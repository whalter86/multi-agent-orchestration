#!/usr/bin/env python3
import argparse
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

APPIUM = os.environ.get("APPIUM_URL", "http://127.0.0.1:4723")
DEVICE = os.environ.get("SPIKE_ANDROID_DEVICE", "emulator-5554")
APP_ID = "com.spike.beachvolleyball"
REPORT_ROOT = Path(os.environ.get("SPIKE_SMOKE_REPORT_DIR", "/home/whalter86/.openclaw/workspace/smoke-reports/android"))
LATEST_SUMMARY = REPORT_ROOT / "LATEST_SUMMARY.json"
LATEST_LINK = REPORT_ROOT / "latest"
SESSION_ID = None
RUN_ID = time.strftime("run-%Y%m%dT%H%M%SZ", time.gmtime())
REPORT_DIR = REPORT_ROOT / RUN_ID

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_SETUP = 2

CLASS_PRODUCT = "product/auth-regression"
CLASS_HARNESS = "test-harness/selector-wait"
CLASS_INFRA = "infra/appium-emulator-env"

FLOW_LOGIN = "login"
FLOW_ONBOARDING_WELCOME = "login_then_onboarding_welcome"
FLOW_GET_STARTED = "login_then_get_started"
SUPPORTED_FLOWS = [FLOW_LOGIN, FLOW_ONBOARDING_WELCOME, FLOW_GET_STARTED]

EMAIL = os.environ.get("SPIKE_SMOKE_EMAIL")
PASSWORD = os.environ.get("SPIKE_SMOKE_PASSWORD")
API_BASE_URL = os.environ.get("SPIKE_API_URL", "http://spike-backend.tailade6f.ts.net:8000/api/v1")
UAT_PERSONA = os.environ.get("SPIKE_UAT_PERSONA", "player-junior")
UAT_JOURNEY = os.environ.get("SPIKE_UAT_JOURNEY", "first_login_and_orientation")

JOURNEY_CONFIG = {
    "first_login_and_orientation": {
        "support_level": "supported-now",
        "default_flow": FLOW_ONBOARDING_WELCOME,
        "target_surface": "onboarding_welcome",
        "entry_surface": "authenticated_first_run",
        "evidence_level": "direct",
        "review_prompts": [
            "Did the persona understand what to do after login?",
            "Did the onboarding / first authenticated screen create trust?",
            "What was the biggest clarity problem in the first-run experience?",
        ],
    },
    "first_login_to_play": {
        "support_level": "supported-now",
        "default_flow": FLOW_GET_STARTED,
        "target_surface": "play_tab",
        "entry_surface": "onboarding_welcome",
        "evidence_level": "direct",
        "review_prompts": [
            "Did the persona reach the main Play surface confidently?",
            "Was the handoff from onboarding into the app understandable?",
            "What would make first-use navigation clearer?",
        ],
    },
    "player_discover_play_surface": {
        "support_level": "supported-now",
        "default_flow": FLOW_GET_STARTED,
        "target_surface": "play_tab",
        "entry_surface": "onboarding_welcome",
        "evidence_level": "direct",
        "review_prompts": [
            "Did the player reach the Play surface and understand what was actionable there?",
            "Was discovery of courts or sessions understandable at first glance?",
            "What blocked or weakened confidence in the discovery experience?",
        ],
    },
    "player_join_or_leave_session": {
        "support_level": "next-build",
        "default_flow": FLOW_GET_STARTED,
        "target_surface": "session_detail",
        "entry_surface": "play_tab",
        "evidence_level": "blocked-before-target",
        "review_prompts": [
            "Is availability understandable before acting?",
            "Is the outcome obvious after the action?",
            "If full/waitlisted, is the next step clear?",
        ],
    },
    "club_member_understand_my_club": {
        "support_level": "next-build",
        "default_flow": FLOW_ONBOARDING_WELCOME,
        "target_surface": "my_club_tab",
        "entry_surface": "onboarding_welcome",
        "evidence_level": "entry-signal-only",
        "review_prompts": [
            "Does the page orient the member quickly?",
            "Are club actions obvious?",
            "Are session tabs useful and understandable?",
        ],
    },
    "trainer_review_session_context": {
        "support_level": "next-build",
        "default_flow": FLOW_ONBOARDING_WELCOME,
        "target_surface": "trainer_session_context",
        "entry_surface": "authenticated_first_run",
        "evidence_level": "blocked-before-target",
        "review_prompts": [
            "Can the trainer find the relevant session quickly?",
            "Is the information hierarchy good enough?",
            "Does the UI help a junior trainer avoid mistakes?",
        ],
    },
    "organizer_create_session": {
        "support_level": "next-build",
        "default_flow": FLOW_ONBOARDING_WELCOME,
        "target_surface": "create_session_flow",
        "entry_surface": "authenticated_first_run",
        "evidence_level": "blocked-before-target",
        "review_prompts": [
            "Is the form understandable?",
            "Are constraints / missing data explained well?",
            "Does the success state build trust?",
        ],
    },
    "organizer_admin_control_center": {
        "support_level": "next-build",
        "default_flow": FLOW_ONBOARDING_WELCOME,
        "target_surface": "admin_dashboard",
        "entry_surface": "authenticated_first_run",
        "evidence_level": "blocked-before-target",
        "review_prompts": [
            "Does the dashboard signal priorities?",
            "Are admin actions discoverable?",
            "Does the overview feel actionable or thin?",
        ],
    },
    "player_explore_platform": {
        "support_level": "future",
        "default_flow": FLOW_ONBOARDING_WELCOME,
        "target_surface": "exploration",
        "entry_surface": "authenticated_first_run",
        "evidence_level": "blocked-before-target",
        "review_prompts": [
            "What looks inviting versus confusing for a curious player?",
            "Where does navigation feel shallow or dead-end?",
            "What single UI improvement would make exploration feel safer?",
        ],
    },
    "trainer_explore_platform": {
        "support_level": "future",
        "default_flow": FLOW_ONBOARDING_WELCOME,
        "target_surface": "exploration",
        "entry_surface": "authenticated_first_run",
        "evidence_level": "blocked-before-target",
        "review_prompts": [
            "What looks inviting versus confusing for a curious trainer?",
            "Where does navigation feel shallow or dead-end?",
            "What single UI improvement would make exploration feel safer?",
        ],
    },
    "organizer_explore_platform": {
        "support_level": "future",
        "default_flow": FLOW_ONBOARDING_WELCOME,
        "target_surface": "exploration",
        "entry_surface": "authenticated_first_run",
        "evidence_level": "blocked-before-target",
        "review_prompts": [
            "What looks inviting versus confusing for a curious organizer?",
            "Where does navigation feel shallow or dead-end?",
            "What single UI improvement would make exploration feel safer?",
        ],
    },
}

