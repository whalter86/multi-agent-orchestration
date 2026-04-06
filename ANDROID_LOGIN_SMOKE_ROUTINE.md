# Android Native Smoke Routine

Purpose: keep one fast native emulator/app auth smoke in the Spike operating loop. Local web deployment/browser testing is discontinued.

## Canonical entrypoints
- Build gate for agent use: `/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/ensure_latest_native_android_build.sh`
- Gate state: `/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/state/android_native_build_state.json`
- Smoke runner: `/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/run_android_login_smoke.sh`
- Preflight: `/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/check_android_smoke_env.sh`
- Python smoke engine: `/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/android_smoke_test.py`
- Setup doc: `/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/ANDROID_NATIVE_SMOKE_SETUP.md`

## Supported flows
1. `login`
   - pass when auth reaches authenticated UI
   - current acceptable success endpoint: onboarding welcome or Play tab
2. `login_then_onboarding_welcome`
   - pass only if login reaches the onboarding welcome/checklist screen
   - require visible `Recommended next steps`, `Complete your profile`, `Discover courts and sessions`, `Join or create your club`, and `Go to Play`
   - now also supports partial-evidence journey reporting for blocked native paths such as `club_member_understand_my_club`
3. `login_then_get_started`
   - pass only if onboarding `Go to Play` reaches Play tab
   - when Play is reached, runner now verifies core discovery signals (`Play`, `Find a court or session`)
   - keep as secondary/expansion coverage until it is consistently green

The primary reusable post-login User Agent/UAT path is now `login_then_onboarding_welcome`.

Examples:
```bash
SPIKE_SMOKE_TARGET=login_then_onboarding_welcome \
/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/run_android_login_smoke.sh

/home/whalter86/.openclaw/workspace/orchestration/spike-multi-agent/run_android_native_user_flow.sh login_then_onboarding_welcome
```

## Preflight coverage
The dedicated preflight checks, in order:
- Android SDK env present
- required commands available (`python3`, `curl`, `adb`)
- smoke credentials available
- Appium reachable and ready
- target device reachable in adb
- Spike app package installed on target device
- Appium session can activate Spike and land on a known smoke screen

## Exit codes
- `0` = PASS
- `1` = reproducible smoke failure (`product/auth-regression` or `test-harness/selector-wait`)
- `2` = setup/infrastructure/preflight failure (`infra/appium-emulator-env`)

## Stable evidence paths
- latest bundle: `/home/whalter86/.openclaw/workspace/smoke-reports/android/latest`
- latest summary: `/home/whalter86/.openclaw/workspace/smoke-reports/android/LATEST_SUMMARY.json`

Each run also writes a timestamped bundle under:
- `/home/whalter86/.openclaw/workspace/smoke-reports/android/run-<timestamp>/`

## Handling rules
- Native-only path; no browser fallback.
- For agent/UAT work, use the build gate first; use the raw smoke runner directly only for debugging/manual smoke.
- The gate compares current default-mainline SHA against `last_validated_main_sha` and rebuilds only when SHA changed.
- If the build is already current but the requested target flow has not yet been validated on that build, the gate reruns smoke for that flow without rebuilding.
- If the current mainline SHA is not validated, do not claim fresh native validation from an older smoke artifact.
- Do not leak credentials in logs or handoffs.
- Use latest summary/bundle as evidence source.
- If preflight fails, fix environment before treating it as product regression.
