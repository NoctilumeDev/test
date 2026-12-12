"""Validate v1/v2 contracts and keep the agreed checks fixed for each run."""
from __future__ import annotations

import copy
from pathlib import PurePosixPath, PureWindowsPath
import re
from typing import Any

from veritrail.acceptance_plan import RULE_OPERATORS
from veritrail.canonical import sha256_json

from .exchange import PROTOCOL


ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
OPERATORS = RULE_OPERATORS - {"exists"}
DOMAINS = {"ledger", "distributed", "compiler", "operating_system"}
KINDS = {"invariant", "closure", "precondition", "relation"}
FIELDS = {"schema_version", "id", "version", "goal", "scope", "assumptions", "exclusions",
          "controls", "open_questions", "artifact", "checks", "obligations"}


class ContractError(ValueError):
    """The contract or saved request cannot be used for this check."""


def _object(value: Any, fields: set[str], label: str) -> None:
    if not isinstance(value, dict) or set(value) != fields:
        raise ContractError(f"{label} must contain exactly: {', '.join(sorted(fields))}")


def _text(value: Any, label: str) -> None:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ContractError(f"{label} must be a non-empty string without NUL")


def _identifier(value: Any, label: str) -> None:
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise ContractError(f"{label} must be 1-64 lowercase letters, digits, '.', '_' or '-', starting with a letter or digit")


def _json(value: Any, label: str) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if isinstance(value, float):
        raise ContractError(f"{label}: floating-point literals are unsupported; use an explicit integer scale")
    if isinstance(value, list):
        for item in value:
            _json(item, label)
        return
    if isinstance(value, dict) and all(isinstance(key, str) for key in value):
        for item in value.values():
            _json(item, label)
        return
    raise ContractError(f"{label} must be JSON with string object keys")


def is_operand(value: Any) -> bool:
    return isinstance(value, dict) and set(value) == {"check", "path"}


def _operand(value: Any, check_ids: set[str], label: str) -> str:
    _object(value, {"check", "path"}, label)
    if not isinstance(value["check"], str) or value["check"] not in check_ids:
        raise ContractError(f"{label}.check must reference a declared check")
    pointer = value["path"]
    if (not isinstance(pointer, str) or not pointer.startswith("/facts/")
            or not pointer.split("/")[2] or re.search(r"~(?:[^01]|$)", pointer)):
        raise ContractError(f"{label}.path must be an RFC 6901 pointer under /facts/<topKey>")
    return value["check"]


def validate_command_shape(adapter: dict) -> None:
    """Legacy commands retain their four fields. The fifth opts in to a specific protocol."""
    fields = {"kind", "pack", "argv", "timeout_seconds"}
    if not isinstance(adapter, dict) or adapter.get("kind") != "command":
        raise ContractError("external observer requires a command adapter")
    if "protocol" in adapter:
        if adapter["protocol"] != PROTOCOL:
            raise ContractError("Unsupported checker protocol")
        fields.add("protocol")
    _object(adapter, fields, "command adapter")


