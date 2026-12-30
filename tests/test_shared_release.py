import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import sync_shared as sync


class ReleaseTest(unittest.TestCase):
    def test_real_lock(self):
        files = json.loads((sync.ROOT / sync.LOCK).read_text(encoding="utf8"))
        for name, digest in files.items():
            self.assertEqual(sync.digest((sync.ROOT / name).read_bytes()), digest, name)

    def test_requires_approval_of_merged_revision_and_public_label(self):
        pr = dict(
            merged_at="2026-03",
            base=dict(ref="main"),
            user=dict(id=1),
            head=dict(repo=dict(full_name="HarmoLab/haiku_loop"), sha="a"),
            labels=[dict(name="publish-human-app")],
        )
        review = dict(
            user=dict(id=2),
            author_association="MEMBER",
            state="APPROVED",
            submitted_at="2026-02",
            commit_id="a",
        )
        self.assertTrue(sync.approved(pr, [review]))
        for edit in [dict(labels=[]), dict(merged_at=None), dict(base=dict(ref="dev"))]:
            self.assertFalse(sync.approved(pr | edit, [review]))
        for edit in [
            dict(user=dict(id=1)),
            dict(author_association="NONE"),
            dict(commit_id="b"),
            dict(submitted_at="2026-04"),
            dict(state="DISMISSED"),
        ]:
            self.assertFalse(sync.approved(pr, [review | edit]))
        self.assertFalse(sync.approved(pr, [review, review | dict(state="CHANGES_REQUESTED")]))

    def test_sync_only_declared_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "test.j2"
            path.write_bytes(b"old")
            (root / sync.LOCK).write_text(json.dumps({path.name: sync.digest(b"old")}))
            release = dict(
                destination="maejima-ryosuke/ai_issa_human_eval",
                publish=True,
                files={path.name: sync.digest(b"new")},
            )
            self.assertFalse(sync.prepare(root, release | dict(publish=False), "a"))
            with self.assertRaises(ValueError):
                sync.prepare(root, release | dict(files={"other": "x"}), "a")
            with patch.object(sync, "fetch", return_value=b"wrong"), self.assertRaises(ValueError):
                sync.prepare(root, release, "a")
            self.assertEqual(path.read_bytes(), b"old")
            with patch.object(sync, "fetch", return_value=b"new"):
                self.assertTrue(sync.prepare(root, release, "a"))
                self.assertFalse(sync.prepare(root, release, "a"))
            self.assertEqual(path.read_bytes(), b"new")

    def test_reviewed_release_to_proposal(self):
        import os

        pr = dict(
            merged_at="2026-03",
            base=dict(ref="main"),
            user=dict(id=1),
            head=dict(repo=dict(full_name="HarmoLab/haiku_loop"), sha="a"),
            merge_commit_sha="b",
            number=9,
            labels=[dict(name="publish-human-app")],
        )
        review = dict(
            user=dict(id=2),
            author_association="MEMBER",
            state="APPROVED",
            submitted_at="2026-02",
            commit_id="a",
        )
        release = json.dumps(
            dict(
                destination="maejima-ryosuke/ai_issa_human_eval",
                publish=True,
                files={"test.j2": sync.digest(b"new")},
            )
        ).encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "output"
            (root / "test.j2").write_bytes(b"old")
            (root / sync.LOCK).write_text(json.dumps({"test.j2": sync.digest(b"old")}))
            with (
                patch.object(sync, "ROOT", root),
                patch.dict(os.environ, GITHUB_OUTPUT=str(output)),
                patch.object(sync, "api", side_effect=[[dict(sha="a")], [pr], pr, [review]]),
                patch.object(sync, "fetch", side_effect=[release, release, release, b"new"]),
            ):
                sync.main()
            self.assertTrue(output.read_text().startswith("branch=sync/shared-"))
            self.assertEqual((root / "test.j2").read_bytes(), b"new")
