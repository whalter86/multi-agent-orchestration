#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
SPIKE_REPO_ROOT="${SPIKE_REPO_ROOT:-$WORKSPACE_ROOT/projects/spike}"
SPIKE_FRONTEND_ROOT="${SPIKE_FRONTEND_ROOT:-$SPIKE_REPO_ROOT/frontend}"
SPIKE_ANDROID_ROOT="${SPIKE_ANDROID_ROOT:-$SPIKE_FRONTEND_ROOT/android}"
SMOKE_RUNNER="${SPIKE_NATIVE_SMOKE_RUNNER:-$SCRIPT_DIR/run_android_login_smoke.sh}"
STATE_DIR="${SPIKE_NATIVE_BUILD_STATE_DIR:-$SCRIPT_DIR/state}"
STATE_FILE="${SPIKE_NATIVE_BUILD_STATE_FILE:-$STATE_DIR/android_native_build_state.json}"
REPORT_DIR="${SPIKE_NATIVE_BUILD_REPORT_DIR:-$STATE_DIR/android-native-build-gate-runs}"
LATEST_REPORT_FILE="${SPIKE_NATIVE_BUILD_LATEST_REPORT_FILE:-$STATE_DIR/android_native_build_gate_latest.json}"
TARGET_FLOW="${SPIKE_NATIVE_BUILD_TARGET_FLOW:-${SPIKE_SMOKE_TARGET:-login}}"
BUILD_WORKDIR="${SPIKE_NATIVE_BUILD_WORKDIR:-$SPIKE_ANDROID_ROOT}"
BUILD_COMMAND="${SPIKE_NATIVE_BUILD_COMMAND:-./gradlew app:assembleDebug app:installDebug}"
SMOKE_COMMAND="${SPIKE_NATIVE_SMOKE_COMMAND:-$SMOKE_RUNNER}"
FETCH_REMOTE="${SPIKE_NATIVE_BUILD_FETCH_REMOTE:-1}"
DEFAULT_ANDROID_SDK_ROOT="${SPIKE_NATIVE_BUILD_ANDROID_SDK_ROOT:-${ANDROID_SDK_ROOT:-${ANDROID_HOME:-/home/whalter86/Android}}}"
ANDROID_LOCAL_PROPERTIES_PATH="${SPIKE_NATIVE_BUILD_LOCAL_PROPERTIES_PATH:-$SPIKE_ANDROID_ROOT/local.properties}"
SPIKE_ANDROID_DEVICE="${SPIKE_ANDROID_DEVICE:-emulator-5554}"
SPIKE_NATIVE_BUILD_APP_ID="${SPIKE_NATIVE_BUILD_APP_ID:-com.spike.beachvolleyball}"
SPIKE_NATIVE_BUILD_TIMEOUT_SECONDS="${SPIKE_NATIVE_BUILD_TIMEOUT_SECONDS:-240}"
SPIKE_NATIVE_BUILD_DEVICE_SHELL_TIMEOUT_SECONDS="${SPIKE_NATIVE_BUILD_DEVICE_SHELL_TIMEOUT_SECONDS:-15}"
SPIKE_NATIVE_BUILD_RECOVERY_MAX_ATTEMPTS="${SPIKE_NATIVE_BUILD_RECOVERY_MAX_ATTEMPTS:-1}"
SPIKE_ANDROID_AVD_NAME="${SPIKE_ANDROID_AVD_NAME:-}"
DRY_RUN=0

