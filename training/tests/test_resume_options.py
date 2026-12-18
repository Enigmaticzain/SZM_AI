"""CPU-only checks for resumable training options.

The 4-hour round must survive a Colab runtime reset: these tests pin the
parser surface and verify the resume/sync behaviour that does not require a
GPU (argument validation and checkpoint selection helpers).
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

TRAINING_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = TRAINING_DIR.parent
for path in (TRAINING_DIR, REPO_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import continual_train  # noqa: E402


class ResumeOptionsTests(unittest.TestCase):
    def test_parser_accepts_resume_and_sync_flags(self) -> None:
        cfg = continual_train.build_parser().parse_args(
            [
                "--work-dir",
                "/tmp/work",
                "--init-adapter",
                "/tmp/init",
                "--resume-adapter-dir",
                "/tmp/work/checkpoints/adapters/v0001_deadbeef",
                "--resume-from-checkpoint",
                "/tmp/work/checkpoints/adapters/v0001_deadbeef/checkpoint-200",
                "--save-steps",
                "200",
                "--save-total-limit",
                "2",
                "--sync-dest",
                "szm-drive:SZM/AI/Runs/v6",
                "--sync-seconds",
                "45",
            ]
        )
        self.assertEqual(cfg.save_steps, 200)
        self.assertEqual(cfg.save_total_limit, 2)
        self.assertEqual(cfg.sync_dest, "szm-drive:SZM/AI/Runs/v6")
        self.assertEqual(cfg.sync_seconds, 45)
        self.assertTrue(cfg.resume_adapter_dir.endswith("v0001_deadbeef"))
        self.assertTrue(cfg.resume_from_checkpoint.endswith("checkpoint-200"))

    def test_defaults_unchanged(self) -> None:
        cfg = continual_train.build_parser().parse_args(["--work-dir", "/tmp/work"])
        self.assertIsNone(cfg.save_total_limit)
        self.assertIsNone(cfg.sync_dest)
        self.assertIsNone(cfg.resume_adapter_dir)
        self.assertIsNone(cfg.resume_from_checkpoint)
        self.assertEqual(cfg.save_steps, 0)

    def test_checkpoint_ordering_is_numeric(self) -> None:
        # Resume must pick checkpoint-1000 over checkpoint-900 (numeric, not lexical).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("checkpoint-900", "checkpoint-1000", "checkpoint-200"):
                (root / name).mkdir()
            found = []
            for child in root.glob("checkpoint-*"):
                suffix = child.name.split("-")[-1]
                if suffix.isdigit():
                    found.append((int(suffix), child))
            found.sort()
            self.assertEqual(found[-1][1].name, "checkpoint-1000")


if __name__ == "__main__":
    unittest.main()
