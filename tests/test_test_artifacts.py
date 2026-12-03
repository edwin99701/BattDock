
import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_artifacts as artifacts


class TestArtifactRetention(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name).resolve()
        self.managed = self.workspace / "release" / "test_builds" / "managed"
        self.managed.mkdir(parents=True)
        scope = patch.object(artifacts, "MANAGED", self.managed)
        scope.start()
        self.addCleanup(scope.stop)
        self.output = io.StringIO()
        capture = contextlib.redirect_stdout(self.output)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    def fixture(self, index, status):
        version = f"v9.8.7-test.{index}"
        stamp = f"20261128T150000{index:06d}Z"
        run = self.managed / f"{version}_{stamp}"
        run.mkdir()
        state = dict(schema=1, id=run.name, version=version, status=status, finished=stamp)
        artifacts.write_state(run, state)
        for name in ("scratch", "packages", "evidence"):
            (run / name).mkdir()
        (run / "scratch" / "cache.bin").write_bytes(b"fixture")
        (run / "evidence" / "captured.log").write_bytes(b"evidence")
        for name in artifacts.RECORDS:
            (run / name).write_bytes(b"preserve")
        for path in artifacts.packages(run, state):
            path.write_bytes(b"package")
        return run, state

    def test_retention_preview_and_repeat(self):
        passed = [self.fixture(n, "success") for n in range(1, 5)]
        failed = [self.fixture(n, "failed") for n in range(5, 10)]
        regression, regression_state = self.fixture(10, "success")
        for file in artifacts.packages(regression, regression_state):
            file.unlink()
        foreign = self.workspace / "release" / "assets_v9.8.7"
        foreign.mkdir()
        asset = foreign / "BattDock.exe"
        asset.write_bytes(b"formal")
        legacy = self.managed / "unregistered"
        legacy.mkdir()
        unknown = legacy / "do-not-delete"
        unknown.write_bytes(b"legacy")
        artifacts.cleanup()
        self.assertTrue(all((run / "scratch").is_dir() for run, _ in passed + failed))
        for _ in range(2):
            artifacts.cleanup(execute=True)
        for index, (run, state) in enumerate(passed):
            self.assertFalse((run / "scratch").exists())
            self.assertTrue(all(path.exists() == (index >= 2) for path in artifacts.packages(run, state)))
        for index, (run, state) in enumerate(failed):
            self.assertEqual((run / "scratch").exists(), index >= 2)
            self.assertTrue(all(path.exists() for path in artifacts.packages(run, state)))
        for run, _ in passed + failed:
            self.assertTrue((run / "evidence" / "captured.log").is_file())
            self.assertTrue(all((run / name).read_bytes() == b"preserve" for name in artifacts.RECORDS))
        self.assertEqual(asset.read_bytes(), b"formal")
        self.assertEqual(unknown.read_bytes(), b"legacy")

    def test_active_and_interrupted_runs(self):
        run, _ = self.fixture(1, "running")
        with artifacts.lease(run / ".run.lock"):
            artifacts.cleanup(execute=True, recover=True)
            self.assertEqual(artifacts.read_state(run)["status"], "running")
        artifacts.cleanup(execute=True, recover=True)
        self.assertEqual(artifacts.read_state(run)["status"], "failed")
        self.assertTrue((run / "scratch").is_dir())

    def test_link_and_embedded_records_are_preserved(self):
        run, _ = self.fixture(1, "success")
        report = run / "scratch" / "TEST_REPORT.md"
        report.write_bytes(b"unexpected report")
        artifacts.cleanup(execute=True)
        self.assertTrue(report.exists())
        another, _ = self.fixture(2, "success")
        outside = self.workspace / "outside"
        outside.mkdir()
        marker = outside / "keep.txt"
        marker.write_bytes(b"protected")
        try:
            (another / "scratch" / "external").symlink_to(outside, target_is_directory=True)
        except OSError:
            import subprocess
            link = another / "scratch" / "external"
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/j", str(link), str(outside)],
                           check=True, capture_output=True)
        artifacts.cleanup(execute=True)
        self.assertTrue((another / "scratch").is_dir())
        self.assertEqual(marker.read_bytes(), b"protected")
