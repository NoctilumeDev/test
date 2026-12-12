"""Read agent replies through a command interface; the host checks the result."""
from __future__ import annotations

import json
from pathlib import Path

from veritrail.canonical import sha256_json
from veritrail.errors import VeriTrailError
from veritrail.jsonio import read_stable_bytes

from . import exchange, processes
from .artifacts import checked_path


def verify_command_input(output: Path, request: dict) -> None:
    """The file argument and stdin must still contain the exact bytes sent by the host."""
    expected = (json.dumps(request, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    for name in ("request.json", "process/stdin.json"):
        actual = read_stable_bytes(checked_path(output / name), label=name, max_bytes=len(expected))
        if actual != expected:
            raise ValueError(f"Command input changed: {name}")


def agent_reply(request: dict, response: dict) -> dict:
    exchange.validate(response, event="agent_reply", parent=request)
    if response["data"]["action"] == "candidate" and response["missing"]:
        raise ValueError("Resolve missing information before submitting a candidate")
    return response["data"]


def invoke(spec: dict, request: dict, workspace: Path, output_dir: Path) -> dict:
    argv = processes.validate_argv(spec.get("argv"))
    timeout = processes.validate_timeout(spec.get("timeout_seconds"))
    workspace = Path(workspace).resolve(strict=True)
    if not workspace.is_dir():
        raise ValueError("workspace must be a directory")
    output = Path(output_dir).absolute()
    use_messages = "protocol" in spec
    if use_messages:
        if spec["protocol"] != exchange.PROTOCOL:
            raise ValueError("Unsupported agent protocol")
        if request.get("workspace") != str(workspace):
            raise ValueError("The order must refer to the agent's workspace")
        request = exchange.make(
            "assignment", task_id=request["task_id"], object_id=request["contract"]["id"], version=None,
            contract_sha256=sha256_json(request["contract"]), run_id=output.name, data={"order": request})
    output.mkdir(parents=True, exist_ok=False)
    output = output.resolve(strict=True)
    request_path, response_path = output / "request.json", output / "response.json"
    processes.write_json(request_path, request)
    command = processes.expand_argv(argv, {"python": processes.base_python(),
                                         "request": str(request_path), "response": str(response_path),
                                         "workspace": str(workspace)})
    process = processes.run(command, workspace, request, timeout, output / "process")
    result = {"action": "blocked", "reason": "agent command did not complete", "process": process}
    if use_messages:
        result["message"] = {"protocol": exchange.PROTOCOL, "request_sha256": request["sha256"],
                             "response_sha256": None}
    if process["status"] != "COMPLETED":
        result["reason"] = f"agent command {process['status']}: {process.get('reason', '')}"
        return result
    try:
        response = processes.read_json_object(response_path)
        if use_messages:
            verify_command_input(output, request)
            data = agent_reply(request, response)
            result["message"]["response_sha256"] = response["sha256"]
            return {**data, "process": process, "message": result["message"]}
        action = response.get("action")
        if action == "candidate":
            if set(response) != {"action"}:
                raise ValueError("candidate response only declares action; workspace is host-owned")
            return {"action": action, "process": process}
        if action == "ask":
            questions = response.get("questions")
            if set(response) != {"action", "questions"} or not isinstance(questions, list) or not questions \
                    or any(not isinstance(q, str) or not q.strip() for q in questions):
                raise ValueError("ask requires nonempty questions")
            return {"action": action, "questions": questions, "process": process}
        if action == "blocked":
            reason = response.get("reason")
            if set(response) != {"action", "reason"} or not isinstance(reason, str) or not reason.strip():
                raise ValueError("blocked requires a nonempty reason")
            return {"action": action, "reason": reason, "process": process}
        raise ValueError("unsupported agent action; self-declared done is not acceptance")
    except (OSError, ValueError, TypeError, RecursionError, VeriTrailError) as exc:
        result["reason"] = "invalid or missing agent response: " + str(exc)
        return result
