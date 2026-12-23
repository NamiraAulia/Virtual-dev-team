from __future__ import annotations

"""
Sandbox Test Runner Gate (Level 5 Autonomous Verification).

Applies a proposed PatchSet inside an isolated temporary directory (never mutating
the live workspace) and executes a deterministic test command (`unittest`, `pytest`,
or `npm test`) with strict timeout bounds.

Returns structured telemetry (`SandboxTestResult`) that can be attached to
`verification_breakdown` and fed back into `PatchGeneratorUseCase` for
bounded self-repair loops.
"""

import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from app.domain.patch import PatchSet

logger = logging.getLogger(__name__)

DEFAULT_IGNORE_DIRS = (".git", "venv", ".venv", "node_modules", "__pycache__", ".pytest_cache")


@dataclass
class SandboxTestResult:
    """Structured result of applying a PatchSet in a sandbox and running tests."""

    passed: bool
    stage: str  # "completed" | "apply_patch" | "timeout" | "skipped"
    status: str = ""  # "passed" | "failed" | "timeout" | "infra_error"
    exit_code: int = 0
    command: list[str] = field(default_factory=list)
    duration_ms: float = 0.0
    applied_files: list[str] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    error_summary: str | None = None

    def __post_init__(self) -> None:
        if not self.status:
            if self.passed:
                self.status = "passed"
            elif self.stage == "timeout":
                self.status = "timeout"
            elif self.stage == "skipped":
                self.status = "infra_error"
            else:
                self.status = "failed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "stage": self.stage,
            "status": self.status,
            "exit_code": self.exit_code,
            "command": self.command,
            "duration_ms": round(self.duration_ms, 1),
            "applied_files": self.applied_files,
            "error_summary": self.error_summary,
        }


def _safe_copy_workspace(src_dir: Path, dst_dir: Path) -> None:
    """Copy workspace into temp sandbox while skipping heavy/irrelevant directories."""
    def _ignore(directory: str, names: list[str]) -> set[str]:
        return {name for name in names if name in DEFAULT_IGNORE_DIRS}

    shutil.copytree(src_dir, dst_dir, dirs_exist_ok=True, ignore=_ignore)


def _apply_patch_set_to_dir(patch_set: PatchSet, sandbox_dir: Path) -> tuple[bool, list[str], str | None]:
    """Apply all PatchActions in memory/disk inside sandbox_dir without touching source repo."""
    applied_files: list[str] = []
    sandbox_root = sandbox_dir.resolve()

    for action in patch_set.actions:
        rel_path = action.file_path.lstrip("/")
        target_path = (sandbox_root / rel_path).resolve()

        # Prevent path traversal outside sandbox_dir
        if not str(target_path).startswith(str(sandbox_root)):
            return False, applied_files, f"Path traversal blocked for '{action.file_path}'."

        if target_path.exists():
            original = target_path.read_text(encoding="utf-8")
            if action.search_block:
                match_count = original.count(action.search_block)
                if match_count == 0:
                    return (
                        False,
                        applied_files,
                        f"search_block not found in '{action.file_path}' during sandbox apply.",
                    )
                if match_count > 1:
                    return (
                        False,
                        applied_files,
                        f"search_block in '{action.file_path}' matched {match_count} times, but must match exactly once.",
                    )
                updated = original.replace(action.search_block, action.replace_block, 1)
            else:
                updated = action.replace_block
        else:
            if action.search_block.strip():
                return (
                    False,
                    applied_files,
                    f"Target file '{action.file_path}' does not exist for non-empty search_block.",
                )
            target_path.parent.mkdir(parents=True, exist_ok=True)
            updated = action.replace_block

        target_path.write_text(updated, encoding="utf-8")
        if action.file_path not in applied_files:
            applied_files.append(action.file_path)

    return True, applied_files, None


def _summarize_failure(stdout: str, stderr: str, max_chars: int = 800) -> str:
    """Extract the most informative tail of test output for self-repair feedback."""
    combined = "\n".join(part.strip() for part in (stderr, stdout) if part and part.strip())
    if not combined:
        return "Test command failed with no output."
    if len(combined) <= max_chars:
        return combined
    return "..." + combined[-max_chars:]


