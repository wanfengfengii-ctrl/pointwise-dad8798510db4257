"""Shared cue sheets: one registered instant shared by two rehearsals.

The module is the coordination layer described in SHARED_CUES.md.  The local
clock and phase machine stay the original one (player.phase conventions); only
the designated beat of each side is routed through the shared adjudication.
"""
from dataclasses import replace
import json
import os
from fractions import Fraction
import sqlite3

from cues.accent import classify_beat
from cues.readback import attach_shared_sound
from cues.output import emit_cue
from player.clock import elapsed_since, parse_local_time
from player.phase import BeatBoundary, advance_phase
from player.state import load_device_state, save_device_state
from scores.durations import encode_rational, parse_rational
from scores.editions import read_edition
from sessions.database import Conflict
from sessions.lifecycle import read_run
from sessions.tempo_orders import list_tempo_orders


POLICY_FIRST_ARRIVAL = 'first_arrival'
POLICY_B_PRIORITY = 'b_priority'
POLICIES = (POLICY_FIRST_ARRIVAL, POLICY_B_PRIORITY)

_SOUND_PREFIX = 'sound-'


def resolve_policy(policy: str | None) -> str:
    if policy is None:
        policy = (os.environ.get('SHARED_CUE_POLICY')
                  or os.environ.get('SHARED_POLICY')
                  or POLICY_FIRST_ARRIVAL)
    if not isinstance(policy, str) or policy not in POLICIES:
        raise ValueError("policy must be 'first_arrival' or 'b_priority'")
    return policy


def sound_id_for(shared_id: str) -> str:
    return f'{_SOUND_PREFIX}{shared_id}'


# ---------------------------------------------------------------------------
# Request parsing and registration
# ---------------------------------------------------------------------------

def _nonempty_text(value: object, field: str) -> str:
    if isinstance(value, str) and value.strip():
        return value
    raise ValueError(f'{field} must be a nonempty string')


def _positive_beat(value: object, field: str) -> int:
    if type(value) is not int or isinstance(value, bool) or value < 1:
        raise ValueError(f'{field} must be an integer starting from 1')
    return value


def _parse_side(value: object, prefix: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f'{prefix} must be an object with run_id and beat')
    return {
        'run_id': _nonempty_text(value.get('run_id'), f'{prefix}.run_id'),
        'beat': _positive_beat(value.get('beat'), f'{prefix}.beat'),
    }


def parse_registration(body: dict, server_policy: str) -> tuple[str, dict, dict, str]:
    shared_id = _nonempty_text(body.get('shared_id'), 'shared_id')
    a = _parse_side(body.get('a'), 'a')
    b = _parse_side(body.get('b'), 'b')
    body_policy = body.get('policy')
    if body_policy is None:
        policy = server_policy
    else:
        if not isinstance(body_policy, str) or body_policy not in POLICIES:
            raise ValueError("policy must be 'first_arrival' or 'b_priority'")
        policy = body_policy
    return shared_id, a, b, policy


def _registration_dict(row: sqlite3.Row) -> dict:
    return {
        'shared_id': row['shared_id'],
        'at': row['at'],
        'policy': row['policy'],
        'a': {'run_id': row['a_run_id'], 'beat': row['a_beat'], 'accent': row['a_accent']},
        'b': {'run_id': row['b_run_id'], 'beat': row['b_beat'], 'accent': row['b_accent']},
    }


