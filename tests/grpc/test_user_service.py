"""
gRPC tests for UserService (grpc_api/users.proto): the same users and transactions as the REST API, over gRPC.

What changes from testing REST:
  - errors are gRPC status codes (NOT_FOUND, INVALID_ARGUMENT...), not HTTP statuses, and carry a message, not a body
  - the API key travels in metadata, not an HTTP header
  - ListTransactions is a server stream: the reply is many messages, and an error arrives while reading it
  - every call has a deadline (tests/grpc/conftest.py), so a hung server fails a test instead of hanging the run
  - the contract is the .proto file: tests/grpc/test_contract.py checks the generated code and the field numbers
"""
from datetime import datetime, timezone

import grpc
import pytest

from grpc_api import users_pb2
from utils.assertions import assert_grpc_error, assert_status
from utils.factories import make_deposit, make_user

pytestmark = pytest.mark.grpc

STANDARD, PREMIUM = users_pb2.ACCOUNT_TYPE_STANDARD, users_pb2.ACCOUNT_TYPE_PREMIUM
REST_ACCOUNT_TYPES = {"standard": STANDARD, "premium": PREMIUM}


def new_user_fields(**overrides) -> dict:
    """make_user() in the proto's field names: {"name", "email", "account_type"}."""
    user = make_user()
    return {"name": user["name"], "email": user["email"],
            "account_type": REST_ACCOUNT_TYPES[user["accountType"]]} | overrides


def instant(timestamp) -> datetime:
    """A protobuf Timestamp as a timezone-aware datetime, comparable with REST's '2026-10-17T12:00:00.000Z'."""
    return timestamp.ToDatetime(tzinfo=timezone.utc)


# ---------- unary calls ----------

def test_get_seed_user(grpc_user):
    user = grpc_user.get_user("123")

    assert (user.id, user.name, user.email, user.account_type) == ("123", "John Doe", "john@example.com", PREMIUM)
    assert instant(user.created_at) == datetime.fromisoformat("2026-10-17T12:00:00.000Z")


def test_create_user_then_get_it(grpc_user, grpc_new_user):
    fields = new_user_fields()
    created = grpc_new_user(**fields)

    assert created.id, "no id assigned"
    assert (created.name, created.email, created.account_type) == (fields["name"], fields["email"],
                                                                    fields["account_type"])
    assert grpc_user.get_user(created.id) == created           # protobuf messages compare field by field


@pytest.mark.negative
def test_get_unknown_user_returns_not_found(grpc_user):
    with pytest.raises(grpc.RpcError) as err:
        grpc_user.get_user("no-such-user")
    assert_grpc_error(err.value, grpc.StatusCode.NOT_FOUND, "no-such-user")


@pytest.mark.negative
@pytest.mark.parametrize("override, field", [
    ({"name": "A"}, "name"),                                   # under 2 characters
    ({"name": "Line\nbreak"}, "name"),
    ({"email": "not-an-email"}, "email"),
    ({"account_type": users_pb2.ACCOUNT_TYPE_UNSPECIFIED}, "account_type"),   # the proto3 default: field left out
], ids=["short-name", "control-char-in-name", "bad-email", "account-type-unspecified"])
def test_invalid_user_returns_invalid_argument(grpc_user, override, field):
    with pytest.raises(grpc.RpcError) as err:
        grpc_user.create_user(**new_user_fields(**override))
    assert_grpc_error(err.value, grpc.StatusCode.INVALID_ARGUMENT, f"{field}:")


@pytest.mark.negative
def test_duplicate_email_returns_already_exists(grpc_user, grpc_new_user):
    first = grpc_new_user(**new_user_fields())

    with pytest.raises(grpc.RpcError) as err:
        grpc_user.create_user(**new_user_fields(email=first.email.upper()))     # emails are case-insensitive
    assert_grpc_error(err.value, grpc.StatusCode.ALREADY_EXISTS)


# ---------- authentication: every RPC, not just one ----------

CALLS = {
    "GetUser": lambda client: client.get_user("123"),
    "CreateUser": lambda client: client.create_user(**new_user_fields()),
    "ListTransactions": lambda client: client.list_transactions("123"),
}


@pytest.mark.negative
@pytest.mark.auth
@pytest.mark.parametrize("api_key", [None, "wrong-key"], ids=["no-key", "wrong-key"])
@pytest.mark.parametrize("rpc", CALLS)
def test_every_rpc_needs_a_valid_api_key(grpc_as, rpc, api_key):
    with pytest.raises(grpc.RpcError) as err:
        CALLS[rpc](grpc_as(api_key))
    assert_grpc_error(err.value, grpc.StatusCode.UNAUTHENTICATED)


# ---------- server streaming ----------

def test_transactions_stream_in_order_with_exact_cents(grpc_admin, admin_api, fresh_user):
    amounts = [0.01, 19.99, 999_999.99]                         # smallest, a typical float trap, the largest allowed
    created = []
    for amount in amounts:
        res = admin_api.post("/api/transactions", make_deposit(userId=fresh_user["id"]) | {"amount": amount})
        assert_status(res, 201)
        created.append(res.json()["id"])

    stream = grpc_admin.list_transactions(fresh_user["id"])

    assert [tx.id for tx in stream] == created, "missing, extra or out-of-order messages"
    assert [tx.amount_cents for tx in stream] == [1, 1999, 99_999_999]
    assert {(tx.user_id, tx.type, tx.status) for tx in stream} == {(fresh_user["id"], "deposit", "completed")}


def test_user_without_transactions_gets_an_empty_stream(grpc_admin, fresh_user):
    assert grpc_admin.list_transactions(fresh_user["id"]) == []      # the stream ends cleanly with no messages


@pytest.mark.negative
def test_another_users_transactions_are_permission_denied(grpc_user):
    with pytest.raises(grpc.RpcError) as err:
        grpc_user.list_transactions("456")                      # the user key belongs to user 123
    assert_grpc_error(err.value, grpc.StatusCode.PERMISSION_DENIED)


@pytest.mark.negative
def test_permission_is_checked_before_the_user_exists(grpc_user):
    # PERMISSION_DENIED, not NOT_FOUND: otherwise a stranger could probe which user ids exist
    with pytest.raises(grpc.RpcError) as err:
        grpc_user.list_transactions("no-such-user")
    assert_grpc_error(err.value, grpc.StatusCode.PERMISSION_DENIED)


@pytest.mark.negative
def test_unknown_users_transactions_return_not_found(grpc_admin):
    with pytest.raises(grpc.RpcError) as err:
        grpc_admin.list_transactions("no-such-user")
    assert_grpc_error(err.value, grpc.StatusCode.NOT_FOUND)


# ---------- the same data over both protocols ----------

def test_user_created_over_rest_reads_the_same_over_grpc(grpc_user, fresh_user):
    user = grpc_user.get_user(fresh_user["id"])

    assert (user.name, user.email, user.account_type) == (
        fresh_user["name"], fresh_user["email"], REST_ACCOUNT_TYPES[fresh_user["accountType"]])
    assert instant(user.created_at) == datetime.fromisoformat(fresh_user["createdAt"])


def test_user_created_over_grpc_reads_the_same_over_rest(grpc_new_user, user_api):
    user = grpc_new_user(**new_user_fields())

    res = user_api.get(f"/api/users/{user.id}")

    assert_status(res, 200)
    rest = res.json()
    assert (rest["name"], rest["email"], REST_ACCOUNT_TYPES[rest["accountType"]]) == (
        user.name, user.email, user.account_type)
    assert datetime.fromisoformat(rest["createdAt"]) == instant(user.created_at)
