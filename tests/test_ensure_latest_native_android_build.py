import json
import os
import subprocess
from pathlib import Path


SCRIPT_PATH = Path("/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/ensure_latest_native_android_build.sh")


def _init_git_repo(repo_root: Path) -> None:
    subprocess.run(["git", "init", "-b", "master"], cwd=repo_root, check=True, capture_output=True, text=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo_root, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_root, check=True)
    (repo_root / "README.md").write_text("test\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo_root, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo_root, check=True, capture_output=True, text=True)


def _write_fake_adb(
    adb_path: Path,
    *,
    shell_hangs: bool,
    package_installed: bool = True,
    recovery_marker: Path | None = None,
) -> None:
    adb_path.parent.mkdir(parents=True, exist_ok=True)
    if recovery_marker is not None:
        recovery_logic = f"[[ -f {str(recovery_marker)!r} ]] && shell_hangs=0 || shell_hangs=1\n"
        emu_kill_logic = f"  rm -f {str(recovery_marker)!r}\n"
    else:
        recovery_logic = f"shell_hangs={1 if shell_hangs else 0}\n"
        emu_kill_logic = ""

    package_response = "  echo package:/data/app/com.spike.beachvolleyball/base.apk\n  exit 0\n" if package_installed else "  exit 0\n"

    adb_path.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        + recovery_logic
        + "args=(\"$@\")\n"
        + "if [[ ${#args[@]} -ge 4 && \"${args[0]}\" == \"-s\" && \"${args[2]}\" == \"emu\" && \"${args[3]}\" == \"kill\" ]]; then\n"
        + emu_kill_logic
        + "  exit 0\n"
        + "fi\n"
        + "if [[ ${#args[@]} -ge 3 && \"${args[0]}\" == \"-s\" && \"${args[2]}\" == \"get-state\" ]]; then\n"
        + "  echo device\n"
        + "  exit 0\n"
        + "fi\n"
        + "if [[ ${#args[@]} -ge 5 && \"${args[0]}\" == \"-s\" && \"${args[2]}\" == \"shell\" && \"${args[3]}\" == \"getprop\" && \"${args[4]}\" == \"sys.boot_completed\" ]]; then\n"
        + "  if [[ \"$shell_hangs\" == \"1\" ]]; then python3 -c 'import time; time.sleep(2)'; exit 0; fi\n"
        + "  echo 1\n"
        + "  exit 0\n"
        + "fi\n"
        + "if [[ ${#args[@]} -ge 5 && \"${args[0]}\" == \"-s\" && \"${args[2]}\" == \"shell\" && \"${args[3]}\" == \"getprop\" ]]; then\n"
        + "  if [[ \"$shell_hangs\" == \"1\" ]]; then python3 -c 'import time; time.sleep(2)'; exit 0; fi\n"
        + "  echo 35\n"
        + "  exit 0\n"
        + "fi\n"
        + "if [[ ${#args[@]} -ge 6 && \"${args[0]}\" == \"-s\" && \"${args[2]}\" == \"shell\" && \"${args[3]}\" == \"pm\" && \"${args[4]}\" == \"path\" ]]; then\n"
        + "  if [[ \"$shell_hangs\" == \"1\" ]]; then python3 -c 'import time; time.sleep(2)'; exit 0; fi\n"
        + package_response
        + "fi\n"
        + "if [[ ${#args[@]} -ge 1 && \"${args[0]}\" == \"wait-for-device\" ]]; then\n"
        + "  exit 0\n"
        + "fi\n"
        + "exit 0\n",
        encoding="utf-8",
    )
    adb_path.chmod(0o755)


def _write_fake_emulator(path: Path, *, recovery_marker: Path, list_avd_name: str = "spike-android-35") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    list_avds = "" if list_avd_name == "" else f"  echo {list_avd_name}\n"
    path.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "if [[ ${1:-} == '-list-avds' ]]; then\n"
        + list_avds
        + "  exit 0\n"
        + "fi\n"
        + f"touch {str(recovery_marker)!r}\n"
        + "exit 0\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def _write_fake_gradlew(path: Path, *, hangs: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        + ("python3 -c 'import time; time.sleep(2)'\n" if hangs else "echo 'gradle ok'\n")
        + "exit 0\n",
        encoding="utf-8",
    )
    path.chmod(0o755)


def _write_fake_smoke_runner(path: Path) -> None:
    path.write_text("#!/usr/bin/env bash\nset -euo pipefail\necho 'smoke ok'\n", encoding="utf-8")
    path.chmod(0o755)


