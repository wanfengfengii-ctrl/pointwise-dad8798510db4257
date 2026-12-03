from tests.support import ApiCase


class PlayoutTests(ApiCase):
    def test_first_two_cues(self):
        run_id = self.open_run()
        first = self.local(run_id, 0)['cues']
        second = self.local(run_id, 4)['cues']
        self.assertEqual([(cue['at'], cue['accent']) for cue in first + second], [('0', 'strong'), ('4', 'weak')])
        self.assertEqual(self.local(run_id, 4)['cues'], [])
        self.assertEqual(self.heard(run_id), first + second)

    def test_open_identity(self):
        self.assert_http_error(404, self.open_run, edition_id='missing')
        self.assert_http_error(404, self.heard, 'run-opening-1')
        edition = self.publish(self.preview())
        run_id = self.open_run(edition_id=edition['edition_id'])
        first = self.local(run_id, 0)['cues']
        self.assertEqual(self.open_run(edition_id=edition['edition_id']), run_id)
        self.assertEqual(self.heard(run_id), first)
        other = self.publish(self.preview(beat_length=2), 'publish-2')
        self.assert_http_error(409, self.open_run, edition_id=other['edition_id'])
        self.assertEqual(self.local(run_id, 4)['cues'][0]['source']['beat_length'], '4')

    def test_multi_bar_and_score_end(self):
        run_id = self.open_run()
        self.local(run_id, 0)
        more = self.local(run_id, 14)['cues']
        self.assertEqual([cue['at'] for cue in more], ['4', '8', '12'])
        heard = self.heard(run_id)
        self.assertEqual([cue['at'] for cue in heard], ['0', '4', '8', '12'])
        self.assertEqual([cue['seq'] for cue in heard], [1, 2, 3, 4])
        self.assertEqual((heard[-1]['bar'], heard[-1]['bar_beat'], heard[-1]['accent']), (2, 1, 'strong'))
        tail = self.local(run_id, 48)
        self.assertEqual([cue['at'] for cue in tail['cues']], ['16', '20'])
        self.assertEqual((tail['position']['beat'], tail['position']['phase']), (6, '1'))
        self.assertEqual(self.local(run_id, 60)['cues'], [])

    def test_empty_heard(self):
        run_id = self.open_run()
        self.assertEqual(self.heard(run_id), [])
        self.assert_http_error(404, self.heard, 'unknown')

    def _pause_and_resume(self, run_id):
        self.local(run_id, 0)
        paused = self.local(run_id, 3, 'pause')
        self.assertTrue(paused['position']['paused'])
        self.assertEqual(paused['position']['phase'], '3/4')
        held = self.local(run_id, 5)
        self.assertEqual(held['position']['at'], '5')
        self.assertEqual(held['position']['phase'], '3/4')
        self.assertEqual(held['cues'], [])
        resumed = self.local(run_id, 7, 'resume')
        self.assertFalse(resumed['position']['paused'])
        self.assertEqual(resumed['position']['phase'], '3/4')
        self.assertEqual(resumed['cues'], [])
        self.assertEqual(self.local(run_id, '15/2')['cues'], [])
        self.assertEqual([cue['at'] for cue in self.local(run_id, 8)['cues']], ['8'])
        self.assertEqual([cue['at'] for cue in self.heard(run_id)], ['0', '8'])

    def test_single_speed_pause_and_resume(self):
        self._pause_and_resume(self.open_run())

    def test_local_only(self):
        run_id = self.open_run()
        self.port.offline = True
        self.assertIsNone(self.change(run_id)['receipt'])
        self.assertEqual(self.status()['state'], 'pending')
        self._pause_and_resume(run_id)
        self.assertEqual(self.status()['state'], 'pending')

    def test_forward_after_rejection(self):
        run_id = self.open_run()
        self.local(run_id, 4)
        original = self.heard(run_id)
        self.assert_http_error(400, self.local, run_id, 3)
        self.assertEqual(self.heard(run_id), original)
        following = self.local(run_id, 7)
        self.assertEqual(following['cues'], [])
        self.assertEqual(following['position']['phase'], '3/4')
        self.assertEqual([cue['at'] for cue in self.local(run_id, 8)['cues']], ['8'])
        self.assertEqual(self.local(run_id, 8)['cues'], [])
