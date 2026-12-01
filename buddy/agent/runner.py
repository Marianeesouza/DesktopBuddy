"""Roda o agente em segundo plano sem deixar outra thread tocar na interface.

A thread de trabalho só fala com o modelo. Quando ele pede uma função, ela
coloca o pedido numa fila e espera. A thread da interface atende quando puder:
na hora, depois de um trabalho em segundo plano ou depois de o usuário
confirmar. A interface nunca espera pela thread de trabalho.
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
        execute(nome, parâmetros, responder)  roda na thread da interface e
            chama responder(Result), agora ou depois, também nela
        schedule(ms, função)                  ex.: o `after` do Tk
        on_action(Result)                     uma função terminou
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
        """Depois disto, nenhuma função nova deste trabalho é executada."""
        if self._job:
            self._job.cancelled.set()
            self._job = None

    def active(self, job):
        return job is self._job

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
        while self.active(job):
            try:
                event = job.events.get_nowait()
            except queue.Empty:
                return
            if event[0] == "done":
                self._job = None
                self._on_done(event[1], event[2])
                return
            _kind, name, arguments, answer = event
            respond = self._responder(job, answer)
            try:
                self._execute(name, arguments, respond)
            except Exception:
                traceback.print_exc()
                respond(Result(False, f"Erro inesperado em {name}."))

    def _responder(self, job, answer):
        answered = []

        def respond(result):
            if answered or not self.active(job):
                return  # repetido, ou o pedido foi cancelado
            answered.append(True)
            self._on_action(result)
            answer.put(result)

        return respond

    def _keep_polling(self, job):
        self.poll(job)
        if self.active(job):
            self._schedule(POLL_MS, lambda: self._keep_polling(job))