def register_shared_cue(db: sqlite3.Connection, body: object, server_policy: str) -> dict:
    if not isinstance(body, dict):
        raise ValueError('request body must be an object')
    shared_id, a, b, policy = parse_registration(body, server_policy)

    previous = db.execute(
        'SELECT * FROM shared_cue_sheets WHERE shared_id = ?', (shared_id,),
    ).fetchone()
    if previous is not None:
        if (previous['a_run_id'], previous['a_beat'],
                previous['b_run_id'], previous['b_beat']) != (
                a['run_id'], a['beat'], b['run_id'], b['beat']):
            raise Conflict('shared_id already binds different shared cue parameters')
        # Original number with identical parameters re-claims the registration.
        return _registration_dict(previous)

    run_a = read_run(db, a['run_id'])  # unknown reference -> KeyError -> 404
    run_b = read_run(db, b['run_id'])
    if run_a.run_id == run_b.run_id:
        raise Conflict('the two shared cue sessions must be different runs')

    for spec, run in ((a, run_a), (b, run_b)):
        if run.state == 'closed':
            raise Conflict(f'run {run.run_id} is already closed')
        device = load_device_state(db, run.run_id)
        if device.phase.beat != 0:
            raise Conflict(f'run {run.run_id} has already started walking its beat')
        if list_tempo_orders(db, run.run_id):
            raise Conflict(f'run {run.run_id} already has a tempo change order')
        if db.execute(
            'SELECT 1 FROM shared_cue_sides WHERE run_id = ? LIMIT 1', (run.run_id,),
        ).fetchone() is not None:
            raise Conflict(f'run {run.run_id} already joins another shared cue sheet')

    edition_a = read_edition(db, run_a.edition_id)
    edition_b = read_edition(db, run_b.edition_id)
    if not 1 <= a['beat'] <= len(edition_a.proof.beat_map):
        raise ValueError('a.beat is outside the frozen score')
    if not 1 <= b['beat'] <= len(edition_b.proof.beat_map):
        raise ValueError('b.beat is outside the frozen score')

    at_a = (a['beat'] - 1) * edition_a.proof.beat_length
    at_b = (b['beat'] - 1) * edition_b.proof.beat_length
    if at_a != at_b:
        raise Conflict(
            'the two designated beats do not arrive at the same instant '
            'under the frozen edition initial beat length',
        )

    accent_a = classify_beat(edition_a.proof.beat_map, a['beat']).accent
    accent_b = classify_beat(edition_b.proof.beat_map, b['beat']).accent
    at_text = encode_rational(at_a)

    db.execute(
        '''INSERT INTO shared_cue_sheets
           (shared_id, policy, at, a_run_id, a_beat, a_accent, b_run_id, b_beat, b_accent)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (shared_id, policy, at_text,
         a['run_id'], a['beat'], accent_a,
         b['run_id'], b['beat'], accent_b),
    )
    db.execute(
        '''INSERT INTO shared_cue_sides (shared_id, side, run_id, beat, state)
           VALUES (?, 'a', ?, ?, 'pending')''',
        (shared_id, a['run_id'], a['beat']),
    )
    db.execute(
        '''INSERT INTO shared_cue_sides (shared_id, side, run_id, beat, state)
           VALUES (?, 'b', ?, ?, 'pending')''',
        (shared_id, b['run_id'], b['beat']),
    )
    return _registration_dict(db.execute(
        'SELECT * FROM shared_cue_sheets WHERE shared_id = ?', (shared_id,),
    ).fetchone())


# ---------------------------------------------------------------------------
# Read-only query and book support
# ---------------------------------------------------------------------------

def _sound_dict(row: sqlite3.Row) -> dict:
    return {
        'sound_id': row['sound_id'], 'at': row['at'], 'accent': row['accent'],
        'origin_run_id': row['origin_run_id'], 'origin_beat': row['origin_beat'],
    }


def _side_dict(sheet: sqlite3.Row, side: sqlite3.Row) -> dict:
    accent = sheet['a_accent'] if side['side'] == 'a' else sheet['b_accent']
    return {
        'run_id': side['run_id'], 'beat': side['beat'], 'accent': accent,
        'state': side['state'], 'arrived_at': side['arrived_at'],
        'sound_id': side['sound_id'],
    }


def read_shared_cue(db: sqlite3.Connection, shared_id: str) -> dict:
    sheet = db.execute(
        'SELECT * FROM shared_cue_sheets WHERE shared_id = ?', (shared_id,),
    ).fetchone()
    if sheet is None:
        raise KeyError('unknown shared_id')
    sides = {
        row['side']: row for row in db.execute(
            'SELECT * FROM shared_cue_sides WHERE shared_id = ?', (shared_id,),
        )
    }
    sound = db.execute(
        'SELECT * FROM shared_sounds WHERE shared_id = ?', (shared_id,),
    ).fetchone()
    return {
        'shared_id': sheet['shared_id'], 'at': sheet['at'], 'policy': sheet['policy'],
        'a': _side_dict(sheet, sides['a']),
        'b': _side_dict(sheet, sides['b']),
        'sound': None if sound is None else _sound_dict(sound),
    }


def get_sheet_for_run(db: sqlite3.Connection, run_id: str):
    side = db.execute(
        'SELECT * FROM shared_cue_sides WHERE run_id = ?', (run_id,),
    ).fetchone()
    if side is None:
        return None
    sheet = db.execute(
        'SELECT * FROM shared_cue_sheets WHERE shared_id = ?', (side['shared_id'],),
    ).fetchone()
    return sheet, side


def shared_close_pending(db: sqlite3.Connection, run_id: str) -> bool:
    found = get_sheet_for_run(db, run_id)
    if found is None:
        return False
    sheet, _side = found
    row = db.execute(
        "SELECT COUNT(*) AS n FROM shared_cue_sides "
        "WHERE shared_id = ? AND state = 'pending'", (sheet['shared_id'],),
    ).fetchone()
    return row['n'] > 0


def build_shared_cue_entry(db: sqlite3.Connection, run_id: str) -> dict | None:
    found = get_sheet_for_run(db, run_id)
    if found is None:
        return None
    sheet, side = found
    sound = db.execute(
        'SELECT * FROM shared_sounds WHERE shared_id = ?', (sheet['shared_id'],),
    ).fetchone()
    sound_view = None
    if side['state'] != 'separated' and sound is not None:
        sound_view = _sound_dict(sound)
    return {
        'shared_id': sheet['shared_id'],
        'beat': side['beat'],
        'state': side['state'],
        'arrived_at': side['arrived_at'],
        'sound': sound_view,
    }


# ---------------------------------------------------------------------------
# Adjudication state machine
# ---------------------------------------------------------------------------

def _update_side(db: sqlite3.Connection, shared_id: str, which: str,
                 state: str, arrived_at: Fraction | None, sound_id: str | None) -> None:
    db.execute(
        '''UPDATE shared_cue_sides
           SET state = ?, arrived_at = ?, sound_id = ?
           WHERE shared_id = ? AND side = ?''',
        (state,
         encode_rational(arrived_at) if arrived_at is not None else None,
         sound_id, shared_id, which),
    )


def earliest_designated_arrival(device, beat: int) -> Fraction | None:
    """Earliest absolute local time at which `beat` can still be reached.

    Uses the persisted watermark/phase exactly like player.phase does.  Returns
    None when the beat has already been crossed.
    """
    phase = device.phase
    if beat <= phase.beat:
        return None
    if phase.beat == 0:
        return (beat - 1) * device.source.beat_length
    remaining = (1 - phase.progress) * device.source.beat_length
    return device.at + remaining + (beat - phase.beat - 1) * device.source.beat_length


def _settle_designated(db: sqlite3.Connection, sheet: sqlite3.Row, side: sqlite3.Row,
                       at: Fraction, emit_designated):
    """Settle one side's designated arrival at actual time `at`.

    `emit_designated` appends the run's local cue for the boundary and returns
    the Cue (or None for a duplicate).  Returns (response_state, cue) where
    response_state is 'waiting' only for a deferred b-priority A decision.
    """
    shared_id = sheet['shared_id']
    which = side['side']
    self_accent = sheet['a_accent'] if which == 'a' else sheet['b_accent']
    other_which = 'b' if which == 'a' else 'a'
    other_accent = sheet['b_accent'] if which == 'a' else sheet['a_accent']
    registered_at = parse_rational(sheet['at'])
    sound = db.execute(
        'SELECT * FROM shared_sounds WHERE shared_id = ?', (shared_id,),
    ).fetchone()

    # A pause or other clock movement made the designated beat late: it sounds
    # on its own and the two registered instants have separated.
    if at != registered_at:
        cue = emit_designated()
        _update_side(db, shared_id, which, 'separated', at, None)
        return 'applied', cue

    if sound is not None:
        if sound['accent'] == self_accent:
            # Same instant and same timbre: both sessions recognize this one sound.
            cue = emit_designated()
            _update_side(db, shared_id, which, 'heard', at, sound['sound_id'])
            return 'applied', cue
        # Different timbre at the registered instant: the required color was
        # not heard through the shared sound -> this side records a missed beat.
        _update_side(db, shared_id, which, 'missed', at, None)
        return 'applied', None

    # No shared sound exists yet.
    if (sheet['policy'] == POLICY_B_PRIORITY and which == 'a'
            and self_accent != other_accent):
        other = db.execute(
            'SELECT * FROM shared_cue_sides WHERE shared_id = ? AND side = ?',
            (shared_id, other_which),
        ).fetchone()
        if other['state'] == 'pending':
            other_device = load_device_state(db, other['run_id'])
            earliest = earliest_designated_arrival(other_device, other['beat'])
            # B may still reach the registered instant -> A waits without acting.
            if earliest is not None and earliest <= registered_at:
                return 'waiting', None
            # B's phase and time already prove its beat can only be late.

    # First effective on-time arrival (first-arrival policy, the priority side
    # B, a same-timbre pair, or a non-priority A whose rival is proven late).
    cue = emit_designated()
    if cue is not None:
        origin_seq = cue.seq
    else:
        existing = db.execute(
            'SELECT seq FROM cues WHERE run_id = ? AND beat = ?',
            (side['run_id'], side['beat']),
        ).fetchone()
        origin_seq = existing['seq'] if existing is not None else 0
    sound_id = sound_id_for(shared_id)
    db.execute(
        '''INSERT INTO shared_sounds
           (sound_id, shared_id, at, accent, origin_run_id, origin_beat, origin_seq)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (sound_id, shared_id, encode_rational(at), self_accent,
         side['run_id'], side['beat'], origin_seq),
    )
    _update_side(db, shared_id, which, 'heard', at, sound_id)
    return 'applied', cue


