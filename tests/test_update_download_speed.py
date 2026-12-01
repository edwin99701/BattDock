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

    def test_multipart_four_thread_range_download_and_sha256_integrity(self):
        import hashlib
        import re

        # 构造带唯一字节模式的非整数倍（600KB + 137B）ZIP 负载，验证 4 分片含尾片不对齐拼接与 SHA-256 完整性
        payload = b"PK\x03\x04" + bytes((i * 31 + (i >> 8)) & 0xFF for i in range(600 * 1024 + 137 - 4))
        expected_sha = hashlib.sha256(payload).hexdigest().lower()
        seen_ranges = []
        range_lock = threading.Lock()
        progress_points = []

        def open_url(req, timeout):
            rng = req.get_header("Range")
            if rng:
                m = re.match(r"bytes=(\d+)-(\d+)", rng)
                self.assertIsNotNone(m)
                start, end = int(m.group(1)), int(m.group(2))
                end = min(end, len(payload) - 1)
                sub = payload[start : end + 1]
                with range_lock:
                    seen_ranges.append((start, end))

                class PartialResp(io.BytesIO):
                    status = 206
                    headers = {
                        "Accept-Ranges": "bytes",
                        "Content-Range": f"bytes {start}-{end}/{len(payload)}",
                        "Content-Length": str(len(sub)),
                    }
                    read1 = io.BytesIO.read

                return PartialResp(sub)
            raise AssertionError("支持 Range 时不应退回整包单流请求")

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "BattDock-test.zip"
            with patch("updater.build_candidate_urls", return_value=[self.nodes[0]]), \
                 patch("updater.urllib.request.urlopen", side_effect=open_url):
                updater.download_update_asset(
                    self.nodes[0][1],
                    target,
                    expected_size=len(payload),
                    on_progress=lambda d, t: progress_points.append((d, t)),
                    probe_mirrors=False,
                )
            # 1 次 0-0 探针 + 4 个并发分片
            seg_ranges = sorted(r for r in seen_ranges if r != (0, 0))
            self.assertEqual(len(seg_ranges), updater.MULTIPART_WORKERS)
            self.assertEqual(seg_ranges[0][0], 0)
            self.assertEqual(seg_ranges[-1][1], len(payload) - 1)
            for i in range(len(seg_ranges) - 1):
                self.assertEqual(seg_ranges[i][1] + 1, seg_ranges[i + 1][0])
            self.assertEqual(updater.compute_file_sha256(target), expected_sha)
            # 进度单调不倒退且无残留 .seg* 临时分片
            dones = [d for d, _ in progress_points]
            self.assertEqual(dones, sorted(dones))
            self.assertEqual(dones[-1], len(payload))
            self.assertEqual(list(Path(tmp).glob("*.seg*")), [])

    def test_range_unsupported_falls_back_cleanly_to_single_stream(self):
        payload = b"PK\x03\x04" + b"S" * (384 * 1024 - 4)
        stream_calls = []

        def open_url(req, timeout):
            if req.has_header("Range"):
                # 服务端返回 200 且不含 Accept-Ranges: bytes，表示不支持分片
                return self.response(payload, 0.0)
            stream_calls.append(req.full_url)
            return self.response(payload, 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "single.zip"
            with patch("updater.build_candidate_urls", return_value=[self.nodes[0]]), \
                 patch("updater.urllib.request.urlopen", side_effect=open_url):
                updater.download_update_asset(self.nodes[0][1], target, len(payload), probe_mirrors=False)
            self.assertEqual(stream_calls, [self.nodes[0][1]])
            self.assertEqual(target.read_bytes(), payload)

    def test_five_second_150kbps_circuit_breaker_switches_source_with_monotonic_progress(self):
        payload = b"PK\x03\x04" + b"Z" * (512 * 1024 - 4)
        sources = []
        progress = []
        clock_val = [0.0]

        def fake_monotonic():
            return clock_val[0]

        def open_url(req, timeout):
            url = req.full_url
            is_slow = url == self.nodes[0][1]
            if req.has_header("Range"):
                # 测速与分片探测阶段均返回 200（走单流以便精确控制虚拟时钟），且 slow 在测速时略快从而先被选中
                if is_slow:
                    clock_val[0] += 0.02
                else:
                    clock_val[0] += 0.05
                return self.response(payload, 0.0)

            class TimedResp(io.BytesIO):
                status = 200
                headers = {"Content-Length": str(len(payload))}

                def read(self_r, size=-1):
                    chunk = super().read(size)
                    if chunk:
                        # slow 节点每 64KB 耗时 1.0s（64 KB/s < 150 KB/s），5 秒内触发熔断切源
                        clock_val[0] += 1.0 if is_slow else 0.05
                    return chunk

                read1 = read

            return TimedResp(payload)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "switched.zip"
            with patch("updater.build_candidate_urls", return_value=self.nodes), \
                 patch("updater.urllib.request.urlopen", side_effect=open_url), \
                 patch("updater.time.perf_counter", side_effect=fake_monotonic), \
                 patch("updater.time.monotonic", side_effect=fake_monotonic):
                updater.download_update_asset(
                    self.nodes[0][1],
                    target,
                    len(payload),
                    on_progress=lambda d, t: progress.append((d, t)),
                    on_source_change=sources.append,
                )
            self.assertEqual(sources, [self.nodes[0][0], self.nodes[1][0]])
            self.assertEqual(target.read_bytes(), payload)
            dones = [d for d, _ in progress]
            self.assertEqual(dones, sorted(dones))
            self.assertEqual(dones[-1], len(payload))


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
