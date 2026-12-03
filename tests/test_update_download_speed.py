"""更新包测速与持续低速切换回归。"""

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import io
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from battdock import updater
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

        with patch("battdock.updater.urllib.request.urlopen", side_effect=open_url), \
             patch("battdock.updater.time.perf_counter", side_effect=self.now):
            ranked = updater.rank_candidate_urls(self.nodes + [bad])
        self.assertEqual(ranked, [self.nodes[1], self.nodes[0], bad])

    def test_switches_after_sustained_low_speed_and_retries_if_backup_fails(self):
        for backup_fails in (False, True):
            with self.subTest(backup_fails=backup_fails), tempfile.TemporaryDirectory() as tmp:
                attempts = []

                def open_url(req, timeout):
                    first = req.full_url == self.nodes[0][1]
                    self.advance(0.01 if first else 0.05)
                    rng = req.get_header("Range") or ""
                    if req.get_method() == "HEAD" or rng == f"bytes=0-{updater.DOWNLOAD_PROBE_BYTES - 1}":
                        return self.response(self.package, 0.02 if first else 0.04)
                    attempts.append(req.full_url)
                    if not first and backup_fails:
                        raise OSError("备用节点下载失败")
                    if rng.startswith("bytes=") and rng.endswith("-"):
                        start = int(rng[6:-1])
                        sub = self.package[start:]
                        advance = self.advance
                        sec = 12 if first else 0.02

                        class ResumeResp(io.BytesIO):
                            status = 206
                            headers = {
                                "Content-Range": f"bytes {start}-{len(self.package) - 1}/{len(self.package)}",
                                "Content-Length": str(len(sub)),
                            }

                            def read(self_r, size=-1):
                                chunk = super().read(size)
                                if chunk:
                                    advance(sec)
                                return chunk

                            read1 = read

                        return ResumeResp(sub)
                    return self.response(self.package, 12 if first else 0.02)

                target = Path(tmp) / "update.zip"
                with patch("battdock.updater.build_candidate_urls", return_value=self.nodes), \
                     patch("battdock.updater.urllib.request.urlopen", side_effect=open_url), \
                     patch("battdock.updater.time.perf_counter", side_effect=self.now), \
                     patch("battdock.updater.time.monotonic", side_effect=self.now):
                    updater.download_update_asset(
                        self.nodes[0][1], target, len(self.package), read_stall_timeout=60.0
                    )
                expected = [self.nodes[0][1], self.nodes[1][1]]
                if backup_fails:
                    expected.append(self.nodes[0][1])
                self.assertEqual(attempts, expected)
                self.assertEqual(target.read_bytes(), self.package)
                self.assertFalse(target.with_suffix(".zip.part").exists())

    def test_cross_node_resume_preserves_part_and_never_resets_progress(self):
        import hashlib
        import re

        # 构造非整数倍（600KB + 137B）ZIP 负载：节点 1 下到 50% 断流，节点 2 携带 Range 从 50% 无缝续传，绝不归零重下
        payload = b"PK\x03\x04" + bytes((i * 31 + (i >> 8)) & 0xFF for i in range(600 * 1024 + 137 - 4))
        expected_sha = hashlib.sha256(payload).hexdigest().lower()
        split_at = len(payload) // 2
        seen_requests = []
        progress_points = []

        def open_url(req, timeout):
            rng = req.get_header("Range")
            url = req.full_url
            seen_requests.append((url, rng))
            if url == self.nodes[0][1]:
                # 节点 1 下完前半部分后模拟断连，必须保留 .part
                class HalfResp(io.BytesIO):
                    status = 200
                    headers = {"Content-Length": str(len(payload))}
                    read1 = io.BytesIO.read

                return HalfResp(payload[:split_at])

            # 节点 2 必须收到 Range: bytes=<split_at>- 并返回 206 续传后半部分
            self.assertIsNotNone(rng)
            m = re.match(r"bytes=(\d+)-$", rng)
            self.assertIsNotNone(m, f"期望开放式断点续传 Range 头，实际为 {rng!r}")
            start = int(m.group(1))
            self.assertEqual(start, split_at)
            sub = payload[start:]

            class ResumeResp(io.BytesIO):
                status = 206
                headers = {
                    "Accept-Ranges": "bytes",
                    "Content-Range": f"bytes {start}-{len(payload) - 1}/{len(payload)}",
                    "Content-Length": str(len(sub)),
                }
                read1 = io.BytesIO.read

            return ResumeResp(sub)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "BattDock-resume.zip"
            with patch("battdock.updater.build_candidate_urls", return_value=self.nodes), \
                 patch("battdock.updater.urllib.request.urlopen", side_effect=open_url):
                updater.download_update_asset(
                    self.nodes[0][1],
                    target,
                    expected_size=len(payload),
                    on_progress=lambda d, t: progress_points.append((d, t)),
                    probe_mirrors=False,
                )
            self.assertEqual(updater.compute_file_sha256(target), expected_sha)
            self.assertEqual(len(seen_requests), 2)
            self.assertEqual(seen_requests[1], (self.nodes[1][1], f"bytes={split_at}-"))
            dones = [d for d, _ in progress_points]
            self.assertEqual(dones, sorted(dones))
            self.assertEqual(dones[-1], len(payload))
            self.assertFalse(target.with_suffix(".zip.part").exists())

    def test_probe_total_timeout_capped_at_2_5s_and_github_direct_races_equally(self):
        import time as real_time

        gh_url = "https://github.com/edwin99701/BattDock/releases/download/v3.1.1/BattDock-v3.1.1-Windows-x64-Portable.zip"
        cands = updater.build_candidate_urls(gh_url, update_source=updater.UPDATE_SOURCE_AUTO)
        self.assertIn(("GitHub 官方", gh_url), cands)

        hang_closed = threading.Event()

        class HungProbeResp:
            status = 206
            headers = {"Content-Range": f"bytes 0-131071/{len(self.package)}"}

            def read1(self_r, _n=-1):
                hang_closed.wait(5.0)
                return b""

            def close(self_r):
                hang_closed.set()

        def open_url(req, timeout):
            if req.full_url == gh_url:
                return self.response(self.package[: updater.DOWNLOAD_PROBE_BYTES], 0.0)
            return HungProbeResp()

        t0 = real_time.monotonic()
        with patch("battdock.updater.urllib.request.urlopen", side_effect=open_url):
            ranked = updater.rank_candidate_urls(cands, probe_timeout=0.35)
        elapsed = real_time.monotonic() - t0
        self.assertLess(elapsed, 1.2, "测速必须按封顶时间返回，不得被挂死镜像拖慢")
        self.assertEqual(updater.PROBE_TOTAL_TIMEOUT_SEC, 2.5)
        self.assertEqual(ranked[0], ("GitHub 官方", gh_url))

    def test_range_unsupported_falls_back_cleanly_to_single_stream(self):
        payload = b"PK\x03\x04" + b"S" * (384 * 1024 - 4)
        stream_calls = []

        def open_url(req, timeout):
            stream_calls.append(req.full_url)
            return self.response(payload, 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "single.zip"
            with patch("battdock.updater.build_candidate_urls", return_value=[self.nodes[0]]), \
                 patch("battdock.updater.urllib.request.urlopen", side_effect=open_url):
                updater.download_update_asset(self.nodes[0][1], target, len(payload), probe_mirrors=False)
            self.assertEqual(stream_calls, [self.nodes[0][1]])
            self.assertEqual(target.read_bytes(), payload)

    def test_six_second_80kbps_and_four_second_stall_seamless_switch(self):
        # 1) 进度 < 85% 且连续 6s 低于 80 KB/s -> 无感切源并携带 Range 续传
        payload = b"PK\x03\x04" + b"Z" * (640 * 1024 - 4)
        sources = []
        progress = []
        resume_ranges = []
        clock_val = [0.0]

        def fake_monotonic():
            return clock_val[0]

        def open_url_slow(req, timeout):
            url = req.full_url
            is_slow = url == self.nodes[0][1]
            rng = req.get_header("Range")
            if is_slow:
                class SlowResp(io.BytesIO):
                    status = 200
                    headers = {"Content-Length": str(len(payload))}

                    def read1(self_r, size=-1):
                        # 每 64KB 耗时 1.6s -> 40 KB/s (< 80 KB/s)，6s 后在第 4 块（~256KB=40% < 85%）触发切源
                        chunk = super().read(size)
                        if chunk:
                            clock_val[0] += 1.6
                        return chunk

                return SlowResp(payload)

            resume_ranges.append(rng)
            start = int(rng.split("=")[1].rstrip("-")) if rng else 0
            sub = payload[start:]

            class FastResumeResp(io.BytesIO):
                status = 206 if rng else 200
                headers = {
                    "Content-Range": f"bytes {start}-{len(payload) - 1}/{len(payload)}",
                    "Content-Length": str(len(sub)),
                }
                read1 = io.BytesIO.read

            return FastResumeResp(sub)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "switched.zip"
            with patch("battdock.updater.build_candidate_urls", return_value=self.nodes), \
                 patch("battdock.updater.urllib.request.urlopen", side_effect=open_url_slow), \
                 patch("battdock.updater.time.monotonic", side_effect=fake_monotonic):
                updater.download_update_asset(
                    self.nodes[0][1],
                    target,
                    len(payload),
                    on_progress=lambda d, t: progress.append((d, t)),
                    on_source_change=sources.append,
                    probe_mirrors=False,
                    read_stall_timeout=30.0,
                )
            self.assertEqual(sources, [self.nodes[0][0], self.nodes[1][0]])
            self.assertEqual(target.read_bytes(), payload)
            self.assertTrue(resume_ranges and resume_ranges[0].startswith("bytes=") and not resume_ranges[0].startswith("bytes=0-"))
            dones = [d for d, _ in progress]
            self.assertEqual(dones, sorted(dones))
            self.assertEqual(dones[-1], len(payload))

        # 2) 单节点读取卡死 4s 无新字节 -> 强关 socket 并无缝续传到备用节点
        stall_closed = threading.Event()
        stall_resume_ranges = []

        def open_url_stall(req, timeout):
            url = req.full_url
            rng = req.get_header("Range")
            if url == self.nodes[0][1]:
                sent = [False]

                class StallResp:
                    status = 200
                    headers = {"Content-Length": str(len(payload))}

                    def read1(self_r, size=-1):
                        if not sent[0]:
                            sent[0] = True
                            return payload[:65536]
                        stall_closed.wait(5.0)
                        raise OSError("socket closed by stall watchdog")

                    def close(self_r):
                        stall_closed.set()

                return StallResp()

            stall_resume_ranges.append(rng)
            start = int(rng.split("=")[1].rstrip("-")) if rng else 0
            sub = payload[start:]

            class FastResp(io.BytesIO):
                status = 206
                headers = {
                    "Content-Range": f"bytes {start}-{len(payload) - 1}/{len(payload)}",
                    "Content-Length": str(len(sub)),
                }
                read1 = io.BytesIO.read

            return FastResp(sub)

        with tempfile.TemporaryDirectory() as tmp:
            target2 = Path(tmp) / "stall_resume.zip"
            with patch("battdock.updater.build_candidate_urls", return_value=self.nodes), \
                 patch("battdock.updater.urllib.request.urlopen", side_effect=open_url_stall):
                updater.download_update_asset(
                    self.nodes[0][1],
                    target2,
                    len(payload),
                    probe_mirrors=False,
                    read_stall_timeout=0.25,
                )
            self.assertTrue(stall_closed.is_set())
            self.assertEqual(stall_resume_ranges, ["bytes=65536-"])
            self.assertEqual(target2.read_bytes(), payload)

    def test_progress_above_85_percent_never_triggers_low_speed_switch(self):
        payload = b"PK\x03\x04" + b"Q" * (640 * 1024 - 4)  # 10 chunks of 64KB
        sources = []
        clock_val = [0.0]

        def fake_monotonic():
            return clock_val[0]

        def open_url(req, timeout):
            chunks_read = [0]

            class SlowNearEndResp(io.BytesIO):
                status = 200
                headers = {"Content-Length": str(len(payload))}

                def read1(self_r, size=-1):
                    chunk = super().read(size)
                    if chunk:
                        chunks_read[0] += 1
                        # 前 9 块极快到达 90%（>=85%），最后一块即使耗时 20s 低速也不得触发切源
                        clock_val[0] += 0.01 if chunks_read[0] <= 8 else 10.0
                    return chunk

            return SlowNearEndResp(payload)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "near_end.zip"
            with patch("battdock.updater.build_candidate_urls", return_value=self.nodes), \
                 patch("battdock.updater.urllib.request.urlopen", side_effect=open_url), \
                 patch("battdock.updater.time.monotonic", side_effect=fake_monotonic):
                updater.download_update_asset(
                    self.nodes[0][1],
                    target,
                    len(payload),
                    on_source_change=sources.append,
                    probe_mirrors=False,
                    read_stall_timeout=60.0,
                )
            # 仅在首个节点完成，绝不因 >=85% 低速切源
            self.assertEqual(sources, [self.nodes[0][0]])
            self.assertEqual(target.read_bytes(), payload)

    def test_cancel_download_force_closes_active_socket_within_one_second(self):
        import time as real_time

        in_read = threading.Event()
        sock_closed = threading.Event()

        class FakeSock:
            def settimeout(self_s, _t):
                pass

            def shutdown(self_s, _how):
                sock_closed.set()

            def close(self_s):
                sock_closed.set()

        class BlockingResp:
            status = 200
            headers = {"Content-Length": str(len(self.package))}

            def __init__(self_r):
                self_r._sock = FakeSock()

            def read1(self_r, _n=-1):
                in_read.set()
                sock_closed.wait(5.0)
                raise OSError("aborted by cancel")

            def close(self_r):
                sock_closed.set()

        cancel_ev = threading.Event()
        abort_holder = [None]
        err_holder = []

        def worker():
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    target = Path(tmp) / "cancel.zip"
                    with patch("battdock.updater.build_candidate_urls", return_value=[self.nodes[0]]), \
                         patch("battdock.updater.urllib.request.urlopen", return_value=BlockingResp()):
                        updater.download_update_asset(
                            self.nodes[0][1],
                            target,
                            len(self.package),
                            cancel_event=cancel_ev,
                            probe_mirrors=False,
                            on_register_abort=lambda cb: abort_holder.__setitem__(0, cb),
                        )
            except Exception as exc:
                err_holder.append(exc)

        th = threading.Thread(target=worker, daemon=True)
        th.start()
        self.assertTrue(in_read.wait(timeout=2.0))
        t0 = real_time.monotonic()
        cancel_ev.set()
        if abort_holder[0] is not None:
            abort_holder[0]()
        th.join(timeout=1.0)
        elapsed = real_time.monotonic() - t0
        self.assertFalse(th.is_alive(), "取消下载必须在 1 秒内终止")
        self.assertLess(elapsed, 1.0)
        self.assertTrue(sock_closed.is_set())
        self.assertTrue(err_holder and "取消" in str(err_holder[0]))


class TestUpdateInstallationGate(unittest.TestCase):
    def setUp(self):
        from battdock import mouse_battery_app as mba
        from battdock.app_config import AppConfig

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