# ---------------------------------------------------------------------------
# Shared /local actions with action_id idempotency
# ---------------------------------------------------------------------------

def _build_response(db: sqlite3.Connection, run_id: str, state, cues: list,
                    response_state: str) -> dict:
    enriched = attach_shared_sound(db, run_id, cues)
    return {
        'position': state.as_dict(),
        'cues': [cue.as_dict() for cue in enriched],
        'state': response_state,
    }


def _apply_pause_flag(state, action: str):
    if action == 'advance':
        return state
    want_paused = action == 'pause'
    if state.paused == want_paused:
        return state
    return replace(state, paused=want_paused)


def _emit_boundaries(db: sqlite3.Connection, state, boundaries, edition):
    cues = []
    for boundary in boundaries:
        cue = emit_cue(db, state.run_id, edition, boundary, state.source)
        if cue is not None:
            cues.append(cue)
    return cues


def _advance_shared_clock(db: sqlite3.Connection, state, at: Fraction,
                          sheet: sqlite3.Row, side: sqlite3.Row):
    """Move the local clock; intercept the designated boundary for adjudication."""
    elapsed = elapsed_since(state.at, at)
    phase = state.phase
    cues: list = []
    response_state = 'applied'
    deferred: BeatBoundary | None = None

    if not state.paused:
        edition = read_edition(db, state.edition_id)
        phase, boundaries = advance_phase(
            phase, state.at, elapsed, state.source.beat_length,
            len(edition.proof.beat_map),
        )
        for boundary in boundaries:
            if boundary.beat == side['beat']:
                outcome, cue = _settle_designated(
                    db, sheet, side, boundary.at,
                    lambda boundary=boundary, edition=edition:
                        emit_cue(db, state.run_id, edition, boundary, state.source),
                )
                if outcome == 'waiting':
                    response_state = 'waiting'
                    deferred = boundary
                elif cue is not None:
                    cues.append(cue)
            else:
                cue = emit_cue(db, state.run_id, edition, boundary, state.source)
                if cue is not None:
                    cues.append(cue)

    advanced = replace(state, at=at, phase=phase)
    save_device_state(db, advanced)
    return advanced, cues, response_state, deferred


