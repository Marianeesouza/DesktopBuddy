"""Funções de foco, registradas para botões, comandos e agente."""

from buddy.actions import ActionError, Parameter
from buddy.commands import MAX_BREAK, MAX_CYCLES, MAX_EXTEND, MAX_WORK
from buddy.pomodoro import Phase, format_seconds


def register(registry, timer, settings, on_phase_change=lambda event: None):
    def require_active():
        if not timer.active:
            raise ActionError("Nenhum foco em andamento.")

    def require_timed(verb):
        require_active()
        if not timer.timed:
            raise ActionError(f"O foco livre não tem fim para {verb}.")

    def status():
        phases = {Phase.IDLE: "parado", Phase.FOCUS: "foco", Phase.BREAK: "pausa"}
        data = {
            "fase": phases[timer.phase],
            "pausado": timer.paused,
            "padroes": {
                "foco_minutos": settings["focus_minutes"],
                "pausa_minutos": settings["break_minutes"],
                "ciclos": settings["cycles"],
            },
        }
        if not timer.active:
            return "Nenhum foco em andamento.", data
        key = "segundos_restantes" if timer.timed else "segundos_decorridos"
        data[key] = timer.display_seconds()
        data["ciclo"] = timer.cycle
        data["total_de_ciclos"] = timer.cycles
        kind = "restantes" if timer.timed else "decorridos"
        return f"{phases[timer.phase].capitalize()}: {format_seconds(timer.display_seconds())} {kind}.", data

    def start_pomodoro(focus_minutes=None, break_minutes=None, cycles=None):
        work = settings["focus_minutes"] if focus_minutes is None else focus_minutes
        pause = settings["break_minutes"] if break_minutes is None else break_minutes
        total = settings["cycles"] if cycles is None else cycles
        timer.start(work, pause, total)
        repeat = f"{total} ciclo(s)" if total else "repetindo sem fim"
        return f"Pomodoro iniciado: {work} min de foco, {pause} min de pausa, {repeat}."

    def start_free_focus():
        timer.start_free()
        return "Foco livre iniciado."

    def pause_focus():
        require_active()
        if timer.paused:
            raise ActionError("Já está pausado.")
        timer.pause()
        return "Tempo pausado."

    def resume_focus():
        require_active()
        if not timer.paused:
            raise ActionError("O tempo já está correndo.")
        timer.resume()
        return "Tempo retomado."

    def stop_focus():
        require_active()
        timer.stop()
        return "Foco encerrado."

    def skip_phase():
        require_timed("pular")
        on_phase_change(timer.skip())
        return "Fase encerrada."

    def extend_phase(minutes):
        require_timed("estender")
        timer.extend(minutes)
        return f"{minutes} min acrescentados."

    registry.add("get_focus_status", "Consulta o estado do cronômetro e os tempos padrão.", status)
    registry.add(
        "start_pomodoro",
        "Inicia um Pomodoro, substituindo o foco atual. Omita o que o usuário não disser para usar o padrão.",
        start_pomodoro,
        {
            "focus_minutes": Parameter("Minutos de foco.", 1, MAX_WORK),
            "break_minutes": Parameter("Minutos de pausa. 0 emenda os ciclos.", 0, MAX_BREAK),
            "cycles": Parameter("Quantidade de ciclos. 0 repete sem fim.", 0, MAX_CYCLES),
        },
    )
    registry.add(
        "start_free_focus",
        "Inicia um foco sem tempo definido, substituindo o atual.",
        start_free_focus,
    )
    registry.add("pause_focus", "Pausa o cronômetro.", pause_focus)
    registry.add("resume_focus", "Retoma o cronômetro pausado.", resume_focus)
    registry.add("stop_focus", "Encerra o foco atual.", stop_focus)
    registry.add("skip_phase", "Encerra agora a fase atual (foco ou pausa) e vai para a próxima.", skip_phase)
    registry.add(
        "extend_phase",
        "Acrescenta minutos à fase atual.",
        extend_phase,
        {"minutes": Parameter("Minutos extras.", 1, MAX_EXTEND, required=True)},
    )