JOURNEY_META = JOURNEY_CONFIG.get(UAT_JOURNEY, {})

SUMMARY = {
    "run_id": RUN_ID,
    "report_dir": str(REPORT_DIR),
    "status": "running",
    "mode": "native-role-based-uat",
    "target_flow": os.environ.get("SPIKE_SMOKE_TARGET", FLOW_LOGIN),
    "persona": UAT_PERSONA,
    "journey": UAT_JOURNEY,
    "goal_outcome": None,
    "classification": None,
    "result_screen": None,
    "journey_support_level": JOURNEY_META.get("support_level", "unmapped"),
    "journey_entry_surface": JOURNEY_META.get("entry_surface"),
    "journey_target_surface": JOURNEY_META.get("target_surface"),
    "journey_evidence_level": JOURNEY_META.get("evidence_level", "unknown"),
    "journey_blocker": None,
    "appium_url": APPIUM,
    "device": DEVICE,
    "app_id": APP_ID,
    "external_exit_code": None,
    "steps": [],
    "assertions": [],
    "artifacts": {},
    "uat_review": {
        "prompts": JOURNEY_META.get("review_prompts", []),
        "what_worked": [],
        "friction_points": [],
        "why_it_matters": [],
        "improvement_suggestions": [],
    },
    "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
}


class SmokeError(RuntimeError):
    def __init__(self, message: str, classification: str, exit_code: int = EXIT_FAIL):
        super().__init__(message)
        self.classification = classification
        self.exit_code = exit_code


class SetupError(SmokeError):
    def __init__(self, message: str):
        super().__init__(message, CLASS_INFRA, EXIT_SETUP)


class HarnessError(SmokeError):
    def __init__(self, message: str):
        super().__init__(message, CLASS_HARNESS, EXIT_FAIL)


class ProductError(SmokeError):
    def __init__(self, message: str):
        super().__init__(message, CLASS_PRODUCT, EXIT_FAIL)


def is_uiautomator2_infra_flake(message: str) -> bool:
    lowered = (message or "").lower()
    markers = [
        "instrumentation process is not running",
        "instrumentation process cannot be initialized",
        "cannot be proxied to uiautomator2 server",
        "socket hang up",
        "uiautomator2",
    ]
    return any(marker in lowered for marker in markers)


def adb(*args: str, check: bool = True):
    sdk_root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or "/home/whalter86/Android"
    adb_bin = Path(sdk_root) / "platform-tools" / "adb"
    cmd = [str(adb_bin if adb_bin.exists() else "adb"), "-s", DEVICE, *args]
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def recover_uiautomator2_stack(reason: str):
    record_step("uiautomator2_recovery_start", reason=reason)
    commands = [
        ("shell", "am", "force-stop", "io.appium.uiautomator2.server"),
        ("shell", "am", "force-stop", "io.appium.uiautomator2.server.test"),
        ("shell", "am", "force-stop", APP_ID),
    ]
    for command in commands:
        try:
            adb(*command, check=False)
        except Exception as exc:
            record_step("uiautomator2_recovery_command_failed", command=" ".join(command), error=str(exc))
    time.sleep(2)
    record_step("uiautomator2_recovery_done", reason=reason)