def validate_contract(contract: dict) -> dict:
    """Check the contract's format and return a separate copy.

    Drafts may have open questions; make_plan/evaluate require answers first.
    This checks the written requirements. It cannot find every requirement the
    author left out.
    """
    if not isinstance(contract, dict) or type(contract.get("schema_version")) is not int \
            or contract["schema_version"] not in (1, 2):
        raise ContractError("schema_version must be integer 1 or 2")
    fields = FIELDS | {"experiments", "diagnoses", "claims"} if contract["schema_version"] == 2 else FIELDS
    _object(contract, fields, "contract")
    _json(contract, "contract")
    _identifier(contract["id"], "contract.id")
    if type(contract["version"]) is not int or contract["version"] <= 0:
        raise ContractError("version must be a positive integer")
    for field in ("goal", "scope"):
        _text(contract[field], field)
    for field in ("assumptions", "exclusions", "controls", "open_questions"):
        if not isinstance(contract[field], list):
            raise ContractError(f"{field} must be a list")
        for value in contract[field]:
            _text(value, field)
    _object(contract["artifact"], {"entrypoint"}, "artifact")
    entrypoint = contract["artifact"]["entrypoint"]
    _text(entrypoint, "artifact.entrypoint")
    if (PurePosixPath(entrypoint).is_absolute() or PureWindowsPath(entrypoint).drive
            or "\\" in entrypoint or ":" in entrypoint or any(part in ("", ".", "..") for part in entrypoint.split("/"))):
        raise ContractError("artifact.entrypoint must be a relative slash-separated path without traversal")
    checks = contract["checks"]
    if not isinstance(checks, list) or not checks:
        raise ContractError("checks must be a non-empty list")
    check_ids: set[str] = set()
    for check in checks:
        _object(check, {"id", "adapter"}, "check")
        _identifier(check["id"], "check.id")
        if check["id"] in check_ids:
            raise ContractError(f"duplicate check ID: {check['id']}")
        check_ids.add(check["id"])
        adapter = check["adapter"]
        if not isinstance(adapter, dict):
            raise ContractError("check.adapter must be an object")
        if adapter.get("kind") == "builtin":
            _object(adapter, {"kind", "domain"}, "builtin adapter")
            if not isinstance(adapter["domain"], str) or adapter["domain"] not in DOMAINS:
                raise ContractError("unknown builtin domain")
        elif adapter.get("kind") == "command":
            validate_command_shape(adapter)
            _text(adapter["pack"], "adapter.pack")
            if not (PurePosixPath(adapter["pack"]).is_absolute() or PureWindowsPath(adapter["pack"]).is_absolute()):
                raise ContractError("adapter.pack must be an operator-selected absolute path")
            if not isinstance(adapter["argv"], list) or any(not isinstance(value, str) or "\0" in value for value in adapter["argv"]):
                raise ContractError("adapter.argv must be a list of strings without NUL")
            timeout = adapter["timeout_seconds"]
            if type(timeout) is not int or not 1 <= timeout <= 86400:
                raise ContractError("adapter.timeout_seconds must be an integer from 1 to 86400")
        else:
            raise ContractError("adapter.kind must be builtin or command")
    obligations = contract["obligations"]
    if not isinstance(obligations, list) or not obligations:
        raise ContractError("obligations must declare a non-empty mandatory denominator")
    obligation_ids: set[str] = set()
    referenced: set[str] = set()
    kinds: set[str] = set()
    for obligation in obligations:
        _object(obligation, {"id", "kind", "statement", "left", "operator", "right"}, "obligation")
        _identifier(obligation["id"], "obligation.id")
        if obligation["id"] in obligation_ids:
            raise ContractError(f"duplicate obligation ID: {obligation['id']}")
        obligation_ids.add(obligation["id"])
        if not isinstance(obligation["kind"], str) or obligation["kind"] not in KINDS:
            raise ContractError("unknown obligation kind")
        kinds.add(obligation["kind"])
        _text(obligation["statement"], "obligation.statement")
        if obligation["operator"] == "exists":
            raise ContractError("exists is unsupported in v1: observe an explicit valid presence Boolean and compare it with eq")
        if not isinstance(obligation["operator"], str) or obligation["operator"] not in OPERATORS:
            raise ContractError("unsupported obligation operator")
        referenced.add(_operand(obligation["left"], check_ids, "obligation.left"))
        if is_operand(obligation["right"]):
            referenced.add(_operand(obligation["right"], check_ids, "obligation.right"))
        else:
            _json(obligation["right"], "obligation.right")
            # M reserves this exact object shape for its own evidence operands.
            if isinstance(obligation["right"], dict) and set(obligation["right"]) == {"requirement_id", "path"}:
                raise ContractError("right literal uses M's reserved operand shape")
    if not {"invariant", "closure"}.issubset(kinds):
        raise ContractError("at least one invariant and one closure obligation are required")
    if contract["schema_version"] == 2:
        from .method import validate_method
        referenced.update(validate_method(contract))
    if referenced != check_ids:
        raise ContractError("every declared check must be referenced by an obligation")
    return copy.deepcopy(contract)


def contract_digest(contract: dict) -> str:
    return sha256_json(validate_contract(contract))
