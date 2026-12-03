import json
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import serving


def open_pair(api, b_bars=(1, 2)):
    runs = {}
    for side, counts in (("a", (3,)), ("b", b_bars)):
        bars = [{"meter": f"{count}/4", "beats": count} for count in counts]
        proof = api.post("/preview", draft_id=f"shared-{side}", title=f"Group {side.upper()}",
                         bars=bars, beat_length=4)
        edition = api.post("/publish", proof_id=proof["proof_id"], publish_id=f"shared-{side}")
        opened = api.post("/open", edition_id=edition["edition_id"], opening_id=f"shared-{side}")
        runs[side] = opened["run_id"]
    return runs


def cue_points(cues):
    return [(cue["beat"], cue["at"], cue["accent"]) for cue in cues]


def main():
    expected = {
        "a": [(1, "0", "strong"), (2, "4", "weak"), (3, "8", "weak")],
        "b": [(1, "0", "strong"), (2, "4", "strong"), (3, "8", "weak")],
    }
    actual, books = {}, {}
    with TemporaryDirectory(prefix="shared-cue-fixture-") as directory:
        database = Path(directory) / "rehearsal.sqlite3"
        with serving(database) as api:
            runs = open_pair(api)
            for at in (4, 8):
                for run_id in runs.values():
                    api.post("/local", run_id=run_id, action="advance", at=at)
            for side, run_id in runs.items():
                heard = api.get("/heard", run_id=run_id)["cues"]
                actual[side] = cue_points(heard)
                result = api.post("/close", run_id=run_id, close_id=f"shared-fixture-{side}")
                if result["state"] != "closed" or result["book"]["cues"] != heard:
                    raise AssertionError(f"{side} ordinary book disagrees with heard cues")
                books[result["book_id"]] = result["book"]
        with serving(database) as api:
            for book_id, original in books.items():
                if api.get("/book", book_id=book_id) != original:
                    raise AssertionError(f"{book_id} changed after reopen")
    if actual != expected:
        raise AssertionError(f"ordinary playback expected {expected!r}, got {actual!r}")
    print(json.dumps({"ordinary_playback": actual, "reopened_books": sorted(books)}))


if __name__ == "__main__":
    main()