def _base_env(tmp_path: Path, repo_root: Path, android_root: Path, state_root: Path, smoke_runner: Path) -> dict[str, str]:
    return {
        **os.environ,
        "SPIKE_REPO_ROOT": str(repo_root),
        "SPIKE_ANDROID_ROOT": str(android_root),
        "SPIKE_NATIVE_BUILD_WORKDIR": str(android_root),
        "SPIKE_NATIVE_SMOKE_RUNNER": str(smoke_runner),
        "SPIKE_NATIVE_SMOKE_COMMAND": str(smoke_runner),
        "SPIKE_NATIVE_BUILD_STATE_DIR": str(state_root),
        "SPIKE_NATIVE_BUILD_STATE_FILE": str(state_root / "state.json"),
        "SPIKE_NATIVE_BUILD_REPORT_DIR": str(state_root / "reports"),
        "SPIKE_NATIVE_BUILD_LATEST_REPORT_FILE": str(state_root / "latest-report.json"),
        "SPIKE_NATIVE_BUILD_FETCH_REMOTE": "0",
        "SPIKE_NATIVE_BUILD_TARGET_REF": "master",
        "SPIKE_NATIVE_BUILD_DEVICE_SHELL_TIMEOUT_SECONDS": "1",
        "SPIKE_NATIVE_BUILD_TIMEOUT_SECONDS": "1",
        "SPIKE_SMOKE_REPORT_DIR": str(tmp_path / "smoke-reports"),
        "LC_ALL": "C.UTF-8",
    }


