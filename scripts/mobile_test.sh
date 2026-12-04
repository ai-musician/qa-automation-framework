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
# stops what this script started, and waits until it has exited: an emulator still shutting down looks like a
# connected device to the next run, which would then wait for it to boot
cleanup() { for pid in "${started[@]:-}"; do [ -n "$pid" ] && { kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null; } || true; done; }
trap cleanup EXIT

echo "== Building the app"
(cd mobile/android && ./gradlew --quiet assembleDebug)

if [ "$(adb get-state 2>/dev/null)" != "device" ]; then
  echo "== Starting emulator $AVD"
  emulator -avd "$AVD" -no-snapshot-save -no-audio -no-boot-anim ${EMULATOR_FLAGS:-} > reports/emulator.log 2>&1 &
  started+=($!)
fi
echo "== Waiting for Android to finish booting"
# up to 5 minutes; getprop fails while the device is missing or "offline", and the loop just tries again
for _ in $(seq 150); do
  [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ] && break
  sleep 2
done
[ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ] \
  || { echo "Android did not finish booting in 5 minutes (adb devices: $(adb devices | tail -n +2 | xargs))"; exit 1; }

# "Booted" isn't "ready": right after boot nothing has focus yet, and on a slow CI emulator a system dialog
# ("System UI isn't responding") can appear and cover the app in every test. So wait for the home screen,
# closing any such dialog, before the tests start. Up to 2 minutes; if it never comes, the tests say what's on screen.
echo "== Waiting for the home screen"
focus=""
for _ in $(seq 60); do
  focus=$(adb shell dumpsys window 2>/dev/null | grep -m1 mCurrentFocus | tr -d '\r' || true)
  case "$focus" in
    *"Not Responding"*)
      echo "  closing a dialog: ${focus##*=}"
      adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS > /dev/null 2>&1 || true
      adb shell input keyevent KEYCODE_HOME || true ;;
    *auncher*) break ;;                                       # Pixel Launcher or Launcher3: the home screen
    *) adb shell input keyevent KEYCODE_HOME || true ;;       # nothing yet, or another app: ask for home
  esac
  sleep 2
done
echo "  in front: ${focus##*=}"

# The network comes up ~10 s after boot, then switches once (mobile data, then Wi-Fi). A test that starts sooner sees
# "Can't reach the server". So wait until Android has a default network and it has stayed the same for ~6 s.
echo "== Waiting for the network"
net=""; same=0
for _ in $(seq 60); do
  now=$(adb shell dumpsys connectivity 2>/dev/null | grep -m1 'Active default network' | tr -d '\r' || true)
  now=${now##*: }
  if [ -n "$now" ] && [ "$now" != none ] && [ "$now" = "$net" ]; then same=$((same + 1)); else same=0; fi
  net=$now
  [ "$same" -ge 3 ] && break
  sleep 2
done
echo "  default network: ${net:-none}"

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
