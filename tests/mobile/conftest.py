"""
Fixtures for the mobile tests: an Appium session on an Android device or emulator, the app started fresh for each
test, and a new customer with their own API key to sign in as.

Needs an Appium server (APPIUM_URL) with the UiAutomator2 driver, a device or emulator, and the app built:
scripts/mobile_test.sh does all three. The tests run one at a time: there is one device.
"""
import os
from pathlib import Path

import allure
import pytest
from appium import webdriver
from appium.options.android import UiAutomator2Options
from selenium.common.exceptions import WebDriverException

from tests.mobile.screens import PACKAGE, LoginScreen
from utils.assertions import assert_status
from utils.redact import add_secret

ROOT = Path(__file__).resolve().parents[2]
APPIUM_URL = os.getenv("APPIUM_URL", "http://127.0.0.1:4723")
APK = Path(os.getenv("MOBILE_APP", ROOT / "mobile/android/app/build/outputs/apk/debug/app-debug.apk"))
SCREENSHOTS = ROOT / "reports/artifacts/mobile"


@pytest.fixture(scope="session")
def driver():
    """One Appium session for the whole run: installing the app and starting UiAutomator2 takes ~10 s, once."""
    if not APK.exists():
        pytest.fail(f"No app at {APK}. Build it: (cd mobile/android && ./gradlew assembleDebug)", pytrace=False)
    options = UiAutomator2Options().load_capabilities({
        "platformName": "Android",
        "appium:automationName": "UiAutomator2",
        "appium:app": str(APK),
        "appium:enforceAppInstall": True,        # always the APK just built, even with the same version number
        "appium:autoGrantPermissions": True,
        "appium:disableWindowAnimation": True,   # fewer timing differences between runs
        "appium:newCommandTimeout": 120,
        "appium:uiautomator2ServerInstallTimeout": 120_000,   # first run on a fresh emulator is slow
        "appium:adbExecTimeout": 60_000,
    })
    if os.getenv("ANDROID_SERIAL"):              # several devices connected: which one
        options.udid = os.environ["ANDROID_SERIAL"]
    try:
        session = webdriver.Remote(APPIUM_URL, options=options)
    except WebDriverException as e:
        pytest.fail(f"Could not start an Appium session at {APPIUM_URL}: {e.msg}\n"
                    "Start Appium and an emulator, or run scripts/mobile_test.sh", pytrace=False)
    except Exception as e:                       # connection refused: no Appium server
        pytest.fail(f"No Appium server at {APPIUM_URL} ({type(e).__name__}). Run scripts/mobile_test.sh", pytrace=False)
    yield session
    session.quit()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Keeps each phase's result on the test, so the app fixture knows in teardown whether the test failed."""
    outcome = yield
    report = outcome.get_result()
    setattr(item, f"report_{report.when}", report)


@pytest.fixture
def app(driver, request) -> LoginScreen:
    """The app, started fresh at the sign-in screen. Stopping it ends its process, and the session it kept in memory."""
    if driver.orientation != "PORTRAIT":
        driver.orientation = "PORTRAIT"
    driver.terminate_app(PACKAGE)
    driver.activate_app(PACKAGE)
    try:
        screen = LoginScreen(driver)
    except AssertionError as e:                  # the app didn't come up: show what was on screen instead
        attach_failure(driver, request.node.name)
        raise AssertionError(f"{e} (in front: {driver.current_package}/{driver.current_activity})") from None
    yield screen

    report = getattr(request.node, "report_call", None)
    if report is not None and report.failed:
        attach_failure(driver, request.node.name)


def attach_failure(driver, test_name: str):
    """What the device showed when the test failed: a screenshot and the view hierarchy, in Allure and reports/."""
    try:
        png = driver.get_screenshot_as_png()
        allure.attach(png, name="screen", attachment_type=allure.attachment_type.PNG)
        allure.attach(driver.page_source, name="view hierarchy", attachment_type=allure.attachment_type.XML)
        SCREENSHOTS.mkdir(parents=True, exist_ok=True)
        (SCREENSHOTS / f"{test_name}.png".replace("/", "_")).write_bytes(png)
    except WebDriverException:
        pass                                     # the session itself is broken: the test's own error says why


@pytest.fixture
def mobile_user(fresh_user, admin_api) -> dict:
    """A new customer with their own API key. Each test signs in as someone with no transactions, so tests don't
    see each other's data. The key is masked in logs and reports, and stops working when fresh_user deletes the user."""
    res = admin_api.post(f"/api/users/{fresh_user['id']}/api-keys")
    assert_status(res, 201)
    api_key = res.json()["apiKey"]
    add_secret(api_key)
    return fresh_user | {"apiKey": api_key}
