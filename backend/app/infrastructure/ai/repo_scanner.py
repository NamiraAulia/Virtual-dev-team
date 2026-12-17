from __future__ import annotations

"""
Static Pre-Filter & Single-Pass Triage Schemas ($0 Token Layer).

Filters changed files using zero-token static checks (AST/delimiter syntax,
secret/PII patterns, bare except blocks, debug leftovers) and extracts a compact
Repo Map (signatures + targeted snippets) before any LLM call is made.
"""

import ast
import re
from typing import Literal, Optional

# pyrefly: ignore [missing-import]
from pydantic import BaseModel, Field

from app.infrastructure.ai.ast_verifier import validate_patched_syntax

IGNORED_PATH_PARTS = (
    "node_modules/",
    ".next/",
    "vendor/",
    "venv/",
    ".venv/",
    "dist/",
    "build/",
    ".git/",
    "__pycache__/",
)
SOURCE_EXTENSIONS = (".py", ".go", ".ts", ".tsx", ".js", ".jsx", ".json")

_STATIC_RULES: list[tuple[str, str, re.Pattern[str]]] = [
    ("hardcoded_secret", "high", re.compile(r"(AIza[0-9A-Za-z_-]{20,}|ghp_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{20,}|AKIA[0-9A-Z]{16})")),
    ("code_injection_risk", "high", re.compile(r"(\beval\s*\(|\bexec\s*\(|dangerouslySetInnerHTML|\binnerHTML\s*=)")),
    ("command_injection_risk", "high", re.compile(r"(subprocess\.[A-Za-z_]+\([^)]*shell\s*=\s*True|\bos\.system\s*\()")),
    ("tls_verification_disabled", "high", re.compile(r"(\bverify\s*=\s*False\b|InsecureSkipVerify\s*:\s*true)")),
    ("sql_string_interpolation", "high", re.compile(r"(execute\(\s*f[\"'][^\"']*(?:SELECT|INSERT|UPDATE|DELETE)\b|fmt\.Sprintf\([^)]*(?:SELECT|INSERT|UPDATE|DELETE)\b)", re.IGNORECASE)),
    ("go_command_exec", "medium", re.compile(r"\bexec\.Command\s*\(")),
    ("go_panic_call", "medium", re.compile(r"\bpanic\s*\(")),
    ("wildcard_cors", "medium", re.compile(r"allow_origins\s*=\s*\[\s*[\"']\*[\"']\s*\]")),
    ("bare_except", "medium", re.compile(r"^\s*except\s*:\s*(pass)?\s*$", re.MULTILINE)),
    ("swallowed_exception", "medium", re.compile(r"^\s*except\s+Exception(?:\s+as\s+\w+)?\s*:\s*\n\s*pass\s*$", re.MULTILINE)),
    ("debug_leftover", "low", re.compile(r"\b(debugger|console\.log\()\b")),
    ("todo_fixme", "low", re.compile(r"\b(FIXME|XXX|HACK|TODO)\b")),
]


class StaticSignal(BaseModel):
    """A zero-token static finding detected before calling any LLM."""

    file_path: str
    line_number: int = 1
    category: str
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    message: str
    snippet: str = ""


class ScanFinding(BaseModel):
    """A triaged bug/risk finding produced by Single-Pass Triage (Dev + QA + PM)."""

    title: str = Field(..., min_length=3, max_length=180)
    description: str = Field(..., min_length=5)
    file_path: str
    line_number: int = 1
    severity: Literal["low", "medium", "high", "critical"] = "medium"
    bug_category: str
    dev_note: str = ""
    qa_note: str = ""
    pm_decision: Literal["accept", "skip"] = "accept"


class SinglePassTriageResult(BaseModel):
    """Structured output of 1-shot Dev+QA+PM triage."""

    findings: list[ScanFinding] = Field(default_factory=list)
    summary: str = ""


class StaticPreFilter:
    """Zero-token static analyzer and compact Repo Map builder."""

    @staticmethod
    def is_scannable_path(file_path: str) -> bool:
        if any(part in file_path for part in IGNORED_PATH_PARTS):
            return False
        return file_path.endswith(SOURCE_EXTENSIONS)

    @staticmethod
    def extract_snippet(content: str, line_number: int, radius: int = 4) -> str:
        lines = content.splitlines()
        start = max(0, line_number - 1 - radius)
        end = min(len(lines), line_number + radius)
        return "\n".join(f"{idx + 1}: {lines[idx]}" for idx in range(start, end))

    @staticmethod
    def build_repo_map(files: dict[str, str]) -> str:
        """Build a compact Repo Map (file paths + function/class signatures only)."""
        sections: list[str] = []
        for path, content in files.items():
            symbols: list[str] = []
            if path.endswith(".py"):
                try:
                    tree = ast.parse(content)
                    for node in ast.walk(tree):
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                            symbols.append(f"L{node.lineno}:{node.name}")
                except SyntaxError:
                    symbols.append("SyntaxError")
            elif path.endswith(".go"):
                for idx, line in enumerate(content.splitlines(), start=1):
                    match = re.match(
                        r"^\s*(?:func\s+(?:\([^)]*\)\s*)?([A-Za-z0-9_]+)|type\s+([A-Za-z0-9_]+)\s+(?:struct|interface))",
                        line,
                    )
                    if match:
                        sym = match.group(1) or match.group(2)
                        if sym:
                            symbols.append(f"L{idx}:{sym}")
            else:
                for idx, line in enumerate(content.splitlines(), start=1):
                    match = re.match(
                        r"^\s*(?:export\s+)?(?:async\s+)?(?:function|class|const)\s+([A-Za-z0-9_]+)",
                        line,
                    )
                    if match:
                        symbols.append(f"L{idx}:{match.group(1)}")
            sig_text = ", ".join(symbols[:12]) if symbols else "module"
            sections.append(f"- {path} ({sig_text})")
        return "\n".join(sections)

    @classmethod
    def scan_files(cls, files: dict[str, str]) -> list[StaticSignal]:
        """Run zero-token static checks across candidate files."""
        signals: list[StaticSignal] = []
        for path, content in files.items():
            if not cls.is_scannable_path(path):
                continue

            # 1. Syntax / AST / delimiter validation
            ok, err_msg = validate_patched_syntax(path, content)
            if not ok and err_msg:
                signals.append(
                    StaticSignal(
                        file_path=path,
                        line_number=1,
                        category="syntax_error",
                        severity="high",
                        message=err_msg,
                        snippet=cls.extract_snippet(content, 1),
                    )
                )

            # 2. Regex static rules
            for category, severity, pattern in _STATIC_RULES:
                for match in pattern.finditer(content):
                    line_no = content[: match.start()].count("\n") + 1
                    signals.append(
                        StaticSignal(
                            file_path=path,
                            line_number=line_no,
                            category=category,
                            severity=severity,  # type: ignore[arg-type]
                            message=f"Detected {category} at {path}:{line_no}",
                            snippet=cls.extract_snippet(content, line_no),
                        )
                    )
        return signals
