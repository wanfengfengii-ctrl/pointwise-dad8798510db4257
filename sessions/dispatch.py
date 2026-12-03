from typing import Protocol

from player.clock import LocalClock
from player.tempo import BoundaryTempoObservation, apply_boundary_tempo, observe_boundary_tempo
from sessions.database import Store
from sessions.tempo_orders import TempoOrder


class TempoPort(Protocol):
    def deliver(self, order: TempoOrder) -> BoundaryTempoObservation | None: ...

    def observe(self, order_id: str) -> BoundaryTempoObservation | None: ...


class LocalTempoPort:
    def __init__(self, store: Store, clock: LocalClock | None = None):
        self.store = store
        self.clock = clock

    def deliver(self, order: TempoOrder) -> BoundaryTempoObservation | None:
        with self.store.write() as db:
            return apply_boundary_tempo(db, order.run_id, order.order_id, order.beat_length, self.clock)

    def observe(self, order_id: str) -> BoundaryTempoObservation | None:
        with self.store.read() as db:
            return observe_boundary_tempo(db, order_id)


def deliver_tempo(port: TempoPort, order: TempoOrder) -> BoundaryTempoObservation | None:
    try:
        return port.deliver(order)
    except (TimeoutError, ConnectionError):
        return None


def query_tempo_observation(port: TempoPort, order_id: str) -> BoundaryTempoObservation | None:
    try:
        return port.observe(order_id)
    except (TimeoutError, ConnectionError):
        return None
