"""BattDock 日常测试入口和受管理产物回收。"""

import argparse
from contextlib import contextmanager, redirect_stdout
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import zipfile


ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
PACKAGE = ROOT / "src" / "battdock"


def repository_storage():
    # 关联工作树共用主仓库的配额，测试产物不会成为卸载工作树的障碍。
    common = subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT,
    ).decode("utf-8").strip()
    git_dir = Path(common)
    if not git_dir.is_absolute() or git_dir.name != ".git":
        raise ValueError(f"无法确定 BattDock 主仓库目录：{common}")
    return git_dir.parent / "release" / "test_builds" / "managed"


MANAGED = repository_storage()
VERSION = r"v\d+\.\d+\.\d+-(?:test|layout)\.\d+"
RUN_ID = re.compile(VERSION + r"_\d{8}T\d{12}Z")
RECORDS = {"TEST_REPORT.md", "SHA256SUMS.txt"}
MARKER = "battdock-test-run.json"


def plain_path(path):
    """拒绝任何层级的重解析点，包括 Windows 目录联接。"""
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if part.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"重解析点：{part}")


def inside(path, boundary):
    plain_path(path)
    resolved = path.resolve()
    if resolved != path or path == boundary or not path.is_relative_to(boundary):
        raise ValueError(f"超出授权目录：{path}")


def tree_stats(path, protected=False):
    plain_path(path)
    if not path.exists():
        return 0, 0
    pending = [path]
    count = size = 0
    while pending:
        entry = pending.pop()
        info = entry.lstat()
        if entry.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"重解析点：{entry}")
        if entry.is_dir():
            pending.extend(entry.iterdir())
        elif entry.is_file():
            if protected and entry.name.casefold() in {name.casefold() for name in RECORDS}:
                raise ValueError(f"临时目录内发现受保护记录：{entry}")
            count += 1
            size += info.st_size
        else:
            raise ValueError(f"未知文件类型：{entry}")
    return count, size


@contextmanager
def lease(path, wait=False):
    """独占 Windows 文件句柄，可由运行中的子进程继承。"""
    plain_path(path)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    deadline = time.monotonic() + (10 if wait else 0)
    while True:
        handle = create(str(path), 0xC0000000, 0, None, 4, 0x80, None)
        if handle != ctypes.c_void_p(-1).value:
            break
        error = ctypes.get_last_error()
        if error not in (32, 33) or time.monotonic() >= deadline:
            if error in (32, 33):
                raise BlockingIOError(f"测试进程仍持有 {path.name}")
            raise ctypes.WinError(error)
        time.sleep(.1)
    try:
        yield handle
    finally:
        kernel.CloseHandle(handle)


def timestamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def write_state(run, state):
    target = run / MARKER
    temp = run / (MARKER + ".tmp")
    inside(target, run)
    inside(temp, run)
    temp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    temp.replace(target)


