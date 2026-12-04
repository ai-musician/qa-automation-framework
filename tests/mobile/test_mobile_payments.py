"""
Sending money and reading the history in the Android app. What the app shows is checked against what the API stored,
so a test catches the app showing success for a payment that was never saved.
"""
import pytest

from tests.mobile.screens import HomeScreen
from utils.factories import RECIPIENT_ID

pytestmark = pytest.mark.mobile


def saved(admin_api, user_id) -> list[dict]:
    """The user's transactions, as the API stored them."""
    return admin_api.get(f"/api/transactions/{user_id}").json()["transactions"]


def test_deposit_is_shown_and_saved(app, mobile_user, admin_api):
    home = app.sign_in(mobile_user["apiKey"])

    home.send("deposit", "25.50")

    assert home.result() == "Transaction completed: deposit of $25.50"
    [tx] = saved(admin_api, mobile_user["id"])
    assert (tx["type"], tx["amount"], tx["status"]) == ("deposit", 25.5, "completed")


def test_transfer_to_another_user(app, mobile_user, admin_api):
    home = app.sign_in(mobile_user["apiKey"])

    home.send("transfer", "10", recipient=RECIPIENT_ID)

    assert home.result() == "Transaction completed: transfer of $10.00"
    [tx] = saved(admin_api, mobile_user["id"])
    assert (tx["type"], tx["amount"], tx["recipientId"]) == ("transfer", 10, RECIPIENT_ID)


def test_recipient_field_is_only_for_transfers(app, mobile_user):
    home = app.sign_in(mobile_user["apiKey"])
    assert home.shown("recipient_id")                # transfer is selected first

    home.choose("deposit")
    assert not home.shown("recipient_id")

    home.choose("transfer")
    assert home.shown("recipient_id")


@pytest.mark.negative
@pytest.mark.parametrize("amount, message", [
    ("-5", "amount must be greater than 0"),
    ("0", "amount must be greater than 0"),
    ("12.345", "amount must have at most 2 decimal places"),
    ("1000001", "amount must be at most 1,000,000"),
    ("", "amount must be a number"),
], ids=["negative", "zero", "3 decimals", "over the limit", "empty"])
def test_invalid_amount_is_shown_and_nothing_is_saved(app, mobile_user, admin_api, amount, message):
    home = app.sign_in(mobile_user["apiKey"])

    home.send("deposit", amount)

    assert home.error("amount") == message           # under the field it belongs to
    assert home.error("tx") == "Request validation failed"
    assert saved(admin_api, mobile_user["id"]) == []


@pytest.mark.negative
@pytest.mark.parametrize("recipient, field, message", [
    ("", "recipient", "recipientId is required for transfers"),
    ("no-such-user", "tx", "Recipient no-such-user not found"),
], ids=["missing", "unknown"])
def test_transfer_to_a_bad_recipient_is_refused(app, mobile_user, admin_api, recipient, field, message):
    home = app.sign_in(mobile_user["apiKey"])

    home.send("transfer", "5", recipient=recipient)

    assert home.error(field) == message
    assert saved(admin_api, mobile_user["id"]) == []


def test_history_lists_my_transactions_newest_first(app, mobile_user, admin_api):
    # set up through the API: quicker than tapping, and the test is about the history screen
    for tx in ({"type": "deposit", "amount": 100},
               {"type": "withdrawal", "amount": 30.25},
               {"type": "transfer", "amount": 5, "recipientId": RECIPIENT_ID}):
        assert admin_api.post("/api/transactions", {"userId": mobile_user["id"], **tx}).status_code == 201

    history = app.sign_in(mobile_user["apiKey"]).open_history()

    assert history.count() == "3 transactions"
    assert history.rows() == [
        (f"transfer to {RECIPIENT_ID}", "$5.00", "completed"),
        ("withdrawal", "$30.25", "completed"),
        ("deposit", "$100.00", "completed"),
    ]


def test_history_of_a_new_customer_is_empty(app, mobile_user):
    history = app.sign_in(mobile_user["apiKey"]).open_history()

    assert history.count() == "No transactions yet"
    assert history.rows() == []


def test_payment_being_typed_survives_rotation(app, mobile_user, driver):
    """Rotating the phone recreates the screen: what was typed and chosen must still be there."""
    home = app.sign_in(mobile_user["apiKey"])
    home.fill("withdrawal", "42.10")

    driver.orientation = "LANDSCAPE"
    home = HomeScreen(driver)
    assert home.find("amount").text == "42.10"
    assert not home.shown("recipient_id")            # still a withdrawal

    home.tap("send")
    assert home.result() == "Transaction completed: withdrawal of $42.10"

    driver.orientation = "PORTRAIT"                  # ... and the result survives the next rotation
    assert HomeScreen(driver).result() == "Transaction completed: withdrawal of $42.10"
