"""
Screen objects for the Android app (mobile/android): what a test does on each screen, in the user's words.

Every view the tests use has an Android resource id, so a locator is just its name: "amount" is
com.example.mockpayments:id/amount. No XPath, so a layout change doesn't break the tests.
"""
import time

from appium.webdriver.applicationstate import ApplicationState
from appium.webdriver.common.appiumby import AppiumBy
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.support.ui import WebDriverWait

PACKAGE = "com.example.mockpayments"
WAIT = 15            # seconds; covers an API call from the emulator
SCROLL_AFTER = 2     # seconds


def by_id(name: str) -> tuple[str, str]:
    return AppiumBy.ID, f"{PACKAGE}:id/{name}"


def in_foreground(driver) -> bool:
    """Is the app the one on screen? (Back from the first screen sends it to the background.)"""
    return driver.query_app_state(PACKAGE) == ApplicationState.RUNNING_IN_FOREGROUND


class Screen:
    anchor = ""          # a view only this screen has: creating the object waits for it, so a test knows where it is

    def __init__(self, driver):
        self.driver = driver
        self._scroll = "down"
        self.find(self.anchor)

    def _wait(self, condition, failure: str):
        try:
            return WebDriverWait(self.driver, WAIT, ignored_exceptions=[WebDriverException]).until(condition)
        except TimeoutException:
            raise AssertionError(f"{type(self).__name__}: {failure}") from None

    def find(self, name: str):
        """Waits for the view. A view off screen (in landscape, or below the keyboard) isn't in the hierarchy at all,
        so after SCROLL_AFTER seconds without it, each try scrolls a little first. Not sooner: a swipe takes ~2 s,
        and most waits are only for the API to answer."""
        started = time.monotonic()

        def displayed(d):
            elements = d.find_elements(*by_id(name))
            if elements and elements[0].is_displayed():
                return elements[0]
            if time.monotonic() - started > SCROLL_AFTER:
                self._scroll_a_little()
            return False
        return self._wait(displayed, f"'{name}' is not shown")

    def _scroll_a_little(self):
        """One swipe down the screen's scroll view; at the bottom, it turns and goes back up."""
        containers = self.driver.find_elements(AppiumBy.CLASS_NAME, "android.widget.ScrollView")
        if not containers:
            return
        can_go_on = self.driver.execute_script("mobile: scrollGesture", {
            "elementId": containers[0].id, "direction": self._scroll, "percent": 0.7})
        if not can_go_on:
            self._scroll = "up" if self._scroll == "down" else "down"

    def shown(self, name: str) -> bool:
        elements = self.driver.find_elements(*by_id(name))
        return bool(elements) and elements[0].is_displayed()

    def text(self, name: str, ignore: tuple[str, ...] = ()) -> str:
        """The view's text, once it has one (results and errors appear when the API answers)."""
        def has_text(d):
            text = self.find(name).text
            return text if text and text not in ignore else False
        return self._wait(has_text, f"'{name}' never showed any text")

    def type(self, name: str, text: str):
        field = self.find(name)
        field.clear()
        if text:
            field.send_keys(text)
        if self.driver.is_keyboard_shown():          # the keyboard can cover the button the test taps next
            self.driver.hide_keyboard()

    def tap(self, name: str):
        self.find(name).click()


class LoginScreen(Screen):
    anchor = "sign_in"

    def sign_in(self, api_key: str) -> "HomeScreen":
        self.type("api_key", api_key)
        self.tap("sign_in")
        return HomeScreen(self.driver)

    def sign_in_expecting_error(self, api_key: str) -> str:
        self.type("api_key", api_key)
        self.tap("sign_in")
        return self.text("login_error")


class HomeScreen(Screen):
    anchor = "welcome"

    def greeting(self) -> str:
        return self.text("welcome")

    def account(self) -> str:
        return self.text("account_type")

    def choose(self, tx_type: str):
        self.tap(f"type_{tx_type}")                  # type_transfer, type_deposit, type_withdrawal

    def fill(self, tx_type: str, amount: str, recipient: str | None = None):
        self.choose(tx_type)
        if recipient is not None:
            self.type("recipient_id", recipient)
        self.type("amount", amount)

    def send(self, tx_type: str, amount: str, recipient: str | None = None):
        self.fill(tx_type, amount, recipient)
        self.tap("send")

    def result(self) -> str:
        return self.text("tx_result")

    def error(self, field: str) -> str:
        """field: "amount", "recipient", or "tx" for the message under the button."""
        return self.text(f"{field}_error")

    def open_history(self) -> "HistoryScreen":
        self.tap("history")
        return HistoryScreen(self.driver)

    def sign_out(self) -> LoginScreen:
        self.tap("sign_out")
        return LoginScreen(self.driver)


class HistoryScreen(Screen):
    anchor = "history_count"

    def count(self) -> str:
        return self.text("history_count", ignore=("Loading…",))

    def rows(self) -> list[tuple[str, str, str]]:
        """(type, amount, status) for each row, top to bottom."""
        self.count()                                  # loaded
        return [tuple(row.find_element(*by_id(cell)).text for cell in ("tx_row_type", "tx_row_amount", "tx_row_status"))
                for row in self.driver.find_elements(*by_id("tx_row"))]
