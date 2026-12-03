"""Contract tests for the shared cue sheet feature (SHARED_CUES.md)."""
import json
import os
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

from demo import serving
from tests.support import ApiCase


def open_custom_pair(api, tag, a_counts=(3,), b_counts=(1, 2), policy=None):
    runs = {}
    for side, counts in (("a", a_counts), ("b", b_counts)):
        bars = [{"meter": f"{count}/4", "beats": count} for count in counts]
        proof = api.post("/preview", draft_id=f"shared-{tag}-{side}",
                         title=f"Group {side.upper()} {tag}", bars=bars, beat_length=4)
        edition = api.post("/publish", proof_id=proof["proof_id"],
                          publish_id=f"shared-{tag}-{side}")
        opened = api.post("/open", edition_id=edition["edition_id"],
                         opening_id=f"shared-{tag}-{side}")
        runs[side] = opened["run_id"]
    return runs


def register(api, shared_id, runs, beat_a=2, beat_b=2, **extra):
    body = {"shared_id": shared_id,
            "a": {"run_id": runs["a"], "beat": beat_a},
            "b": {"run_id": runs["b"], "beat": beat_b}}
    body.update(extra)
    return api.post("/shared-cues", **body)


def shared_get(api, shared_id):
    return api.get("/shared-cues", shared_id=shared_id)


def cue_beats(cues):
    return [(c["seq"], c["beat"], c["at"], c["accent"], c.get("sound_id")) for c in cues]