def run_sandbox_tests(
    patch_set: PatchSet,
    workspace_dir: str | Path,
    test_command: Sequence[str] | None = None,
    timeout_seconds: int | None = None,
) -> SandboxTestResult:
    """
    Materialize `workspace_dir` into an isolated temp directory, apply `patch_set`,
    and run `test_command` (defaults to `python3 -m unittest discover -s tests`).
    """
    if timeout_seconds is None:
        timeout_seconds = int(os.environ.get("SANDBOX_TIMEOUT_SECONDS", "45"))
    src_path = Path(workspace_dir)
    if not src_path.exists() or not src_path.is_dir():
        return SandboxTestResult(
            passed=False,
            stage="skipped",
            exit_code=-1,
            error_summary=f"Workspace directory '{workspace_dir}' does not exist.",
        )

    cmd = list(test_command) if test_command else [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
    start = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix="vdt_sandbox_") as tmp_dir:
        sandbox_path = Path(tmp_dir)
        _safe_copy_workspace(src_path, sandbox_path)

        ok, applied_files, apply_err = _apply_patch_set_to_dir(patch_set, sandbox_path)
        if not ok:
            elapsed = (time.perf_counter() - start) * 1000
            return SandboxTestResult(
                passed=False,
                stage="apply_patch",
                exit_code=1,
                command=cmd,
                duration_ms=elapsed,
                applied_files=applied_files,
                error_summary=apply_err,
            )

        has_backend_tests = not (sandbox_path / "tests").is_dir() and (sandbox_path / "backend" / "tests").is_dir()
        run_cwd = sandbox_path
        if test_command:
            cmd = list(test_command)
            if Path(cmd[0]).name in ("npm", "npx", "node"):
                for nm_rel in ("node_modules", "frontend/node_modules"):
                    src_nm = src_path / nm_rel
                    dst_nm = sandbox_path / nm_rel
                    if src_nm.is_dir() and dst_nm.parent.is_dir() and not dst_nm.exists():
                        os.symlink(src_nm, dst_nm, target_is_directory=True)
            references_backend_prefix = any(str(arg).startswith(("backend/", "backend\\")) for arg in cmd)
            references_tests_rel = any(
                str(arg) == "tests" or str(arg).startswith(("tests/", "tests\\"))
                for arg in cmd
            )
            if has_backend_tests and references_tests_rel and not references_backend_prefix:
                run_cwd = sandbox_path / "backend"
        elif has_backend_tests:
            cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
            run_cwd = sandbox_path / "backend"
        else:
            cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]

        _allowed_env = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR", "TEMP", "TMP", "VIRTUAL_ENV")
        env = {k: os.environ[k] for k in _allowed_env if k in os.environ}
        if (sandbox_path / "backend").is_dir() and not (sandbox_path / "tests").is_dir():
            env["PYTHONPATH"] = f"{sandbox_path / 'backend'}{os.pathsep}{sandbox_path}"
        else:
            env["PYTHONPATH"] = str(sandbox_path)

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(run_cwd),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                shell=False,
            )
            elapsed = (time.perf_counter() - start) * 1000
            passed = proc.returncode == 0
            error_summary = None if passed else _summarize_failure(proc.stdout, proc.stderr)
            return SandboxTestResult(
                passed=passed,
                stage="completed",
                exit_code=proc.returncode,
                command=cmd,
                duration_ms=elapsed,
                applied_files=applied_files,
                stdout=proc.stdout,
                stderr=proc.stderr,
                error_summary=error_summary,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed = (time.perf_counter() - start) * 1000
            return SandboxTestResult(
                passed=False,
                stage="timeout",
                exit_code=-1,
                command=cmd,
                duration_ms=elapsed,
                applied_files=applied_files,
                stdout=exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                stderr=exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or ""),
                error_summary=f"Sandbox test timed out after {timeout_seconds}s.",
            )
