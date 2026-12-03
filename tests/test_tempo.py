from tests.support import ApiCase


class TempoTests(ApiCase):
    def assert_boundary_receipt(self, result, run_id):
        self.assertEqual(result['state'], 'confirmed')
        receipt = result['receipt']
        self.assertEqual((receipt['run_id'], receipt['order_id'], receipt['beat_length']), (run_id, 'tempo-1', '2'))
        self.assertEqual((receipt['at'], receipt['beat'], receipt['phase']), ('4', 2, '0'))

    def test_boundary_settles_at_old_speed(self):
        run_id = self.open_run()
        self.local(run_id, 0)
        self.clock.set(run_id, 4)
        result = self.change(run_id)
        self.assert_boundary_receipt(result, run_id)
        self.assertEqual(self.local(run_id, 4)['cues'], [])
        self.local(run_id, 6)
        cues = self.heard(run_id)
        self.assertEqual([(cue['at'], cue['beat']) for cue in cues], [('0', 1), ('4', 2), ('6', 3)])
        self.assertEqual([cue['source']['order_id'] for cue in cues], [None, None, 'tempo-1'])
        self.assertEqual([cue['source']['beat_length'] for cue in cues], ['4', '4', '2'])
        self.assertEqual(self.status(), result)

    def test_delayed_confirmation(self):
        run_id = self.open_run()
        self.local(run_id, 4)
        self.port.held.add('tempo-1')
        expected_pending = {'order_id': 'tempo-1', 'state': 'pending', 'receipt': None}
        self.assertEqual(self.change(run_id), expected_pending)
        self.assertEqual(self.status(), expected_pending)
        self.assertEqual(self.local(run_id, 4)['position']['source']['beat_length'], '4')
        self.port.held.remove('tempo-1')
        received = self.change(run_id)
        self.assert_boundary_receipt(received, run_id)
        self.assertEqual(self.status(), received)
        self.assertEqual([cue['at'] for cue in self.heard(run_id)], ['0', '4'])

    def test_original_receipt(self):
        run_id = self.open_run()
        self.local(run_id, 0)
        self.clock.set(run_id, 4)
        self.port.lose_reply.add('tempo-1')
        self.port.hidden.add('tempo-1')
        pending = self.change(run_id)
        self.assertEqual((pending['state'], pending['receipt']), ('pending', None))
        self.assertEqual(self.status(), pending)
        self.assertEqual([cue['at'] for cue in self.local(run_id, 6)['cues']], ['6'])
        self.restart_service()
        result = self.status()
        self.assert_boundary_receipt(result, run_id)
        self.assertEqual(self.change(run_id), result)
        self.assertEqual([cue['at'] for cue in self.heard(run_id)], ['0', '4', '6'])

    def test_equivalent_params_and_conflicting_retries(self):
        run_id = self.open_run()
        self.local(run_id, 4)
        result = self.change(run_id)
        self.assert_boundary_receipt(result, run_id)
        self.assertEqual(self.change(run_id, '4/2'), result)
        other = self.open_run('opening-2')
        self.assert_http_error(409, self.change, other, 2)
        self.assertEqual(self.heard(other), [])
        self.assert_http_error(409, self.change, run_id, 3)
        self.assertEqual(self.status(), result)
        self.assertEqual(self.local(run_id, 6)['cues'][0]['source']['beat_length'], '2')
        self.assert_http_error(404, self.status, 'unregistered')