class FirstArrivalFlowTests(ApiCase):
    def test_classroom_first_arrival_flow_and_books(self):
        runs = open_custom_pair(self.api, "fa")
        ra, rb = runs["a"], runs["b"]

        reg = register(self.api, "class-pair-fa", runs, policy="first_arrival")
        self.assertEqual(reg, {
            "shared_id": "class-pair-fa", "at": "4", "policy": "first_arrival",
            "a": {"run_id": ra, "beat": 2, "accent": "weak"},
            "b": {"run_id": rb, "beat": 2, "accent": "strong"},
        })
        view = shared_get(self.api, "class-pair-fa")
        self.assertEqual((view["a"]["state"], view["b"]["state"], view["sound"]),
                         ("pending", "pending", None))
        self.assertIsNone(view["a"]["arrived_at"])
        self.assertIsNone(view["a"]["sound_id"])

        a4 = self.api.post("/local", run_id=ra, action_id="a-4", action="advance", at=4)
        self.assertEqual(a4["state"], "applied")
        self.assertEqual([(c["beat"], c["at"], c["accent"]) for c in a4["cues"]],
                         [(1, "0", "strong"), (2, "4", "weak")])
        self.assertEqual(a4["cues"][1]["sound_id"], "sound-class-pair-fa")

        view = shared_get(self.api, "class-pair-fa")
        sound_id = "sound-class-pair-fa"
        self.assertEqual(view["a"], {
            "run_id": ra, "beat": 2, "accent": "weak", "state": "heard",
            "arrived_at": "4", "sound_id": sound_id})
        self.assertEqual(view["b"]["state"], "pending")
        self.assertEqual(view["sound"], {
            "sound_id": sound_id, "at": "4", "accent": "weak",
            "origin_run_id": ra, "origin_beat": 2})

        b4 = self.api.post("/local", run_id=rb, action_id="b-4", action="advance", at=4)
        self.assertEqual(b4["state"], "applied")
        # B's designated strong beat is withheld: only beat 1 is actually cued.
        self.assertEqual([c["beat"] for c in b4["cues"]], [1])
        self.assertNotIn("sound_id", b4["cues"][0])

        view = shared_get(self.api, "class-pair-fa")
        self.assertEqual(view["b"]["state"], "missed")
        self.assertEqual((view["b"]["arrived_at"], view["b"]["sound_id"]), ("4", None))
        self.assertEqual(view["a"]["state"], "heard")
        self.assertEqual(view["sound"]["sound_id"], sound_id)

        # Same action id + equivalent params re-claims the original report.
        replay = self.api.post("/local", run_id=rb, action_id="b-4",
                               action="advance", at="4/1")
        self.assertEqual(replay, b4)

        a8 = self.api.post("/local", run_id=ra, action_id="a-8", action="advance", at=8)
        self.assertEqual(cue_beats(a8["cues"]), [(3, 3, "8", "weak", None)])
        b8 = self.api.post("/local", run_id=rb, action_id="b-8", action="advance", at=8)
        self.assertEqual(cue_beats(b8["cues"]), [(2, 3, "8", "weak", None)])

        close_a = self.api.post("/close", run_id=ra, close_id="close-fa-a")
        self.assertEqual(close_a["state"], "closed")
        book_a = close_a["book"]
        self.assertEqual([c["beat"] for c in book_a["cues"]], [1, 2, 3])
        self.assertEqual(book_a["cues"][1]["sound_id"], sound_id)
        self.assertEqual(book_a["shared_cue"], {
            "shared_id": "class-pair-fa", "beat": 2, "state": "heard",
            "arrived_at": "4", "sound": view["sound"]})

        close_b = self.api.post("/close", run_id=rb, close_id="close-fa-b")
        self.assertEqual(close_b["state"], "closed")
        book_b = close_b["book"]
        # Losing book keeps sounded positions 1,3 and the missed position 2.
        self.assertEqual([(c["seq"], c["beat"]) for c in book_b["cues"]],
                         [(1, 1), (2, 3)])
        self.assertEqual(book_b["shared_cue"], {
            "shared_id": "class-pair-fa", "beat": 2, "state": "missed",
            "arrived_at": "4", "sound": view["sound"]})

        # Reopen the same database: books and the registration survive.
        self.restart_service()
        self.assertEqual(self.api.get("/book", book_id=book_a["book_id"]), book_a)
        self.assertEqual(self.api.get("/book", book_id=book_b["book_id"]), book_b)
        self.assertEqual(register(self.api, "class-pair-fa", runs), reg)
        replayed_a4 = self.api.post("/local", run_id=ra, action_id="a-4",
                                    action="advance", at=4)
        self.assertEqual(replayed_a4, a4)
        self.assertEqual(shared_get(self.api, "class-pair-fa")["sound"]["sound_id"], sound_id)

    def test_close_waits_until_both_sides_settled(self):
        runs = open_custom_pair(self.api, "wait")
        register(self.api, "sheet-wait", runs, policy="first_arrival")
        waiting = self.api.post("/close", run_id=runs["a"], close_id="close-wait-a")
        self.assertEqual((waiting["state"], waiting["book_id"], waiting["book"]),
                         ("waiting", None, None))
        self.assert_http_error(404, self.api.get, "/book", book_id=f"book-{runs['a']}")
        # Same close id re-attempt keeps waiting.
        self.assertEqual(
            self.api.post("/close", run_id=runs["a"], close_id="close-wait-a"), waiting)
        self.api.post("/local", run_id=runs["a"], action_id="a-4", action="advance", at=4)
        self.api.post("/local", run_id=runs["b"], action_id="b-4", action="advance", at=4)
        closed = self.api.post("/close", run_id=runs["a"], close_id="close-wait-a")
        self.assertEqual(closed["state"], "closed")
        self.assertEqual(closed["book"]["shared_cue"]["state"], "heard")
        close_b = self.api.post("/close", run_id=runs["b"], close_id="close-wait-b")
        self.assertEqual(close_b["state"], "closed")


