import os
import stat
import tempfile
import unittest
from unittest import mock

import _paths  # noqa: F401
from marketslib import LEGACY_PLUGIN_IDS, PLUGIN_ID, state


class StateDirAdoptsTheRetiredIdsFiles(unittest.TestCase):
    """2.0.0 changed the plugin ID, and the state dir is named after it. The
    first run under the new ID copies the old dir's files across."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.parent = os.path.join(self.tmp.name, "omarchy")
        self.old = os.path.join(self.parent, LEGACY_PLUGIN_IDS[0])
        self.new = os.path.join(self.parent, PLUGIN_ID)
        env = {k: v for k, v in os.environ.items() if k != "MARKETS_STATE_DIR"}
        env["XDG_STATE_HOME"] = self.tmp.name
        self.env = mock.patch.dict(os.environ, env, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def write(self, directory, name, text):
        os.makedirs(directory, exist_ok=True)
        with open(os.path.join(directory, name), "w", encoding="utf-8") as f:
            f.write(text)

    def read(self, directory, name):
        with open(os.path.join(directory, name), encoding="utf-8") as f:
            return f.read()

    def test_first_run_copies_the_old_files_and_leaves_them_in_place(self):
        self.write(self.old, "watchlist.json", '{"v":1}')
        self.write(self.old, "portfolio.json", '{"holdings":[]}')
        self.write(self.old, ".tmp-half-written", "x")
        os.makedirs(os.path.join(self.old, "subdir"))
        self.assertEqual(state.state_dir(), self.new)
        self.assertEqual(sorted(os.listdir(self.new)), ["portfolio.json", "watchlist.json"])
        self.assertEqual(self.read(self.new, "watchlist.json"), '{"v":1}')
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.new, "watchlist.json")).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.new).st_mode), 0o700)
        self.assertEqual(self.read(self.old, "watchlist.json"), '{"v":1}')
        self.assertEqual([n for n in os.listdir(self.parent) if n.startswith(".adopt-")], [])

    def test_an_existing_new_dir_is_never_overwritten(self):
        self.write(self.old, "watchlist.json", '{"old":true}')
        self.write(self.new, "watchlist.json", '{"new":true}')
        state.state_dir()
        self.assertEqual(self.read(self.new, "watchlist.json"), '{"new":true}')

    def test_the_copy_happens_once(self):
        self.write(self.old, "watchlist.json", '{"v":1}')
        state.state_dir()
        self.write(self.old, "watchlist.json", '{"v":2}')
        os.remove(os.path.join(self.new, "watchlist.json"))
        state.state_dir()
        self.assertEqual(os.listdir(self.new), [])

    def test_no_old_dir_is_a_fresh_empty_dir(self):
        self.assertEqual(state.state_dir(), self.new)
        self.assertEqual(os.listdir(self.new), [])

    def test_an_override_never_adopts(self):
        self.write(self.old, "watchlist.json", '{"v":1}')
        override = os.path.join(self.tmp.name, "elsewhere")
        with mock.patch.dict(os.environ, {"MARKETS_STATE_DIR": override}):
            self.assertEqual(state.state_dir(), override)
        self.assertEqual(os.listdir(override), [])
        self.assertFalse(os.path.exists(self.new))

    def test_a_failed_copy_starts_fresh_instead_of_failing(self):
        self.write(self.old, "watchlist.json", '{"v":1}')
        with mock.patch.object(state.shutil, "copyfile", side_effect=OSError("disk full")):
            self.assertEqual(state.state_dir(), self.new)
        self.assertEqual(os.listdir(self.new), [])
        self.assertEqual([n for n in os.listdir(self.parent) if n.startswith(".adopt-")], [])


if __name__ == "__main__":
    unittest.main()