def test_gate_fails_fast_when_adb_shell_is_unresponsive(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    android_root = repo_root / "frontend" / "android"
    state_root = tmp_path / "state"
    sdk_root = tmp_path / "android-sdk"
    smoke_runner = tmp_path / "fake-smoke.sh"

    repo_root.mkdir(parents=True)
    _init_git_repo(repo_root)
    _write_fake_gradlew(android_root / "gradlew", hangs=False)
    _write_fake_smoke_runner(smoke_runner)
    _write_fake_adb(sdk_root / "platform-tools" / "adb", shell_hangs=True)

    env = _base_env(tmp_path, repo_root, android_root, state_root, smoke_runner)
    env["SPIKE_NATIVE_BUILD_ANDROID_SDK_ROOT"] = str(sdk_root)
    env["SPIKE_NATIVE_BUILD_RECOVERY_MAX_ATTEMPTS"] = "0"

    completed = subprocess.run([str(SCRIPT_PATH)], env=env, capture_output=True, text=True)

    assert completed.returncode == 2
    latest_report = json.loads((state_root / "latest-report.json").read_text(encoding="utf-8"))
    assert latest_report["status"] == "build_preflight_failed"
    assert "adb shell became unresponsive" in latest_report["error"]
    build_log = Path(latest_report["artifacts"]["build_log"])
    assert "adb shell preflight failed" in build_log.read_text(encoding="utf-8")


def test_gate_recovers_by_restarting_emulator_before_install(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    android_root = repo_root / "frontend" / "android"
    state_root = tmp_path / "state"
    sdk_root = tmp_path / "android-sdk"
    smoke_runner = tmp_path / "fake-smoke.sh"
    recovery_marker = tmp_path / "emulator-recovered"

    repo_root.mkdir(parents=True)
    _init_git_repo(repo_root)
    _write_fake_gradlew(android_root / "gradlew", hangs=False)
    _write_fake_smoke_runner(smoke_runner)
    _write_fake_adb(
        sdk_root / "platform-tools" / "adb",
        shell_hangs=True,
        recovery_marker=recovery_marker,
    )
    _write_fake_emulator(sdk_root / "emulator" / "emulator", recovery_marker=recovery_marker)

    env = _base_env(tmp_path, repo_root, android_root, state_root, smoke_runner)
    env["SPIKE_NATIVE_BUILD_ANDROID_SDK_ROOT"] = str(sdk_root)
    env["SPIKE_NATIVE_BUILD_COMMAND"] = "./gradlew"
    env["SPIKE_NATIVE_BUILD_RECOVERY_MAX_ATTEMPTS"] = "1"

    completed = subprocess.run([str(SCRIPT_PATH)], env=env, capture_output=True, text=True)

    assert completed.returncode == 0
    latest_report = json.loads((state_root / "latest-report.json").read_text(encoding="utf-8"))
    assert latest_report["status"] == "validated"
    recovery_log = state_root / "reports" / latest_report["run_id"] / "emulator-recovery.log"
    assert "Emulator recovery succeeded" in recovery_log.read_text(encoding="utf-8")


def test_gate_recovers_with_avd_directory_fallback_when_emulator_list_is_empty(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    android_root = repo_root / "frontend" / "android"
    state_root = tmp_path / "state"
    sdk_root = tmp_path / "android-sdk"
    smoke_runner = tmp_path / "fake-smoke.sh"
    recovery_marker = tmp_path / "emulator-recovered"
    avd_home = tmp_path / ".android" / "avd"
    avd_dir = avd_home / "spike-android-35.avd"
    avd_ini = avd_home / "spike-android-35.ini"

    repo_root.mkdir(parents=True)
    _init_git_repo(repo_root)
    _write_fake_gradlew(android_root / "gradlew", hangs=False)
    _write_fake_smoke_runner(smoke_runner)
    _write_fake_adb(
        sdk_root / "platform-tools" / "adb",
        shell_hangs=True,
        recovery_marker=recovery_marker,
    )
    _write_fake_emulator(sdk_root / "emulator" / "emulator", recovery_marker=recovery_marker, list_avd_name="")
    avd_dir.mkdir(parents=True, exist_ok=True)
    (avd_dir / "hardware-qemu.ini.lock").write_text("stale", encoding="utf-8")

    env = _base_env(tmp_path, repo_root, android_root, state_root, smoke_runner)
    env["SPIKE_NATIVE_BUILD_ANDROID_SDK_ROOT"] = str(sdk_root)
    env["SPIKE_NATIVE_BUILD_COMMAND"] = "./gradlew"
    env["SPIKE_NATIVE_BUILD_RECOVERY_MAX_ATTEMPTS"] = "1"
    env["HOME"] = str(tmp_path)

    completed = subprocess.run([str(SCRIPT_PATH)], env=env, capture_output=True, text=True)

    assert completed.returncode == 0
    latest_report = json.loads((state_root / "latest-report.json").read_text(encoding="utf-8"))
    assert latest_report["status"] == "validated"
    assert avd_ini.exists()
    assert "path=" in avd_ini.read_text(encoding="utf-8")
    assert not (avd_dir / "hardware-qemu.ini.lock").exists()
    recovery_log = state_root / "reports" / latest_report["run_id"] / "emulator-recovery.log"
    assert "Emulator recovery succeeded" in recovery_log.read_text(encoding="utf-8")


def test_gate_reports_build_timeout_instead_of_hanging(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    android_root = repo_root / "frontend" / "android"
    state_root = tmp_path / "state"
    sdk_root = tmp_path / "android-sdk"
    smoke_runner = tmp_path / "fake-smoke.sh"

    repo_root.mkdir(parents=True)
    _init_git_repo(repo_root)
    _write_fake_gradlew(android_root / "gradlew", hangs=True)
    _write_fake_smoke_runner(smoke_runner)
    _write_fake_adb(sdk_root / "platform-tools" / "adb", shell_hangs=False)

    env = _base_env(tmp_path, repo_root, android_root, state_root, smoke_runner)
    env["SPIKE_NATIVE_BUILD_ANDROID_SDK_ROOT"] = str(sdk_root)
    env["SPIKE_NATIVE_BUILD_COMMAND"] = "./gradlew"

    completed = subprocess.run([str(SCRIPT_PATH)], env=env, capture_output=True, text=True)

    assert completed.returncode == 1
    latest_report = json.loads((state_root / "latest-report.json").read_text(encoding="utf-8"))
    assert latest_report["status"] == "build_failed"
    assert "timed out" in latest_report["error"]


def test_gate_allows_fresh_install_when_app_is_not_installed_yet(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    android_root = repo_root / "frontend" / "android"
    state_root = tmp_path / "state"
    sdk_root = tmp_path / "android-sdk"
    smoke_runner = tmp_path / "fake-smoke.sh"

    repo_root.mkdir(parents=True)
    _init_git_repo(repo_root)
    _write_fake_gradlew(android_root / "gradlew", hangs=False)
    _write_fake_smoke_runner(smoke_runner)
    _write_fake_adb(sdk_root / "platform-tools" / "adb", shell_hangs=False, package_installed=False)

    env = _base_env(tmp_path, repo_root, android_root, state_root, smoke_runner)
    env["SPIKE_NATIVE_BUILD_ANDROID_SDK_ROOT"] = str(sdk_root)
    env["SPIKE_NATIVE_BUILD_COMMAND"] = "./gradlew"

    completed = subprocess.run([str(SCRIPT_PATH)], env=env, capture_output=True, text=True)

    assert completed.returncode == 2
    latest_report = json.loads((state_root / "latest-report.json").read_text(encoding="utf-8"))
    assert latest_report["status"] == "build_preflight_failed"
    assert "after install and before smoke" in latest_report["error"]
    build_log = Path(latest_report["artifacts"]["build_log"])
    build_log_text = build_log.read_text(encoding="utf-8")
    assert "gradle ok" in build_log_text
    assert "adb shell preflight failed" not in build_log_text
