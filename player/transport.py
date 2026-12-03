from dataclasses import replace
from fractions import Fraction
import sqlite3

from cues.history import Cue
from cues.output import emit_cue
from player.clock import elapsed_since, parse_local_time
from player.phase import advance_phase
from player.state import DeviceState, load_device_state, save_device_state
from scores.editions import read_edition
from sessions.database import Conflict


def advance_device(db: sqlite3.Connection, state: DeviceState,
                   at: Fraction) -> tuple[DeviceState, list[Cue]]:
    if state.closed:
        raise Conflict('rehearsal is closed')
    elapsed = elapsed_since(state.at, at)
    cues = []
    phase = state.phase
    if not state.paused:
        edition = read_edition(db, state.edition_id)
        phase, boundaries = advance_phase(
            phase, state.at, elapsed, state.source.beat_length, len(edition.proof.beat_map),
        )
        for boundary in boundaries:
            cue = emit_cue(db, state.run_id, edition, boundary, state.source)
            if cue is not None:
                cues.append(cue)
    advanced = replace(state, at=at, phase=phase)
    if advanced != state:
        save_device_state(db, advanced)
    return advanced, cues


def apply_local_action(db: sqlite3.Connection, run_id: str, action: str,
                       at: object) -> tuple[DeviceState, list[Cue]]:
    if action not in ('advance', 'pause', 'resume'):
        raise ValueError('unknown local action')
    state = load_device_state(db, run_id)
    current, cues = advance_device(db, state, parse_local_time(at))
    if action != 'advance':
        paused = action == 'pause'
        if current.paused != paused:
            current = replace(current, paused=paused)
            save_device_state(db, current)
    return current, cues
