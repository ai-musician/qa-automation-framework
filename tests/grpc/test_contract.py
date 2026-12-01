"""
Contract checks on grpc_api/users.proto. They need no server, so they also run where GRPC_TARGET is empty.

  - The generated Python code matches the .proto. Otherwise someone changed the .proto and forgot to regenerate, or
    edited the generated code by hand.
  - Existing field numbers and RPC signatures never change. On the wire a field is its number, not its name, so a
    renumbered field, or an old number reused for something else, silently breaks every client already deployed.
    Adding a field with a new number is safe and passes. (In a bigger project, `buf breaking` runs this kind of check
    against the main branch.)
"""
import subprocess
import sys
from pathlib import Path

import pytest

from grpc_api import users_pb2

pytestmark = pytest.mark.grpc

ROOT = Path(__file__).resolve().parents[2]
GENERATED = ["users_pb2.py", "users_pb2.pyi", "users_pb2_grpc.py"]
REGENERATE = "python -m grpc_tools.protoc -I . --python_out=. --pyi_out=. --grpc_python_out=. grpc_api/users.proto"

# What clients already depend on. Change these only on purpose, with a plan for the clients.
FIELDS = {
    "User": {"id": 1, "name": 2, "email": 3, "account_type": 4, "created_at": 5},
    "GetUserRequest": {"id": 1},
    "CreateUserRequest": {"name": 1, "email": 2, "account_type": 3},
    "ListTransactionsRequest": {"user_id": 1},
    "Transaction": {"id": 1, "user_id": 2, "amount_cents": 3, "type": 4, "recipient_id": 5, "status": 6,
                    "created_at": 7},
}
ENUM_VALUES = {"ACCOUNT_TYPE_UNSPECIFIED": 0, "ACCOUNT_TYPE_STANDARD": 1, "ACCOUNT_TYPE_PREMIUM": 2}
RPCS = {                                   # request, response, does the server stream?
    "GetUser": ("GetUserRequest", "User", False),
    "CreateUser": ("CreateUserRequest", "User", False),
    "ListTransactions": ("ListTransactionsRequest", "Transaction", True),
}


def test_generated_code_matches_the_proto(tmp_path):
    subprocess.run([sys.executable, "-m", "grpc_tools.protoc", "-I", str(ROOT),
                    f"--python_out={tmp_path}", f"--pyi_out={tmp_path}", f"--grpc_python_out={tmp_path}",
                    str(ROOT / "grpc_api" / "users.proto")], check=True, capture_output=True, text=True)

    stale = [name for name in GENERATED
             if (tmp_path / "grpc_api" / name).read_bytes() != (ROOT / "grpc_api" / name).read_bytes()]
    assert not stale, f"grpc_api/{', '.join(stale)} no longer match users.proto. Regenerate: {REGENERATE}"


@pytest.mark.parametrize("message", FIELDS)
def test_existing_field_numbers_never_change(message):
    actual = {field.number: field.name for field in users_pb2.DESCRIPTOR.message_types_by_name[message].fields}

    moved = {name: number for name, number in FIELDS[message].items() if actual.get(number) != name}
    assert not moved, (f"{message}: {moved} must keep these numbers; found {actual}. "
                       "Deployed clients read fields by number: add new fields with new numbers instead")


def test_enum_values_never_change():
    actual = {value.name: value.number for value in users_pb2.AccountType.DESCRIPTOR.values}
    assert {name: actual.get(name) for name in ENUM_VALUES} == ENUM_VALUES


def test_rpc_signatures_never_change():
    service = users_pb2.DESCRIPTOR.services_by_name["UserService"]
    actual = {m.name: (m.input_type.name, m.output_type.name, m.server_streaming) for m in service.methods}

    assert {rpc: actual.get(rpc) for rpc in RPCS} == RPCS, "an RPC was removed, or its types or streaming changed"
