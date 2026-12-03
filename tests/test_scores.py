from tests.support import ApiCase


class ScoreTests(ApiCase):
    def test_preview_and_publish(self):
        proof = self.preview()
        self.assertEqual(proof['total_beats'], 6)
        self.assertEqual(proof['duration'], '24')
        self.assertEqual(proof['bar_starts'], ['0', '12'])
        self.assertEqual([(beat['bar'], beat['bar_beat'], beat['accent']) for beat in proof['beat_map']], [
            (1, 1, 'strong'), (1, 2, 'weak'), (1, 3, 'weak'),
            (2, 1, 'strong'), (2, 2, 'weak'), (2, 3, 'weak'),
        ])
        edition = self.publish(proof)
        self.assertEqual(edition['proof_id'], proof['proof_id'])
        self.assertEqual(edition['beat_map'], proof['beat_map'])
        self.assertEqual(self.publish(proof), edition)

    def test_rational_preview(self):
        proof = self.preview(beat_length='6/4')
        self.assertEqual(proof['beat_length'], '3/2')
        self.assertEqual(proof['bar_starts'], ['0', '9/2'])
        self.assertEqual(proof['duration'], '9')
        self.assertEqual(self.preview(beat_length='3/2'), proof)
        edition = self.publish(proof)
        run_id = self.open_run(edition_id=edition['edition_id'])
        self.assertEqual([cue['at'] for cue in self.local(run_id, '9/2')['cues']], ['0', '3/2', '3', '9/2'])
        self.assertEqual(self.heard(run_id)[-1]['accent'], 'strong')

    def test_superseded_proof(self):
        first = self.preview()
        edition = self.publish(first)
        revised = self.preview(beat_length=2)
        self.assertEqual(revised['revision'], first['revision'] + 1)
        self.assert_http_error(409, self.publish, first, 'late-edition')
        self.assertEqual(self.publish(first), edition)
        self.assert_http_error(409, self.publish, revised)
        updated_edition = self.publish(revised, 'late-edition')
        self.assertEqual(updated_edition['beat_length'], '2')
        self.restart_service()
        old_run = self.api.post('/open', edition_id=edition['edition_id'], opening_id='old-run')
        self.assertEqual(old_run['edition'], edition)
        self.assertEqual([cue['at'] for cue in self.local(old_run['run_id'], 4)['cues']], ['0', '4'])

    def test_invalid_beat_length(self):
        for value in (0, -1, None, 1.5, True, '1/0', '1/-2', ''):
            with self.subTest(value=value):
                self.assert_http_error(400, self.preview, draft_id='invalid-speed', beat_length=value)
        self.assert_http_error(404, self.api.post, '/publish', proof_id='proof-invalid-speed:1', publish_id='rejected')
        valid = self.preview(draft_id='invalid-speed')
        self.assertEqual(valid['revision'], 1)
        self.assertEqual(self.publish(valid, 'rejected')['proof_id'], valid['proof_id'])

    def test_invalid_meter_and_counts(self):
        old = self.preview()
        for bars in ([], [{'meter': '3/3', 'beats': 3}], [{'meter': '0/4', 'beats': 3}],
                     [{'meter': '3/0', 'beats': 3}], [{'meter': '3/4', 'beats': 0}],
                     [{'meter': '3/4', 'beats': True}]):
            with self.subTest(bars=bars):
                self.assert_http_error(400, self.preview, bars=bars)
        self.assertEqual(self.preview(), old)
        self.assertEqual(self.publish(old)['proof_id'], old['proof_id'])
