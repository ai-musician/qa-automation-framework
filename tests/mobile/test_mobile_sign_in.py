"""Signing in and out of the Android app, and what happens to the session when the app leaves the screen."""
import pytest
from selenium.webdriver.support.ui import WebDriverWait

import config
from tests.mobile.screens import PACKAGE, HomeScreen, in_foreground

pytestmark = pytest.mark.mobile


def test_sign_in_shows_my_account(app, mobile_user):
    home = app.sign_in(mobile_user["apiKey"])

    assert home.greeting() == f"Hi, {mobile_user['name']}"
    assert home.account() == f"{mobile_user['accountType'].capitalize()} account · ID {mobile_user['id']}"


@pytest.mark.negative
@pytest.mark.auth
@pytest.mark.parametrize("api_key, message", [
    ("not-a-real-key", "Invalid API key"),           # the API's message, shown as is
    ("", "Enter your API key"),                      # checked in the app: no request sent
], ids=["wrong key", "empty"])
def test_bad_api_key_shows_an_error(app, api_key, message):
    assert app.sign_in_expecting_error(api_key) == message


@pytest.mark.negative
@pytest.mark.auth
def test_admin_key_is_refused(app):
    """The app is for customers: an admin key signs in at the API, but has no account of its own to show."""
    assert app.sign_in_expecting_error(config.env.admin_api_key) == "This app is for customers: use a customer API key"


def test_sign_out_leaves_nothing_to_go_back_to(app, mobile_user, driver):
    login = app.sign_in(mobile_user["apiKey"]).sign_out()
    assert login.shown("api_key")

    driver.back()                                    # Back from sign-in leaves the app, not back into the account
    WebDriverWait(driver, 5).until(lambda d: not in_foreground(d))


def test_back_from_home_leaves_the_app_still_signed_in(app, mobile_user, driver):
    app.sign_in(mobile_user["apiKey"])

    driver.back()                                    # Home replaced sign-in: Back leaves the app
    WebDriverWait(driver, 5).until(lambda d: not in_foreground(d))
    driver.activate_app(PACKAGE)

    assert HomeScreen(driver).greeting() == f"Hi, {mobile_user['name']}"


def test_still_signed_in_after_the_app_was_in_the_background(app, mobile_user, driver):
    app.sign_in(mobile_user["apiKey"])

    driver.background_app(3)                         # home button, wait 3 s, back to the app

    assert HomeScreen(driver).greeting() == f"Hi, {mobile_user['name']}"
