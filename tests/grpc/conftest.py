"""
Fixtures for the gRPC tests: a channel to the API's gRPC port, and clients that call UserService as a given caller.

GRPC_TARGET (config.py) says where that port is. When it's empty these tests skip themselves, the way tests/db does
without DATABASE_URL: the AWS QA environment opens only the REST port.
"""
import logging

import allure
import grpc
import pytest
from google.protobuf import text_format

import config as settings
from conftest import ADMIN_API_KEY, API_KEY
from grpc_api import users_pb2, users_pb2_grpc
from utils.redact import redact, redact_headers

log = logging.getLogger("api")

DEADLINE = 5     # seconds. Every call gets one: without it, a hung server would hang the whole test run


class GrpcClient:
    """Calls UserService as one caller (an API key, or none) and logs every call to api.log and the Allure report,
    with the key masked, the same way the REST Client does (conftest.py)."""

    def __init__(self, channel, api_key=None):
        self.stub = users_pb2_grpc.UserServiceStub(channel)
        self.metadata = [("authorization", f"Bearer {api_key}")] if api_key else []

    def _call(self, method, request, send):
        try:
            response = send()
        except grpc.RpcError as err:
            self._log(method, request, f"{err.code().name}: {err.details()}", "")
            raise
        messages = response if isinstance(response, list) else [response]      # a stream is a list of messages
        shown = "\n".join(text_format.MessageToString(m, as_one_line=True) for m in messages)[:500]
        self._log(method, request, "OK", f"{len(messages)} message(s)\n{shown}")
        return response

    def _log(self, method, request, outcome, response):
        metadata = redact_headers(dict(self.metadata)) or "(none)"
        request, response = redact(text_format.MessageToString(request, as_one_line=True)), redact(response)
        log.info("gRPC %s -> %s\n  metadata: %s\n  request:  %s\n  response: %s",
                 method, outcome, metadata, request, response)
        allure.attach(f"gRPC {method} -> {outcome}\n\nMetadata:\n{metadata}\n\nRequest:\n{request}\n\n"
                      f"Response:\n{response}",
                      name=f"gRPC {method} -> {outcome.split(':')[0]}", attachment_type=allure.attachment_type.TEXT)

    def get_user(self, user_id):
        request = users_pb2.GetUserRequest(id=user_id)
        return self._call("GetUser", request,
                          lambda: self.stub.GetUser(request, metadata=self.metadata, timeout=DEADLINE))

    def create_user(self, **fields):
        request = users_pb2.CreateUserRequest(**fields)
        return self._call("CreateUser", request,
                          lambda: self.stub.CreateUser(request, metadata=self.metadata, timeout=DEADLINE))

    def list_transactions(self, user_id):
        """The whole server stream as a list. A stream reports its error while it's being read, so list() raises it."""
        request = users_pb2.ListTransactionsRequest(user_id=user_id)
        return self._call("ListTransactions", request,
                          lambda: list(self.stub.ListTransactions(request, metadata=self.metadata, timeout=DEADLINE)))


@pytest.fixture(scope="session")
def grpc_channel():
    """One channel per test process: gRPC channels are meant to be long-lived and shared (HTTP/2, one connection)."""
    target = settings.env.grpc_target
    if not target:
        pytest.skip("no gRPC target: GRPC_TARGET is empty (this API's gRPC port isn't reachable here)")
    with grpc.insecure_channel(target) as channel:
        try:
            grpc.channel_ready_future(channel).result(timeout=10)
        except grpc.FutureTimeoutError:
            pytest.fail(f"nothing answers gRPC at {target} (GRPC_TARGET)")
        yield channel


@pytest.fixture
def grpc_user(grpc_channel):
    """Calls as a normal user: the seed user 123."""
    return GrpcClient(grpc_channel, API_KEY)


@pytest.fixture
def grpc_admin(grpc_channel):
    return GrpcClient(grpc_channel, ADMIN_API_KEY)


@pytest.fixture
def grpc_as(grpc_channel):
    """A client for any API key, or none (grpc_as(None)): for the UNAUTHENTICATED cases."""
    return lambda api_key: GrpcClient(grpc_channel, api_key)


@pytest.fixture
def grpc_new_user(grpc_user, admin_api):
    """A user created over gRPC, deleted afterwards over REST (gRPC has no DeleteUser), so shared environments stay clean."""
    created = []

    def create(**fields):
        user = grpc_user.create_user(**fields)
        created.append(user.id)
        return user

    yield create
    for user_id in created:
        admin_api.delete(f"/api/users/{user_id}")        # 404 is fine: the test may have deleted it already