def apply_local_http(db: sqlite3.Connection, run_id: str, action: str,
                     at_value: object, action_id: object) -> dict:
    found = get_sheet_for_run(db, run_id)
    if found is None:
        # Ordinary rehearsal: the original contract; action_id is not tracked.
        from player.transport import apply_local_action
        state, cues = apply_local_action(db, run_id, action, at_value)
        return {'position': state.as_dict(), 'cues': [cue.as_dict() for cue in cues]}
    sheet, side = found
    return apply_shared_local_action(db, sheet, side, run_id, action, at_value, action_id)


def apply_shared_local_action(db: sqlite3.Connection, sheet: sqlite3.Row,
                              side: sqlite3.Row, run_id: str, action: str,
                              at_value: object, action_id: object) -> dict:
    if not isinstance(action_id, str) or not action_id.strip():
        raise ValueError('shared-cue local actions require a nonempty action_id')
    if action not in ('advance', 'pause', 'resume'):
        raise ValueError('unknown local action')
    at = parse_local_time(at_value)
    at_key = encode_rational(at)

    record = db.execute(
        'SELECT * FROM shared_local_actions WHERE run_id = ? AND action_id = ?',
        (run_id, action_id),
    ).fetchone()
    if record is not None:
        if record['action'] != action or parse_rational(record['at']) != at:
            raise Conflict('action_id already binds different action parameters')
        if record['status'] == 'applied':
            # Completed report re-claimed with identical parameters.
            return json.loads(record['response'])
        return _continue_waiting_action(db, sheet, side, record, action, at)

    waiting_other = db.execute(
        "SELECT action_id FROM shared_local_actions "
        "WHERE run_id = ? AND status = 'waiting' LIMIT 1", (run_id,),
    ).fetchone()
    if waiting_other is not None:
        raise Conflict(
            'a pending shared-cue action must be continued with its original action_id',
        )

    state = load_device_state(db, run_id)
    if state.closed:
        raise Conflict('rehearsal is closed')

    advanced, cues, response_state, deferred = _advance_shared_clock(
        db, state, at, sheet, side,
    )
    advanced = _apply_pause_flag(advanced, action)
    save_device_state(db, advanced)

    response = _build_response(db, run_id, advanced, cues, response_state)
    db.execute(
        '''INSERT INTO shared_local_actions
           (run_id, action_id, action, at, status, response, pending_beat, pending_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (run_id, action_id, action, at_key, response['state'],
         json.dumps(response, ensure_ascii=False),
         deferred.beat if deferred is not None else None,
         encode_rational(deferred.at) if deferred is not None else None),
    )
    return response


def _continue_waiting_action(db: sqlite3.Connection, sheet: sqlite3.Row,
                             side: sqlite3.Row, record: sqlite3.Row,
                             action: str, at: Fraction) -> dict:
    run_id = side['run_id']
    state = load_device_state(db, run_id)
    # Re-run the clock with the original parameters; the first call already
    # moved the watermark, so a same-parameter replay crosses no new boundary.
    elapsed = elapsed_since(state.at, at)
    phase = state.phase
    cues: list = []
    if not state.paused and elapsed >= 0:
        edition = read_edition(db, state.edition_id)
        phase, boundaries = advance_phase(
            phase, state.at, elapsed, state.source.beat_length,
            len(edition.proof.beat_map),
        )
        cues = _emit_boundaries(db, state, boundaries, edition)
    advanced = replace(state, at=at, phase=phase)
    advanced = _apply_pause_flag(advanced, action)
    save_device_state(db, advanced)

    pending_at = (parse_rational(record['pending_at'])
                  if record['pending_at'] else parse_rational(sheet['at']))
    edition = read_edition(db, advanced.edition_id)
    boundary = BeatBoundary(side['beat'], pending_at)
    settle_state, designated = _settle_designated(
        db, sheet, side, pending_at,
        lambda: emit_cue(db, run_id, edition, boundary, advanced.source),
    )
    if designated is not None:
        cues.append(designated)

    response_state = 'waiting' if settle_state == 'waiting' else 'applied'
    response = _build_response(db, run_id, advanced, cues, response_state)
    pending_at_text = (encode_rational(pending_at)
                       if response_state == 'waiting' else record['pending_at'])
    db.execute(
        '''UPDATE shared_local_actions
           SET status = ?, response = ?, pending_at = ?
           WHERE run_id = ? AND action_id = ?''',
        (response_state, json.dumps(response, ensure_ascii=False),
         pending_at_text, run_id, record['action_id']),
    )
    return response