usage() {
  cat <<'EOF'
Usage: ensure_latest_native_android_build.sh [--dry-run]

Behavior:
- Resolve the current default mainline ref (origin/HEAD when available; falls back to origin/main, origin/master, main, master)
- Compare current mainline SHA with persisted last_validated_main_sha
- If unchanged: reuse existing validated native build
- If changed: rebuild/install Android app, run native smoke, then persist state
- If build/install/smoke fails for current SHA: mark current_main_validated=false and exit non-zero

Options:
  --dry-run   Decide and write a report without running build/install/smoke
  -h, --help  Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 64
      ;;
  esac
done

mkdir -p "$STATE_DIR" "$REPORT_DIR"

json_quote() {
  python3 - <<'PY' "$1"
import json, sys
print(json.dumps(sys.argv[1]))
PY
}

iso_now() {
  date -u +"%Y-%m-%dT%H:%M:%SZ"
}

epoch_now() {
  date -u +"%s"
}

state_get() {
  local key="$1"
  python3 - <<'PY' "$STATE_FILE" "$key"
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
key = sys.argv[2]
if not path.exists():
    print("")
    raise SystemExit(0)
try:
    data = json.loads(path.read_text(encoding="utf-8"))
except Exception:
    print("")
    raise SystemExit(0)
value = data.get(key)
if value is None:
    print("")
elif isinstance(value, bool):
    print("true" if value else "false")
else:
    print(value)
PY
}

write_json_atomically() {
  local destination="$1"
  local payload_file="$2"
  python3 - <<'PY' "$destination" "$payload_file"
import pathlib, sys

destination = pathlib.Path(sys.argv[1])
payload = pathlib.Path(sys.argv[2]).read_text(encoding='utf-8')
tmp = destination.with_name('.' + destination.name + '.tmp')
tmp.write_text(payload, encoding='utf-8')
tmp.replace(destination)
PY
}

resolve_target_ref() {
  if [[ -n "${SPIKE_NATIVE_BUILD_TARGET_REF:-}" ]]; then
    echo "$SPIKE_NATIVE_BUILD_TARGET_REF"
    return 0
  fi

  local head_ref
  head_ref="$(git -C "$SPIKE_REPO_ROOT" symbolic-ref refs/remotes/origin/HEAD 2>/dev/null || true)"
  if [[ -n "$head_ref" ]]; then
    echo "${head_ref#refs/remotes/}"
    return 0
  fi

  for candidate in origin/main origin/master main master; do
    if git -C "$SPIKE_REPO_ROOT" rev-parse --verify "$candidate" >/dev/null 2>&1; then
      echo "$candidate"
      return 0
    fi
  done

  return 1
}

sanitize_message() {
  python3 - <<'PY' "$1"
import sys
print(sys.argv[1].replace('\n', ' ').replace('\r', ' ').strip())
PY
}

resolve_adb_bin() {
  local sdk_root="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$DEFAULT_ANDROID_SDK_ROOT}}"
  if [[ -n "$sdk_root" && -x "$sdk_root/platform-tools/adb" ]]; then
    echo "$sdk_root/platform-tools/adb"
  else
    command -v adb
  fi
}

resolve_emulator_bin() {
  local sdk_root="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$DEFAULT_ANDROID_SDK_ROOT}}"
  if [[ -n "$sdk_root" && -x "$sdk_root/emulator/emulator" ]]; then
    echo "$sdk_root/emulator/emulator"
  else
    command -v emulator
  fi
}

resolve_android_avd_name() {
  if [[ -n "$SPIKE_ANDROID_AVD_NAME" ]]; then
    echo "$SPIKE_ANDROID_AVD_NAME"
    return 0
  fi

  if [[ "$SPIKE_ANDROID_DEVICE" != emulator-* ]]; then
    return 1
  fi

  local emulator_bin
  emulator_bin="$(resolve_emulator_bin 2>/dev/null || true)"
  if [[ -n "$emulator_bin" ]]; then
    mapfile -t avds < <("$emulator_bin" -list-avds 2>/dev/null)
    if [[ ${#avds[@]} -eq 1 && -n "${avds[0]}" ]]; then
      echo "${avds[0]}"
      return 0
    fi
  fi

  local avd_home="${ANDROID_AVD_HOME:-$HOME/.android/avd}"
  if [[ -d "$avd_home" ]]; then
    mapfile -t avds < <(find "$avd_home" -maxdepth 1 -mindepth 1 -type d -name '*.avd' -printf '%f\n' 2>/dev/null | sed 's/\.avd$//' | sort -u)
    if [[ ${#avds[@]} -eq 1 && -n "${avds[0]}" ]]; then
      echo "${avds[0]}"
      return 0
    fi
  fi

  return 1
}

run_with_timeout() {
  local seconds="$1"
  shift
  timeout --signal=TERM --kill-after=5s "${seconds}s" "$@"
}

android_device_shell_is_responsive() {
  local adb_bin="$1"
  local require_app_package="${2:-0}"
  local output=""

  output="$(run_with_timeout "$SPIKE_NATIVE_BUILD_DEVICE_SHELL_TIMEOUT_SECONDS" "$adb_bin" -s "$SPIKE_ANDROID_DEVICE" get-state 2>/dev/null || true)"
  if [[ "$output" != "device" ]]; then
    return 1
  fi

  output="$(run_with_timeout "$SPIKE_NATIVE_BUILD_DEVICE_SHELL_TIMEOUT_SECONDS" "$adb_bin" -s "$SPIKE_ANDROID_DEVICE" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)"
  if [[ "$output" != "1" ]]; then
    return 1
  fi

  output="$(run_with_timeout "$SPIKE_NATIVE_BUILD_DEVICE_SHELL_TIMEOUT_SECONDS" "$adb_bin" -s "$SPIKE_ANDROID_DEVICE" shell getprop ro.build.version.sdk 2>/dev/null | tr -d '\r' || true)"
  if [[ -z "${output// }" ]]; then
    return 1
  fi

  if [[ "$require_app_package" == "1" ]]; then
    output="$(run_with_timeout "$SPIKE_NATIVE_BUILD_DEVICE_SHELL_TIMEOUT_SECONDS" "$adb_bin" -s "$SPIKE_ANDROID_DEVICE" shell pm path "$SPIKE_NATIVE_BUILD_APP_ID" 2>/dev/null | tr -d '\r' || true)"
    if [[ "$output" != package:* ]]; then
      return 1
    fi
  fi

  return 0
}

ensure_android_install_target_ready() {
  local adb_bin="$1"
  local log_path="$2"
  local require_app_package="${3:-0}"
  local attempt=0
  local recovery_log="${RUN_DIR:-$STATE_DIR}/emulator-recovery.log"

  while true; do
    if android_device_shell_is_responsive "$adb_bin" "$require_app_package"; then
      return 0
    fi

    if (( attempt >= SPIKE_NATIVE_BUILD_RECOVERY_MAX_ATTEMPTS )); then
      break
    fi

    if ! recover_android_emulator "$adb_bin" "$require_app_package" "$recovery_log"; then
      break
    fi

    attempt=$((attempt + 1))
  done

  {
    echo "[android-native-build-gate] adb shell preflight failed for $SPIKE_ANDROID_DEVICE"
    if [[ "$require_app_package" == "1" ]]; then
      echo "[android-native-build-gate] Expected responsive shell + installed package lookup before smoke"
    else
      echo "[android-native-build-gate] Expected responsive shell before install/build"
    fi
    echo "[android-native-build-gate] This is classified as infra/appium-emulator-env"
  } >> "$log_path"

  return 1
}

ensure_android_avd_registration() {
  local avd_name="$1"
  local avd_home="${ANDROID_AVD_HOME:-$HOME/.android/avd}"
  local avd_dir="$avd_home/${avd_name}.avd"
  local avd_ini="$avd_home/${avd_name}.ini"

  [[ -d "$avd_dir" ]] || return 1
  [[ -f "$avd_ini" ]] && return 0

  mkdir -p "$avd_home"
  {
    echo "avd.ini.encoding=UTF-8"
    echo "path=$avd_dir"
    echo "path.rel=avd/${avd_name}.avd"
  } > "$avd_ini"

  return 0
}

recover_android_emulator() {
  local adb_bin="$1"
  local require_app_package="${2:-0}"
  local log_path="$3"
  local avd_name=""
  local emulator_bin=""
  local waited=0

  avd_name="$(resolve_android_avd_name 2>/dev/null || true)"
  emulator_bin="$(resolve_emulator_bin 2>/dev/null || true)"
  if [[ -z "$avd_name" || -z "$emulator_bin" ]]; then
    {
      echo "[android-native-build-gate] adb shell recovery unavailable for $SPIKE_ANDROID_DEVICE"
      echo "[android-native-build-gate] Missing emulator binary or unique AVD mapping"
    } >> "$log_path"
    return 1
  fi

  if ! ensure_android_avd_registration "$avd_name"; then
    {
      echo "[android-native-build-gate] adb shell recovery unavailable for $SPIKE_ANDROID_DEVICE"
      echo "[android-native-build-gate] Missing registered AVD metadata for $avd_name"
    } >> "$log_path"
    return 1
  fi

  {
    echo "[android-native-build-gate] Attempting emulator recovery for $SPIKE_ANDROID_DEVICE via AVD $avd_name"
    echo "[android-native-build-gate] Killing stale emulator session"
  } >> "$log_path"

  mapfile -t emulator_serials < <("$adb_bin" devices 2>/dev/null | awk '/^emulator-[0-9]+[[:space:]]/ {print $1}')
  for serial in "${emulator_serials[@]:-}"; do
    [[ -n "$serial" ]] || continue
    echo "[android-native-build-gate] Requesting adb emu kill for $serial" >> "$log_path"
    run_with_timeout 10 "$adb_bin" -s "$serial" emu kill >> "$log_path" 2>&1 || true
  done

  run_with_timeout 10 "$adb_bin" -s "$SPIKE_ANDROID_DEVICE" emu kill >> "$log_path" 2>&1 || true
  pkill -TERM -f "qemu-system.*-avd $avd_name" >/dev/null 2>&1 || true
  pkill -TERM -f "emulator.*(@$avd_name|-avd $avd_name)" >/dev/null 2>&1 || true

  local avd_dir="${ANDROID_AVD_HOME:-$HOME/.android/avd}/${avd_name}.avd"
  if [[ -d "$avd_dir" ]]; then
    find "$avd_dir" -maxdepth 2 \( -name '*.lock' -o -name 'multiinstance.lock' -o -name 'hardware-qemu.ini.lock' \) -print -delete >> "$log_path" 2>&1 || true
  fi

  local shutdown_waited=0
  while pgrep -f "qemu-system.*-avd $avd_name|emulator.*(@$avd_name|-avd $avd_name)" >/dev/null 2>&1; do
    if (( shutdown_waited >= 30 )); then
      echo "[android-native-build-gate] Emulator process did not exit cleanly for $avd_name, forcing kill" >> "$log_path"
      pkill -KILL -f "qemu-system.*-avd $avd_name" >/dev/null 2>&1 || true
      pkill -KILL -f "emulator.*(@$avd_name|-avd $avd_name)" >/dev/null 2>&1 || true
      sleep 2
      break
    fi
    sleep 2
    shutdown_waited=$((shutdown_waited + 2))
  done

  echo "[android-native-build-gate] Restarting adb server to clear stale emulator transports" >> "$log_path"
  "$adb_bin" kill-server >> "$log_path" 2>&1 || true
  "$adb_bin" start-server >> "$log_path" 2>&1 || true

  {
    echo "[android-native-build-gate] Restarting emulator $avd_name"
    nohup "$emulator_bin" -avd "$avd_name" -port 5554 -no-window -no-audio -gpu swiftshader_indirect -no-boot-anim -no-snapshot-load -no-snapshot-save >> "$log_path" 2>&1 &
  } >> "$log_path" 2>&1

  run_with_timeout 15 "$adb_bin" wait-for-device >> "$log_path" 2>&1 || true

  while (( waited < 120 )); do
    if android_device_shell_is_responsive "$adb_bin" "$require_app_package"; then
      echo "[android-native-build-gate] Emulator recovery succeeded for $SPIKE_ANDROID_DEVICE" >> "$log_path"
      return 0
    fi
    echo "[android-native-build-gate] Emulator still not responsive, attempting adb reconnect on $SPIKE_ANDROID_DEVICE" >> "$log_path"
    run_with_timeout 10 "$adb_bin" reconnect offline >> "$log_path" 2>&1 || true
    run_with_timeout 10 "$adb_bin" reconnect device >> "$log_path" 2>&1 || true
    sleep 5
    waited=$((waited + 5))
  done

  echo "[android-native-build-gate] Emulator recovery timed out for $SPIKE_ANDROID_DEVICE" >> "$log_path"
  return 1
}

TARGET_REF=""
CURRENT_MAIN_SHA=""
CURRENT_MAIN_SUBJECT=""
CURRENT_MAIN_COMMITTED_AT=""
RUN_AT="$(iso_now)"
RUN_ID="run-$(date -u +"%Y%m%dT%H%M%SZ")"
RUN_DIR="$REPORT_DIR/$RUN_ID"
mkdir -p "$RUN_DIR"
BUILD_LOG="$RUN_DIR/build.log"
SMOKE_LOG="$RUN_DIR/smoke.log"
REPORT_FILE="$RUN_DIR/report.json"
FETCH_STATUS="skipped"
FETCH_NOTE=""
BUILD_EXIT_CODE=""
SMOKE_EXIT_CODE=""

if [[ ! -d "$SPIKE_REPO_ROOT/.git" ]]; then
  error_message="Spike git repo not found at $SPIKE_REPO_ROOT"
  cat > "$REPORT_FILE" <<EOF
{
  "run_id": $(json_quote "$RUN_ID"),
  "ran_at": $(json_quote "$RUN_AT"),
  "status": "setup_failed",
  "decision": "blocked",
  "error": $(json_quote "$error_message"),
  "state_file": $(json_quote "$STATE_FILE")
}
EOF
  write_json_atomically "$LATEST_REPORT_FILE" "$REPORT_FILE"
  cat "$REPORT_FILE"
  exit 2
fi

if [[ "$FETCH_REMOTE" == "1" ]]; then
  # Refresh GitHub App token before fetch (tokens expire after 1h)
  GITHUB_APP_TOKEN_SCRIPT="${SCRIPT_DIR}/scripts/github-app-token.sh"
  if [[ -f "$GITHUB_APP_TOKEN_SCRIPT" ]]; then
    source "$GITHUB_APP_TOKEN_SCRIPT" 2>/dev/null || true
    if [[ -n "${GITHUB_APP_TOKEN:-}" ]]; then
      git -C "$SPIKE_REPO_ROOT" remote set-url origin "https://x-access-token:${GITHUB_APP_TOKEN}@github.com/whalter86/spike.git"
    fi
  fi

  if git -C "$SPIKE_REPO_ROOT" fetch origin --prune >/dev/null 2>"$RUN_DIR/fetch.stderr"; then
    FETCH_STATUS="ok"
  else
    FETCH_STATUS="failed"
    FETCH_NOTE="$(sanitize_message "$(cat "$RUN_DIR/fetch.stderr" 2>/dev/null || true)")"
  fi
fi

if ! TARGET_REF="$(resolve_target_ref)"; then
  error_message="Could not resolve target mainline ref from repo at $SPIKE_REPO_ROOT"
  cat > "$REPORT_FILE" <<EOF
{
  "run_id": $(json_quote "$RUN_ID"),
  "ran_at": $(json_quote "$RUN_AT"),
  "status": "setup_failed",
  "decision": "blocked",
  "error": $(json_quote "$error_message"),
  "fetch_status": $(json_quote "$FETCH_STATUS"),
  "fetch_note": $(json_quote "$FETCH_NOTE"),
  "state_file": $(json_quote "$STATE_FILE")
}
EOF
  write_json_atomically "$LATEST_REPORT_FILE" "$REPORT_FILE"
  cat "$REPORT_FILE"
  exit 2
fi

CURRENT_MAIN_SHA="$(git -C "$SPIKE_REPO_ROOT" rev-parse "$TARGET_REF")"
CURRENT_MAIN_SUBJECT="$(git -C "$SPIKE_REPO_ROOT" log -1 --format=%s "$TARGET_REF")"
CURRENT_MAIN_COMMITTED_AT="$(git -C "$SPIKE_REPO_ROOT" log -1 --format=%cI "$TARGET_REF")"
LAST_BUILT_SHA="$(state_get last_built_main_sha)"
LAST_VALIDATED_SHA="$(state_get last_validated_main_sha)"
PREVIOUS_STATE_STATUS="$(state_get last_gate_status)"

DECISION="rebuild_required"
STATUS="running"
ERROR_MESSAGE=""
CURRENT_MAIN_VALIDATED="false"

LAST_SMOKE_TARGET_FLOW="$(state_get last_smoke_target_flow)"
LAST_SMOKE_STATUS="$(state_get last_smoke_status)"

if [[ -n "$LAST_VALIDATED_SHA" && "$CURRENT_MAIN_SHA" == "$LAST_VALIDATED_SHA" ]]; then
  CURRENT_MAIN_VALIDATED="true"
  if [[ "$LAST_SMOKE_TARGET_FLOW" == "$TARGET_FLOW" && "$LAST_SMOKE_STATUS" == "pass" ]]; then
    DECISION="skip_reuse_validated_build"
    STATUS="validated_reuse"
  else
    DECISION="rerun_smoke_on_validated_build"
    STATUS="running"
  fi
fi

prepare_android_env() {
  local sdk_root="$DEFAULT_ANDROID_SDK_ROOT"

  if [[ -z "$sdk_root" || ! -d "$sdk_root" ]]; then
    return 0
  fi

  export ANDROID_HOME="$sdk_root"
  export ANDROID_SDK_ROOT="$sdk_root"
  export PATH="$sdk_root/platform-tools:$sdk_root/emulator:$sdk_root/cmdline-tools/latest/bin:$PATH"

  if [[ ! -f "$ANDROID_LOCAL_PROPERTIES_PATH" ]]; then
    mkdir -p "$(dirname "$ANDROID_LOCAL_PROPERTIES_PATH")"
    printf 'sdk.dir=%s\n' "$sdk_root" > "$ANDROID_LOCAL_PROPERTIES_PATH"
  fi
}

run_build() {
  (
    prepare_android_env
    cd "$BUILD_WORKDIR"
    run_with_timeout "$SPIKE_NATIVE_BUILD_TIMEOUT_SECONDS" bash -lc "$BUILD_COMMAND"
  ) >"$BUILD_LOG" 2>&1
}

run_smoke() {
  (
    prepare_android_env
    cd "$SCRIPT_DIR"
    SPIKE_SMOKE_TARGET="$TARGET_FLOW" bash -lc "$SMOKE_COMMAND"
  ) >"$SMOKE_LOG" 2>&1
}

if [[ "$DECISION" == "rebuild_required" && "$DRY_RUN" == "0" ]]; then
  ADB_BIN="$(resolve_adb_bin)"
  if ! ensure_android_install_target_ready "$ADB_BIN" "$BUILD_LOG" 0; then
    STATUS="build_preflight_failed"
    ERROR_MESSAGE="adb shell became unresponsive on $SPIKE_ANDROID_DEVICE before install; classified as infra/appium-emulator-env"
  else
    set +e
    run_build
    BUILD_EXIT_CODE=$?
    set -e
    if [[ "$BUILD_EXIT_CODE" != "0" ]]; then
      STATUS="build_failed"
      if [[ "$BUILD_EXIT_CODE" == "124" ]]; then
        if grep -q "TimeoutException getting properties for device $SPIKE_ANDROID_DEVICE" "$BUILD_LOG" 2>/dev/null; then
          ERROR_MESSAGE="build/install hit adb property fetch timeout on $SPIKE_ANDROID_DEVICE after ${SPIKE_NATIVE_BUILD_TIMEOUT_SECONDS}s; classified as infra/appium-emulator-env"
        else
          ERROR_MESSAGE="build/install timed out after ${SPIKE_NATIVE_BUILD_TIMEOUT_SECONDS}s for $CURRENT_MAIN_SHA"
        fi
      else
        ERROR_MESSAGE="build/install failed for $CURRENT_MAIN_SHA"
      fi
    else
      if ! ensure_android_install_target_ready "$ADB_BIN" "$SMOKE_LOG" 1; then
        STATUS="build_preflight_failed"
        ERROR_MESSAGE="adb shell became unresponsive on $SPIKE_ANDROID_DEVICE after install and before smoke; classified as infra/appium-emulator-env"
      else
        set +e
        run_smoke
        SMOKE_EXIT_CODE=$?
        set -e
        if [[ "$SMOKE_EXIT_CODE" == "0" ]]; then
          STATUS="validated"
          CURRENT_MAIN_VALIDATED="true"
        else
          STATUS="smoke_failed"
          ERROR_MESSAGE="native smoke failed for $CURRENT_MAIN_SHA"
        fi
      fi
    fi
  fi
elif [[ "$DECISION" == "rerun_smoke_on_validated_build" && "$DRY_RUN" == "0" ]]; then
  ADB_BIN="$(resolve_adb_bin)"
  if ! ensure_android_install_target_ready "$ADB_BIN" "$SMOKE_LOG" 1; then
    STATUS="build_preflight_failed"
    ERROR_MESSAGE="adb shell became unresponsive on $SPIKE_ANDROID_DEVICE before smoke rerun; classified as infra/appium-emulator-env"
  else
    set +e
    run_smoke
    SMOKE_EXIT_CODE=$?
    set -e
    if [[ "$SMOKE_EXIT_CODE" == "0" ]]; then
      STATUS="validated_flow_on_reused_build"
      CURRENT_MAIN_VALIDATED="true"
    else
      STATUS="smoke_failed"
      ERROR_MESSAGE="native smoke failed for $CURRENT_MAIN_SHA"
    fi
  fi
elif [[ "$DECISION" == "rebuild_required" && "$DRY_RUN" == "1" ]]; then
  STATUS="dry_run_rebuild_required"
elif [[ "$DECISION" == "rerun_smoke_on_validated_build" && "$DRY_RUN" == "1" ]]; then
  STATUS="dry_run_smoke_rerun_required"
else
  STATUS="validated_reuse"
fi

LATEST_SUMMARY_PATH=""
LATEST_SUMMARY_STATUS=""
LATEST_SUMMARY_CLASSIFICATION=""
LATEST_SUMMARY_REPORT_DIR=""
if [[ -f "$WORKSPACE_ROOT/smoke-reports/android/LATEST_SUMMARY.json" ]]; then
  LATEST_SUMMARY_PATH="$WORKSPACE_ROOT/smoke-reports/android/LATEST_SUMMARY.json"
  LATEST_SUMMARY_STATUS="$(python3 - <<'PY' "$LATEST_SUMMARY_PATH"
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
try:
    data = json.loads(path.read_text(encoding='utf-8'))
except Exception:
    print("")
    raise SystemExit(0)
print(data.get('status', ''))
PY
)"
  LATEST_SUMMARY_CLASSIFICATION="$(python3 - <<'PY' "$LATEST_SUMMARY_PATH"
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
try:
    data = json.loads(path.read_text(encoding='utf-8'))
except Exception:
    print("")
    raise SystemExit(0)
print(data.get('classification', ''))
PY
)"
  LATEST_SUMMARY_REPORT_DIR="$(python3 - <<'PY' "$LATEST_SUMMARY_PATH"
import json, pathlib, sys
path = pathlib.Path(sys.argv[1])
try:
    data = json.loads(path.read_text(encoding='utf-8'))
except Exception:
    print("")
    raise SystemExit(0)
print(data.get('report_dir', ''))
PY
)"
fi

LAST_CHECKED_AT="$RUN_AT"
LAST_ATTEMPTED_SHA="$(state_get last_attempted_main_sha)"
LAST_ATTEMPTED_AT="$(state_get last_attempted_at)"
NEW_LAST_BUILT_SHA="$LAST_BUILT_SHA"
NEW_LAST_BUILT_AT="$(state_get last_built_at)"
NEW_LAST_VALIDATED_SHA="$LAST_VALIDATED_SHA"
NEW_LAST_VALIDATED_AT="$(state_get last_validated_at)"
LAST_FAILURE_AT="$(state_get last_failure_at)"
LAST_SUCCESS_AT="$(state_get last_success_at)"
LAST_BUILD_STATUS="$(state_get last_build_status)"
LAST_SMOKE_STATUS="$(state_get last_smoke_status)"
LAST_ERROR="$(state_get last_error)"
LAST_VALIDATED_TARGET_FLOW="$(state_get last_validated_target_flow)"
LAST_VALIDATED_TARGET_FLOW_AT="$(state_get last_validated_target_flow_at)"

case "$STATUS" in
  validated_reuse)
    LAST_BUILD_STATUS="reused"
    LAST_SMOKE_STATUS="reused"
    LAST_ERROR=""
    LAST_SUCCESS_AT="$RUN_AT"
    ;;
  validated|validated_flow_on_reused_build)
    LAST_ATTEMPTED_SHA="$CURRENT_MAIN_SHA"
    LAST_ATTEMPTED_AT="$RUN_AT"
    if [[ "$STATUS" == "validated" ]]; then
      NEW_LAST_BUILT_SHA="$CURRENT_MAIN_SHA"
      NEW_LAST_BUILT_AT="$RUN_AT"
      LAST_BUILD_STATUS="success"
    else
      LAST_BUILD_STATUS="reused"
    fi
    NEW_LAST_VALIDATED_SHA="$CURRENT_MAIN_SHA"
    NEW_LAST_VALIDATED_AT="$RUN_AT"
    LAST_FAILURE_AT=""
    LAST_SUCCESS_AT="$RUN_AT"
    LAST_SMOKE_STATUS="pass"
    LAST_VALIDATED_TARGET_FLOW="$TARGET_FLOW"
    LAST_VALIDATED_TARGET_FLOW_AT="$RUN_AT"
    LAST_ERROR=""
    ;;
  build_preflight_failed)
    LAST_ATTEMPTED_SHA="$CURRENT_MAIN_SHA"
    LAST_ATTEMPTED_AT="$RUN_AT"
    LAST_FAILURE_AT="$RUN_AT"
    LAST_BUILD_STATUS="device_unresponsive"
    LAST_SMOKE_STATUS="not_run"
    LAST_ERROR="$ERROR_MESSAGE"
    ;;
  build_failed)
    LAST_ATTEMPTED_SHA="$CURRENT_MAIN_SHA"
    LAST_ATTEMPTED_AT="$RUN_AT"
    LAST_FAILURE_AT="$RUN_AT"
    LAST_BUILD_STATUS="failed"
    LAST_SMOKE_STATUS="not_run"
    LAST_ERROR="$ERROR_MESSAGE"
    ;;
  smoke_failed)
    LAST_ATTEMPTED_SHA="$CURRENT_MAIN_SHA"
    LAST_ATTEMPTED_AT="$RUN_AT"
    if [[ -n "$BUILD_EXIT_CODE" && "$BUILD_EXIT_CODE" == "0" ]]; then
      NEW_LAST_BUILT_SHA="$CURRENT_MAIN_SHA"
      NEW_LAST_BUILT_AT="$RUN_AT"
      LAST_BUILD_STATUS="success"
    else
      LAST_BUILD_STATUS="reused"
    fi
    LAST_FAILURE_AT="$RUN_AT"
    LAST_SMOKE_STATUS="failed"
    LAST_ERROR="$ERROR_MESSAGE"
    ;;
  dry_run_rebuild_required|dry_run_smoke_rerun_required)
    LAST_ERROR="dry-run only; no build/install/smoke executed"
    ;;
