from __future__ import annotations

"""
Static Pre-Filter & Single-Pass Triage Schemas ($0 Token Layer).

Filters changed files using zero-token static checks (AST/delimiter syntax,
secret/PII patterns, bare except blocks, debug leftovers) and extracts a compact
Repo Map (signatures + targeted snippets) before any LLM call is made.
"""

import ast
import hashlib
import io
import re
import tokenize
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

_COMMON_STATIC_RULES: list[tuple[str, str, re.Pattern[str]]] = [
    ("hardcoded_secret", "high", re.compile(r"(AIza[0-9A-Za-z_-]{20,}|ghp_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{20,}|AKIA[0-9A-Z]{16})")),
    ("sql_string_interpolation", "high", re.compile(r"(execute\(\s*f[\"'][^\"']*(?:SELECT|INSERT|UPDATE|DELETE)\b|fmt\.Sprintf\([^)]*(?:SELECT|INSERT|UPDATE|DELETE)\b)", re.IGNORECASE)),
    ("wildcard_cors", "medium", re.compile(r"allow_origins\s*=\s*\[\s*[\"']\*[\"']\s*\]")),
]

_NON_PYTHON_STATIC_RULES: list[tuple[str, str, re.Pattern[str]]] = [
    ("code_injection_risk", "high", re.compile(r"(\beval\s*\(|dangerouslySetInnerHTML|\binnerHTML\s*=)")),
    ("command_injection_risk", "high", re.compile(r"(\bexec\s*\(|child_process\.exec\s*\()")),
    ("tls_verification_disabled", "high", re.compile(r"(InsecureSkipVerify\s*:\s*true|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['\"]0['\"])")),
    ("go_command_exec", "medium", re.compile(r"\bexec\.Command\s*\(")),
    ("go_panic_call", "medium", re.compile(r"\bpanic\s*\(")),
    ("debug_leftover", "low", re.compile(r"\b(debugger|console\.log\()\b")),
    ("todo_fixme", "low", re.compile(r"\b(FIXME|XXX|HACK|TODO)\b")),
]

_TODO_PATTERN = re.compile(r"\b(FIXME|XXX|HACK|TODO)\b")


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


class CodeHealthReport(BaseModel):
    """Zero-token static code health & architecture summary."""

    health_score: int = 100
    grade: str = "A"
    files_analyzed: int = 0
    total_functions: int = 0
    total_loc: int = 0
    issue_counts: dict[str, int] = Field(default_factory=dict)
    issues: list[StaticSignal] = Field(default_factory=list)


