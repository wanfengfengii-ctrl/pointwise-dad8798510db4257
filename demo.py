from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from sessions.http import create_server


SAMPLE_SCORE = {
    'draft_id': 'river-song', 'title': '溪桥练习曲',
    'bars': [{'meter': '3/4', 'beats': 3}, {'meter': '3/4', 'beats': 3}],
    'beat_length': 4,
}


class Client:
    def __init__(self, port):
        self.base = f'http://127.0.0.1:{port}'

    def get(self, path, **parameters):
        query = '?' + urlencode(parameters) if parameters else ''
        with urlopen(self.base + path + query, timeout=5) as response:
            return json.load(response)

    def post(self, path, **body):
        request = Request(self.base + path, json.dumps(body).encode('utf-8'),
                          {'Content-Type': 'application/json'}, method='POST')
        with urlopen(request, timeout=5) as response:
            return json.load(response)


@contextmanager
def serving(database, **options):
    with create_server(database, **options) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
        thread.start()
        try:
            yield Client(server.server_port)
        finally:
            server.shutdown()
            thread.join()


def _scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual,
              code_paths, oracle):
    if actual != expected or downstream_actual != downstream_expected:
        raise AssertionError(f'{case_id}: {actual!r}, downstream {downstream_actual!r}')
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }, ensure_ascii=False))


def main():
    with TemporaryDirectory(prefix='rehearsal-demo-') as directory:
        database = Path(directory) / 'rehearsal.sqlite3'
        with serving(database) as api:
            proof = api.post('/preview', **SAMPLE_SCORE)
            edition = api.post('/publish', proof_id=proof['proof_id'], publish_id='demo-edition')
            _scenario('v1', SAMPLE_SCORE, {'total': 6, 'starts': ['0', '12'], 'duration': '24'},
                      {'total': proof['total_beats'], 'starts': proof['bar_starts'],
                       'duration': proof['duration']},
                      {'starts': ['0', '12'], 'source': proof['proof_id']},
                      {'starts': edition['bar_starts'], 'source': edition['proof_id']},
                      ['scores/meter.py', 'scores/preview.py', 'scores/editions.py'],
                      'Two groups of three beats at four units give starts 0 and 12, duration 24.')

            paused_run = api.post('/open', edition_id=edition['edition_id'], opening_id='demo-pause')['run_id']
            paused = api.post('/local', run_id=paused_run, action='pause', at=3)
            resumed = api.post('/local', run_id=paused_run, action='resume', at=7)
            api.post('/local', run_id=paused_run, action='advance', at=8)
            pause_book = api.post('/close', run_id=paused_run, close_id='demo-close-pause')['book']
            _scenario('v4', {'beat_length': 4, 'pause': 3, 'resume': 7, 'advance': 8},
                      {'pause_phase': '3/4', 'resume_phase': '3/4', 'resume_cues': []},
                      {'pause_phase': paused['position']['phase'], 'resume_phase': resumed['position']['phase'],
                       'resume_cues': resumed['cues']},
                      ['0', '8'], [cue['at'] for cue in pause_book['cues']],
                      ['player/phase.py', 'player/transport.py', 'archive/closing.py'],
                      'Three of four units elapsed before pause. The last unit runs from 7 to 8.')

            run_id = api.post('/open', edition_id=edition['edition_id'], opening_id='demo-tempo')['run_id']
            api.post('/local', run_id=run_id, action='advance', at=4)
            api.post('/change', run_id=run_id, order_id='demo-change', beat_length=2)
            receipt = api.get('/status', order_id='demo-change')['receipt']
            api.post('/local', run_id=run_id, action='advance', at=6)
            closed = api.post('/close', run_id=run_id, close_id='demo-close-tempo')
        with serving(database) as api:
            book = api.get('/book', book_id=closed['book_id'])
            if book != closed['book']:
                raise AssertionError('reopened service changed the frozen book')
            _scenario('v8.recorded_cues', {'initial_length': 4, 'change_at': 4, 'new_length': 2,
                                           'advance_to': 6, 'book_id': closed['book_id']},
                      {'at': '4', 'beat': 2, 'phase': '0'},
                      {key: receipt[key] for key in ('at', 'beat', 'phase')},
                      {'cue_times': ['0', '4', '6'], 'source_orders': [None, None, 'demo-change'],
                       'edition_id': edition['edition_id']},
                      {'cue_times': [cue['at'] for cue in book['cues']],
                       'source_orders': [cue['source']['order_id'] for cue in book['cues']],
                       'edition_id': book['edition']['edition_id']},
                      ['player/tempo.py', 'sessions/order_results.py', 'archive/reconcile.py', 'archive/lookup.py'],
                      'The first old interval ends at 4. The next interval has length 2 and ends at 6.')


if __name__ == '__main__':
    main()
