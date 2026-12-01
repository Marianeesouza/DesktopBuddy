"""Liga o cronômetro, as preferências e as janelas."""

import time
import tkinter as tk
import webbrowser

from buddy import commands, focus_actions, task_actions
from buddy.actions import Registry, Result
from buddy.agent.gemini import GeminiModel, load_api_key
from buddy.agent.loop import Agent
from buddy.agent.runner import AgentRunner
from buddy.background import Background
from buddy.config import PROJECT_ROOT, Settings, load_config
from buddy.github.client import GraphQL, get_token
from buddy.github.store import ProjectStore
from buddy.pomodoro import Event, Phase, Pomodoro, format_seconds
from buddy.sprites import SpriteStore, snap_size
from buddy.ui import theme
from buddy.ui.panel import Panel
from buddy.ui.sprite_window import SpriteWindow
from buddy.ui.toast import Toast
from buddy.winapi import enable_dpi_awareness

TICK_MS = 250
MAX_REPLY = 700
TASK_ACTIONS = ("tasks_refresh", "tasks_changed", "task_start", "task_complete", "task_create", "task_open")


class App:
    def __init__(self, settings=None, config=None, store=None):
        enable_dpi_awareness()
        self.config = config or load_config()
        self.settings = settings or Settings(self.config)
        self.timer = Pomodoro()
        self.actions = Registry()
        focus_actions.register(
            self.actions, self.timer, self.settings,
            on_phase_change=lambda event: self._announce(event, sound=False),
        )
        self.store = store or self._create_store()
        task_actions.register(self.actions, self.store)
        self.current_task = None  # (id, título) da tarefa em foco
        self._pending_tasks = set()
        self._loading_tasks = False
        self._creating_task = False
        self._tasks_error = None
        self._tick_id = None
        self._runner = None  # criado no primeiro pedido ao agente

        self.root = tk.Tk()
        self.root.title("Desktop Buddy")
        self.background = Background(self.root.after)
        self.scale = self.root.winfo_fpixels("1i") / 96
        self._build_sprite()

        panel_width = round(340 * self.scale)
        self.panel = Panel(self.root, panel_width, self.scale, self.settings, self.dispatch)
        self.toast = Toast(self.root, round(260 * self.scale), self.scale, self.refresh)
        self.menu = tk.Menu(self.root, tearoff=False)

        self.sprite.place(self.settings["position"])
        self.refresh()

    def run(self):
        self.root.mainloop()

    def _create_store(self):
        config = self.config["github"]
        graphql = GraphQL(lambda: get_token(config["account"], PROJECT_ROOT / ".env"))
        return ProjectStore(config, graphql, self.settings.path.with_name("github_cache.json"))

    def _build_sprite(self):
        size = snap_size(self.settings["sprite_size"] * self.scale)
        store = SpriteStore(self.config["sprites"], size, theme.KEY_COLOR)
        self.sprite = SpriteWindow(
            self.root, store, size, self.scale,
            on_click=self.toggle_panel,
            on_menu=self.show_menu,
            on_moved=self._on_moved,
        )

    # Ações

    def dispatch(self, action, **arguments):
        """Executa uma ação vinda de botão, menu ou comando.

        Retorna False se não foi possível, para o texto digitado continuar no
        campo.
        """
        if action == "command":
            return self._run_command(arguments["text"])
        if action in TASK_ACTIONS:
            getattr(self, f"_{action}")(**arguments)
            return True
        if action in self.actions:
            return self._run_action(action, arguments).ok

        if action == "settings":
            self.panel.show_settings()
        elif action == "save_settings":
            self._save_settings(arguments)
        elif action == "close_panel":
            self.panel.hide()
        elif action == "help":
            self.panel.set_feedback(commands.HELP)
        elif action == "new_conversation":
            self._new_conversation()
        elif action == "cancel_agent":
            self._cancel_agent()
        elif action == "show_tasks":
            self.panel.show_page("tasks")
            self._tasks_opened()
        elif action == "tasks_opened":
            self._tasks_opened()
        elif action == "quit":
            self.quit()
            return True
        else:
            raise ValueError(f"Ação desconhecida: {action}")

        self.refresh()
        return True

    def _run_action(self, name, arguments):
        """Para funções locais e imediatas."""
        result = self.actions.run(name, arguments)
        if not result.ok:
            self.panel.set_feedback(result.message, error=True)
        self._after_action(name, arguments, result)
        return result

    def perform(self, name, arguments, done):
        """Executa qualquer função; `done(Result)` roda na thread da interface."""
        action = self.actions.get(name)
        if action is None or not action.background:
            result = self.actions.run(name, arguments)
            self._after_action(name, arguments, result)
            done(result)
            return

        def finished(result):
            self._after_action(name, arguments, result)
            done(result)

        self.background.run(
            lambda: self.actions.run(name, arguments),
            done=finished,
            failed=lambda _error: finished(Result(False, f"Erro inesperado em {name}.")),
        )

    def _after_action(self, name, arguments, result):
        if result.ok:
            if name == "stop_focus":
                self.current_task = None
            elif name == "start_task":
                self.current_task = (arguments["task_id"], result.data["titulo"])
            elif name == "complete_task" and self.current_task:
                if self.current_task[0] == arguments["task_id"]:
                    self.current_task = None
        self.refresh()
        self._schedule_tick()

    # Tarefas (botões e comandos; o clique do usuário já é a autorização)

    def _tasks_opened(self):
        if self.store.is_stale():
            self._tasks_refresh()
        else:
            self.refresh_tasks_view()

    def _tasks_changed(self):
        self.refresh_tasks_view()

    def _tasks_refresh(self):
        if self._loading_tasks:
            return
        self._loading_tasks = True

        def done(result):
            self._loading_tasks = False
            self._tasks_error = None if result.ok else result.message
            self.refresh_tasks_view()

        self.perform("refresh_tasks", {}, done)
        self.refresh_tasks_view()

    def _task_change(self, name, task_id):
        """Roda uma alteração em uma tarefa, sem permitir cliques repetidos."""
        if task_id in self._pending_tasks:
            return
        self._pending_tasks.add(task_id)

        def done(result):
            self._pending_tasks.discard(task_id)
            self.panel.set_feedback(result.message, error=not result.ok)
            self.refresh_tasks_view()

        self.perform(name, {"task_id": task_id}, done)
        self.refresh_tasks_view()

    def _task_start(self, task_id):
        task = self.store.snapshot.find(task_id) if self.store.snapshot else None
        if task is None:
            return
        # O foco começa na hora, mesmo que o GitHub demore ou falhe.
        self.current_task = (task.id, task.title)
        if not self.timer.active:
            self._run_action("start_pomodoro", {})
        self.refresh()
        if task.status != self.config["github"]["in_progress_status"]:
            self._task_change("start_task", task_id)
        self.refresh_tasks_view()

    def _task_complete(self, task_id):
        self._task_change("complete_task", task_id)

    def _task_create(self, title):
        if self._creating_task:
            self.panel.set_feedback("Aguarde a tarefa anterior ser criada.", error=True)
            return
        self._creating_task = True

        def done(result):
            self._creating_task = False
            if result.ok:
                self.panel.clear_new_task(title)
            self.panel.set_feedback(result.message, error=not result.ok)
            self.refresh_tasks_view()

        self.perform("create_task", {"title": title}, done)
        self.panel.set_feedback("Criando a tarefa…")
        self.refresh_tasks_view()

    def _task_open(self, task_id):
        task = self.store.snapshot.find(task_id) if self.store.snapshot else None
        if task and task.url and task.url.startswith("https://github.com/"):
            webbrowser.open(task.url)

    def refresh_tasks_view(self):
        view = self.panel.tasks
        self.panel.render_tasks(
            tasks=self.store.select(view.filter),
            status=self._tasks_status(),
            loading=self._loading_tasks,
            pending=self._pending_tasks,
            creating=self._creating_task,
            current_id=self.current_task[0] if self.current_task else None,
        )

    def _tasks_status(self):
        snapshot = self.store.snapshot
        if self._loading_tasks:
            return "Atualizando…"
        saved = ""
        if snapshot:
            saved = time.strftime("%d/%m %H:%M", time.localtime(snapshot.fetched_at))
        if self._tasks_error:
            return f"{self._tasks_error} Mostrando a cópia de {saved}." if snapshot else self._tasks_error
        if snapshot is None:
            return "Ainda sem tarefas."
        origin = "cópia salva de" if snapshot.from_cache else "atualizado em"
        return f"{snapshot.title} · {origin} {saved}"

    def _run_command(self, text):
        try:
            command = commands.parse(text)
        except commands.CommandError as error:
            self.panel.set_feedback(str(error), error=True)
            return False

        if command is None:
            return self._ask_agent(text.strip())

        if command.action not in ("help", "new_conversation"):
            self.panel.set_feedback("")
        if command.action == "get_focus_status":
            result = self._run_action(command.action, command.args)
            self.panel.set_feedback(result.message)
            return True
        return self.dispatch(command.action, **command.args)

    # Agente

    @property
    def agent_busy(self):
        return self._runner is not None and self._runner.busy

    def create_model(self):
        """Ponto único de criação do modelo; os testes o substituem."""
        key = load_api_key(PROJECT_ROOT / ".env")
        if not key:
            return None
        return GeminiModel(key, self.config["agent"]["model"], self.actions)

    def _ask_agent(self, text):
        if not self.settings["agent_enabled"]:
            self.panel.set_feedback(f"Não entendi. Comandos: {commands.HELP}", error=True)
            return False
        if self.agent_busy:
            self.panel.set_feedback("O agente ainda está respondendo. Aguarde ou cancele.", error=True)
            return False
        if self._runner is None:
            model = self.create_model()
            if model is None:
                self.panel.set_feedback(
                    "Para pedidos em texto livre, adicione GEMINI_API_KEY ao arquivo .env. "
                    "Digite ajuda para ver os comandos.",
                    error=True,
                )
                return False
            self._runner = AgentRunner(
                Agent(model, max_steps=self.config["agent"]["max_steps"]),
                execute=self._execute_for_agent,
                schedule=self.root.after,
                on_action=self._on_agent_action,
                on_done=self._on_agent_done,
            )
        self.panel.set_feedback("")
        self.panel.start_agent(text)
        self._runner.submit(text)
        self.refresh()
        return True

    def _execute_for_agent(self, name, arguments, respond):
        problem, question = self.actions.confirmation(name, arguments)
        if problem:
            respond(problem)
        elif question is None:
            self.perform(name, arguments, lambda result: self._agent_performed(result, respond))
        else:
            self._ask_confirmation(name, arguments, question, respond)

    def _ask_confirmation(self, name, arguments, question, respond):
        job_runner = self._runner

        def accept():
            self.panel.close_confirmation()
            if job_runner.busy:
                self.perform(name, arguments, lambda result: self._agent_performed(result, respond))

        def reject():
            self.panel.close_confirmation()
            respond(Result(False, "O usuário não autorizou esta ação."))

        if not self.panel.visible:
            self.toast.dismiss()
            self.panel.unread = True
            self.panel.open()
        self.panel.ask_confirmation(question, accept, reject)
        self.refresh()

    def _agent_performed(self, result, respond):
        respond(result)
        self.refresh_tasks_view()

    def _on_agent_action(self, result):
        self.panel.add_agent_step(result.message, result.ok)

    def _on_agent_done(self, reply, failed):
        if len(reply) > MAX_REPLY:
            reply = reply[:MAX_REPLY].rstrip() + "…"
        self.panel.finish_agent()
        self.panel.set_feedback(reply, error=failed)
        if not self.panel.visible:
            self.panel.unread = True
            self.toast.display(reply)
        self.refresh()

    def _cancel_agent(self):
        if not self.agent_busy:
            return
        self._runner.cancel()
        self.panel.finish_agent()
        self.panel.set_feedback("Pedido cancelado. O que já foi feito continua valendo.")

    def _new_conversation(self):
        if self.agent_busy:
            self.panel.set_feedback("Cancele o pedido atual antes de limpar a conversa.", error=True)
            return
        if self._runner:
            self._runner.agent.reset()
        self.panel.clear_agent_steps()
        self.panel.set_feedback("Conversa com o agente apagada.")

    def _save_settings(self, changes):
        old_size = self.settings["sprite_size"]
        self.settings.update(**changes)
        if self.settings["sprite_size"] != old_size:
            self._rebuild_sprite()
        self.panel.toggle_settings()
        self.panel.set_feedback("Ajustes salvos. Os tempos valem a partir do próximo foco.")

    def _rebuild_sprite(self):
        position = [self.root.winfo_x(), self.root.winfo_y()]
        self.sprite.destroy()
        self._build_sprite()
        self.sprite.place(position)
        self.refresh()
        self.root.update_idletasks()

    # Janelas

    def toggle_panel(self):
        if self.panel.visible:
            self.panel.hide()
        else:
            self.toast.dismiss()
            self.panel.open()
        self.refresh()

    def show_menu(self, event):
        self.menu.delete(0, tk.END)
        self.menu.add_command(label="Abrir painel", command=self._open_panel)
        if not self.timer.active:
            self.menu.add_command(label="Iniciar Pomodoro", command=lambda: self.dispatch("start_pomodoro"))
        else:
            action, text = (
                ("resume_focus", "Continuar") if self.timer.paused else ("pause_focus", "Pausar")
            )
            self.menu.add_command(label=text, command=lambda: self.dispatch(action))
            self.menu.add_command(label="Parar", command=lambda: self.dispatch("stop_focus"))
        self.menu.add_separator()
        self.menu.add_command(label="Sair", command=self.quit)
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def _open_panel(self):
        if not self.panel.visible:
            self.toggle_panel()

    def _on_moved(self, finished):
        for popup in (self.panel, self.toast):
            if popup.visible:
                popup.reposition()
        if finished:
            self.root.update_idletasks()
            self.settings.update(position=[self.root.winfo_x(), self.root.winfo_y()])

    def refresh(self):
        timer = self.timer
        resting = timer.phase is Phase.IDLE
        if self.toast.visible:
            name = "showing"
        elif self.agent_busy:
            name = "thinking"
        elif timer.phase is Phase.FOCUS and not timer.paused:
            name = "focus"
        elif timer.phase is Phase.BREAK:
            name = "break"
        else:
            name = "idle"
        self.sprite.show(name)

        if resting:
            self.sprite.set_badge("")
        else:
            prefix = "pausado " if timer.paused else ""
            color = theme.BREAK if timer.phase is Phase.BREAK else theme.FOCUS
            self.sprite.set_badge(prefix + format_seconds(timer.display_seconds()), color)

        self.panel.refresh(timer, self.current_task[1] if self.current_task else None)

    # Tempo

    def _schedule_tick(self):
        """O relógio só roda enquanto há tempo correndo."""
        if self.timer.running and self._tick_id is None:
            self._tick_id = self.root.after(TICK_MS, self._tick)

    def _tick(self):
        self._tick_id = None
        self._announce(self.timer.tick(), sound=True)
        self.refresh()
        self._schedule_tick()

    def _announce(self, event, sound):
        if event is Event.FINISHED:
            self.current_task = None
        messages = {
            Event.BREAK_STARTED: "Hora da pausa. Levante e descanse os olhos.",
            Event.FOCUS_STARTED: "De volta ao foco!",
            Event.FINISHED: "Pomodoro concluído. Bom trabalho!",
        }
        if event not in messages:
            return
        # Com o painel aberto, o aviso aparece nele para não cobri-lo.
        if self.panel.visible:
            self.panel.set_feedback(messages[event])
        else:
            self.toast.display(messages[event])
        if sound and self.settings["sound"]:
            self.root.bell()

    def quit(self):
        if self._runner:
            self._runner.cancel()
        self.settings.update(position=[self.root.winfo_x(), self.root.winfo_y()])
        self.root.destroy()
