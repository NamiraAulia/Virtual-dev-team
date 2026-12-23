from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.project import ProjectRecord
from app.infrastructure.ai.business_logic_extractor import BusinessLogicExtractor
from app.infrastructure.security.auth import verify_api_key
from app.main import app
from app.presentation.api_v1.projects import get_db
from app.use_cases.repo_scanner import RepoScannerUseCase


class _FakeDB:
    def __init__(self, project: ProjectRecord) -> None:
        self._project = project

    def get_project(self, project_id: str) -> ProjectRecord | None:
        return self._project if project_id == self._project.id else None


class _FakeGitHubAdapter:
    def __init__(self, files: dict[str, str]) -> None:
        self._files = files

    def get_head_commit_sha(self, branch: str = "main") -> str:
        return "abc1234567890"

    def get_changed_files_since(
        self,
        base_sha: str | None,
        head_sha: str,
        max_cold_start_files: int = 20,
    ) -> list[str]:
        return list(self._files.keys())[:max_cold_start_files]

    def read_file(self, path: str) -> dict[str, str]:
        return {"content": self._files[path]}

    def read_full_file(self, path: str) -> dict[str, str]:
        return {"content": self._files[path]}


class TestBusinessLogicExtractor(unittest.TestCase):
    def test_extracts_web_backend_logic_and_sanitizes_secrets(self) -> None:
        files = {
            "backend/app/api/orders.py": (
                "from fastapi import APIRouter, HTTPException\n"
                "router = APIRouter()\n\n"
                "class OrderStatus:\n"
                "    '''Order lifecycle states.'''\n"
                "    PENDING = 'pending'\n\n"
                "@router.post('/orders')\n"
                "def create_order(amount: int):\n"
                "    '''Validate order amount before creation.'''\n"
                "    if amount <= 0:\n"
                "        raise HTTPException(status_code=400, detail='Invalid')\n"
                "    if amount > 1000:\n"
                "        return {'tier': 'vip', 'key': 'ghp_1234567890abcdefghij1234567890abcdef'}\n"
                "    return {'tier': 'standard'}\n"
            ),
            "backend/tests/test_orders.py": "def test_ignored():\n    assert True\n",
        }
        report = BusinessLogicExtractor.extract(
            repo_full_name="owner/shop-app",
            file_contents=files,
            language="en",
        )
        self.assertEqual(report.project_type, "web_backend")
        self.assertEqual(report.tokens_used, 0)
        self.assertEqual(report.endpoints_count, 1)
        self.assertGreaterEqual(report.rules_count, 2)
        self.assertIn("POST /orders", report.markdown)
        self.assertIn("OrderStatus", report.markdown)
        self.assertIn("create_order()", report.markdown)
        self.assertNotIn("ghp_1234567890", report.markdown)
        self.assertEqual([c.id for c in report.flow_clusters], ["c_entry", "c_logic"])
        self.assertEqual([n.id for n in report.flow_nodes], ["endpoints", "rules", "states"])
        self.assertEqual(len(report.flow_edges), 2)

    def test_extracts_uipath_xaml_and_project_json(self) -> None:
        files = {
            "project.json": '{"name": "InvoiceBot", "main": "Main.xaml", "expressionLanguage": "CSharp"}',
            "Main.xaml": (
                '<Activity xmlns="http://schemas.microsoft.com/netfx/2009/xaml/activities">'
                '  <Sequence DisplayName="Process Invoices">'
                '    <If DisplayName="Check Amount > 1000" />'
                '    <InvokeWorkflowFile WorkflowFileName="SendApproval.xaml" />'
                "  </Sequence>"
                "</Activity>"
            ),
        }
        report = BusinessLogicExtractor.extract(
            repo_full_name="owner/rpa-invoices",
            file_contents=files,
            language="id",
        )
        self.assertEqual(report.project_type, "uipath_rpa")
        self.assertEqual(report.workflows_count, 1)
        self.assertIn("InvoiceBot", report.markdown)
        self.assertIn("Check Amount > 1000", report.markdown)
        self.assertIn("SendApproval.xaml", report.markdown)
        self.assertEqual([c.id for c in report.flow_clusters], ["c_entry", "c_rpa"])
        self.assertEqual([n.id for n in report.flow_nodes], ["trigger", "workflows"])
        self.assertEqual(report.flow_edges[0].label, "memulai proses")

    def test_use_case_extract_business_logic_uses_github_adapter(self) -> None:
        project = ProjectRecord(
            id="proj-1",
            name="Demo",
            repo_full_name="owner/demo",
            default_branch="main",
        )
        db = _FakeDB(project)
        gh = _FakeGitHubAdapter(
            {
                "backend/app/routes.py": (
                    "@router.get('/ping')\n"
                    "def ping():\n"
                    "    if True:\n"
                    "        if True:\n"
                    "            return {'ok': True}\n"
                ),
                "backend/tests/test_routes.py": "def test_ping(): pass\n",
            }
        )
        use_case = RepoScannerUseCase()
        report = use_case.extract_business_logic(
            project_id="proj-1",
            db=db,  # type: ignore[arg-type]
            settings=Settings(),
            gh=gh,  # type: ignore[arg-type]
            max_files=20,
            language="id",
        )
        self.assertEqual(report.files_analyzed, 1)
        self.assertEqual(report.endpoints_count, 1)
        self.assertIn("GET /ping", report.markdown)

    def test_local_business_logic_endpoint_and_system_flow(self) -> None:
        project = ProjectRecord(
            id="proj-local-1",
            name="LocalApp",
            repo_full_name="owner/local-app",
            default_branch="main",
        )
        app.dependency_overrides[get_db] = lambda: _FakeDB(project)
        app.dependency_overrides[verify_api_key] = lambda: None
        try:
            client = TestClient(app)
            resp = client.post(
                "/api/v1/projects/proj-local-1/business-logic/local",
                json={
                    "repo_name": "my-local-folder",
                    "language": "id",
                    "files": {
                        "src/api.py": "@router.post('/checkout')\ndef checkout(total: int):\n    if total <= 0:\n        raise ValueError('bad')\n    if total > 100:\n        return 'vip'\n    return 'ok'\n",
                        "node_modules/pkg/index.js": "console.log('ignored');",
                    },
                },
            )
        finally:
            app.dependency_overrides.clear()

        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["source"], "local")
        self.assertEqual(data["files_analyzed"], 1)
        self.assertIn("```mermaid", data["markdown"])
        self.assertIn("flowchart LR", data["markdown"])
        self.assertIn("POST /checkout", data["markdown"])


if __name__ == "__main__":
    unittest.main()