def ensure_report_dir():
    REPORT_DIR.mkdir(parents=True, exist_ok=True)


def req(method: str, path: str, body=None, timeout=120):
    url = APPIUM + path
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, method=method, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise SetupError(f"HTTP {exc.code} {path}: {detail}")
    except urllib.error.URLError as exc:
        raise SetupError(f"Appium request failed for {path}: {exc}")
    except TimeoutError as exc:
        raise SetupError(f"Timed out calling Appium {path}: {exc}")


def record_step(name: str, **extra):
    item = {"name": name, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    item.update(extra)
    SUMMARY["steps"].append(item)


def record_assertion(name: str, ok: bool, details: str = ""):
    SUMMARY["assertions"].append({
        "name": name,
        "ok": ok,
        "details": details,
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    })


def add_uat_note(bucket: str, text: str):
    if not text:
        return
    SUMMARY.setdefault("uat_review", {}).setdefault(bucket, []).append(text)


def set_goal_outcome(value: str):
    SUMMARY["goal_outcome"] = value


def current_journey_meta():
    return JOURNEY_CONFIG.get(UAT_JOURNEY, {})


def set_journey_blocker(text: str):
    SUMMARY["journey_blocker"] = text


def set_journey_evidence_level(value: str):
    SUMMARY["journey_evidence_level"] = value


def write_summary():
    ensure_report_dir()
    SUMMARY["completed_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    summary_path = REPORT_DIR / "summary.json"
    SUMMARY["artifacts"]["summary"] = str(summary_path)
    summary_path.write_text(json.dumps(SUMMARY, indent=2), encoding="utf-8")
    update_latest(summary_path)
    return summary_path


def update_latest(summary_path: Path):
    REPORT_ROOT.mkdir(parents=True, exist_ok=True)

    tmp_summary = REPORT_ROOT / ".LATEST_SUMMARY.json.tmp"
    tmp_summary.write_text(summary_path.read_text(encoding="utf-8"), encoding="utf-8")
    tmp_summary.replace(LATEST_SUMMARY)

    tmp_link = REPORT_ROOT / ".latest.tmp"
    try:
        if tmp_link.exists() or tmp_link.is_symlink():
            tmp_link.unlink()
        tmp_link.symlink_to(REPORT_DIR.name)
        tmp_link.replace(LATEST_LINK)
    except FileExistsError:
        if LATEST_LINK.exists() or LATEST_LINK.is_symlink():
            LATEST_LINK.unlink()
        tmp_link.symlink_to(REPORT_DIR.name)
        tmp_link.replace(LATEST_LINK)


def status_check():
    return req("GET", "/status", timeout=10)


def create_session():
    global SESSION_ID
    body = {
        "capabilities": {
            "alwaysMatch": {
                "platformName": "Android",
                "appium:automationName": "UiAutomator2",
                "appium:deviceName": DEVICE,
                "appium:udid": DEVICE,
                "appium:appPackage": APP_ID,
                "appium:appActivity": ".MainActivity",
                "appium:noReset": False,
                "appium:newCommandTimeout": 300,
            },
            "firstMatch": [{}],
        }
    }
    result = req("POST", "/session", body)
    value = result.get("value") or {}
    SESSION_ID = value.get("sessionId") or result.get("sessionId")
    if not SESSION_ID:
        raise SetupError(f"Appium did not return a session id: {json.dumps(result)}")
    return SESSION_ID


def bootstrap_session(max_attempts: int = 3):
    last_error = None
    for attempt in range(1, max_attempts + 1):
        record_step("session_bootstrap_attempt", attempt=attempt, max_attempts=max_attempts)
        try:
            create_session()
            activate_app()
            package_name = current_package()
            if package_name != APP_ID:
                raise SetupError(f"Unexpected current package after activate_app: {package_name}")
            xml = source()
            return package_name, xml, attempt
        except SetupError as exc:
            last_error = exc
            message = str(exc)
            if attempt >= max_attempts or not is_uiautomator2_infra_flake(message):
                raise
            record_step("session_bootstrap_retry", attempt=attempt, error=message)
            delete_session()
            recover_uiautomator2_stack(message)

    if last_error:
        raise last_error
    raise SetupError("Failed to bootstrap Appium session")


def delete_session():
    global SESSION_ID
    if SESSION_ID:
        try:
            req("DELETE", f"/session/{SESSION_ID}")
        except Exception:
            pass
        SESSION_ID = None


def source() -> str:
    return req("GET", f"/session/{SESSION_ID}/source").get("value", "")


def save_source(name: str, xml: str):
    ensure_report_dir()
    out = REPORT_DIR / f"{name}.xml"
    out.write_text(xml, encoding="utf-8")
    SUMMARY["artifacts"].setdefault("xml", []).append(str(out))
    return out


def screenshot(name: str):
    ensure_report_dir()
    b64 = req("GET", f"/session/{SESSION_ID}/screenshot").get("value")
    if not b64:
        raise SetupError("Appium screenshot response was empty")
    out = REPORT_DIR / f"{name}.png"
    out.write_bytes(base64.b64decode(b64))
    SUMMARY["artifacts"].setdefault("screenshots", []).append(str(out))
    return out


def find(xpath: str):
    result = req("POST", f"/session/{SESSION_ID}/element", {"using": "xpath", "value": xpath})
    value = result.get("value") or {}
    element_id = value.get("element-6066-11e4-a52e-4f735466cecf") or value.get("ELEMENT")
    if not element_id:
        raise HarnessError(f"Element not found for xpath: {xpath}")
    return element_id


def click(element_id: str):
    req("POST", f"/session/{SESSION_ID}/element/{element_id}/click", {})


def clear(element_id: str):
    req("POST", f"/session/{SESSION_ID}/element/{element_id}/clear", {})


def send_keys(element_id: str, text: str):
    req("POST", f"/session/{SESSION_ID}/element/{element_id}/value", {"text": text, "value": list(text)})


def wait_for_texts(texts, timeout=20):
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        last = source()
        if all(text in last for text in texts):
            return last
        time.sleep(1)
    raise HarnessError(f"Timed out waiting for texts {texts}; last source length={len(last)}")


def detect_android_blocking_dialog(xml: str):
    if not xml:
        return None

    dialog_title = None
    if "System UI isn't responding" in xml:
        dialog_title = "System UI isn't responding"
    elif "SPIKE isn't responding" in xml:
        dialog_title = "SPIKE isn't responding"
    elif "isn't responding" in xml and "android:id/aerr_wait" in xml:
        dialog_title = "Android ANR dialog"

    if not dialog_title:
        return None

    return {
        "title": dialog_title,
        "wait_xpath": '//*[@resource-id="android:id/aerr_wait" or @text="Wait" or contains(@content-desc, "Wait")]',
    }


def recover_from_android_blocking_dialog(xml: str):
    dialog = detect_android_blocking_dialog(xml)
    if not dialog:
        return False

    save_source("00-android-blocking-dialog", xml)
    screenshot("00-android-blocking-dialog")
    record_step("android_blocking_dialog_detected", title=dialog["title"])

    wait_button = find(dialog["wait_xpath"])
    click(wait_button)
    record_step("android_blocking_dialog_wait_clicked", title=dialog["title"])
    time.sleep(5)
    activate_app()
    record_step("android_blocking_dialog_app_reactivated", title=dialog["title"])
    return True


def wait_for_any_screen(cases, timeout=30):
    deadline = time.time() + timeout
    last = ""
    recovered_dialogs = 0
    while time.time() < deadline:
        last = source()
        if recovered_dialogs < 2 and recover_from_android_blocking_dialog(last):
            recovered_dialogs += 1
            deadline += 10
            continue
        for name, texts in cases:
            if all(text in last for text in texts):
                return name, last
        time.sleep(1)
    names = ", ".join(name for name, _ in cases)
    dialog = detect_android_blocking_dialog(last)
    if dialog:
        raise HarnessError(f"Blocked by Android system dialog while waiting for screen: {dialog['title']}")
    raise HarnessError(f"Timed out waiting for any known screen: {names}; last source length={len(last)}")


def activate_app():
    req("POST", f"/session/{SESSION_ID}/appium/device/activate_app", {"appId": APP_ID})


def current_package():
    result = req("GET", f"/session/{SESSION_ID}/appium/device/current_package")
    return result.get("value")


def onboarding_texts_present(xml: str):
    required = [
        "Welcome to SPIKE",
        "Recommended next steps",
        "Complete your profile",
        "Discover courts and sessions",
        "Join or create your club",
        "Go to Play",
    ]
    missing = [text for text in required if text not in xml]
    return missing


def blocked_journey_improvement_suggestion(journey_name: str, persona: str):
    suggestions = {
        "trainer_review_session_context": "Once the onboarding handoff works, land trainers on the next relevant session with roster/status context and clearer coach responsibilities.",
        "organizer_create_session": "Once the app reaches club surfaces, expose a prominent create-session CTA plus required club/court context before the form starts.",
        "organizer_admin_control_center": "Once admin surfaces are reachable, start organizers on a dashboard with obvious priority actions for submissions, courts, sessions, and clubs.",
        "player_explore_platform": "For a curious player, route onboarding into a clearly labeled first destination and show safe next steps so exploration does not feel like guesswork.",
        "trainer_explore_platform": "For a curious trainer, surface sessions, roster context, and operational responsibilities immediately so exploration feels purposeful.",
        "organizer_explore_platform": "For a curious organizer, surface an admin home with obvious control-center entry points and workload signals right after first-run.",
    }
    return suggestions.get(journey_name)


def verify_play_surface(xml: str):
    required = [
        "Play",
        "Find a court or session",
    ]
    missing = [text for text in required if text not in xml]
    record_assertion(
        "play_surface_core_signals_visible",
        ok=not missing,
        details="missing=" + ", ".join(missing) if missing else "play title + discovery field visible",
    )
    if missing:
        add_uat_note("friction_points", f"Play surface loaded without core discovery signals: {', '.join(missing)}")
        add_uat_note("why_it_matters", "Players need an immediately understandable discovery surface once onboarding hands them into the app.")
        raise ProductError(f"Play surface missing expected texts: {', '.join(missing)}")
    add_uat_note("what_worked", "The Play surface exposed a visible discovery entry point immediately after the onboarding handoff.")
    add_uat_note("improvement_suggestions", "Next deepen Play validation with filter, availability, and session-card checks once the handoff is stable.")
    record_step("play_surface_verified")


def capture_blocked_journey_evidence(journey_name: str, xml: str):
    if journey_name != "club_member_understand_my_club":
        blocker = (
            f"Journey '{journey_name}' is defined for native UAT reporting, but the current smoke account/build still stops before its target surface."
        )
        set_journey_blocker(blocker)
        set_journey_evidence_level("blocked-before-target")
        add_uat_note("friction_points", blocker)
        add_uat_note("why_it_matters", "Runner support exists, but real user validation still needs a reachable native target surface and role fixtures.")
        suggestion = blocked_journey_improvement_suggestion(journey_name, UAT_PERSONA)
        if suggestion:
            add_uat_note("improvement_suggestions", suggestion)
        set_goal_outcome("not achieved")
        record_step("blocked_journey_evidence_captured", journey=journey_name)
        return

    has_club_signal = "Join or create your club" in xml
    record_assertion(
        "club_entry_signal_visible_on_onboarding",
        ok=has_club_signal,
        details="Join or create your club visible on onboarding" if has_club_signal else "club entry signal missing from onboarding",
    )
    if not has_club_signal:
        add_uat_note("friction_points", "The onboarding checklist did not even signal how a new member should enter club context.")
        add_uat_note("why_it_matters", "Without a visible club entry signal, members cannot form a mental model for where club-specific activity lives.")
        raise ProductError("Club-member onboarding evidence missing 'Join or create your club' signal")

    blocker = "The app still stalls on onboarding after Go to Play, so the My Club target surface cannot yet be reached for native UAT."
    set_journey_blocker(blocker)
    set_journey_evidence_level("entry-signal-only")
    set_goal_outcome("not achieved")
    add_uat_note("what_worked", "Onboarding clearly signaled that club context should exist via 'Join or create your club'.")
    add_uat_note("friction_points", blocker)
    add_uat_note("why_it_matters", "Club members need an actual club home with upcoming/past context, not just a promise on the onboarding checklist.")
    add_uat_note("improvement_suggestions", "Once the onboarding handoff works, route this journey into My Club and verify orientation, session tabs, and next-step clarity.")
    record_step("club_member_blocked_evidence_captured")


def preflight():
    problems = []
    sdk_root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or "/home/whalter86/Android"
    if not Path(sdk_root).exists():
        problems.append(f"Android SDK root not found: {sdk_root}")
    else:
        os.environ.setdefault("ANDROID_HOME", sdk_root)
        os.environ.setdefault("ANDROID_SDK_ROOT", sdk_root)
    if not EMAIL or not PASSWORD:
        problems.append("SPIKE_SMOKE_EMAIL / SPIKE_SMOKE_PASSWORD missing")

    try:
        status = status_check()
        ready = bool((status.get("value") or {}).get("ready"))
        if not ready:
            problems.append(f"Appium not ready: {json.dumps(status)}")
    except SmokeError as exc:
        problems.append(str(exc))

    if problems:
        raise SetupError("; ".join(problems))

    record_step("preflight_session_start")
    try:
        package_name, _, bootstrap_attempt = bootstrap_session()
        screen_name, xml = wait_for_any_screen([
            ("landing", ["SPIKE", "Ready to spike?", "Login"]),
            ("login", ["Username or Email", "Password", "Sign In"]),
            ("onboarding", ["Welcome to SPIKE", "Go to Play"]),
        ], timeout=20)
    except HarnessError as exc:
        raise SetupError(str(exc)) from exc
    save_source("00-preflight-screen", xml)
    screenshot("00-preflight-screen")
    record_step("preflight_session_ok", package_name=package_name, screen=screen_name, bootstrap_attempt=bootstrap_attempt)


def detect_initial_screen():
    xml = source()
    if all(text in xml for text in ["SPIKE", "Ready to spike?", "Login"]):
        save_source("01-landing", xml)
        screenshot("01-landing")
        record_step("landing_detected")
        return "landing", xml

    if all(text in xml for text in ["Username or Email", "Password", "Sign In"]):
        save_source("01-login-already-open", xml)
        screenshot("01-login-already-open")
        record_step("login_screen_already_open")
        return "login", xml

    if "Welcome to SPIKE" in xml and "Go to Play" in xml:
        save_source("01-onboarding-already-open", xml)
        screenshot("01-onboarding-already-open")
        record_step("onboarding_already_open")
        return "onboarding", xml

    record_step("initial_screen_wait")
    screen_name, xml = wait_for_any_screen([
        ("landing", ["SPIKE", "Ready to spike?", "Login"]),
        ("login", ["Username or Email", "Password", "Sign In"]),
        ("onboarding", ["Welcome to SPIKE", "Go to Play"]),
    ], timeout=20)
    save_source(f"01-{screen_name}", xml)
    screenshot(f"01-{screen_name}")
    record_step("initial_screen_detected", screen=screen_name)
    return screen_name, xml


def ensure_login_screen(current_screen: str):
    if current_screen == "landing":
        login_button = find('//*[@clickable="true" and (@text="Login" or contains(@content-desc, "Login"))]')
        click(login_button)
        record_step("landing_login_clicked")

    if current_screen != "onboarding":
        xml = wait_for_texts(["Username or Email", "Password", "Sign In"], timeout=20)
        save_source("02-login-screen", xml)
        screenshot("02-login-screen")
        record_step("login_screen_ready")
        return xml

    return None


def submit_login():
    user_input = find('//*[@class="android.widget.EditText" and (@hint="Enter your username or email" or @text="Enter your username or email")]')
    pwd_input = find('//*[@class="android.widget.EditText" and (@hint="Enter your password" or @text="Enter your password")]')
    clear(user_input)
    send_keys(user_input, EMAIL)
    clear(pwd_input)
    send_keys(pwd_input, PASSWORD)
    record_step("credentials_entered")

    sign_in = find('//*[@clickable="true" and @content-desc="Sign In"]')
    click(sign_in)
    record_step("submit_clicked")


def wait_for_post_login():
    try:
        screen_name, xml = wait_for_any_screen([
            ("onboarding", ["Welcome to SPIKE", "Go to Play"]),
            ("play_tab", ["Play", "Find a court or session"]),
            ("login_error", ["Invalid email or password"]),
        ], timeout=30)
    except HarnessError:
        xml = source()
        if all(text in xml for text in ["Username or Email", "Password", "Sign In"]):
            screen_name = "login_screen"
        else:
            screen_name = "unknown"
    save_source("03-post-login", xml)
    screenshot("03-post-login")
    record_step("post_login_screen", screen=screen_name)
    SUMMARY["result_screen"] = screen_name
    return screen_name, xml


def verify_onboarding_welcome(xml: str):
    missing = onboarding_texts_present(xml)
    record_assertion(
        "onboarding_welcome_recommended_next_steps_visible",
        ok=not missing,
        details="missing=" + ", ".join(missing) if missing else "all expected onboarding texts present",
    )
    if missing:
        add_uat_note("friction_points", f"Onboarding welcome omitted expected guidance: {', '.join(missing)}")
        add_uat_note("why_it_matters", "A first-time player may not understand the next meaningful step after login.")
        raise ProductError(f"Onboarding welcome screen missing expected texts: {', '.join(missing)}")
    save_source("04-onboarding-welcome-verified", xml)
    screenshot("04-onboarding-welcome-verified")
    SUMMARY["result_screen"] = "onboarding_welcome"
    add_uat_note("what_worked", "The onboarding welcome screen showed clear first-run guidance and visible next steps.")
    record_step("onboarding_welcome_verified")


def run_get_started_flow():
    get_started = find('//*[@clickable="true" and (@content-desc="Go to Play" or @text="Go to Play")]')
    click(get_started)
    record_step("onboarding_get_started_clicked")

    # WHA-166: Check for pre-permission priming modal and skip it if present
    deadline = time.time() + 5
    while time.time() < deadline:
        xml = source()
        if "Allow SPIKE" in xml or "Skip for now" in xml:
            try:
                skip_button = find('//*[@clickable="true" and (@content-desc="Skip location permission" or @text="Skip for now")]')
                click(skip_button)
                record_step("location_priming_skipped")
                break
            except Exception:
                pass
        time.sleep(1)

    deadline = time.time() + 20
    last_xml = ""
    while time.time() < deadline:
        last_xml = source()
        if all(text in last_xml for text in ["Play", "Find a court or session"]):
            screen_name = "play_tab"
            break
        time.sleep(1)
    else:
        screen_name = "onboarding" if all(text in last_xml for text in ["Welcome to SPIKE", "Go to Play"]) else "unknown"

    xml = last_xml
    save_source("04-after-get-started", xml)
    screenshot("04-after-get-started")
    record_step("after_get_started_screen", screen=screen_name)
    SUMMARY["result_screen"] = screen_name
    record_assertion(
        "get_started_transitions_to_play_tab",
        ok=(screen_name == "play_tab"),
        details=f"screen={screen_name}",
    )
    if screen_name == "play_tab":
        add_uat_note("what_worked", "The first-run handoff from onboarding into the Play surface completed successfully.")
        if UAT_JOURNEY in {"player_discover_play_surface", "player_join_or_leave_session"}:
            add_uat_note("what_worked", "The player reached the discovery surface where courts or sessions should be explorable.")
        verify_play_surface(xml)
    else:
        add_uat_note("friction_points", "The onboarding CTA did not clearly hand the user into the main app surface.")
        if UAT_JOURNEY == "player_discover_play_surface":
            add_uat_note("friction_points", "The player could not even enter the Play discovery surface, so downstream discovery usability could not be evaluated.")
        add_uat_note("why_it_matters", "A failed or unclear handoff after onboarding weakens first-use confidence immediately.")
        raise ProductError("Go to Play did not transition to the Play tab")


def reset_backend_onboarding(email: str, password: str) -> bool:
    """
    WHA-280: Reset the smoke account's onboarding_completed flag on the backend
    before running onboarding-dependent flows.

    Without this previous successful runs that completed onboarding persist the flag,
    causing subsequent runs to skip the welcome screen and go straight to Play.
    """
    if not email or not password:
        return False
    try:
        import urllib.parse
        # Login to get access token
        login_url = f"{API_BASE_URL}/users/auth/login"
        login_data = urllib.parse.urlencode({"username": email, "password": password}).encode("utf-8")
        login_req = urllib.request.Request(login_url, data=login_data, headers={"Content-Type": "application/x-www-form-urlencoded"})
        with urllib.request.urlopen(login_req, timeout=10) as resp:
            token = json.loads(resp.read().decode("utf-8"))["access_token"]
        # Reset onboarding flag
        reset_url = f"{API_BASE_URL}/users/me/reset-onboarding"
        reset_req = urllib.request.Request(reset_url, method="POST", headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        })
        with urllib.request.urlopen(reset_req, timeout=10) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            ok = result.get("onboarding_completed") is False
            if ok:
                print("[reset-onboarding] Backend flag reset to False — onboarding will show on next login", flush=True)
            return ok
    except Exception as exc:
        print(f"[reset-onboarding] Warning: could not reset ({exc}); proceeding anyway.", flush=True)
        return False


def run_smoke(target_flow: str):
    print(f"report_dir={REPORT_DIR}", flush=True)
    ensure_report_dir()

    # WHA-280: Reset onboarding before any flow that depends on seeing the welcome screen.
    # Previous runs that completed onboarding persist the flag on the backend, causing
    # subsequent logins to skip onboarding entirely.
    if target_flow in (FLOW_ONBOARDING_WELCOME, FLOW_GET_STARTED) and EMAIL and PASSWORD:
        print("[1/6] reset onboarding flag on backend (WHA-280)", flush=True)
        reset_backend_onboarding(EMAIL, PASSWORD)
        record_step("onboarding_flag_reset")
        session_offset = 1
    else:
        session_offset = 0

    print(f"[{1+session_offset}/6] create session", flush=True)
    record_step("create_session_start")
    package_name, _, bootstrap_attempt = bootstrap_session()
    record_step("create_session_done")
    record_step("session_bootstrap_ready", package_name=package_name, bootstrap_attempt=bootstrap_attempt)

    print(f"[{2+session_offset}/6] detect current screen", flush=True)
    current_screen, current_xml = detect_initial_screen()

    add_uat_note("what_worked", f"Native session launched for persona '{UAT_PERSONA}' on journey '{UAT_JOURNEY}'.")

    if current_screen != "onboarding":
        print(f"[{3+session_offset}/6] verify login screen", flush=True)
        ensure_login_screen(current_screen)

        if not EMAIL or not PASSWORD:
            SUMMARY["status"] = "pass"
            SUMMARY["classification"] = None
            SUMMARY["result_screen"] = "login_screen"
            SUMMARY["external_exit_code"] = EXIT_PASS
            set_goal_outcome("achieved-with-friction")
            add_uat_note("friction_points", "No credentials were available, so the persona could not complete authenticated UAT.")
            add_uat_note("why_it_matters", "Without credentials, the run proves only pre-login surfaces and cannot validate the intended user goal.")
            write_summary()
            print("PASS: pre-login smoke succeeded (no credentials provided, login submit skipped)", flush=True)
            return EXIT_PASS

        print(f"[{4+session_offset}/6] submit login", flush=True)
        submit_login()

        print(f"[{5+session_offset}/6] wait for post-login result", flush=True)
        screen_name, current_xml = wait_for_post_login()
        if screen_name == "login_error":
            add_uat_note("friction_points", "The persona hit a visible invalid-credentials error at sign-in.")
            add_uat_note("why_it_matters", "Users cannot proceed into the app at all when authentication fails.")
            raise ProductError("Login failed with visible invalid-credentials error")
        if screen_name not in {"onboarding", "play_tab"}:
            add_uat_note("friction_points", "Sign-in did not transition into a clear authenticated surface.")
            add_uat_note("why_it_matters", "From the user perspective the app appears stuck or unreliable right after login.")
            raise ProductError("Login submit did not transition to an authenticated UI")
    else:
        SUMMARY["result_screen"] = "onboarding"
        add_uat_note("what_worked", "The app resumed directly on onboarding, suggesting the first-run orientation surface was reachable.")

    if target_flow == FLOW_LOGIN:
        record_assertion(
            "authenticated_ui_reached",
            ok=SUMMARY["result_screen"] in {"onboarding", "play_tab", "onboarding_welcome"},
            details=f"screen={SUMMARY['result_screen']}",
        )
        set_goal_outcome("achieved")
        add_uat_note("what_worked", f"The persona reached authenticated UI: {SUMMARY['result_screen']}.")
    elif target_flow == FLOW_ONBOARDING_WELCOME:
        if "Welcome to SPIKE" not in current_xml:
            add_uat_note("friction_points", "Expected onboarding guidance was not present after login.")
            add_uat_note("why_it_matters", "A first-time player may land in the app without orientation or reassurance.")
            raise ProductError("Expected onboarding welcome screen after login, but it was not present")
        print(f"[{6+session_offset}/6] verify onboarding welcome content", flush=True)
        verify_onboarding_welcome(current_xml)
        if UAT_JOURNEY == "club_member_understand_my_club":
            capture_blocked_journey_evidence(UAT_JOURNEY, current_xml)
        elif UAT_JOURNEY in {"trainer_review_session_context", "organizer_create_session", "organizer_admin_control_center", "player_explore_platform", "trainer_explore_platform", "organizer_explore_platform"}:
            capture_blocked_journey_evidence(UAT_JOURNEY, current_xml)
        else:
            set_goal_outcome("achieved")
            add_uat_note("improvement_suggestions", "Next step: continue one journey deeper into Play discovery so orientation evidence turns into real in-app UAT.")
    elif target_flow == FLOW_GET_STARTED:
        if SUMMARY["result_screen"] != "onboarding":
            add_uat_note("friction_points", "The flow expected onboarding before the main-app handoff, but that context was missing.")
            raise ProductError("Expected onboarding screen before Go to Play flow")
        print(f"[{6+session_offset}/6] run onboarding Go to Play flow", flush=True)
        run_get_started_flow()
        if UAT_JOURNEY == "player_join_or_leave_session":
            blocker = "The Play entry handoff is the furthest reachable player surface today; session join/leave validation still needs a real session detail surface."
            set_journey_blocker(blocker)
            set_journey_evidence_level("play-entry-only")
            set_goal_outcome("not achieved")
            add_uat_note("friction_points", blocker)
            add_uat_note("why_it_matters", "Booking confidence depends on availability, waitlist state, and post-action confirmation that are not yet reachable in this path.")
            add_uat_note("improvement_suggestions", "Next extend the runner from Play into a real session card/detail before claiming booking UAT coverage.")
        else:
            set_goal_outcome("achieved")
            if UAT_JOURNEY == "player_discover_play_surface":
                add_uat_note("improvement_suggestions", "Next expand automation inside Play itself: confirm search, filters, and nearby discovery are understandable once the handoff works.")
    else:
        raise SetupError(f"Unsupported target flow: {target_flow}")

    SUMMARY["status"] = "pass"
    SUMMARY["classification"] = None
    SUMMARY["external_exit_code"] = EXIT_PASS
    write_summary()
    print(f"PASS: reached {SUMMARY['result_screen']}", flush=True)
    return EXIT_PASS


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["run", "preflight"], default="run")
    parser.add_argument(
        "--target-flow",
        choices=SUPPORTED_FLOWS,
        default=os.environ.get("SPIKE_SMOKE_TARGET", FLOW_LOGIN),
    )
    return parser.parse_args()


