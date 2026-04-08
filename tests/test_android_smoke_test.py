from pathlib import Path
import importlib.util

import pytest


MODULE_PATH = Path("/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/android_smoke_test.py")
spec = importlib.util.spec_from_file_location("android_smoke_test", MODULE_PATH)
android_smoke_test = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(android_smoke_test)


SYSTEM_UI_DIALOG_XML = """<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>
<hierarchy>
  <android.widget.TextView text="System UI isn't responding" resource-id="android:id/alertTitle" />
  <android.widget.Button text="Close app" resource-id="android:id/aerr_close" />
  <android.widget.Button text="Wait" resource-id="android:id/aerr_wait" />
</hierarchy>
"""


ONBOARDING_XML = """<hierarchy>
  <android.widget.TextView text="Welcome to SPIKE" />
  <android.widget.TextView text="Recommended next steps" />
  <android.widget.Button text="Get Started" />
</hierarchy>
"""


def test_detect_android_blocking_dialog_finds_system_ui_anr():
    dialog = android_smoke_test.detect_android_blocking_dialog(SYSTEM_UI_DIALOG_XML)

    assert dialog == {
        "title": "System UI isn't responding",
        "wait_xpath": '//*[@resource-id="android:id/aerr_wait" or @text="Wait" or contains(@content-desc, "Wait")]',
    }


def test_detect_android_blocking_dialog_ignores_normal_onboarding_xml():
    assert android_smoke_test.detect_android_blocking_dialog(ONBOARDING_XML) is None


def test_recover_from_android_blocking_dialog_clicks_wait_and_reactivates(monkeypatch):
    events = []

    monkeypatch.setattr(android_smoke_test, "save_source", lambda name, xml: events.append(("save_source", name)))
    monkeypatch.setattr(android_smoke_test, "screenshot", lambda name: events.append(("screenshot", name)))
    monkeypatch.setattr(android_smoke_test, "record_step", lambda name, **extra: events.append(("record_step", name, extra)))
    monkeypatch.setattr(android_smoke_test, "find", lambda xpath: events.append(("find", xpath)) or "wait-button")
    monkeypatch.setattr(android_smoke_test, "click", lambda element_id: events.append(("click", element_id)))
    monkeypatch.setattr(android_smoke_test, "activate_app", lambda: events.append(("activate_app", None)))
    monkeypatch.setattr(android_smoke_test.time, "sleep", lambda seconds: events.append(("sleep", seconds)))

    recovered = android_smoke_test.recover_from_android_blocking_dialog(SYSTEM_UI_DIALOG_XML)

    assert recovered is True
    assert ("save_source", "00-android-blocking-dialog") in events
    assert ("screenshot", "00-android-blocking-dialog") in events
    assert ("click", "wait-button") in events
    assert ("activate_app", None) in events
    assert ("sleep", 5) in events


def test_wait_for_any_screen_recovers_once_and_then_returns_screen(monkeypatch):
    xml_sequence = iter([
        SYSTEM_UI_DIALOG_XML,
        ONBOARDING_XML,
    ])
    monkeypatch.setattr(android_smoke_test, "source", lambda: next(xml_sequence))
    monkeypatch.setattr(android_smoke_test, "recover_from_android_blocking_dialog", lambda xml: "isn't responding" in xml)
    monkeypatch.setattr(android_smoke_test.time, "sleep", lambda seconds: None)

    screen_name, xml = android_smoke_test.wait_for_any_screen(
        [("onboarding", ["Welcome to SPIKE", "Get Started"])], timeout=1
    )

    assert screen_name == "onboarding"
    assert "Welcome to SPIKE" in xml


def test_is_uiautomator2_infra_flake_detects_instrumentation_crash():
    assert android_smoke_test.is_uiautomator2_infra_flake(
        "HTTP 500: instrumentation process is not running (probably crashed)"
    ) is True


def test_bootstrap_session_retries_after_uiautomator2_crash(monkeypatch):
    events = []
    attempts = iter([
        android_smoke_test.SetupError(
            "HTTP 500 /source: cannot be proxied to UiAutomator2 server because the instrumentation process is not running"
        ),
        (android_smoke_test.APP_ID, "<hierarchy />", 2),
    ])

    def fake_create_session():
        outcome = next(attempts)
        if isinstance(outcome, Exception):
            raise outcome
        events.append(("create_session", outcome[2]))
        return "session-id"

    monkeypatch.setattr(android_smoke_test, "create_session", fake_create_session)
    monkeypatch.setattr(android_smoke_test, "activate_app", lambda: events.append(("activate_app", None)))
    monkeypatch.setattr(android_smoke_test, "current_package", lambda: android_smoke_test.APP_ID)
    monkeypatch.setattr(android_smoke_test, "source", lambda: "<hierarchy />")
    monkeypatch.setattr(android_smoke_test, "delete_session", lambda: events.append(("delete_session", None)))
    monkeypatch.setattr(android_smoke_test, "recover_uiautomator2_stack", lambda reason: events.append(("recover", reason)))
    monkeypatch.setattr(android_smoke_test, "record_step", lambda name, **extra: events.append((name, extra)))

    package_name, xml, attempt = android_smoke_test.bootstrap_session(max_attempts=2)

    assert package_name == android_smoke_test.APP_ID
    assert xml == "<hierarchy />"
    assert attempt == 2
    assert any(event[0] == "session_bootstrap_retry" for event in events)
    assert any(event[0] == "delete_session" for event in events)
    assert any(event[0] == "recover" for event in events)