esac

STATE_PAYLOAD_FILE="$RUN_DIR/state.json"
cat > "$STATE_PAYLOAD_FILE" <<EOF
{
  "schema_version": 1,
  "last_checked_at": $(json_quote "$LAST_CHECKED_AT"),
  "main_ref": $(json_quote "$TARGET_REF"),
  "current_main_sha": $(json_quote "$CURRENT_MAIN_SHA"),
  "current_main_committed_at": $(json_quote "$CURRENT_MAIN_COMMITTED_AT"),
  "current_main_subject": $(json_quote "$CURRENT_MAIN_SUBJECT"),
  "current_main_validated": $CURRENT_MAIN_VALIDATED,
  "last_attempted_main_sha": $(json_quote "$LAST_ATTEMPTED_SHA"),
  "last_attempted_at": $(json_quote "$LAST_ATTEMPTED_AT"),
  "last_built_main_sha": $(json_quote "$NEW_LAST_BUILT_SHA"),
  "last_built_at": $(json_quote "$NEW_LAST_BUILT_AT"),
  "last_validated_main_sha": $(json_quote "$NEW_LAST_VALIDATED_SHA"),
  "last_validated_at": $(json_quote "$NEW_LAST_VALIDATED_AT"),
  "last_gate_status": $(json_quote "$STATUS"),
  "last_build_status": $(json_quote "$LAST_BUILD_STATUS"),
  "last_smoke_status": $(json_quote "$LAST_SMOKE_STATUS"),
  "last_smoke_target_flow": $(json_quote "$TARGET_FLOW"),
  "last_validated_target_flow": $(json_quote "$LAST_VALIDATED_TARGET_FLOW"),
  "last_validated_target_flow_at": $(json_quote "$LAST_VALIDATED_TARGET_FLOW_AT"),
  "last_success_at": $(json_quote "$LAST_SUCCESS_AT"),
  "last_failure_at": $(json_quote "$LAST_FAILURE_AT"),
  "last_error": $(json_quote "$LAST_ERROR"),
  "last_gate_report_path": $(json_quote "$REPORT_FILE"),
  "last_build_log_path": $(json_quote "$BUILD_LOG"),
  "last_smoke_log_path": $(json_quote "$SMOKE_LOG"),
  "last_smoke_summary_path": $(json_quote "$LATEST_SUMMARY_PATH"),
  "last_smoke_report_dir": $(json_quote "$LATEST_SUMMARY_REPORT_DIR"),
  "fetch_status": $(json_quote "$FETCH_STATUS"),
  "fetch_note": $(json_quote "$FETCH_NOTE")
}
EOF

