from dataclasses import dataclass

from cues.accent import classify_beat
from cues.history import Cue
from cues.source import changed_source, initial_source
from scores.editions import Edition
from sessions.lifecycle import Run
from sessions.order_results import TempoReceipt


@dataclass(frozen=True)
class ReconciledRun:
    run: Run
    edition: Edition
    cues: tuple[Cue, ...]
    receipts: tuple[TempoReceipt, ...]


def reconcile_run(run: Run, edition: Edition, cues: list[Cue],
                  receipts: list[TempoReceipt]) -> ReconciledRun:
    if run.edition_id != edition.edition_id:
        raise RuntimeError('edition does not belong to the closing run')
    for receipt in receipts:
        if receipt.run_id != run.run_id:
            raise RuntimeError('tempo receipt does not belong to the closing run')
        if not 1 <= receipt.beat <= len(edition.proof.beat_map):
            raise RuntimeError('tempo receipt falls outside the frozen score')
    if any(current.at < previous.at for previous, current in zip(receipts, receipts[1:])):
        raise RuntimeError('tempo receipt times contradict device application order')

    source = initial_source(edition.proof.beat_length)
    receipt_index = 0
    previous_time = None
    for seq, cue in enumerate(cues, 1):
        if (cue.run_id, cue.edition_id, cue.seq) != (run.run_id, run.edition_id, seq):
            raise RuntimeError('cue identity or playback sequence does not reconcile')
        # seq numbers the cues actually heard in order; beat keeps the frozen
        # score numbering, so a missed shared beat may leave a seq gap.
        if cue.position != classify_beat(edition.proof.beat_map, cue.position.beat):
            raise RuntimeError('cue position contradicts the frozen score')
        if previous_time is not None and cue.at <= previous_time:
            raise RuntimeError('cue times are outside playback order')
        previous_time = cue.at
        # A cue at the change instant was reached under the preceding speed.
        while receipt_index < len(receipts) and receipts[receipt_index].at < cue.at:
            receipt = receipts[receipt_index]
            source = changed_source(receipt.order_id, receipt.beat_length)
            receipt_index += 1
        if cue.source != source:
            raise RuntimeError('cue speed origin has no matching playback evidence')
    return ReconciledRun(run, edition, tuple(cues), tuple(receipts))
