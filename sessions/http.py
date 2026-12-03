import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from archive.closing import close_run
from archive.lookup import get_book
from cues.readback import read_heard
from player.clock import LocalClock
from scores.editions import publish_edition
from scores.preview import make_preview
from sessions.database import Conflict, Store
from sessions.dispatch import LocalTempoPort, TempoPort, deliver_tempo, query_tempo_observation
from sessions.opening import open_run
from sessions.order_results import get_order_status, record_receipt
from sessions.shared_cues import (
    apply_local_http,
    read_shared_cue,
    register_shared_cue,
    resolve_policy,
)
from sessions.tempo_orders import read_tempo_order, register_tempo_order


def _text(value: object, field: str) -> str:
    if isinstance(value, str) and value.strip():
        try:
            value.encode('utf-8')
        except UnicodeEncodeError as error:
            raise ValueError(f'{field} must be valid Unicode text') from error
        return value
    raise ValueError(f'{field} must be a nonempty string')


def _parameter(parameters: dict, field: str) -> str:
    values = parameters.get(field, [])
    if len(values) != 1:
        raise ValueError(f'exactly one {field} is required')
    return _text(values[0], field)


def _order_view(order_id, receipt):
    return {
        'order_id': order_id,
        'state': 'pending' if receipt is None else 'confirmed',
        'receipt': None if receipt is None else receipt.as_dict(),
    }


class _RehearsalServer(ThreadingHTTPServer):
    def __init__(self, port: int, store: Store, tempo_port: TempoPort, policy: str):
        self.store = store
        self.tempo_port = tempo_port
        self.policy = policy
        super().__init__(('127.0.0.1', port), RehearsalHandler)


class RehearsalHandler(BaseHTTPRequestHandler):
    server: _RehearsalServer

    def do_GET(self):
        self._handle(self._get)

    def do_POST(self):
        self._handle(self._post)

    def _handle(self, route):
        try:
            url = urlsplit(self.path)
            result = route(url.path, parse_qs(url.query, keep_blank_values=True))
            status, value = 200, result
        except ValueError as error:
            status, value = 400, {'error': 'invalid_input', 'detail': str(error)}
        except KeyError as error:
            status, value = 404, {'error': 'not_found', 'detail': error.args[0]}
        except Conflict as error:
            status, value = 409, {'error': 'conflict', 'detail': str(error)}
        except (RuntimeError, sqlite3.Error) as error:
            self.log_error('business transaction failed: %s', error)
            status, value = 500, {'error': 'transaction_failed', 'detail': 'request could not be committed'}
        payload = json.dumps(value, ensure_ascii=True).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _body(self) -> dict:
        length = int(self.headers.get('Content-Length', '0'))
        if length <= 0:
            raise ValueError('a JSON request body is required')
        value = json.loads(self.rfile.read(length).decode('utf-8'))
        if not isinstance(value, dict):
            raise ValueError('request body must be an object')
        return value

    def _get(self, path: str, parameters: dict):
        if path == '/status':
            return self._status(_parameter(parameters, 'order_id'))
        with self.server.store.read() as db:
            if path == '/heard':
                run_id = _parameter(parameters, 'run_id')
                return {'run_id': run_id, 'cues': [cue.as_dict() for cue in read_heard(db, run_id)]}
            if path == '/book':
                return get_book(db, _parameter(parameters, 'book_id')).as_dict()
            if path == '/shared-cues':
                return read_shared_cue(db, _parameter(parameters, 'shared_id'))
        raise KeyError('unknown GET path')

    def _post(self, path: str, parameters: dict):
        if path not in ('/preview', '/publish', '/open', '/local', '/change', '/close',
                        '/shared-cues'):
            raise KeyError('unknown POST path')
        body = self._body()

        def text(field: str) -> str:
            return _text(body.get(field), field)

        if path == '/change':
            return self._change(text('run_id'), text('order_id'), body.get('beat_length'))
        if path == '/shared-cues':
            with self.server.store.write() as db:
                return register_shared_cue(db, body, self.server.policy)
        with self.server.store.write() as db:
            if path == '/preview':
                return make_preview(db, text('draft_id'), text('title'), body.get('bars'),
                                    body.get('beat_length')).as_dict()
            if path == '/publish':
                return publish_edition(db, text('proof_id'), text('publish_id')).as_dict()
            if path == '/open':
                run, edition = open_run(db, text('edition_id'), text('opening_id'))
                return {'run_id': run.run_id, 'state': run.state, 'edition': edition.as_dict()}
            if path == '/local':
                return apply_local_http(
                    db, text('run_id'), text('action'), body.get('at'), body.get('action_id'),
                )
            return close_run(db, text('run_id'), text('close_id')).as_dict()

    def _change(self, run_id: str, order_id: str, length: object):
        with self.server.store.write() as db:
            order = register_tempo_order(db, run_id, order_id, length)
            receipt = get_order_status(db, order_id)
        if receipt is not None:
            return _order_view(order_id, receipt)
        observation = deliver_tempo(self.server.tempo_port, order)
        return self._settle(order, observation)

    def _status(self, order_id: str):
        with self.server.store.read() as db:
            order = read_tempo_order(db, order_id)
            receipt = get_order_status(db, order_id)
        if receipt is not None:
            return _order_view(order_id, receipt)
        observation = query_tempo_observation(self.server.tempo_port, order_id)
        return self._settle(order, observation)

    def _settle(self, order, observation):
        if observation is None:
            with self.server.store.read() as db:
                receipt = get_order_status(db, order.order_id)
        else:
            with self.server.store.write() as db:
                receipt = record_receipt(db, order, observation)
        return _order_view(order.order_id, receipt)


def create_server(database: str | Path, port: int = 0, *, clock: LocalClock | None = None,
                  wrap_port: Callable[[TempoPort], TempoPort] | None = None,
                  policy: str | None = None, **extra) -> _RehearsalServer:
    if policy is None:
        policy = extra.get('shared_policy') or extra.get('cue_policy')
    policy = resolve_policy(policy)
    store = Store(database)
    local = LocalTempoPort(store, clock)
    tempo_port = wrap_port(local) if wrap_port is not None else local
    return _RehearsalServer(port, store, tempo_port, policy)


def main():
    parser = argparse.ArgumentParser(description='Serve the rehearsal API on the loopback interface')
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--port', default=8765, type=int)
    parser.add_argument('--policy', choices=('first_arrival', 'b_priority'), default=None,
                        help='classroom-wide shared-cue policy (defaults to SHARED_CUE_POLICY or first_arrival)')
    options = parser.parse_args()
    with create_server(options.db, options.port, policy=options.policy) as server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