REPORT_PAYLOAD_FILE="$RUN_DIR/report-payload.json"
cat > "$REPORT_PAYLOAD_FILE" <<EOF
{
  "run_id": $(json_quote "$RUN_ID"),
  "ran_at": $(json_quote "$RUN_AT"),
  "decision": $(json_quote "$DECISION"),
  "status": $(json_quote "$STATUS"),
  "dry_run": $( [[ "$DRY_RUN" == "1" ]] && echo true || echo false ),
  "main_ref": $(json_quote "$TARGET_REF"),
  "current_main_sha": $(json_quote "$CURRENT_MAIN_SHA"),
  "current_main_committed_at": $(json_quote "$CURRENT_MAIN_COMMITTED_AT"),
  "current_main_subject": $(json_quote "$CURRENT_MAIN_SUBJECT"),
  "previous_last_built_main_sha": $(json_quote "$LAST_BUILT_SHA"),
  "previous_last_validated_main_sha": $(json_quote "$LAST_VALIDATED_SHA"),
  "current_main_validated": $CURRENT_MAIN_VALIDATED,
  "build_command": $(json_quote "$BUILD_COMMAND"),
  "build_workdir": $(json_quote "$BUILD_WORKDIR"),
  "smoke_command": $(json_quote "$SMOKE_COMMAND"),
  "target_flow": $(json_quote "$TARGET_FLOW"),
  "build_exit_code": $( [[ -n "$BUILD_EXIT_CODE" ]] && printf '%s' "$BUILD_EXIT_CODE" || echo null ),
  "smoke_exit_code": $( [[ -n "$SMOKE_EXIT_CODE" ]] && printf '%s' "$SMOKE_EXIT_CODE" || echo null ),
  "fetch_status": $(json_quote "$FETCH_STATUS"),
  "fetch_note": $(json_quote "$FETCH_NOTE"),
  "error": $(json_quote "$ERROR_MESSAGE"),
  "artifacts": {
    "state_file": $(json_quote "$STATE_FILE"),
    "state_snapshot": $(json_quote "$STATE_PAYLOAD_FILE"),
    "report_file": $(json_quote "$REPORT_FILE"),
    "build_log": $(json_quote "$BUILD_LOG"),
    "smoke_log": $(json_quote "$SMOKE_LOG"),
    "latest_smoke_summary": $(json_quote "$LATEST_SUMMARY_PATH"),
    "latest_smoke_report_dir": $(json_quote "$LATEST_SUMMARY_REPORT_DIR")
  },
  "latest_smoke_summary_status": $(json_quote "$LATEST_SUMMARY_STATUS"),
  "latest_smoke_summary_classification": $(json_quote "$LATEST_SUMMARY_CLASSIFICATION")
}
EOF

cp "$REPORT_PAYLOAD_FILE" "$REPORT_FILE"
write_json_atomically "$STATE_FILE" "$STATE_PAYLOAD_FILE"
write_json_atomically "$LATEST_REPORT_FILE" "$REPORT_FILE"
cat "$REPORT_FILE"

case "$STATUS" in
  validated_reuse|validated|validated_flow_on_reused_build)
    exit 0
    ;;
  dry_run_rebuild_required|dry_run_smoke_rerun_required)
    exit 10
    ;;
  build_preflight_failed)
    exit 2
    ;;
  build_failed|smoke_failed)
    exit 1
    ;;
  *)
    exit 2
    ;;
esac