if __name__ == "__main__":
    exit_code = EXIT_PASS
    args = parse_args()
    SUMMARY["target_flow"] = args.target_flow
    try:
        if args.mode == "preflight":
            preflight()
            SUMMARY["status"] = "pass"
            SUMMARY["classification"] = None
            SUMMARY["external_exit_code"] = EXIT_PASS
            write_summary()
            print("PREFLIGHT_OK", flush=True)
        else:
            exit_code = run_smoke(args.target_flow)
    except SmokeError as exc:
        SUMMARY["status"] = "setup_fail" if exc.exit_code == EXIT_SETUP else "fail"
        SUMMARY["classification"] = exc.classification
        SUMMARY["error"] = str(exc)
        SUMMARY["external_exit_code"] = exc.exit_code
        set_goal_outcome("not achieved")
        add_uat_note("friction_points", str(exc))
        try:
            if SESSION_ID:
                xml = source()
                save_source("99-failure", xml)
                screenshot("99-failure")
        except Exception:
            pass
        write_summary()
        print(f"FAIL [{exc.classification}]: {exc}", flush=True)
        exit_code = exc.exit_code
    except Exception as exc:
        SUMMARY["status"] = "setup_fail"
        SUMMARY["classification"] = CLASS_INFRA
        SUMMARY["error"] = str(exc)
        SUMMARY["external_exit_code"] = EXIT_SETUP
        set_goal_outcome("not achieved")
        add_uat_note("friction_points", str(exc))
        try:
            if SESSION_ID:
                xml = source()
                save_source("99-failure", xml)
                screenshot("99-failure")
        except Exception:
            pass
        write_summary()
        print(f"FAIL [{CLASS_INFRA}]: {exc}", flush=True)
        exit_code = EXIT_SETUP
    finally:
        delete_session()
    sys.exit(exit_code)
