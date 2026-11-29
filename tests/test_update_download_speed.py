"""更新包测速与持续低速切换回归。"""

import io
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import updater


class TestUpdateDownloadSpeed(unittest.TestCase):
    def setUp(self):
        self.clock = threading.local()
        self.package = b"PK\x03\x04" + b"x" * (1024 * 1024 - 4)
        self.nodes = [
            ("首个节点", "https://first.example/update.zip"),
            ("备用节点", "https://backup.example/update.zip"),
        ]

    def now(self):
        return getattr(self.clock, "value", 0.0)

    def advance(self, seconds):
        self.clock.value = self.now() + seconds

    def response(self, body, seconds_per_chunk):
        advance = self.advance

        class Response(io.BytesIO):
            status = 200
            headers = {"Content-Length": str(len(body))}

            def read(self, size=-1):
                chunk = super().read(size)
                if chunk:
                    advance(seconds_per_chunk)
                return chunk

            read1 = read

        return Response(body)

    def test_ranks_zip_body_rate_over_header_latency(self):
        bad = ("错误页", "https://error.example/update.zip")

        def open_url(req, timeout):
            if req.full_url == bad[1]:
                return self.response(b"<html>blocked</html>", 0)
            first = req.full_url == self.nodes[0][1]
            self.advance(0.01 if first else 0.10)
            return self.response(self.package, 0.8 if first else 0.02)

        with patch("updater.urllib.request.urlopen", side_effect=open_url), \
             patch("updater.time.perf_counter", side_effect=self.now):
            ranked = updater.rank_candidate_urls(self.nodes + [bad])
        self.assertEqual(ranked, [self.nodes[1], self.nodes[0], bad])

    def test_switches_after_sustained_low_speed_and_retries_if_backup_fails(self):
        for backup_fails in (False, True):
            with self.subTest(backup_fails=backup_fails), tempfile.TemporaryDirectory() as tmp:
                attempts = []

                def open_url(req, timeout):
                    first = req.full_url == self.nodes[0][1]
                    self.advance(0.01 if first else 0.05)
                    if req.get_method() == "HEAD" or req.has_header("Range"):
                        return self.response(self.package, 0.02 if first else 0.04)
                    attempts.append(req.full_url)
                    if not first and backup_fails:
                        raise OSError("备用节点下载失败")
                    return self.response(self.package, 12 if first else 0.02)

                target = Path(tmp) / "update.zip"
                with patch("updater.build_candidate_urls", return_value=self.nodes), \
                     patch("updater.urllib.request.urlopen", side_effect=open_url), \
                     patch("updater.time.perf_counter", side_effect=self.now), \
                     patch("updater.time.monotonic", side_effect=self.now):
                    updater.download_update_asset(self.nodes[0][1], target, len(self.package))
                expected = [self.nodes[0][1], self.nodes[1][1]]
                if backup_fails:
                    expected.append(self.nodes[0][1])
                self.assertEqual(attempts, expected)
                self.assertEqual(target.read_bytes(), self.package)
                self.assertFalse(target.with_suffix(".zip.part").exists())


class TestUpdateInstallationGate(unittest.TestCase):
    def setUp(self):
        import mouse_battery_app as mba
        from app_config import AppConfig

        self.mba = mba
        with patch.object(mba, "load_config", return_value=AppConfig()):
            self.app = mba.MouseBatteryApp(start_hidden=True)
        self.app._update_state.update(
            status="available", asset_url="https://example.test/version.zip", asset_size=1024
        )

    def test_concurrent_requests_start_one_install_worker(self):
        entered_clear = threading.Event()
        release_clear = threading.Event()
        calls = []
        workers = []

        def clear():
            calls.append(True)
            if len(calls) == 1:
                entered_clear.set()
                release_clear.wait(3)

        first = threading.Thread(target=self.app.download_and_install_update)
        second = threading.Thread(target=self.app.download_and_install_update)
        with patch.object(self.mba, "IS_FROZEN", True), \
             patch.object(self.app._update_cancel, "clear", side_effect=clear), \
             patch.object(self.mba.threading, "Thread") as worker:
            worker.side_effect = lambda **kwargs: workers.append(kwargs) or worker.return_value
            first.start()
            try:
                self.assertTrue(entered_clear.wait(2))
                second.start()
                second.join(timeout=0.5)
            finally:
                release_clear.set()
                first.join(timeout=2)
                if second.ident is not None:
                    second.join(timeout=2)
        self.assertFalse(first.is_alive() or second.is_alive())
        self.assertEqual(len(workers), 1)
        self.assertEqual(self.app._update_state["status"], "downloading")

    def test_background_check_result_cannot_reopen_install_gate(self):
        checked = updater.UpdateCheckResult(
            ok=True, current_version="2.7.8", latest_version="2.7.9",
            has_update=True, asset_url="https://example.test/version.zip"
        )
        with patch.object(self.mba, "IS_FROZEN", True), \
             patch.object(self.mba, "check_for_update", return_value=checked), \
             patch.object(self.mba.threading, "Thread") as worker:
            self.app.check_updates(silent=True)
            check_worker = worker.call_args.kwargs["target"]
            self.app.download_and_install_update()
            check_worker()
            self.app.download_and_install_update()
        self.assertEqual(worker.call_count, 2)
        self.assertEqual(self.app._update_state["status"], "downloading")
