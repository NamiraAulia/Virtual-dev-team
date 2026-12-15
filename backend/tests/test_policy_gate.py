"""Lab 2 — Risk Policy Gate unit tests (deterministic auto-approve vs escalation)."""

import unittest
from unittest.mock import MagicMock

from app.domain.patch import PatchAction, PatchSet
from app.infrastructure.ai.policy_gate import evaluate_patch_risk
from app.use_cases.patch_generator import PatchGeneratorUseCase


def _qa(passed=True, security=True):
    return {"passed": passed, "verdict": "approved" if passed else "changes_requested", "security_passed": security}


def _sandbox(passed=True, stage="completed"):
    return {"passed": passed, "stage": stage}


def _patch(files=("frontend/src/components/Button.tsx",), confidence=95.0, details=None, lines=1):
    block = "\n".join(f"line {i}" for i in range(lines))
    return PatchSet(
        task_id="t-1",
        actions=[
            PatchAction(file_path=f, search_block=block, replace_block=block + " fixed", explanation="fix")
            for f in files
        ],
        summary="fix",
        confidence_score=confidence,
        verification_details=details,
    )


class TestRiskPolicyGate(unittest.TestCase):
    def test_low_risk_with_full_evidence_is_auto_approved(self):
        d = evaluate_patch_risk(_patch(details={"qa_review": _qa(), "sandbox_test": _sandbox()}))
        self.assertEqual(d.decision, "auto_approve")
        self.assertEqual(d.risk_level, "low")
        self.assertTrue(d.to_dict()["auto_approve_eligible"])

    def test_missing_sandbox_evidence_escalates(self):
        d = evaluate_patch_risk(_patch(details={"qa_review": _qa()}))
        self.assertEqual(d.decision, "human_review")
        self.assertIn("no_sandbox_evidence", d.rules_triggered)

    def test_sensitive_path_is_high_risk(self):
        for path in ("backend/app/config.py", "backend/app/core/auth.py", "supabase/migrations/001.sql",
                     "frontend/package.json", ".github/workflows/ci.yml", "backend/.env"):
            d = evaluate_patch_risk(_patch(files=(path,), details={"qa_review": _qa(), "sandbox_test": _sandbox()}))
            self.assertEqual(d.risk_level, "high", path)
            self.assertIn("sensitive_path", d.rules_triggered, path)

    def test_security_finding_is_blocked(self):
        d = evaluate_patch_risk(_patch(details={"qa_review": _qa(False, False), "sandbox_test": _sandbox()}))
        self.assertEqual(d.decision, "blocked")
        self.assertEqual(d.risk_level, "critical")

    def test_failed_sandbox_tests_is_high_risk(self):
        d = evaluate_patch_risk(_patch(details={"qa_review": _qa(), "sandbox_test": _sandbox(False)}))
        self.assertEqual(d.risk_level, "high")
        self.assertIn("sandbox_tests_failed", d.rules_triggered)

    def test_blast_radius_and_low_confidence_escalate(self):
        files = tuple(f"frontend/src/c{i}.tsx" for i in range(4))
        d = evaluate_patch_risk(_patch(files=files, confidence=70.0, lines=100,
                                       details={"qa_review": _qa(), "sandbox_test": _sandbox()}))
        self.assertEqual(d.risk_level, "medium")
        for rule in ("blast_radius_files", "blast_radius_lines", "low_confidence"):
            self.assertIn(rule, d.rules_triggered)

    def test_use_case_attaches_policy_decision_and_logs(self):
        db = MagicMock()
        task = MagicMock(id="t-1")
        patch = _patch(details={"qa_review": _qa(), "sandbox_test": _sandbox()})
        decision = PatchGeneratorUseCase._apply_risk_policy_gate(db, task, patch)
        self.assertEqual(decision.decision, "auto_approve")
        self.assertEqual(patch.verification_details["policy_decision"]["decision"], "auto_approve")
        entry = db.append_log.call_args[0][0]
        self.assertEqual(entry.tool_name, "risk_policy_gate")


if __name__ == "__main__":
    unittest.main()
