import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from mcp_cut import draft, paths, server


class MediaBinTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for module in (draft, paths):
            change = patch.object(
                module, "CAPCUT_PROJECTS_ROOT", self.base / "projects"
            )
            change.start()
            self.addCleanup(change.stop)
        self.d = draft.create_draft("demo", 1920, 1080, 30)
        self.clip = self.base / "video.MOV"
        self.clip.write_bytes(b"sample")
        probe = patch(
            "mcp_cut.media_bin.subprocess.check_output",
            return_value=b'{"streams":[{"width":1920,"height":1080}],"format":{"duration":"2.123456"}}',
        )
        probe.start()
        self.addCleanup(probe.stop)

    def test_import_list_append(self):
        before = (self.d / "draft_info.json").read_bytes()
        (uid,) = server.import_media("demo", str(self.clip))["ids"]
        self.assertEqual(server.import_folder("demo", str(self.base))["skipped"], 1)
        self.assertEqual(server.list_media("demo")["count"], 1)
        self.assertEqual((self.d / "draft_info.json").read_bytes(), before)
        store = draft._read_json(self.d / "draft_virtual_store.json")
        self.assertEqual(store["draft_virtual_store"][1]["value"][0]["child_id"], uid)
        server.add_media_to_timeline("demo", uid)
        _, info, _ = draft._load("demo")
        self.assertEqual(info["duration"], 2123456)
        (video,) = info["materials"]["videos"]
        self.assertEqual(video["local_material_id"], uid)
        self.assertEqual(video["path"], str(self.clip.resolve()))
        self.assertFalse((self.d / "mcp_cut_media").exists())

    def test_missing(self):
        (uid,) = server.import_media("demo", str(self.clip))["ids"]
        self.clip.unlink()
        self.assertFalse(server.list_media("demo")["items"][0]["available"])
        for bad in (uid, "unknown"):
            with self.assertRaises(ValueError):
                server.add_media_to_timeline("demo", bad)
        self.assertEqual(draft._load("demo")[1]["duration"], 0)

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            server.list_media("../demo")
        with self.assertRaises(ValueError):
            server.import_media("demo", str(self.d / "draft_info.json"))
        self.assertEqual(server.list_media("demo")["count"], 0)
