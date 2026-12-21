"""Run the collector and analyst offline against a disposable data directory."""
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


class TrumpCollectionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.scripts = Path(tmp.name) / ".github" / "scripts"
        self.scripts.mkdir(parents=True)
        for name in ("collect-trump.py", "analyst.py"):
            shutil.copy(Path(__file__).with_name(name), self.scripts)
        data = Path(tmp.name) / "data"
        data.mkdir()
        self.posts = data / "trump_posts.json"
        self.pool = data / "pool_meta.json"
        self.meta = {"last_updated": "2026-12-18T00:00:00Z", "source": "twitterapio"}
        self.posts.write_text(json.dumps({"meta": self.meta, "posts": [{"id": "old"}]}))
        self.pool.write_text(json.dumps({"tracks": {"trump": self.meta}}))

    def test_shutdown_on_second_page_preserves_last_collection(self):
        requests = Mock()
        page = Mock(status_code=200)
        page.json.return_value = {"tweets": [{"id": "partial"}],
                                  "has_next_page": True, "next_cursor": "next"}
        gone = Mock(status_code=410, text="discontinued")
        gone.json.return_value = {"code": "service_discontinued"}
        requests.get.side_effect = [page, gone]
        anthropic = Mock()
        anthropic.Anthropic.return_value.messages.create.return_value.content = [Mock(text="stub")]
        keys = dict(TWITTERAPIO_KEY="old", SOCIALDATA_KEY="other", ANTHROPIC_API_KEY="stub")
        with patch.dict(os.environ, keys, clear=True), patch("time.sleep"), \
                patch.dict(sys.modules, requests=requests, anthropic=anthropic):
            try:
                runpy.run_path(str(self.scripts / "collect-trump.py"))
            except SystemExit as stop:
                self.assertEqual(stop.code, 0)
            self.assertEqual(requests.get.call_count, 2)
            self.assertEqual(requests.get.call_args.kwargs["params"]["cursor"], "next")
            self.assertEqual(json.loads(self.pool.read_text())["tracks"]["trump"], self.meta)
            runpy.run_path(str(self.scripts / "analyst.py"))
        result = json.loads(self.posts.read_text())
        self.assertEqual(result["posts"], [{"id": "old"}])
        self.assertEqual(result["meta"], self.meta)
        track = json.loads(self.pool.read_text())["tracks"]["trump"]
        self.assertEqual(track["last_updated"], self.meta["last_updated"])

    def test_empty_success_is_still_a_collection(self):
        requests = Mock()
        requests.get.return_value.status_code = 200
        requests.get.return_value.json.return_value = {"tweets": []}
        with patch.dict(os.environ, TWITTERAPIO_KEY="old", clear=True), \
                patch.dict(sys.modules, requests=requests):
            runpy.run_path(str(self.scripts / "collect-trump.py"))
        self.assertNotEqual(json.loads(self.posts.read_text())["meta"]["last_updated"],
                            self.meta["last_updated"])


if __name__ == "__main__":
    unittest.main()
