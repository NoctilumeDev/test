"""Run source provenance, unmodified upstream tests, and new host/domain tests."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1")
commands = [
    [sys.executable, "-B", "scripts/verify_upstream.py"],
    [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests/upstream/tests", "-t", "tests/upstream", "-v"],
    [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py", "-v"],
]
for command in commands:
    result = subprocess.run(command, cwd=ROOT, env=env)
    if result.returncode:
        raise SystemExit(result.returncode)