class BPriorityFlowTests(ApiCase):
    def test_b_priority_wait_continue_and_miss(self):
        runs = open_custom_pair(self.api, "bp")
        reg = register(self.api, "class-pair-bp", runs, policy="b_priority")
        self.assertEqual(reg["policy"], "b_priority")
        sound_id = "sound-class-pair-bp"

        a_wait = self.api.post("/local", run_id=runs["a"], action_id="a-4",
                               action="advance", at=4)
        self.assertEqual(a_wait["state"], "waiting")
        self.assertEqual([c["beat"] for c in a_wait["cues"]], [1])
        self.assertEqual(a_wait["position"]["beat"], 2)
        view = shared_get(self.api, "class-pair-bp")
        self.assertEqual(view["a"]["state"], "pending")
        self.assertIsNone(view["sound"])

        # The pending side must continue with the original action id/params.
        self.assert_http_error(409, self.api.post, "/local",
                               run_id=runs["a"], action_id="a-5", action="advance", at=5)
        self.assert_http_error(409, self.api.post, "/local",
                               run_id=runs["a"], action_id="a-4", action="advance", at=5)
        # The other side is independent.
        b4 = self.api.post("/local", run_id=runs["b"], action_id="b-4",
                           action="advance", at=4)
        self.assertEqual(b4["state"], "applied")
        self.assertEqual([(c["beat"], c.get("sound_id")) for c in b4["cues"]],
                         [(1, None), (2, sound_id)])
        view = shared_get(self.api, "class-pair-bp")
        self.assertEqual(view["b"]["state"], "heard")
        self.assertEqual(view["sound"], {
            "sound_id": sound_id, "at": "4", "accent": "strong",
            "origin_run_id": runs["b"], "origin_beat": 2})

        # Original parameter continuation settles A as missed.
        a_done = self.api.post("/local", run_id=runs["a"], action_id="a-4",
                               action="advance", at="4")
        self.assertEqual(a_done["state"], "applied")
        self.assertEqual(a_done["cues"], [])
        view = shared_get(self.api, "class-pair-bp")
        self.assertEqual(view["a"]["state"], "missed")
        self.assertEqual((view["a"]["arrived_at"], view["a"]["sound_id"]), ("4", None))
        # Terminal report is re-claimable with equivalent time value.
        self.assertEqual(
            self.api.post("/local", run_id=runs["a"], action_id="a-4",
                          action="advance", at="4/1"), a_done)

        self.api.post("/local", run_id=runs["a"], action_id="a-8", action="advance", at=8)
        self.api.post("/local", run_id=runs["b"], action_id="b-8", action="advance", at=8)
        book_a = self.api.post("/close", run_id=runs["a"], close_id="cbp-a")["book"]
        book_b = self.api.post("/close", run_id=runs["b"], close_id="cbp-b")["book"]
        self.assertEqual([(c["seq"], c["beat"]) for c in book_a["cues"]], [(1, 1), (2, 3)])
        self.assertEqual(book_a["shared_cue"], {
            "shared_id": "class-pair-bp", "beat": 2, "state": "missed",
            "arrived_at": "4", "sound": shared_get(self.api, "class-pair-bp")["sound"]})
        self.assertEqual(book_b["shared_cue"]["state"], "heard")
        self.assertEqual(book_b["shared_cue"]["sound"]["accent"], "strong")

    def test_same_accent_both_recognize_one_sound(self):
        runs = open_custom_pair(self.api, "same", b_counts=(3,))
        register(self.api, "same-tone", runs)
        s = "sound-same-tone"
        a4 = self.api.post("/local", run_id=runs["a"], action_id="a-4", action="advance", at=4)
        b4 = self.api.post("/local", run_id=runs["b"], action_id="b-4", action="advance", at=4)
        self.assertEqual(a4["cues"][1]["sound_id"], s)
        self.assertEqual(b4["cues"][1]["sound_id"], s)
        view = shared_get(self.api, "same-tone")
        self.assertEqual((view["a"]["state"], view["b"]["state"]), ("heard", "heard"))
        self.assertEqual(view["sound"]["accent"], "weak")
        self.assertEqual(view["sound"]["origin_run_id"], runs["a"])
        heard_a = self.api.get("/heard", run_id=runs["a"])["cues"]
        heard_b = self.api.get("/heard", run_id=runs["b"])["cues"]
        self.assertEqual([c["sound_id"] for c in heard_a if c["beat"] == 2], [s])
        self.assertEqual([c["sound_id"] for c in heard_b if c["beat"] == 2], [s])
        self.api.post("/local", run_id=runs["a"], action_id="a-8", action="advance", at=8)
        self.api.post("/local", run_id=runs["b"], action_id="b-8", action="advance", at=8)
        book_a = self.api.post("/close", run_id=runs["a"], close_id="same-a")["book"]
        book_b = self.api.post("/close", run_id=runs["b"], close_id="same-b")["book"]
        self.assertEqual([c["beat"] for c in book_a["cues"]], [1, 2, 3])
        self.assertEqual([c["beat"] for c in book_b["cues"]], [1, 2, 3])
        self.assertEqual(book_a["shared_cue"]["sound"]["sound_id"], s)
        self.assertEqual(book_b["shared_cue"]["sound"]["sound_id"], s)


