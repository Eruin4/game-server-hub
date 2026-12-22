import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class ScheduledBackupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.weekly = self.root / "weekly"
        self.weekly.mkdir(mode=0o700)
        self.script = self.root / "backup-scheduled.sh"
        shutil.copyfile(Path(__file__).resolve().parents[1] / "tools" / self.script.name, self.script)
        (self.root / "backup-pelican.sh").write_text(
            'test "${FAIL_FIXTURE:-0}" = 0 || exit 3\n'
            'mkdir "$1/pelican-20260105T060000Z-fixture5"\n'
            'echo fixture > "$1/pelican-20260105T060000Z-fixture5/SHA256SUMS"\n'
        )
        for day in range(1, 5):
            snapshot = self.weekly / f"pelican-2026010{day}T060000Z-fixture{day}"
            snapshot.mkdir()
            (snapshot / "SHA256SUMS").write_text("fixture")

    def run_backup(self, **env):
        return subprocess.run(
            ["bash", str(self.script), str(self.weekly)],
            env={**os.environ, **env}, capture_output=True, text=True, timeout=10,
        )

    def test_rotates_only_completed_snapshots_in_weekly_directory(self):
        manual = self.root / "outside"
        manual.mkdir()
        (manual / "SHA256SUMS").write_text("manual backup")
        symlink = self.weekly / "pelican-20251231T060000Z-fixture0"
        symlink.symlink_to(manual, target_is_directory=True)
        incomplete = self.weekly / "pelican-20251230T060000Z-fixture0"
        incomplete.mkdir()

        result = self.run_backup()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.weekly / "pelican-20260101T060000Z-fixture1").exists())
        self.assertTrue((self.weekly / "pelican-20260105T060000Z-fixture5").is_dir())
        self.assertTrue(symlink.is_symlink())
        self.assertTrue((manual / "SHA256SUMS").is_file())
        self.assertTrue(incomplete.is_dir())

    def test_failed_backup_keeps_existing_snapshots(self):
        before = set(self.weekly.glob("pelican-*"))
        result = self.run_backup(FAIL_FIXTURE="1")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual(set(self.weekly.glob("pelican-*")), before)
