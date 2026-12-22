from __future__ import annotations

import ast
import json
import re
import xml.etree.ElementTree as ET
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.infrastructure.ai.repo_scanner import IGNORED_PATH_PARTS, StaticPreFilter
from app.infrastructure.security.sanitizer import DataSanitizer

_ROUTE_DECORATOR_RE = re.compile(
    r"""@(?:router|app)\.(get|post|put|patch|delete)\(\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_TS_API_CALL_RE = re.compile(
    r"""apiClient\.(get|post|put|patch|delete)\s*(?:<[^>]+>)?\s*\(\s*[`"']([^`"']+)[`"']""",
    re.IGNORECASE,
)
_GUARD_HTTP_RE = re.compile(r"""raise\s+HTTPException\([^\n]{1,120}\)""")
_DOCTYPE_RE = re.compile(r"<!DOCTYPE[^>]*>", re.IGNORECASE)


class FlowNode(BaseModel):
    """Single node in the visual business-logic flow diagram."""

    id: str
    label: str
    subtitle: str = ""
    cluster_id: str = ""
    category: Literal["entry", "logic", "state", "workflow", "infra"] = "logic"
    items: list[str] = Field(default_factory=list)


class FlowCluster(BaseModel):
    """Grouped business-domain cluster (GitDiagram-style subgraph)."""

    id: str
    label: str
    category: Literal["entry", "logic", "state", "workflow", "infra"] = "logic"
    node_ids: list[str] = Field(default_factory=list)


class FlowEdge(BaseModel):
    """Directed edge connecting two FlowNode items."""

    source: str
    target: str
    label: str = ""


class BusinessLogicReport(BaseModel):
    """Structured $0-token Markdown extraction of repository business logic."""

    project_type: Literal["web_backend", "uipath_rpa", "mixed"] = "web_backend"
    source: Literal["github", "local"] = "github"
    files_analyzed: int = 0
    endpoints_count: int = 0
    rules_count: int = 0
    workflows_count: int = 0
    tokens_used: int = 0
    markdown: str = ""
    flow_clusters: list[FlowCluster] = Field(default_factory=list)
    flow_nodes: list[FlowNode] = Field(default_factory=list)
    flow_edges: list[FlowEdge] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class BusinessLogicExtractor:
    """Deterministic ($0-token) extractor for Web/Backend and UiPath RPA logic."""

    @staticmethod
    def is_extractable_path(path: str) -> bool:
        """Return True for source files, UiPath .xaml workflows, or project.json."""
        lower = path.lower()
        if any(part in lower for part in IGNORED_PATH_PARTS):
            return False
        if StaticPreFilter._is_test_or_scanner_file(path):
            return False
        if lower.endswith(".xaml") or lower.endswith("project.json"):
            return True
        return StaticPreFilter.is_scannable_path(path)

    @classmethod
    def extract(
        cls,
        repo_full_name: str,
        file_contents: dict[str, str],
        language: str = "id",
        source: Literal["github", "local"] = "github",
    ) -> BusinessLogicReport:
        """Extract business rules, endpoints, state models, and UiPath workflows into Markdown."""
        if not file_contents:
            empty_msg = (
                f"# Ringkasan Logika Bisnis: {repo_full_name}\n\n_Tidak ada file yang dapat diekstrak._"
                if language == "id"
                else f"# Business Logic Summary: {repo_full_name}\n\n_No extractable files found._"
            )
            return BusinessLogicReport(
                source=source,
                markdown=DataSanitizer.sanitize_text(empty_msg),
            )

        has_uipath = any(
            p.lower().endswith(".xaml") or p.lower().endswith("project.json")
            for p in file_contents
        )
        has_web = any(
            not p.lower().endswith("project.json") and StaticPreFilter.is_scannable_path(p)
            for p in file_contents
        )

        if has_uipath and has_web:
            project_type: Literal["web_backend", "uipath_rpa", "mixed"] = "mixed"
        elif has_uipath:
            project_type = "uipath_rpa"
        else:
            project_type = "web_backend"

        endpoints: list[str] = []
        states_and_models: list[str] = []
        business_rules: list[str] = []
        uipath_workflows: list[str] = []
        uipath_meta: Optional[str] = None
        warnings: list[str] = []

        for path, content in sorted(file_contents.items()):
            lower = path.lower()
            if lower.endswith("project.json"):
                uipath_meta = cls._parse_uipath_project_json(path, content)
            elif lower.endswith(".xaml"):
                wf_lines = cls._parse_uipath_xaml(path, content)
                uipath_workflows.extend(wf_lines)
            elif lower.endswith(".py"):
                ep, st, rl = cls._extract_python_logic(path, content)
                endpoints.extend(ep)
                states_and_models.extend(st)
                business_rules.extend(rl)
            elif lower.endswith((".ts", ".tsx", ".js", ".jsx")):
                ep, rl = cls._extract_ts_js_logic(path, content)
                endpoints.extend(ep)
                business_rules.extend(rl)

        md = cls._render_markdown(
            repo_full_name=repo_full_name,
            project_type=project_type,
            source=source,
            files_analyzed=len(file_contents),
            uipath_meta=uipath_meta,
            endpoints=endpoints,
            states_and_models=states_and_models,
            business_rules=business_rules,
            uipath_workflows=uipath_workflows,
            language=language,
        )

        flow_clusters, flow_nodes, flow_edges = cls._build_flow_graph(
            project_type=project_type,
            file_contents=file_contents,
            endpoints=endpoints,
            states_and_models=states_and_models,
            business_rules=business_rules,
            uipath_workflows=uipath_workflows,
            language=language,
        )

        return BusinessLogicReport(
            project_type=project_type,
            source=source,
            files_analyzed=len(file_contents),
            endpoints_count=len(endpoints),
            rules_count=len(business_rules) + len(states_and_models),
            workflows_count=len(uipath_workflows),
            tokens_used=0,
            markdown=DataSanitizer.sanitize_text(md),
            flow_clusters=flow_clusters,
            flow_nodes=flow_nodes,
            flow_edges=flow_edges,
            warnings=warnings,
        )

    @staticmethod
    def _extract_python_logic(
        path: str, content: str
    ) -> tuple[list[str], list[str], list[str]]:
        endpoints: list[str] = []
        states: list[str] = []
        rules: list[str] = []

        for match in _ROUTE_DECORATOR_RE.finditer(content):
            method, route = match.group(1).upper(), match.group(2)
            endpoints.append(f"- `{method} {route}` (`{path}`)")

        try:
            tree = ast.parse(content)
        except SyntaxError:
            return endpoints, states, rules

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                name_lower = node.name.lower()
                if any(
                    kw in name_lower
                    for kw in ("status", "state", "policy", "autonomy", "role", "plan")
                ):
                    doc = ast.get_docstring(node) or ""
                    doc_summary = f" — {doc.splitlines()[0]}" if doc else ""
                    states.append(f"- `{node.name}` (`{path}:{node.lineno}`){doc_summary}")

            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("__"):
                    continue
                if_count = sum(1 for n in ast.walk(node) if isinstance(n, ast.If))
                has_raise = any(isinstance(n, ast.Raise) for n in ast.walk(node))
                if if_count >= 2 or (if_count >= 1 and has_raise):
                    doc = ast.get_docstring(node) or ""
                    summary = doc.splitlines()[0] if doc else f"{if_count} conditional branch(es)"
                    rules.append(
                        f"- `{node.name}()` (`{path}:{node.lineno}`): {summary}"
                    )

        return endpoints, states, rules

    @staticmethod
    def _extract_ts_js_logic(path: str, content: str) -> tuple[list[str], list[str]]:
        endpoints: list[str] = []
        rules: list[str] = []

        for match in _TS_API_CALL_RE.finditer(content):
            method, route = match.group(1).upper(), match.group(2)
            endpoints.append(f"- `{method} {route}` (`{path}`)")

        for match in _GUARD_HTTP_RE.finditer(content):
            rules.append(f"- Guard `{match.group(0)}` (`{path}`)")

        return endpoints, rules

    @staticmethod
    def _parse_uipath_project_json(path: str, content: str) -> Optional[str]:
        try:
            data = json.loads(content)
        except Exception:
            return None
        name = data.get("name", "UiPath Project")
        main_wf = data.get("main", "Main.xaml")
        desc = data.get("description", "")
        lang = data.get("expressionLanguage", "VisualBasic")
        return f"- **{name}** (`{path}`): main=`{main_wf}`, expression=`{lang}`" + (
            f" — {desc}" if desc else ""
        )

    @staticmethod
    def _parse_uipath_xaml(path: str, content: str) -> list[str]:
        cleaned = _DOCTYPE_RE.sub("", content)
        try:
            root = ET.fromstring(cleaned)
        except ET.ParseError:
            return [f"- `{path}`: _(XAML parse skipped)_"]

        invokes: list[str] = []
        decisions: list[str] = []
        containers: list[str] = []

        for elem in root.iter():
            tag = elem.tag.split("}")[-1]
            display = elem.attrib.get("DisplayName", "").strip()
            if tag == "InvokeWorkflowFile":
                target = elem.attrib.get("WorkflowFileName", "").strip()
                if target:
                    invokes.append(f"calls `{target}`")
            elif tag in ("If", "FlowDecision", "Switch"):
                label = display or tag
                decisions.append(f"`{label}`")
            elif tag in ("Sequence", "Flowchart", "StateMachine") and display:
                containers.append(display)

        parts: list[str] = []
        if containers:
            parts.append(f"blocks: {', '.join(containers[:4])}")
        if decisions:
            parts.append(f"decisions: {', '.join(decisions[:5])}")
        if invokes:
            parts.append("; ".join(invokes[:5]))

        detail = " | ".join(parts) if parts else "workflow structure detected"
        return [f"- `{path}`: {detail}"]

    @staticmethod
    def _render_markdown(
        *,
        repo_full_name: str,
        project_type: str,
        source: str,
        files_analyzed: int,
        uipath_meta: Optional[str],
        endpoints: list[str],
        states_and_models: list[str],
        business_rules: list[str],
        uipath_workflows: list[str],
        language: str,
    ) -> str:
        is_id = language == "id"
        source_label = "Lokal" if (source == "local" and is_id) else ("Local" if source == "local" else "GitHub")
        lines: list[str] = [
            f"# {'Ringkasan Logika Bisnis' if is_id else 'Business Logic Summary'}: {repo_full_name}",
            "",
            f"- **{'Sumber' if is_id else 'Source'}:** `{source_label}`",
            f"- **{'Tipe Proyek' if is_id else 'Project Type'}:** `{project_type}`",
            f"- **{'File Dianalisis' if is_id else 'Files Analyzed'}:** {files_analyzed} (`$0 Token`)",
            "",
            f"## {'Alur Sistem (System Flow)' if is_id else 'System Flow'}",
            "```mermaid",
            "flowchart LR",
        ]

        if project_type == "uipath_rpa":
            lines.append('    A["Trigger / Input"] --> B["Main / Sequence (.xaml)"]')
            lines.append('    B --> C["Decision (If / Switch)"]')
            lines.append('    C --> D["Invoke Sub-Workflows"]')
        else:
            lines.append(
                f'    A["{"Input / API Request" if not is_id else "Input / Request API"} ({len(endpoints)})"] '
                f'--> B["{"Business Rules & Guards" if not is_id else "Aturan Bisnis & Validasi"} ({len(business_rules)})"]'
            )
            lines.append(
                f'    B --> C["{"Domain State / Models" if not is_id else "Model & State Domain"} ({len(states_and_models)})"]'
            )
            if project_type == "mixed":
                lines.append(f'    C --> D["UiPath Workflows ({len(uipath_workflows)})"]')

        lines.extend(["```", ""])

        if uipath_meta or uipath_workflows:
            lines.append(
                f"## {'Alur Kerja UiPath RPA' if is_id else 'UiPath RPA Workflows'}"
            )
            if uipath_meta:
                lines.append(uipath_meta)
            lines.extend(uipath_workflows[:25])
            lines.append("")

        if endpoints:
            lines.append(
                f"## {'Endpoint & Kontrak API' if is_id else 'API Endpoints & Contracts'}"
            )
            lines.extend(endpoints[:30])
            lines.append("")

        if states_and_models:
            lines.append(
                f"## {'Model Domain, Status & Kebijakan' if is_id else 'Domain Models, States & Policies'}"
            )
            lines.extend(states_and_models[:25])
            lines.append("")

        if business_rules:
            lines.append(
                f"## {'Aturan Bisnis & Percabangan Inti' if is_id else 'Core Business Rules & Branches'}"
            )
            lines.extend(business_rules[:35])
            lines.append("")

        if not (uipath_meta or uipath_workflows or endpoints or states_and_models or business_rules):
            lines.append(
                "_Tidak ada endpoint, state, atau percabangan bisnis eksplisit yang terdeteksi._"
                if is_id
                else "_No explicit endpoints, states, or business branches detected._"
            )

        return "\n".join(lines).strip()

    @staticmethod
    def _clean_items(raw_items: list[str], limit: int = 12) -> list[str]:
        cleaned: list[str] = []
        for item in raw_items[:limit]:
            text = item[2:] if item.startswith("- ") else item
            cleaned.append(DataSanitizer.sanitize_text(text.replace("`", "")))
        return cleaned

    @classmethod
    def _build_flow_graph(
        cls,
        *,
        project_type: str,
        file_contents: dict[str, str],
        endpoints: list[str],
        states_and_models: list[str],
        business_rules: list[str],
        uipath_workflows: list[str],
        language: str,
    ) -> tuple[list[FlowCluster], list[FlowNode], list[FlowEdge]]:
        is_id = language == "id"
        clusters: list[FlowCluster] = []
        nodes: list[FlowNode] = []
        edges: list[FlowEdge] = []

        if project_type == "uipath_rpa":
            wf_items = cls._clean_items(uipath_workflows, limit=12)
            nodes.extend(
                [
                    FlowNode(
                        id="trigger",
                        cluster_id="c_entry",
                        label="Pemicu Otomasi" if is_id else "Automation Trigger",
                        subtitle="project.json",
                        category="entry",
                        items=["Main.xaml"],
                    ),
                    FlowNode(
                        id="workflows",
                        cluster_id="c_rpa",
                        label="Alur Kerja & Keputusan" if is_id else "Workflow & Decisions",
                        subtitle=f"{len(uipath_workflows)} alur" if is_id else f"{len(uipath_workflows)} flows",
                        category="workflow",
                        items=wf_items or ["Main.xaml"],
                    ),
                ]
            )
            clusters.extend(
                [
                    FlowCluster(
                        id="c_entry",
                        label="TITIK MULAI" if is_id else "ENTRY POINT",
                        category="entry",
                        node_ids=["trigger"],
                    ),
                    FlowCluster(
                        id="c_rpa",
                        label="PROSES OTOMASI RPA" if is_id else "RPA AUTOMATION PROCESS",
                        category="workflow",
                        node_ids=["workflows"],
                    ),
                ]
            )
            edges.append(
                FlowEdge(
                    source="trigger",
                    target="workflows",
                    label="memulai proses" if is_id else "starts process",
                )
            )
            return clusters, nodes, edges

        # Classify real files into non-technical business roles
        ui_files: list[str] = []
        entry_files: list[str] = []
        process_files: list[str] = []
        ai_sec_files: list[str] = []
        storage_files: list[str] = []

        for path in sorted(file_contents.keys()):
            lower = path.lower()
            if lower.endswith((".tsx", ".jsx")) or "/components/" in lower or "/hooks/" in lower:
                ui_files.append(path)
            elif any(k in lower for k in ("/api", "/presentation", "routes", "controller", "main.py")):
                entry_files.append(path)
            elif any(k in lower for k in ("/ai/", "/security/", "sanitizer", "auth", "policy")):
                ai_sec_files.append(path)
            elif any(k in lower for k in ("/database/", "supabase", "github", "adapter", "client.ts", "notifier")):
                storage_files.append(path)
            elif any(k in lower for k in ("/use_cases/", "/services/", "/domain/", "usecase")):
                process_files.append(path)

        # Cluster 1: Antarmuka & Pintu Masuk
        entry_node_ids: list[str] = []
        if ui_files:
            nodes.append(
                FlowNode(
                    id="ui_layer",
                    cluster_id="c_entry",
                    label="Layar & Interaksi Pengguna" if is_id else "User Screens & Actions",
                    subtitle=f"{len(ui_files)} halaman/komponen" if is_id else f"{len(ui_files)} screens",
                    category="entry",
                    items=ui_files[:10],
                )
            )
            entry_node_ids.append("ui_layer")

        if endpoints or entry_files:
            nodes.append(
                FlowNode(
                    id="endpoints",
                    cluster_id="c_entry",
                    label="Pintu Masuk Permintaan" if is_id else "Request Entry Points",
                    subtitle=f"{len(endpoints)} jalur" if is_id else f"{len(endpoints)} routes",
                    category="entry",
                    items=cls._clean_items(endpoints) if endpoints else entry_files[:10],
                )
            )
            entry_node_ids.append("endpoints")

        if entry_node_ids:
            clusters.append(
                FlowCluster(
                    id="c_entry",
                    label="INTERAKSI & PINTU MASUK" if is_id else "USER & ENTRY POINTS",
                    category="entry",
                    node_ids=entry_node_ids,
                )
            )

        # Cluster 2: Proses & Aturan Bisnis
        logic_node_ids: list[str] = []
        if business_rules or process_files:
            nodes.append(
                FlowNode(
                    id="rules",
                    cluster_id="c_logic",
                    label="Aturan & Keputusan Bisnis" if is_id else "Business Rules & Decisions",
                    subtitle=f"{len(business_rules)} aturan" if is_id else f"{len(business_rules)} rules",
                    category="logic",
                    items=cls._clean_items(business_rules) if business_rules else process_files[:10],
                )
            )
            logic_node_ids.append("rules")

        if states_and_models:
            nodes.append(
                FlowNode(
                    id="states",
                    cluster_id="c_logic",
                    label="Status & Batasan Sistem" if is_id else "System States & Policies",
                    subtitle=f"{len(states_and_models)} status" if is_id else f"{len(states_and_models)} states",
                    category="state",
                    items=cls._clean_items(states_and_models),
                )
            )
            logic_node_ids.append("states")

        if logic_node_ids:
            clusters.append(
                FlowCluster(
                    id="c_logic",
                    label="LOGIKA & ATURAN INTI" if is_id else "CORE BUSINESS LOGIC",
                    category="logic",
                    node_ids=logic_node_ids,
                )
            )

        # Cluster 3: Otomasi, Keamanan & Penyimpanan
        infra_node_ids: list[str] = []
        if ai_sec_files:
            nodes.append(
                FlowNode(
                    id="ai_security",
                    cluster_id="c_infra",
                    label="Pemeriksaan & Keamanan Data" if is_id else "Analysis & Data Safety",
                    subtitle=f"{len(ai_sec_files)} modul" if is_id else f"{len(ai_sec_files)} modules",
                    category="workflow",
                    items=ai_sec_files[:10],
                )
            )
            infra_node_ids.append("ai_security")

        if storage_files:
            nodes.append(
                FlowNode(
                    id="storage",
                    cluster_id="c_infra",
                    label="Penyimpanan & Koneksi Luar" if is_id else "Database & External Apps",
                    subtitle=f"{len(storage_files)} koneksi" if is_id else f"{len(storage_files)} connectors",
                    category="infra",
                    items=storage_files[:10],
                )
            )
            infra_node_ids.append("storage")

        if uipath_workflows:
            nodes.append(
                FlowNode(
                    id="workflows",
                    cluster_id="c_infra",
                    label="Alur Robot RPA" if is_id else "RPA Robot Workflows",
                    subtitle=f"{len(uipath_workflows)} alur" if is_id else f"{len(uipath_workflows)} flows",
                    category="workflow",
                    items=cls._clean_items(uipath_workflows),
                )
            )
            infra_node_ids.append("workflows")

        if infra_node_ids:
            clusters.append(
                FlowCluster(
                    id="c_infra",
                    label="LAYANAN PENDUKUNG & DATA" if is_id else "SUPPORTING SERVICES & DATA",
                    category="infra",
                    node_ids=infra_node_ids,
                )
            )

        # Build meaningful non-technical directed edges between existing nodes
        node_ids = {n.id for n in nodes}
        candidate_edges = [
            ("ui_layer", "endpoints", "mengirim permintaan" if is_id else "sends requests"),
            ("endpoints", "rules", "memvalidasi & memproses" if is_id else "validates & processes"),
            ("rules", "states", "memperbarui status" if is_id else "updates status"),
            ("rules", "ai_security", "memeriksa & menyaring" if is_id else "checks & sanitizes"),
            ("rules", "storage", "menyimpan & membaca data" if is_id else "saves & reads data"),
            ("ai_security", "storage", "mencatat hasil aman" if is_id else "persists safe output"),
            ("states", "workflows", "memicu otomatisasi" if is_id else "triggers automation"),
        ]
        for src, dst, lbl in candidate_edges:
            if src in node_ids and dst in node_ids:
                edges.append(FlowEdge(source=src, target=dst, label=lbl))

        return clusters, nodes, edges