class SeparationTests(ApiCase):
    def test_pause_delay_separates_late_beat_sounds_alone(self):
        runs = open_custom_pair(self.api, "sep", b_counts=(3,))
        register(self.api, "separated-sheet", runs)
        s = "sound-separated-sheet"

        p3 = self.api.post("/local", run_id=runs["b"], action_id="b-p3",
                           action="pause", at=3)
        self.assertTrue(p3["position"]["paused"])
        self.assertEqual(p3["position"]["phase"], "3/4")
        r5 = self.api.post("/local", run_id=runs["b"], action_id="b-r5",
                           action="resume", at=5)
        self.assertFalse(r5["position"]["paused"])
        self.assertEqual(r5["position"]["phase"], "3/4")

        a4 = self.api.post("/local", run_id=runs["a"], action_id="a-4",
                           action="advance", at=4)
        self.assertEqual(a4["cues"][1]["sound_id"], s)

        b6 = self.api.post("/local", run_id=runs["b"], action_id="b-6",
                           action="advance", at=6)
        self.assertEqual([(c["beat"], c["at"]) for c in b6["cues"]], [(2, "6")])
        self.assertNotIn("sound_id", b6["cues"][0])

        view = shared_get(self.api, "separated-sheet")
        self.assertEqual(view["a"]["state"], "heard")
        self.assertEqual(view["a"]["sound_id"], s)
        self.assertEqual(view["b"]["state"], "separated")
        self.assertEqual((view["b"]["arrived_at"], view["b"]["sound_id"]), ("6", None))
        self.assertEqual(view["sound"]["sound_id"], s)
        self.assertEqual(view["sound"]["at"], "4")

        book_a = self.api.post("/close", run_id=runs["a"], close_id="sep-a")["book"]
        book_b = self.api.post("/close", run_id=runs["b"], close_id="sep-b")["book"]
        self.assertEqual(book_a["shared_cue"]["state"], "heard")
        self.assertEqual(book_a["shared_cue"]["sound"]["sound_id"], s)
        self.assertEqual(book_b["shared_cue"], {
            "shared_id": "separated-sheet", "beat": 2, "state": "separated",
            "arrived_at": "6", "sound": None})
        self.assertEqual([(c["beat"], c["at"]) for c in book_b["cues"]],
                         [(1, "0"), (2, "6")])

    def test_b_priority_wait_until_rival_proven_late_then_continue(self):
        runs = open_custom_pair(self.api, "bsep")
        register(self.api, "bp-pause", runs, policy="b_priority")
        a_wait = self.api.post("/local", run_id=runs["a"], action_id="a-4",
                               action="advance", at=4)
        self.assertEqual(a_wait["state"], "waiting")
        # B pauses at 3: its beat 2 can still arrive exactly at 4.
        self.api.post("/local", run_id=runs["b"], action_id="b-p3", action="pause", at=3)
        again = self.api.post("/local", run_id=runs["a"], action_id="a-4",
                              action="advance", at=4)
        self.assertEqual(again["state"], "waiting")
        # B resumes at 5: its phase/time prove beat 2 can only land at 6.
        self.api.post("/local", run_id=runs["b"], action_id="b-r5", action="resume", at=5)
        a_done = self.api.post("/local", run_id=runs["a"], action_id="a-4",
                               action="advance", at=4)
        self.assertEqual(a_done["state"], "applied")
        self.assertEqual([(c["beat"], c["at"], c.get("sound_id")) for c in a_done["cues"]],
                         [(2, "4", "sound-bp-pause")])
        view = shared_get(self.api, "bp-pause")
        self.assertEqual(view["a"]["state"], "heard")
        self.assertEqual(view["sound"]["accent"], "weak")
        self.assertEqual(view["sound"]["origin_run_id"], runs["a"])
        # B reaches its late beat at 6 and sounds independently.
        b6 = self.api.post("/local", run_id=runs["b"], action_id="b-6",
                           action="advance", at=6)
        self.assertEqual([(c["beat"], c["at"]) for c in b6["cues"]], [(2, "6")])
        view = shared_get(self.api, "bp-pause")
        self.assertEqual(view["b"]["state"], "separated")
        book_a = self.api.post("/close", run_id=runs["a"], close_id="bsep-a")["book"]
        book_b = self.api.post("/close", run_id=runs["b"], close_id="bsep-b")["book"]
        self.assertEqual(book_a["shared_cue"]["state"], "heard")
        self.assertEqual(book_b["shared_cue"]["state"], "separated")
        self.assertIsNone(book_b["shared_cue"]["sound"])


