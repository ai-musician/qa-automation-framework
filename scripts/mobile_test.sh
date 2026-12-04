#!/usr/bin/env bash
# The Android app tests (tests/mobile), from nothing to results:
#   1. builds the app (mobile/android)
#   2. starts the emulator, unless a device or emulator is already connected (CI starts its own)
#   3. starts Appium, unless one is already running at APPIUM_URL
#   4. runs pytest -m mobile; the mock server is started by the root conftest.py, as for the other tests
# Extra arguments go to pytest: scripts/mobile_test.sh -k rotation
#
# Settings: AVD (the emulator to start), APPIUM_URL, ANDROID_HOME, JAVA_HOME (17+)
# Typed text is masked in reports/appium.log (mobile/appium-log-filters.json): the tests type API keys.
set -euo pipefail
cd "$(dirname "$0")/.."

AVD=${AVD:-mock_payments_api35}
APPIUM_URL=${APPIUM_URL:-http://127.0.0.1:4723}
export APPIUM_URL
if [ -z "${ANDROID_HOME:-}" ]; then
  for sdk in "$HOME/Library/Android/sdk" /opt/homebrew/share/android-commandlinetools "$HOME/Android/Sdk"; do
    [ -d "$sdk/platform-tools" ] && export ANDROID_HOME="$sdk" && break
  done
fi
: "${ANDROID_HOME:?set ANDROID_HOME to your Android SDK}"
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
if [ -z "${JAVA_HOME:-}" ] && [ -d /opt/homebrew/opt/openjdk@17 ]; then
  export JAVA_HOME=/opt/homebrew/opt/openjdk@17/libexec/openjdk.jdk/Contents/Home
fi
PYTHON=python
[ -x .venv/bin/python ] && PYTHON=.venv/bin/python
mkdir -p reports
started=()
cleanup() { for pid in "${started[@]:-}"; do [ -n "$pid" ] && kill "$pid" 2>/dev/null || true; done; }
trap cleanup EXIT

echo "== Building the app"
(cd mobile/android && ./gradlew --quiet assembleDebug)

if [ "$(adb get-state 2>/dev/null)" != "device" ]; then
  echo "== Starting emulator $AVD"
  emulator -avd "$AVD" -no-snapshot-save -no-audio -no-boot-anim ${EMULATOR_FLAGS:-} > reports/emulator.log 2>&1 &
  started+=($!)
  adb wait-for-device
fi
echo "== Waiting for Android to finish booting"
adb wait-for-device       # also waits out "device offline" while the adb server (re)connects
until [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ]; do sleep 2; done
# what's in front now: a system dialog ("isn't responding") here would cover the app in every test
adb shell dumpsys window | grep -m1 mCurrentFocus || true

if ! curl -sf "$APPIUM_URL/status" > /dev/null; then
  echo "== Starting Appium"
  port=${APPIUM_URL##*:}
  appium --port "${port%%/*}" --log reports/appium.log --log-filters mobile/appium-log-filters.json --log-no-colors > /dev/null 2>&1 &
  started+=($!)
  for _ in $(seq 60); do curl -sf "$APPIUM_URL/status" > /dev/null && break; sleep 1; done
  curl -sf "$APPIUM_URL/status" > /dev/null || { echo "Appium did not start: see reports/appium.log"; exit 1; }
fi

echo "== Running the mobile tests"
status=0
"$PYTHON" -m pytest -m mobile tests/mobile "$@" || status=$?
if [ "$status" != 0 ]; then
  # crashes and "not responding" dialogs, from Android's own log; only these tags, so nothing the tests typed
  adb logcat -d -v time -s AndroidRuntime:E ActivityManager:* ActivityTaskManager:* > reports/logcat.txt 2>&1 || true
  echo "Android's log of crashes and app starts: reports/logcat.txt"
fi
exit "$status"
