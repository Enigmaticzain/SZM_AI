"""Capability-gated task executor for the legacy LegendaryAI_Assistant prototype.

Security hardening (SZM_AI defensive security programme)
-------------------------------------------------------
The original executor ran commands through a shell and only
checked the first token, which allowed command injection through any argument.
This version:

* never uses a shell — commands are executed as an argv vector via
  ``subprocess.run(..., shell=False)``;
* validates every request against a deny-by-default capability gate that
  mirrors ``szm_ai.security.authorize_command`` (the shared SZM security
  architecture), so an untrusted command string can never reach the OS;
* refuses to execute model-generated Python unless the caller explicitly
  opts out of safe mode, so untrusted model responses cannot automatically
  run code.

The public API (``execute_command``, ``execute_python``, ``get_history``,
``ExecutionResult``, ``safe_mode``) is preserved.
"""

import os
import shlex
import subprocess
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ExecutionResult:
    success: bool
    output: str
    error: str
    exit_code: int
    execution_time: float


#: Deny-by-default capability policy. Programs not listed here are rejected.
#: Mirrors ``szm_ai.security.COMMAND_ALLOWLIST`` / ``COMMAND_DENYLIST``.
_ALLOWED_PROGRAMS = frozenset({
    "python", "python3", "ls", "cat", "echo", "mkdir", "grep", "find", "git",
    "test", "pwd", "head", "tail", "wc",
})
_DENIED_PROGRAMS = frozenset({
    "curl", "wget", "nc", "ncat", "socat", "eval", "node", "npm", "npx", "pip",
    "pip3", "ssh", "scp", "rsync", "base64", "openssl", "chmod", "chown", "sudo",
    "rm", "dd", "mkfs", "shutdown", "reboot", "bash", "sh", "powershell", "cmd",
})

# Prefer the shared, reviewed gate from the SZM AI security module so the two
# repositories do not drift. Fall back to an inline mirror if the module is not
# importable (the legacy prototype may run standalone).
try:  # pragma: no cover - import path depends on runtime layout
    from szm_ai.security import authorize_command as _shared_authorize_command
except Exception:  # pragma: no cover
    _shared_authorize_command = None


def _capability_gate(command: str) -> list[str]:
    """Return a list of reasons the command is denied (empty = allowed).

    Uses the shared SZM AI capability gate when available; otherwise applies the
    same deny-by-default policy inline.
    """
    if _shared_authorize_command is not None:
        decision = _shared_authorize_command(command, _ALLOWED_PROGRAMS, _DENIED_PROGRAMS)
        return decision.get("reasons", [])

    # Inline mirror of szm_ai.security.authorize_command.
    import re

    reasons: list[str] = []
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    for word in tokens:
        if os.path.basename(word.strip("(){};\"'")) in _DENIED_PROGRAMS:
            reasons.append(f"denied program present: {word}")
    # Leading program of the (single) command must be allowlisted.
    program = ""
    for word in tokens:
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", word):
            continue
        program = os.path.basename(word.strip("(){};"))
        break
    if program in _DENIED_PROGRAMS:
        reasons.append(f"command starts with denied program: {program}")
    elif program and program not in _ALLOWED_PROGRAMS:
        reasons.append(f"command starts unreviewed program: {program!r}")
    return reasons