class RegistrationValidationTests(ApiCase):
    def test_field_errors_400(self):
        runs = open_custom_pair(self.api, "val")
        base = {"shared_id": "val-sheet",
                "a": {"run_id": runs["a"], "beat": 2},
                "b": {"run_id": runs["b"], "beat": 2}}
        for patch in (
            {"shared_id": ""},
            {"shared_id": 123},
            {"a": None},
            {"a": {"run_id": runs["a"]}},
            {"a": {"run_id": "", "beat": 2}},
            {"a": {"run_id": runs["a"], "beat": 0}},
            {"a": {"run_id": runs["a"], "beat": -1}},
            {"a": {"run_id": runs["a"], "beat": 1.5}},
            {"a": {"run_id": runs["a"], "beat": True}},
            {"a": {"run_id": runs["a"], "beat": "2"}},
            {"policy": "nope"},
        ):
            body = {**base, **patch}
            with self.subTest(patch=patch):
                self.assert_http_error(400, self.api.post, "/shared-cues", **body)
        # Missing body fields entirely.
        self.assert_http_error(400, self.api.post, "/shared-cues")

    def test_unknown_references_404(self):
        self.assert_http_error(404, self.api.get, "/shared-cues", shared_id="ghost")
        body = {"shared_id": "ghost-reg",
                "a": {"run_id": "run-missing-a", "beat": 1},
                "b": {"run_id": "run-missing-b", "beat": 1}}
        self.assert_http_error(404, self.api.post, "/shared-cues", **body)

    def test_eligibility_conflicts_409(self):
        runs = open_custom_pair(self.api, "elig")
        # Same run on both sides.
        self.assert_http_error(409, register, self.api, "same-run",
                               {"a": runs["a"], "b": runs["a"]})
        # Already walked.
        self.api.post("/local", run_id=runs["a"], action="advance", at=0)
        fresh = open_custom_pair(self.api, "elig2")
        self.assert_http_error(409, register, self.api, "walked", runs)
        self.assert_http_error(409, register, self.api, "walked2",
                               {"a": runs["a"], "b": fresh["b"]})
        # Tempo order exists.
        runs3 = open_custom_pair(self.api, "elig3")
        self.api.post("/change", run_id=runs3["a"], order_id="elig-change", beat_length=2)
        self.assert_http_error(409, register, self.api, "with-change", runs3)
        # Unequal registered instants (B beat 3 at length 4 -> 8).
        runs4 = open_custom_pair(self.api, "elig4")
        self.assert_http_error(409, register, self.api, "unequal",
                               runs4, beat_b=3)
        # Reuse of a run in another sheet.
        runs5 = open_custom_pair(self.api, "elig5")
        register(self.api, "first-sheet", runs5)
        runs6 = open_custom_pair(self.api, "elig6")
        self.assert_http_error(409, register, self.api, "second-sheet",
                               {"a": runs5["a"], "b": runs6["b"]})
        # Closed run cannot register.
        runs7 = open_custom_pair(self.api, "elig7")
        self.api.post("/close", run_id=runs7["a"], close_id="elig7-a")
        self.assert_http_error(409, register, self.api, "closed-run", runs7)

    def test_shared_id_param_conflict_and_reclaim(self):
        runs = open_custom_pair(self.api, "idemp")
        reg = register(self.api, "idemp-sheet", runs)
        self.assertEqual(register(self.api, "idemp-sheet", runs), reg)
        swapped = {"shared_id": "idemp-sheet",
                   "a": {"run_id": runs["a"], "beat": 1},
                   "b": {"run_id": runs["b"], "beat": 2}}
        self.assert_http_error(409, self.api.post, "/shared-cues", **swapped)

    def test_change_rejected_on_shared_run(self):
        runs = open_custom_pair(self.api, "chg")
        register(self.api, "chg-sheet", runs)
        self.assert_http_error(409, self.api.post, "/change",
                               run_id=runs["a"], order_id="shared-change", beat_length=2)
        # Ordinary runs still accept changes.
        ordinary = self.open_run()
        self.assertEqual(self.change(ordinary)["state"], "confirmed")