_BRANCH_PATTERN = re.compile(r"\b(?:if|elif|for|while|except|case|catch)\b|\b(?:and|or)\b|&&|\|\|")
_JS_IMPORT_PATTERN = re.compile(r"""^\s*import\s+.*?\s+from\s+["']([^"']+)["']""", re.MULTILINE)
_GO_IMPORT_PATTERN = re.compile(r"""^\s*(?:import\s+)?["']([^"']+)["']""", re.MULTILINE)
_JS_FUNC_PATTERN = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z0-9_]+)\s*\(")
_GO_FUNC_PATTERN = re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z0-9_]+)\s*\(")

_HEALTH_WEIGHTS = {
    "critical": 4.0,
    "high": 2.5,
    "medium": 1.2,
    "low": 0.5,
}
_INFO_ONLY_CATEGORIES = frozenset({"todo_fixme", "debug_leftover"})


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

    @staticmethod
    def _extract_imports_and_functions(
        path: str, content: str
    ) -> tuple[list[str], list[tuple[int, str, bool]]]:
        """Return (unique_imports, [(lineno, func_name, is_entrypoint_or_decorated)])."""
        imports: list[str] = []
        funcs: list[tuple[int, str, bool]] = []
        if path.endswith(".py"):
            try:
                tree = ast.parse(content)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        imports.extend(alias.name for alias in node.names if alias.name)
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        imports.append(node.module)
                    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        is_decorated = bool(getattr(node, "decorator_list", []))
                        funcs.append((node.lineno, node.name, is_decorated))
            except SyntaxError:
                pass
        elif path.endswith(".go"):
            imports.extend(_GO_IMPORT_PATTERN.findall(content))
            for idx, line in enumerate(content.splitlines(), start=1):
                m = _GO_FUNC_PATTERN.match(line)
                if m:
                    funcs.append((idx, m.group(1), m.group(1) == "main"))
        else:
            imports.extend(_JS_IMPORT_PATTERN.findall(content))
            for idx, line in enumerate(content.splitlines(), start=1):
                m = _JS_FUNC_PATTERN.match(line)
                if m:
                    is_exported = line.lstrip().startswith("export")
                    funcs.append((idx, m.group(1), is_exported))
        return list(dict.fromkeys(imports)), funcs

    @staticmethod
    def _check_architecture_violation(path: str, imports: list[str]) -> Optional[str]:
        """Detect Clean Architecture layer violations (e.g. domain importing infrastructure)."""
        norm = f"/{path.replace(chr(92), '/')}"
        if "/domain/" in norm:
            forbidden = ("use_cases", "infrastructure", "presentation")
            layer = "domain"
        elif "/use_cases/" in norm:
            forbidden = ("presentation",)
            layer = "use_cases"
        else:
            return None

        for imp in imports:
            for target in forbidden:
                if f".{target}." in f".{imp}." or f"/{target}/" in f"/{imp}/":
                    return f"Layer '{layer}' imports higher layer '{target}' via '{imp}'"
        return None

    @classmethod
    def _find_similar_code_blocks(
        cls, files: dict[str, str], window: int = 6, max_findings: int = 5
    ) -> list[StaticSignal]:
        """Detect duplicated normalized code blocks across distinct files."""
        seen: dict[str, tuple[str, int]] = {}
        signals: list[StaticSignal] = []
        reported_pairs: set[tuple[str, str]] = set()

        for path, content in files.items():
            if not cls.is_scannable_path(path):
                continue
            normalized: list[tuple[int, str]] = []
            for idx, raw_line in enumerate(content.splitlines(), start=1):
                stripped = raw_line.strip()
                if not stripped or stripped.startswith(("#", "//", "/*", "*")):
                    continue
                normalized.append((idx, stripped))

            if len(normalized) < window:
                continue
            for i in range(len(normalized) - window + 1):
                chunk = "\n".join(line for _, line in normalized[i : i + window])
                if len(chunk) < 180:
                    continue
                digest = hashlib.sha1(chunk.encode("utf-8", errors="ignore")).hexdigest()
                if digest in seen:
                    orig_path, orig_line = seen[digest]
                    if orig_path != path and (orig_path, path) not in reported_pairs:
                        reported_pairs.add((orig_path, path))
                        dup_line = normalized[i][0]
                        signals.append(
                            StaticSignal(
                                file_path=path,
                                line_number=dup_line,
                                category="similar_code_blocks",
                                severity="low",
                                message=f"Similar code block also found in {orig_path}:{orig_line}",
                                snippet=cls.extract_snippet(content, dup_line),
                            )
                        )
                        if len(signals) >= max_findings:
                            return signals
                else:
                    seen[digest] = (path, normalized[i][0])
        return signals

    @staticmethod
    def _python_function_complexities(content: str) -> list[tuple[str, int, int]]:
        """Compute per-function AST branch complexity for Python files (ignores docstrings/strings)."""
        try:
            tree = ast.parse(content)
        except SyntaxError:
            return []

        branch_types: tuple[type[ast.AST], ...] = (
            ast.If,
            ast.For,
            ast.AsyncFor,
            ast.While,
            ast.ExceptHandler,
            ast.IfExp,
        )
        match_type = getattr(ast, "Match", None)
        if match_type is not None:
            branch_types = branch_types + (match_type,)

        results: list[tuple[str, int, int]] = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            branches = 0
            for child in ast.walk(node):
                if child is not node and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if isinstance(child, branch_types):
                    branches += 1
                elif isinstance(child, ast.BoolOp):
                    branches += max(0, len(child.values) - 1)
                elif isinstance(child, ast.comprehension):
                    branches += len(child.ifs)
            results.append((node.name, node.lineno, branches))
        return results

    @classmethod
    def _find_unused_functions(
        cls,
        files: dict[str, str],
        file_funcs: dict[str, list[tuple[int, str, bool]]],
        max_findings: int = 8,
    ) -> list[StaticSignal]:
        """Detect non-entrypoint functions not referenced in other scanned files."""
        if len(files) < 5:
            return []
        skip_names = {"main", "execute", "render", "setup", "teardown", "get_db", "get_settings"}
        signals: list[StaticSignal] = []

        for path, funcs in file_funcs.items():
            if "/tests/" in f"/{path}" or path.endswith(("_test.py", ".test.ts", ".test.tsx")):
                continue
            own_content = files.get(path, "")
            for line_no, name, is_entry in funcs:
                if (
                    is_entry
                    or len(name) < 4
                    or name.startswith(("_", "test_"))
                    or name in skip_names
                ):
                    continue
                pattern = re.compile(rf"\b{re.escape(name)}\b")
                # Referenced more than once in its own file (definition + call) -> used
                if len(pattern.findall(own_content)) > 1:
                    continue
                # Referenced in any other scanned file -> used
                if any(pattern.search(c) for p, c in files.items() if p != path):
                    continue
                signals.append(
                    StaticSignal(
                        file_path=path,
                        line_number=line_no,
                        category="unused_function",
                        severity="low",
                        message=f"Function '{name}' appears unused across scanned files",
                        snippet=cls.extract_snippet(own_content, line_no),
                    )
                )
                if len(signals) >= max_findings:
                    return signals
        return signals

    @staticmethod
    def _is_test_or_scanner_file(file_path: str) -> bool:
        norm = f"/{file_path.replace(chr(92), '/')}"
        base = norm.rsplit("/", 1)[-1]
        return (
            "/tests/" in norm
            or "/__tests__/" in norm
            or base.startswith("test_")
            or ".test." in base
            or ".spec." in base
            or norm.endswith("/repo_scanner.py")
        )

    @classmethod
    def _scan_python_ast(cls, path: str, content: str) -> list[StaticSignal]:
        """Scan Python code using AST and tokenize to avoid false positives in strings/docstrings."""
        signals: list[StaticSignal] = []

        # 1. Comment-only TODO/FIXME scan via tokenize
        try:
            tokens = tokenize.generate_tokens(io.StringIO(content).readline)
            for tok in tokens:
                if tok.type == tokenize.COMMENT and _TODO_PATTERN.search(tok.string):
                    line_no = tok.start[0]
                    signals.append(
                        StaticSignal(
                            file_path=path,
                            line_number=line_no,
                            category="todo_fixme",
                            severity="low",
                            message=f"Detected todo_fixme at {path}:{line_no}",
                            snippet=cls.extract_snippet(content, line_no),
                        )
                    )
        except (tokenize.TokenError, IndentationError):
            pass

        # 2. AST structural security & exception hygiene checks
        try:
            tree = ast.parse(content)
        except SyntaxError:
            return signals

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                if node.type is None:
                    signals.append(
                        StaticSignal(
                            file_path=path,
                            line_number=node.lineno,
                            category="bare_except",
                            severity="medium",
                            message=f"Detected bare_except at {path}:{node.lineno}",
                            snippet=cls.extract_snippet(content, node.lineno),
                        )
                    )
                elif cls._is_swallowed_exception(node):
                    signals.append(
                        StaticSignal(
                            file_path=path,
                            line_number=node.lineno,
                            category="swallowed_exception",
                            severity="medium",
                            message=f"Detected swallowed_exception at {path}:{node.lineno}",
                            snippet=cls.extract_snippet(content, node.lineno),
                        )
                    )
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in ("eval", "exec"):
                    signals.append(
                        StaticSignal(
                            file_path=path,
                            line_number=node.lineno,
                            category="code_injection_risk",
                            severity="high",
                            message=f"Detected code_injection_risk ({node.func.id}) at {path}:{node.lineno}",
                            snippet=cls.extract_snippet(content, node.lineno),
                        )
                    )
                elif isinstance(node.func, ast.Attribute):
                    owner = getattr(node.func.value, "id", None)
                    attr = node.func.attr
                    if owner == "os" and attr == "system":
                        signals.append(
                            StaticSignal(
                                file_path=path,
                                line_number=node.lineno,
                                category="command_injection_risk",
                                severity="high",
                                message=f"Detected command_injection_risk (os.system) at {path}:{node.lineno}",
                                snippet=cls.extract_snippet(content, node.lineno),
                            )
                        )
                    elif owner == "subprocess" and any(
                        kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                        for kw in node.keywords
                    ):
                        signals.append(
                            StaticSignal(
                                file_path=path,
                                line_number=node.lineno,
                                category="command_injection_risk",
                                severity="high",
                                message=f"Detected command_injection_risk (subprocess.{attr} shell=True) at {path}:{node.lineno}",
                                snippet=cls.extract_snippet(content, node.lineno),
                            )
                        )
                if any(
                    kw.arg == "verify" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                    for kw in node.keywords
                ):
                    signals.append(
                        StaticSignal(
                            file_path=path,
                            line_number=node.lineno,
                            category="tls_verification_disabled",
                            severity="high",
                            message=f"Detected tls_verification_disabled at {path}:{node.lineno}",
                            snippet=cls.extract_snippet(content, node.lineno),
                        )
                    )
        return signals

    @staticmethod
    def _is_swallowed_exception(handler: ast.ExceptHandler) -> bool:
        """Return True when an Exception/BaseException handler only contains pass or ellipsis."""
        is_broad = False
        if isinstance(handler.type, ast.Name) and handler.type.id in ("Exception", "BaseException"):
            is_broad = True
        elif isinstance(handler.type, ast.Tuple):
            is_broad = any(
                isinstance(el, ast.Name) and el.id in ("Exception", "BaseException")
                for el in handler.type.elts
            )
        if not is_broad or len(handler.body) != 1:
            return False
        stmt = handler.body[0]
        if isinstance(stmt, ast.Pass):
            return True
        return (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and stmt.value.value is Ellipsis
        )

    @classmethod
    def scan_files(
        cls,
        files: dict[str, str],
        include_cross_file: bool = True,
        is_partial_scan: bool = False,
    ) -> list[StaticSignal]:
        """Run zero-token static & code health checks across candidate files."""
        signals: list[StaticSignal] = []
        file_funcs: dict[str, list[tuple[int, str, bool]]] = {}

        for path, content in files.items():
            if not cls.is_scannable_path(path):
                continue

            is_test_or_rule_file = cls._is_test_or_scanner_file(path)

            # 1. Syntax / AST / delimiter validation (skip test fixtures & rule definitions)
            if not is_test_or_rule_file:
                ok, err_msg = validate_patched_syntax(path, content)
                if not ok and err_msg:
                    line_match = re.search(r"at line (\d+)", err_msg)
                    err_line = int(line_match.group(1)) if line_match else 1
                    signals.append(
                        StaticSignal(
                            file_path=path,
                            line_number=err_line,
                            category="syntax_error",
                            severity="high",
                            message=err_msg,
                            snippet=cls.extract_snippet(content, err_line, radius=30),
                        )
                    )

            # 2. Static rules (AST-based for Python; regex rules for non-Python & common secrets)
            if not is_test_or_rule_file:
                for category, severity, pattern in _COMMON_STATIC_RULES:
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
                if path.endswith(".py"):
                    signals.extend(cls._scan_python_ast(path, content))
                else:
                    for category, severity, pattern in _NON_PYTHON_STATIC_RULES:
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

            # 3. Structural & Code Health metrics (complexity, size, coupling, architecture)
            imports, funcs = cls._extract_imports_and_functions(path, content)
            file_funcs[path] = funcs

            if path.endswith(".py"):
                for func_name, func_lineno, func_complexity in cls._python_function_complexities(content):
                    if func_complexity > 15:
                        signals.append(
                            StaticSignal(
                                file_path=path,
                                line_number=func_lineno,
                                category="high_complexity",
                                severity="medium",
                                message=f"High cyclomatic complexity (~{func_complexity} branch points) in `{func_name}` ({path}:{func_lineno})",
                                snippet=cls.extract_snippet(content, func_lineno),
                            )
                        )
            else:
                complexity = len(_BRANCH_PATTERN.findall(content))
                if complexity > 30:
                    signals.append(
                        StaticSignal(
                            file_path=path,
                            line_number=1,
                            category="high_complexity",
                            severity="medium",
                            message=f"High cyclomatic complexity (~{complexity} branch points) in {path}",
                            snippet=cls.extract_snippet(content, 1),
                        )
                    )

            loc = sum(1 for ln in content.splitlines() if ln.strip())
            if len(funcs) >= 15 or loc > 450:
                signals.append(
                    StaticSignal(
                        file_path=path,
                        line_number=1,
                        category="large_file",
                        severity="low",
                        message=f"Large file ({loc} LOC, {len(funcs)} functions) — consider modularizing",
                        snippet=cls.extract_snippet(content, 1),
                    )
                )

            if len(imports) >= 10:
                signals.append(
                    StaticSignal(
                        file_path=path,
                        line_number=1,
                        category="highly_coupled",
                        severity="medium",
                        message=f"High coupling ({len(imports)} module imports) in {path}",
                        snippet=cls.extract_snippet(content, 1),
                    )
                )

            arch_err = cls._check_architecture_violation(path, imports)
            if arch_err:
                signals.append(
                    StaticSignal(
                        file_path=path,
                        line_number=1,
                        category="architecture_violation",
                        severity="high",
                        message=arch_err,
                        snippet=cls.extract_snippet(content, 1),
                    )
                )

        if include_cross_file and len(file_funcs) >= 2:
            signals.extend(cls._find_similar_code_blocks(files))
            if not is_partial_scan:
                signals.extend(cls._find_unused_functions(files, file_funcs))

        return signals

    @classmethod
    def compute_health_report(
        cls,
        files: dict[str, str],
        signals: Optional[list[StaticSignal]] = None,
        is_partial_scan: bool = False,
    ) -> CodeHealthReport:
        """Build a 0-100 Code Health Report from scanned files and static signals."""
        resolved_signals = (
            signals
            if signals is not None
            else cls.scan_files(files, is_partial_scan=is_partial_scan)
        )
        total_loc = 0
        total_functions = 0
        for path, content in files.items():
            if not cls.is_scannable_path(path):
                continue
            total_loc += sum(1 for ln in content.splitlines() if ln.strip())
            _, funcs = cls._extract_imports_and_functions(path, content)
            total_functions += len(funcs)

        files_analyzed = sum(1 for p in files if cls.is_scannable_path(p))
        issue_counts: dict[str, int] = {}
        raw_penalty = 0.0
        for sig in resolved_signals:
            issue_counts[sig.category] = issue_counts.get(sig.category, 0) + 1
            if sig.category not in _INFO_ONLY_CATEGORIES:
                raw_penalty += _HEALTH_WEIGHTS.get(sig.severity, 1.0)

        kloc = max(1.0, total_loc / 1000.0)
        normalized_penalty = round((raw_penalty / kloc) * 2.5)
        score = max(0, min(100, 100 - normalized_penalty))
        if score >= 90:
            grade = "A"
        elif score >= 75:
            grade = "B"
        elif score >= 60:
            grade = "C"
        elif score >= 40:
            grade = "D"
        else:
            grade = "F"

        severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        prioritized_signals = sorted(
            resolved_signals,
            key=lambda sig: severity_rank.get(sig.severity, 4),
        )

        return CodeHealthReport(
            health_score=score,
            grade=grade,
            files_analyzed=files_analyzed,
            total_functions=total_functions,
            total_loc=total_loc,
            issue_counts=issue_counts,
            issues=prioritized_signals[:200],
        )