class TaskExecutor:
    def __init__(self, safe_mode: bool = True):
        self.safe_mode = safe_mode
        self.execution_history: list[dict[str, Any]] = []

    def execute_command(self, command: str, cwd: Optional[str] = None,
                        timeout: int = 30) -> ExecutionResult:
        """Execute a command through the capability gate, never through a shell.

        In ``safe_mode`` the command must pass the deny-by-default capability
        gate. Execution uses an argv vector (``shell=False``) so argument
        contents can never be reinterpreted as shell syntax.
        """
        if self.safe_mode:
            reasons = _capability_gate(command)
            # Block inline interpreter code execution (python -c ...) in safe
            # mode: it is arbitrary code execution. Use execute_python() with
            # safe_mode=False only when an owner explicitly accepts the risk.
            try:
                argv_preview = shlex.split(command, posix=True)
            except ValueError:
                argv_preview = command.split()
            if argv_preview and os.path.basename(argv_preview[0]) in ("python", "python3") \
                    and "-c" in argv_preview:
                reasons.append("inline interpreter code execution (-c) is blocked in safe mode")
            if reasons:
                return ExecutionResult(
                    success=False,
                    output="",
                    error=f"Command blocked by capability gate: {'; '.join(reasons)} ({command})",
                    exit_code=1,
                    execution_time=0.0,
                )

        try:
            argv = shlex.split(command, posix=True)
        except ValueError as exc:
            return ExecutionResult(
                success=False, output="", error=f"command is not parseable: {exc}",
                exit_code=1, execution_time=0.0,
            )
        if not argv:
            return ExecutionResult(
                success=False, output="", error="empty command",
                exit_code=1, execution_time=0.0,
            )

        import time
        start = time.time()
        try:
            result = subprocess.run(
                argv,
                cwd=cwd or os.getcwd(),
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=False,  # never a shell: argv vector only
                check=False,
            )
        except subprocess.TimeoutExpired:
            return ExecutionResult(
                success=False, output="", error=f"Command timeout after {timeout}s",
                exit_code=-1, execution_time=timeout,
            )
        except (OSError, ValueError) as exc:
            return ExecutionResult(
                success=False, output="", error=str(exc),
                exit_code=-1, execution_time=time.time() - start,
            )

        exec_result = ExecutionResult(
            success=result.returncode == 0,
            output=(result.stdout or "")[:5000],
            error=(result.stderr or "")[:5000],
            exit_code=result.returncode,
            execution_time=time.time() - start,
        )
        self.execution_history.append({
            "command": command,
            "result": exec_result.__dict__,
            "cwd": cwd,
        })
        return exec_result

    def execute_python(self, code: str, cwd: Optional[str] = None) -> ExecutionResult:
        """Run Python source through the capability gate.

        Running model-generated Python is a privileged operation. It is refused
        while ``safe_mode`` is on (the default), so an untrusted model response
        can never automatically execute code. Callers who explicitly accept the
        risk may construct the executor with ``safe_mode=False``.
        """
        if self.safe_mode:
            return ExecutionResult(
                success=False,
                output="",
                error="executing model-generated Python is disabled in safe mode",
                exit_code=1,
                execution_time=0.0,
            )
        # safe_mode is off: the caller accepts the risk. Still use an argv
        # vector (no shell) so the code is passed as a single literal argument.
        return self._run_python(code, cwd)

    def _run_python(self, code: str, cwd: Optional[str]) -> ExecutionResult:
        import time
        import sys

        start = time.time()
        argv = [sys.executable or "python3", "-c", code]
        try:
            result = subprocess.run(
                argv, cwd=cwd or os.getcwd(), capture_output=True, text=True,
                timeout=30, shell=False, check=False,
            )
        except subprocess.TimeoutExpired:
            return ExecutionResult(
                success=False, output="", error="Python execution timeout",
                exit_code=-1, execution_time=30,
            )
        except (OSError, ValueError) as exc:
            return ExecutionResult(
                success=False, output="", error=str(exc),
                exit_code=-1, execution_time=time.time() - start,
            )
        exec_result = ExecutionResult(
            success=result.returncode == 0,
            output=(result.stdout or "")[:5000],
            error=(result.stderr or "")[:5000],
            exit_code=result.returncode,
            execution_time=time.time() - start,
        )
        self.execution_history.append({"command": "python -c <code>", "result": exec_result.__dict__, "cwd": cwd})
        return exec_result

    def get_history(self) -> list:
        return self.execution_history[-10:]
