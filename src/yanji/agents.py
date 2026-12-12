"""Read agent replies through a command interface; the host checks the result."""
from __future__ import annotations

from pathlib import Path

from . import processes


def invoke(spec: dict, request: dict, workspace: Path, output_dir: Path) -> dict:
    argv = processes.validate_argv(spec.get("argv"))
    timeout = processes.validate_timeout(spec.get("timeout_seconds"))
    workspace = Path(workspace).resolve(strict=True)
    if not workspace.is_dir():
        raise ValueError("workspace must be a directory")
    output = Path(output_dir).absolute()
    output.mkdir(parents=True, exist_ok=False)
    output = output.resolve(strict=True)
    request_path, response_path = output / "request.json", output / "response.json"
    processes.write_json(request_path, request)
    command = processes.expand_argv(argv, {"python": processes.base_python(),
                                         "request": str(request_path), "response": str(response_path),
                                         "workspace": str(workspace)})
    process = processes.run(command, workspace, request, timeout, output / "process")
    result = {"action": "blocked", "reason": "agent command did not complete", "process": process}
    if process["status"] != "COMPLETED":
        result["reason"] = f"agent command {process['status']}: {process.get('reason', '')}"
        return result
    try:
        response = processes.read_json_object(response_path)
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
    except (OSError, ValueError, UnicodeError) as exc:
        result["reason"] = "invalid or missing agent response: " + str(exc)
        return result
