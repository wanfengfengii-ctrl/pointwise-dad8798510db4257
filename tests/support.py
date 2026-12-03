from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError

from demo import SAMPLE_SCORE, serving


class ManualDeviceClock:
    def __init__(self):
        self.times = {}

    def set(self, run_id, at):
        self.times[run_id] = Fraction(at)

    def __call__(self, run_id):
        return self.times.get(run_id)


class ControlledTempoPort:
    """Control transport visibility around real device transactions."""

    def __init__(self, local):
        self.local = local
        self.offline = False
        self.held = set()
        self.hidden = set()
        self.lose_reply = set()

    def deliver(self, order):
        if self.offline:
            raise ConnectionError('local delivery channel unavailable')
        if order.order_id in self.held:
            return None
        result = self.local.deliver(order)
        if order.order_id in self.lose_reply:
            raise TimeoutError('device response lost after delivery')
        return result

    def observe(self, order_id):
        if self.offline or order_id in self.hidden:
            raise ConnectionError('device observation unavailable')
        return self.local.observe(order_id)


class ApiCase(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix='rehearsal-test-'))
        self.database = Path(directory) / 'rehearsal.sqlite3'
        self.service = None
        self.addCleanup(self.stop_service)
        self.start_service()

    def start_service(self):
        self.clock = ManualDeviceClock()

        def wrap(local):
            self.port = ControlledTempoPort(local)
            return self.port

        service = serving(self.database, clock=self.clock, wrap_port=wrap)
        self.api = service.__enter__()
        self.service = service

    def stop_service(self):
        if self.service is not None:
            service, self.service = self.service, None
            service.__exit__(None, None, None)

    def restart_service(self):
        self.stop_service()
        self.start_service()

    def preview(self, **overrides):
        return self.api.post('/preview', **{**SAMPLE_SCORE, **overrides})

    def publish(self, proof, publish_id='publish-1'):
        return self.api.post('/publish', proof_id=proof['proof_id'], publish_id=publish_id)

    def open_run(self, opening_id='opening-1', edition_id=None):
        if edition_id is None:
            edition_id = self.publish(self.preview())['edition_id']
        return self.api.post('/open', opening_id=opening_id, edition_id=edition_id)['run_id']

    def local(self, run_id, at, action='advance'):
        return self.api.post('/local', run_id=run_id, at=at, action=action)

    def heard(self, run_id):
        return self.api.get('/heard', run_id=run_id)['cues']

    def change(self, run_id, beat_length=2, order_id='tempo-1'):
        return self.api.post('/change', run_id=run_id, order_id=order_id, beat_length=beat_length)

    def status(self, order_id='tempo-1'):
        return self.api.get('/status', order_id=order_id)

    def close_run(self, run_id, close_id='close-1'):
        return self.api.post('/close', run_id=run_id, close_id=close_id)

    def book(self, book_id):
        return self.api.get('/book', book_id=book_id)

    def assert_http_error(self, code, call, *args, **kwargs):
        with self.assertRaises(HTTPError) as raised:
            call(*args, **kwargs)
        with raised.exception as error:
            self.assertEqual(error.code, code)
            body = json.load(error)
            self.assertEqual(body['error'], {400: 'invalid_input', 404: 'not_found', 409: 'conflict'}[code])
            self.assertTrue(body['detail'])
            return body
