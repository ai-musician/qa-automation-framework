"""
The gRPC side of the mock API: UserService from grpc_api/users.proto, on GRPC_PORT (default 50052; not the usual
50051, which local tools such as Multipass often hold).

It runs in the same process as the REST API (mock_server/app.py starts it) and uses the same store, API keys and
validation, so a user created over REST can be read over gRPC and the other way round, in memory or on Postgres.

    GetUser            unary           NOT_FOUND
    CreateUser         unary           INVALID_ARGUMENT (the message names the field), ALREADY_EXISTS
    ListTransactions   server stream   PERMISSION_DENIED, NOT_FOUND
    every call                         UNAUTHENTICATED without a valid API key (metadata: authorization: Bearer <key>)

No TLS: the mock only listens on a private network (Docker, Kubernetes) or this machine. A real service would use TLS,
or mTLS between services.
"""
from concurrent import futures
from datetime import datetime
from decimal import Decimal
import uuid

import grpc
from google.protobuf.timestamp_pb2 import Timestamp

from grpc_api import users_pb2, users_pb2_grpc
from mock_server.store import EmailTaken

ACCOUNT_TYPES = {users_pb2.ACCOUNT_TYPE_STANDARD: "standard", users_pb2.ACCOUNT_TYPE_PREMIUM: "premium"}
PROTO_ACCOUNT_TYPES = {name: number for number, name in ACCOUNT_TYPES.items()}
# the REST field names validate_user() reports -> the field names in users.proto
PROTO_FIELDS = {"name": "name", "email": "email", "accountType": "account_type"}


def timestamp(iso: str) -> Timestamp:
    """'2026-10-17T12:00:00.000Z', as the store keeps it -> a protobuf Timestamp."""
    ts = Timestamp()
    ts.FromDatetime(datetime.fromisoformat(iso))
    return ts


class UserService(users_pb2_grpc.UserServiceServicer):
    # The REST app passes in what it shares, instead of this module importing mock_server.app: run as
    # `python -m mock_server.app`, that module is __main__, and importing it again would create a second store and a
    # second set of API keys that the REST side never sees.
    def __init__(self, db, api_keys, validate_user, now):
        self.db, self.api_keys, self.validate_user, self.now = db, api_keys, validate_user, now

    def _caller(self, context) -> dict:
        """The caller the metadata's API key belongs to; without a valid key the call ends with UNAUTHENTICATED."""
        metadata = dict(context.invocation_metadata())
        caller = self.api_keys.get(metadata.get("authorization", "").removeprefix("Bearer "))
        if caller is None:
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing or invalid API key")
        return caller

    @staticmethod
    def _user(user: dict) -> users_pb2.User:
        return users_pb2.User(id=user["id"], name=user["name"], email=user["email"],
                              account_type=PROTO_ACCOUNT_TYPES[user["accountType"]],
                              created_at=timestamp(user["createdAt"]))

    @staticmethod
    def _transaction(tx: dict) -> users_pb2.Transaction:
        return users_pb2.Transaction(
            id=tx["id"], user_id=tx["userId"],
            amount_cents=int(Decimal(str(tx["amount"])) * 100),    # exact: amounts have at most 2 decimal places
            type=tx["type"], recipient_id=tx["recipientId"] or "", status=tx["status"],
            created_at=timestamp(tx["createdAt"]))

    def GetUser(self, request, context):
        self._caller(context)
        user = self.db.get_user(request.id)
        if user is None:
            context.abort(grpc.StatusCode.NOT_FOUND, f"user {request.id} not found")
        return self._user(user)

    def CreateUser(self, request, context):
        self._caller(context)
        fields = {"name": request.name, "email": request.email,
                  "accountType": ACCOUNT_TYPES.get(request.account_type)}     # UNSPECIFIED -> None -> invalid
        problems = self.validate_user(fields)                                  # the same rules as REST
        if problems:
            if "accountType" in problems:
                problems["accountType"] = "must be ACCOUNT_TYPE_STANDARD or ACCOUNT_TYPE_PREMIUM"
            context.abort(grpc.StatusCode.INVALID_ARGUMENT,
                          "; ".join(f"{PROTO_FIELDS[field]}: {problem}" for field, problem in sorted(problems.items())))
        user = {"id": str(uuid.uuid4()), "name": request.name.strip(), "email": request.email,
                "accountType": fields["accountType"], "createdAt": self.now()}
        try:
            self.db.add_user(user)
        except EmailTaken:                                                     # case-insensitive, as in REST
            context.abort(grpc.StatusCode.ALREADY_EXISTS, "a user with this email already exists")
        return self._user(user)

    def ListTransactions(self, request, context):
        caller = self._caller(context)
        # authorization before the lookup, as in REST: a NOT_FOUND must not tell a stranger who exists
        if caller["role"] != "admin" and caller["userId"] != request.user_id:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "you can only list your own transactions")
        if self.db.get_user(request.user_id) is None:
            context.abort(grpc.StatusCode.NOT_FOUND, f"user {request.user_id} not found")
        for tx in self.db.transactions_for(request.user_id):                   # oldest first
            yield self._transaction(tx)


def serve(host: str, port: int, **shared) -> grpc.Server:
    """Starts UserService in background threads and returns at once; the REST server then runs in the main thread."""
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=16))
    users_pb2_grpc.add_UserServiceServicer_to_server(UserService(**shared), server)
    server.add_insecure_port(f"{host}:{port}")
    server.start()
    return server