def finish(run, state, success, note):
    """先保存摘要和校验记录，再提交最终状态，供清理器读取。"""
    state = dict(state, status="success" if success else "failed", finished=timestamp())
    summary = run / "TEST_REPORT.md"
    checksums = run / "SHA256SUMS.txt"
    for path in (summary, checksums):
        inside(path, run)
    if not success:
        proof = run / "evidence"
        inside(proof, run)
        proof.mkdir(exist_ok=True)
        failure = proof / "failure-summary.txt"
        inside(failure, run)
        if not failure.exists():
            failure.write_text(note + "\n", encoding="utf-8")
    rows = []
    for path in packages(run, state):
        if path.is_file():
            with path.open("rb") as stream:
                rows.append(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  packages/{path.name}")
    if not checksums.exists():
        checksums.write_text("\n".join(rows or ["# 本次运行未生成测试包"]) + "\n", encoding="utf-8")
    if not summary.exists():
        summary.write_text(
            f"# {run.name} 测试报告\n\n"
            f"结果 {'通过' if success else '失败'}。{note}\n\n"
            "构建、单测和 QA 日志位于 [evidence](evidence/)。"
            "安装包记录见 [SHA256SUMS.txt](SHA256SUMS.txt)。\n",
            encoding="utf-8",
        )
    write_state(run, state)


def packages(run, state):
    version = state["version"]
    folder = run / "packages"
    candidates = [folder / f"BattDock-{version}-{kind}" for kind in ("Setup.exe", "Windows-x64-Portable.zip")]
    for path in candidates:
        inside(path, run)
    return candidates


def read_state(run):
    inside(run, MANAGED)
    marker = run / MARKER
    inside(marker, run)
    state = json.loads(marker.read_text(encoding="utf-8"))
    if (not isinstance(state, dict) or not RUN_ID.fullmatch(run.name)
            or state.get("schema") != 1 or state.get("id") != run.name
            or state.get("version") != run.name.split("_", 1)[0]
            or state.get("status") not in ("running", "success", "failed")):
        raise ValueError("产物登记不匹配")
    if state["status"] != "running":
        datetime.strptime(state["finished"], "%Y%m%dT%H%M%S%fZ")
    return state


def cleanup(execute=False, recover=False):
    """只遍历固定根目录下的已登记运行。默认预览。"""
    plain_path(MANAGED)
    if not MANAGED.exists():
        print("暂无受管理测试产物。")
        return
    successes, failures = [], []
    for run in sorted(MANAGED.iterdir()):
        if run.name == ".manager.lock":
            continue
        try:
            state = read_state(run)
            if state["status"] == "running":
                if not (execute and recover):
                    print(f"保留运行中或尚未恢复：{run.name}")
                    continue
                with lease(run / ".run.lock"):
                    finish(run, state, False, "运行进程中断。保留此前已写入的证据。")
                    state = read_state(run)
            (successes if state["status"] == "success" else failures).append((run, state))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"跳过 {run.name}：{exc}")
    successes.sort(key=lambda item: (item[1]["finished"], item[0].name), reverse=True)
    failures.sort(key=lambda item: (item[1]["finished"], item[0].name), reverse=True)
    kept_packages = []
    for run, state in successes:
        try:
            if len(kept_packages) < 2 and any(path.is_file() for path in packages(run, state)):
                kept_packages.append(run)
        except (OSError, ValueError) as exc:
            print(f"跳过套件检查 {run.name}：{exc}")
    count = size = 0
    for records, keep, success in ((successes, 2, True), (failures, 3, False)):
        for index, (run, state) in enumerate(records):
            try:
                owned = [run / "scratch"] if success or index >= keep else []
                if success and run not in kept_packages:
                    owned.extend(packages(run, state))
                for path in owned:
                    try:
                        inside(path, run)
                        if not path.exists():
                            continue
                        if (path.name == "scratch") != path.is_dir():
                            raise ValueError(f"产物类型不匹配：{path}")
                        files, bytes_used = tree_stats(path, protected=True)
                        if execute:
                            if path.is_dir():
                                shutil.rmtree(path)
                            else:
                                path.unlink()
                        print(f"{'已回收' if execute else '可回收'} {path}（{files} 文件，{bytes_used} 字节）")
                        count += files
                        size += bytes_used
                    except (OSError, ValueError) as exc:
                        print(f"跳过 {path}：{exc}")
            except (OSError, ValueError) as exc:
                print(f"跳过 {run.name}：{exc}")
    print(f"{'已回收' if execute else '预计可回收'} {count} 文件，逻辑大小 {size / 2**20:.2f} MiB。")


def launch(args, run, handle, env, log):
    # 子进程继承独占句柄。包装进程意外退出后，回收器仍会等待子进程结束。
    info = subprocess.STARTUPINFO(lpAttributeList={"handle_list": [handle]})
    with (run / "evidence" / log).open("wb") as output:
        os.set_handle_inheritable(handle, True)
        try:
            proc = subprocess.Popen(args, cwd=ROOT, env=env, stdout=output, stderr=subprocess.STDOUT,
                                    close_fds=True, startupinfo=info)
        finally:
            os.set_handle_inheritable(handle, False)
        try:
            code = proc.wait()
        except KeyboardInterrupt:
            proc.wait()
            raise
    if code:
        raise RuntimeError(f"{log} 退出码 {code}")


