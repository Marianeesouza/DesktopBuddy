"""Roda o agente em segundo plano sem deixar outra thread tocar na interface.

A thread de trabalho só faz a rede. Quando o modelo pede uma função, ela
coloca o pedido numa fila e espera; a thread da interface executa e responde.
A interface nunca espera pela thread de trabalho.
"""

import queue
import threading
import traceback

from buddy.actions import Result
from buddy.agent.loop import AgentError, Cancelled

POLL_MS = 50


class _Job:
    def __init__(self):
        self.events = queue.Queue()
        self.cancelled = threading.Event()


class AgentRunner:
    def __init__(self, agent, execute, schedule, on_action, on_done):
        """
        execute(nome, parâmetros) -> Result   roda na thread da interface
        schedule(ms, função)                  ex.: o `after` do Tk
        on_action(Result)                     uma função foi executada
        on_done(texto, falhou)                o pedido terminou
        """
        self.agent = agent
        self._execute = execute
        self._schedule = schedule
        self._on_action = on_action
        self._on_done = on_done
        self._job = None

    @property
    def busy(self):
        return self._job is not None

    def submit(self, text):
        if self.busy:
            return False
        job = self._job = _Job()
        threading.Thread(target=self._work, args=(job, text), daemon=True).start()
        self._schedule(POLL_MS, lambda: self._keep_polling(job))
        return True

    def cancel(self):
        """Depois disto, nenhuma função pedida por este trabalho é executada."""
        if self._job:
            self._job.cancelled.set()
            self._job = None

    # Thread de trabalho

    def _work(self, job, text):
        try:
            reply = self.agent.run(
                text,
                execute=lambda name, arguments: self._ask_interface(job, name, arguments),
                cancelled=job.cancelled.is_set,
            )
            job.events.put(("done", reply, False))
        except Cancelled:
            pass
        except AgentError as error:
            job.events.put(("done", str(error), True))
        except Exception:
            traceback.print_exc()
            job.events.put(("done", "Erro inesperado no agente.", True))

    def _ask_interface(self, job, name, arguments):
        answer = queue.Queue(maxsize=1)
        job.events.put(("call", name, arguments, answer))
        while not job.cancelled.is_set():
            try:
                return answer.get(timeout=0.1)
            except queue.Empty:
                pass
        raise Cancelled

    # Thread da interface

    def poll(self, job):
        while job is self._job:
            try:
                event = job.events.get_nowait()
            except queue.Empty:
                return
            if event[0] == "done":
                self._job = None
                self._on_done(event[1], event[2])
                return
            _kind, name, arguments, answer = event
            try:
                result = self._execute(name, arguments)
            except Exception:
                traceback.print_exc()
                result = Result(False, f"Erro inesperado em {name}.")
            answer.put(result)
            self._on_action(result)

    def _keep_polling(self, job):
        self.poll(job)
        if job is self._job:
            self._schedule(POLL_MS, lambda: self._keep_polling(job))
