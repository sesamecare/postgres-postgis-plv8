import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import release


PINS = """# PostgreSQL PostGIS PLV8 pgvector
11.22  3.2.5  3.2.3  0.5.1
16.15  3.6.4  3.2.3  0.8.7
"""
DIGEST = "sha256:" + hashlib.sha256(b"index").hexdigest()


class ReleaseTests(unittest.TestCase):
    def test_calendar_counter(self):
        tags = ["2026.12.18.10", "2026.12.18.9", "2026.12.17.12"]
        self.assertEqual(release.next_tag(tags, "2026.12.18"), "2026.12.18.11")
        self.assertEqual(release.next_tag(tags, "2026.12.19"), "2026.12.19.1")

    def test_partial_release_only_lists_successful_pulls(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = Path(directory) / "16.15.json"
            receipt.write_text(json.dumps(dict(digest=DIGEST, fingerprint="packages")))
            images, missing = release.published(PINS, Path(directory))
            self.assertEqual(missing, ["11.22"])
            body = release.notes("ghcr.io/org/db", "2026.12.18.1", images, missing, ["16"], "- fix")
            self.assertIn("docker pull ghcr.io/org/db:16-2026.12.18.1", body)
            self.assertNotIn("docker pull ghcr.io/org/db:11-", body)
            for expected in ("11.22", "16.15", "3.6.4", "3.2.3", "0.8.7", DIGEST, "- fix"):
                self.assertIn(expected, body)
            receipt.write_text('{"digest":"not-a-digest"}')
            with self.assertRaises(ValueError):
                release.published(PINS, Path(directory))

    def test_ignore_digest_churn_but_release_updates(self):
        current = {"16": dict(postgres="16.15", fingerprint="a", digest=DIGEST)}
        old = {"16": dict(current["16"], digest="previous")}
        self.assertEqual(release.changed(current, old), [])
        self.assertEqual(release.changed(current, {}), ["16"])
        for change in (dict(postgres="16.14"), dict(fingerprint="b")):
            self.assertEqual(release.changed(current, {"16": dict(old["16"], **change)}), ["16"])

    @patch("release.subprocess.run")
    def test_existing_tag_never_retargeted(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, stdout=b"index")
        release.tag_manifest("repo", "16-v1", DIGEST)
        with self.assertRaises(RuntimeError):
            release.tag_manifest("repo", "16-v1", "sha256:" + "a" * 64)
        run.return_value = subprocess.CompletedProcess([], 1, stderr=b"permission denied")
        with self.assertRaises(RuntimeError):
            release.tag_manifest("repo", "16-v2", DIGEST)
        self.assertTrue(all("inspect" in call.args[0] for call in run.call_args_list))