def build_packages(args, run, handle, env):
    scratch = run / "scratch"
    version = args.version
    numeric = tuple(map(int, re.findall(r"\d+", version)))
    version_file = scratch / "version.txt"
    version_text = (TOOLS / "version_info.txt").read_text(encoding="utf-8-sig")
    version_text = re.sub(r"(?<=vers=)\([^)]*\)", str(numeric), version_text)
    version_text = re.sub(r"(StringStruct\('(?:FileVersion|ProductVersion)', ')[^']+",
                          lambda m: m[1] + (version[1:] if "ProductVersion" in m[1] else ".".join(map(str, numeric))),
                          version_text)
    version_file.write_text(version_text, encoding="utf-8")
    hook = scratch / "test_version.py"
    identity = "BattDock-" + version
    # 仅覆盖版本号与独立自启键名（测试版已禁止写自启注册表）；保留默认 CONFIG_DIR_NAME="BattDock"，
    # 使测试版默认共享正式版 config.json 与 battery_history.json（仍可通过 --data-dir / BATTDOCK_DATA_DIR 隔离）。
    hook.write_text(
        f"import battdock.brand as brand\nbrand.APP_VERSION={version[1:]!r}\nbrand.APP_VERSION_TUPLE={numeric!r}\n"
        f"brand.RUN_VALUE_NAME={identity!r}\nbrand.LEGACY_RUN_VALUE_NAME={identity+'-legacy'!r}\n",
        encoding="utf-8",
    )
    pack = [sys.executable, "-m", "PyInstaller", "--onedir", "--windowed", "--name", "BattDock",
            "--icon", str(PACKAGE / "assets" / "app_icon.ico"), "--version-file", str(version_file),
            "--paths", str(ROOT / "src"),
            "--runtime-hook", str(hook), "--workpath", str(scratch / "work"),
            "--distpath", str(scratch / "dist"), "--specpath", str(scratch),
            "--collect-submodules", "battdock", "--collect-submodules", "battdock.providers"]
    for module in ("webview", "clr_loader", "pythonnet"):
        pack += ["--collect-all", module]
    for source, dest in ((PACKAGE / "ui", "ui"), (PACKAGE / "assets", "assets"),
                         (ROOT / "SUPPORTED_DEVICES.md", "."),
                         (ROOT / "THIRD_PARTY_LICENSES.md", "."), (ROOT / "CHANGELOG.md", ".")):
        pack += ["--add-data", f"{source};{dest}"]
    launch([*pack, str(PACKAGE / "__main__.py")], run, handle, env, "pyinstaller.log")
    bundle = scratch / "dist" / "BattDock"
    if not (bundle / "BattDock.exe").is_file():
        raise RuntimeError("构建目录缺少 BattDock.exe")
    folder = run / "packages"
    if args.package in ("Both", "Portable"):
        archive = folder / f"BattDock-{version}-Windows-x64-Portable.zip"
        with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as output:
            for path in sorted(bundle.rglob("*")):
                if path.is_file():
                    output.write(path, Path("BattDock") / path.relative_to(bundle))
        with zipfile.ZipFile(archive) as output:
            if output.testzip() or "BattDock/BattDock.exe" not in output.namelist():
                raise RuntimeError("便携包校验失败")
    if args.package in ("Both", "Setup"):
        if not args.iscc:
            raise RuntimeError("未找到 Inno Setup 编译器，可用 -IsccExe 指定")
        ver = ".".join(map(str, numeric))
        iss = scratch / "test_setup.iss"
        iss.write_text(rf"""[Setup]
AppId={identity}
AppName={identity} 测试版
AppVerName={identity} 测试版
AppVersion={version[1:]}
DefaultDirName={{localappdata}}\Programs\{identity}
DefaultGroupName={identity}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no
OutputDir={folder}
OutputBaseFilename=BattDock-{version}-Setup
SetupIconFile={PACKAGE / 'assets' / 'app_icon.ico'}
VersionInfoVersion={ver}
[Languages]
Name: "chinesesimplified"; MessagesFile: "{TOOLS / 'installer' / 'ChineseSimplified.isl'}"
[Files]
Source: "{bundle}\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs
""", encoding="utf-8-sig")
        launch([args.iscc, str(iss)], run, handle, env, "inno-setup.log")
        if not (folder / f"BattDock-{version}-Setup.exe").is_file():
            raise RuntimeError("未生成测试安装包")


