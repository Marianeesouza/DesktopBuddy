"""Cronômetro de foco, sem threads e sem dependência da interface.

Quem usa a classe chama `tick()` periodicamente. O tempo vem de um relógio
injetável, o que permite testar sem esperar.
"""

import math
import time
from enum import Enum, auto


class Phase(Enum):
    IDLE = auto()
    FOCUS = auto()
    BREAK = auto()


class Event(Enum):
    FOCUS_STARTED = auto()
    BREAK_STARTED = auto()
    FINISHED = auto()


class Pomodoro:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._reset()

    def _reset(self):
        self.phase = Phase.IDLE
        self.paused = False
        self.cycle = 0
        self.cycles = 0  # 0 = repete até o usuário parar
        self._work = None  # segundos; None = foco livre
        self._break = 0
        self._length = None
        self._accumulated = 0.0
        self._resumed_at = None

    # Consultas

    @property
    def active(self):
        return self.phase is not Phase.IDLE

    @property
    def running(self):
        return self.active and not self.paused

    @property
    def timed(self):
        return self.active and self._length is not None

    def elapsed(self):
        if self._resumed_at is None:
            return self._accumulated
        return self._accumulated + (self._clock() - self._resumed_at)

    def display_seconds(self):
        """Tempo restante da fase ou, no foco livre, o tempo decorrido."""
        if not self.active:
            return 0
        if self._length is None:
            return int(self.elapsed())
        return max(0, math.ceil(self._length - self.elapsed()))

    # Ações

    def start_free(self):
        self._reset()
        self._enter(Phase.FOCUS, None)
        self.cycle = 1

    def start(self, work_minutes, break_minutes, cycles):
        if work_minutes <= 0:
            raise ValueError("O tempo de foco precisa ser maior que zero.")
        if break_minutes < 0 or cycles < 0:
            raise ValueError("Pausa e ciclos não podem ser negativos.")
        self._reset()
        self._work = work_minutes * 60
        self._break = break_minutes * 60
        self.cycles = cycles
        self.cycle = 1
        self._enter(Phase.FOCUS, self._work)

    def stop(self):
        self._reset()

    def pause(self):
        if not self.running:
            return
        self._accumulated = self.elapsed()
        self._resumed_at = None
        self.paused = True

    def resume(self):
        if not self.active or not self.paused:
            return
        self._resumed_at = self._clock()
        self.paused = False

    def extend(self, minutes):
        """Acrescenta minutos à fase atual. Retorna False no foco livre."""
        if not self.timed:
            return False
        self._length += minutes * 60
        return True

    def skip(self):
        """Encerra a fase atual agora. Não se aplica ao foco livre."""
        if not self.timed:
            return None
        return self._advance()

    def tick(self):
        """Avança de fase quando o tempo acaba.

        Faz no máximo uma troca por chamada. Se o computador ficou suspenso,
        a fase seguinte começa agora em vez de várias serem consumidas.
        """
        if self.running and self.timed and self.elapsed() >= self._length:
            return self._advance()
        return None

    # Internos

    def _enter(self, phase, length):
        self.phase = phase
        self.paused = False
        self._length = length
        self._accumulated = 0.0
        self._resumed_at = self._clock()

    def _advance(self):
        if self.phase is Phase.FOCUS:
            if self.cycles and self.cycle >= self.cycles:
                # O último ciclo termina no foco, sem uma pausa sobrando.
                self._reset()
                return Event.FINISHED
            if self._break:
                self._enter(Phase.BREAK, self._break)
                return Event.BREAK_STARTED
        self.cycle += 1
        self._enter(Phase.FOCUS, self._work)
        return Event.FOCUS_STARTED


def format_seconds(seconds):
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"
