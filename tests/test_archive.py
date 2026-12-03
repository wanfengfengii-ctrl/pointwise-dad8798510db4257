from tests.support import ApiCase


class ArchiveTests(ApiCase):
    def test_empty_book(self):
        run_id = self.open_run()
        closed = self.close_run(run_id)
        self.assertEqual(closed['state'], 'closed')
        self.assertEqual(closed['book']['cues'], [])
        self.assertEqual(closed['book']['receipts'], [])
        self.restart_service()
        self.assertEqual(self.book(closed['book_id']), closed['book'])
        self.assert_http_error(404, self.book, 'missing')

    def test_recorded_cues_and_reopen(self):
        run_id = self.open_run()
        self.local(run_id, 0)
        self.clock.set(run_id, 4)
        self.port.lose_reply.add('tempo-1')
        self.port.hidden.add('tempo-1')
        self.assertEqual(self.change(run_id)['state'], 'pending')
        waiting = self.close_run(run_id)
        self.assertEqual((waiting['state'], waiting['book_id'], waiting['book']), ('waiting', None, None))
        self.assert_http_error(404, self.book, f'book-{run_id}')
        self.local(run_id, 6)
        self.port.hidden.remove('tempo-1')
        proved = self.status()['receipt']
        self.assertEqual((proved['at'], proved['beat'], proved['phase']), ('4', 2, '0'))
        closed = self.close_run(run_id)
        self.assertEqual(closed['state'], 'closed')
        book = closed['book']
        self.assertEqual(book['cues'], self.heard(run_id))
        self.assertEqual([cue['at'] for cue in book['cues']], ['0', '4', '6'])
        self.assertEqual([cue['source']['order_id'] for cue in book['cues']], [None, None, 'tempo-1'])
        self.assertEqual([cue['edition_id'] for cue in book['cues']], [book['edition']['edition_id']] * 3)
        self.assertEqual(book['receipts'], [proved])
        self.restart_service()
        revised = self.publish(self.preview(beat_length=3), 'another-edition')
        other = self.open_run('another-run', revised['edition_id'])
        self.local(other, 9)
        self.assertEqual(self.book(closed['book_id']), book)

    def test_repeated_close(self):
        run_id = self.open_run()
        self.local(run_id, 4)
        self.port.held.add('tempo-1')
        self.assertEqual(self.change(run_id)['state'], 'pending')
        waiting = self.close_run(run_id)
        self.assertEqual(waiting['state'], 'waiting')
        self.assertIsNone(waiting['book_id'])
        self.assertEqual(self.close_run(run_id), waiting)
        self.restart_service()
        self.assertEqual(self.close_run(run_id), waiting)
        self.assertEqual(self.change(run_id)['state'], 'confirmed')
        result = self.close_run(run_id)
        self.assertEqual(result['state'], 'closed')
        self.assertEqual(self.close_run(run_id), result)
        self.assertEqual(self.close_run(run_id, 'close-alias'), result)
        self.restart_service()
        self.assertEqual(self.close_run(run_id), result)
        self.assertEqual(self.close_run(run_id, 'close-alias'), result)
        self.assertEqual(self.book(result['book_id']), result['book'])
        other = self.open_run('opening-2')
        self.assert_http_error(409, self.close_run, other)
        self.assert_http_error(404, self.close_run, 'missing')

    def test_closed_local(self):
        run_id = self.open_run()
        self.local(run_id, 0)
        self.close_run(run_id)
        original = self.heard(run_id)
        for action in ('advance', 'pause', 'resume'):
            with self.subTest(action=action):
                self.assert_http_error(409, self.local, run_id, 4, action)
        self.assert_http_error(409, self.change, run_id)
        self.assertEqual(self.heard(run_id), original)
