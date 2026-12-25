import copy
import contextlib
import io
import unittest
from discord_releases import CHANNEL, CUTOFF, deliver


def release(tag, date="2026-12-25T18:30:00Z", **kwargs):
    repo = "HoneyBadgerUniverseLLC/Satchel_OS"
    return dict(repo=repo, tag_name=tag, name=tag, key=repo+"@"+tag,
                published_at=date, html_url="https://github.com/HoneyBadgerUniverseLLC/Satchel_OS/releases/tag/"+tag,
                draft=False, prerelease=False, **kwargs)


class Qualification(unittest.TestCase):
    def test_new_once_and_repeated_run(self):
        state = {"cutoff": CUTOFF, "seen": {}}
        history, posts = [], []
        items = [release("v5.0.0", "2026-12-24T00:00:00Z"), release("v5.0.1")]
        def save(s): history.append(copy.deepcopy(s))
        def send(msg):
            self.assertEqual(history[-1]["seen"][items[1]["key"]]["status"], "reserved")
            posts.append(msg)
            return {"id": "mock-id", "channel_id": CHANNEL}
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(deliver(items, state, save, send), 1)
            self.assertEqual(deliver(items, state, save, send), 0)
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["allowed_mentions"], {"parse": []})

    def test_skip_draft_prerelease_and_old(self):
        state = {"cutoff": CUTOFF, "seen": {}}
        a, b, c = release("draft"), release("preview"), release("old", CUTOFF)
        a["draft"] = True
        b["prerelease"] = True
        def forbidden(*args): self.fail("Unexpected send or state update")
        self.assertEqual(deliver([a,b,c], state, forbidden, forbidden), 0)

    def test_ambiguous_send_is_never_retried(self):
        state = {"cutoff": CUTOFF, "seen": {}}
        item = release("v5.0.1")
        history = []
        def save(s): history.append(copy.deepcopy(s))
        def broken(msg): raise RuntimeError("connection lost")
        with self.assertRaises(RuntimeError):
            deliver([item], state, save, broken)
        self.assertEqual(history[-1]["seen"][item["key"]]["status"], "reserved")
        with self.assertRaises(RuntimeError):
            deliver([item], state, save, lambda _: self.fail("duplicate"))

if __name__ == "__main__":
    unittest.main()

