"""Roda trabalho demorado em outra thread e entrega o retorno à interface."""

import queue
import threading
import traceback

POLL_MS = 50


class Background:
    def __init__(self, schedule):
        """`schedule(ms, função)` é o `after` do Tk."""
        self._schedule = schedule
        self._finished = queue.Queue()
        self._pending = 0

    def run(self, work, done, failed):
        """Chamar na thread da interface.

        `done(retorno)` e `failed(exceção)` também rodam nela.
        """

        def target():
            try:
                outcome = (done, work())
            except Exception as error:
                traceback.print_exc()
                outcome = (failed, error)
            self._finished.put(outcome)

        self._pending += 1
        if self._pending == 1:
            self._schedule(POLL_MS, self.poll)
        threading.Thread(target=target, daemon=True).start()

    def poll(self):
        while True:
            try:
                callback, value = self._finished.get_nowait()
            except queue.Empty:
                break
            self._pending -= 1
            callback(value)
        if self._pending:
            self._schedule(POLL_MS, self.poll)