class SharedLocalValidationTests(ApiCase):
    def test_shared_local_action_fields_and_clock(self):
        runs = open_custom_pair(self.api, "locval")
        register(self.api, "locval-sheet", runs, policy="first_arrival")
        self.assert_http_error(400, self.api.post, "/local",
                               run_id=runs["a"], action="advance", at=4)
        self.assert_http_error(400, self.api.post, "/local",
                               run_id=runs["a"], action_id="  ", action="advance", at=4)
        self.assert_http_error(400, self.api.post, "/local",
                               run_id=runs["a"], action_id=7, action="advance", at=4)
        self.assert_http_error(400, self.api.post, "/local",
                               run_id=runs["a"], action_id="a-bad", action="fly", at=4)
        self.assert_http_error(404, self.api.post, "/local",
                               run_id="run-ghost", action_id="x-1", action="advance", at=1)
        self.api.post("/local", run_id=runs["a"], action_id="a-4",
                      action="advance", at=4)
        self.assert_http_error(400, self.api.post, "/local",
                               run_id=runs["a"], action_id="a-back", action="advance", at=3)
        # Rejected backward request leaves the original report and history intact.
        replay = self.api.post("/local", run_id=runs["a"], action_id="a-4",
                               action="advance", at=4)
        self.assertEqual(replay["state"], "applied")
        self.assertEqual([c["beat"] for c in self.api.get("/heard", run_id=runs["a"])["cues"]],
                         [1, 2])


class ServerPolicyTests(unittest.TestCase):
    def test_server_configured_b_priority(self):
        with TemporaryDirectory(prefix="shared-policy-") as directory:
            database = os.path.join(directory, "rehearsal.sqlite3")
            with serving(database, policy="b_priority") as api:
                runs = open_custom_pair(api, "srv")
                reg = register(api, "server-bp", runs)
                self.assertEqual(reg["policy"], "b_priority")
                wait = api.post("/local", run_id=runs["a"], action_id="a-4",
                                action="advance", at=4)
                self.assertEqual(wait["state"], "waiting")
                api.post("/local", run_id=runs["b"], action_id="b-4",
                        action="advance", at=4)
                done = api.post("/local", run_id=runs["a"], action_id="a-4",
                                action="advance", at=4)
                self.assertEqual(done["state"], "applied")
                view = shared_get(api, "server-bp")
                self.assertEqual(view["a"]["state"], "missed")
                self.assertEqual(view["b"]["state"], "heard")

    def test_env_policy_resolution(self):
        from sessions.shared_cues import resolve_policy
        with mock.patch.dict(os.environ, {"SHARED_CUE_POLICY": "b_priority"}):
            self.assertEqual(resolve_policy(None), "b_priority")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(resolve_policy(None), "first_arrival")
        with self.assertRaises(ValueError):
            resolve_policy("bogus")


if __name__ == "__main__":
    unittest.main()