def run_test(args):
    plain_path(MANAGED)
    MANAGED.mkdir(parents=True, exist_ok=True)
    with lease(MANAGED / ".manager.lock", wait=True):
        cleanup(execute=True, recover=True)
        run = MANAGED / f"{args.version}_{timestamp()}"
        run.mkdir()
        lock = lease(run / ".run.lock")
        handle = lock.__enter__()
        state = {"schema": 1, "id": run.name, "version": args.version, "status": "running"}
        try:
            write_state(run, state)
        except BaseException:
            lock.__exit__(None, None, None)
            raise
    print(f"测试目录 {run}", flush=True)
    scratch = run / "scratch"
    error = None
    try:
        for child in (scratch / "temp", scratch / "profile", run / "packages", run / "evidence"):
            child.mkdir(parents=True)
        env = dict(os.environ, PYTHONUTF8="1", TEMP=str(scratch / "temp"), TMP=str(scratch / "temp"),
                   TMPDIR=str(scratch / "temp"), PYTHONPYCACHEPREFIX=str(scratch / "pycache"),
                   PYINSTALLER_CONFIG_DIR=str(scratch / "pyinstaller-cache"),
                   LOCALAPPDATA=str(scratch / "profile"),
                   BATTDOCK_DATA_DIR=str(scratch / "profile" / "BattDock"),
                   WEBVIEW2_USER_DATA_FOLDER=str(scratch / "webview"),
                   BATTDOCK_TEST_RUN=str(run), BATTDOCK_TEST_SCRATCH=str(scratch),
                   BATTDOCK_TEST_EVIDENCE=str(run / "evidence"), BATTDOCK_TEST_PACKAGES=str(run / "packages"))
        launch([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
               run, handle, env, "unittest.log")
        if args.package != "None":
            build_packages(args, run, handle, env)
        if args.qa:
            qa = Path(args.qa).absolute()
            if not qa.is_file():
                raise FileNotFoundError(qa)
            launch([args.shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(qa)],
                   run, handle, env, "qa.log")
    except (Exception, KeyboardInterrupt) as exc:
        error = str(exc) or type(exc).__name__
        print(f"测试失败：{error}", file=sys.stderr)
    try:
        finish(run, state, error is None, error or "单测和所选构建、QA 阶段通过。")
    finally:
        lock.__exit__(None, None, None)
    report = io.StringIO()
    with lease(MANAGED / ".manager.lock", wait=True), redirect_stdout(report):
        cleanup(execute=True)
    cleanup_log = run / "evidence" / "cleanup.log"
    inside(cleanup_log, run)
    cleanup_log.write_text(report.getvalue(), encoding="utf-8")
    print(report.getvalue(), end="")
    return int(error is not None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    build = sub.add_parser("run")
    build.add_argument("version")
    build.add_argument("--package", choices=("None", "Both", "Portable", "Setup"), default="Both")
    build.add_argument("--qa")
    build.add_argument("--iscc")
    build.add_argument("--shell", default="powershell.exe")
    clean = sub.add_parser("cleanup")
    clean.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if args.action == "run":
        if not re.fullmatch(VERSION, args.version):
            parser.error("版本必须为 vX.Y.Z-test.N")
        return run_test(args)
    if args.execute and MANAGED.is_dir():
        with lease(MANAGED / ".manager.lock", wait=True):
            cleanup(execute=True, recover=True)
    else:
        cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
