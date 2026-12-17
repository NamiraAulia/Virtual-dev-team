from __future__ import annotations

"""
Deterministic Markdown / ADR Plan Exporter (0 LLM tokens).

Converts a StandardPlan + TaskRecord into a structured, stakeholder-ready
Markdown document containing:
- Executive Summary & Metadata
- Critical Questions to ask before saying "Yes"
- Business Process Flow (As-Is)
- Blast Radius / Ripple Effects
- Gap Analysis Table (As-Is vs To-Be)
- Weighted Decision Matrix Table
- 3 Solution Options (A, B, C) & QA Test Suggestions
"""

import re
from app.domain.plan import StandardPlan, compute_decision_matrix
from app.domain.task import TaskRecord


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "analysis-report"


def render_plan_markdown(task: TaskRecord, plan: StandardPlan) -> tuple[str, str]:
    """Render a StandardPlan as a clean Markdown / ADR document and suggested filename."""
    lines: list[str] = []
    lines.append(f"# Analysis & Decision Record: {task.title}")
    lines.append("")
    lines.append(f"- **Repository:** `{task.repo_full_name}`")
    lines.append(f"- **Task ID:** `{task.id}`")
    lines.append(f"- **Execution Mode:** `{task.execution_mode.value}`")
    lines.append(f"- **Analysis Focus:** `{task.analysis_type.value}`")
    lines.append(f"- **Status:** `{task.status.value}`")
    lines.append(f"- **Recommended Option:** **{plan.recommendation}**")
    lines.append("")

    lines.append("## 1. Ringkasan Masalah & Konteks")
    lines.append(plan.problem_summary)
    if task.business_context:
        lines.append("")
        lines.append("> **Konteks Bisnis / Permintaan Stakeholder:**")
        lines.append(f"> {task.business_context.strip()}")
    lines.append("")

    if plan.critical_questions:
        lines.append("## 2. Pertanyaan Kritis (Tanyakan Sebelum Bilang \"Iya\")")
        for idx, cq in enumerate(plan.critical_questions, start=1):
            lines.append(f"{idx}. **[{cq.category}] {cq.question}**")
            if cq.why_it_matters:
                lines.append(f"   - *Kenapa penting:* {cq.why_it_matters}")
            if cq.if_ignored_risk:
                lines.append(f"   - *Risiko jika diabaikan:* {cq.if_ignored_risk}")
        lines.append("")

    if plan.business_process_flow:
        lines.append("## 3. Peta Alur Bisnis Saat Ini (As-Is)")
        lines.append("| Step | Aktor | Aksi / Proses | Data / State | Referensi Kode |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for step in plan.business_process_flow:
            ref = f"`{step.code_ref}`" if step.code_ref else "-"
            lines.append(
                f"| {step.step_number} | {step.actor} | {step.action} | {step.data_touched or '-'} | {ref} |"
            )
        lines.append("")

    if plan.blast_radius:
        lines.append("## 4. Peta Dampak Perubahan (Blast Radius)")
        lines.append("| Komponen | Tipe | Risiko | Alasan Dampak | Referensi |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for item in plan.blast_radius:
            ref = f"`{item.code_ref}`" if item.code_ref else "-"
            lines.append(
                f"| {item.component} | `{item.impact_type}` | **{item.severity.upper()}** | {item.reason} | {ref} |"
            )
        lines.append("")

    if plan.gap_analysis:
        lines.append("## 5. Gap Analysis (As-Is vs To-Be)")
        lines.append("| Area | Kondisi Sekarang (As-Is) | Target (To-Be) | Gap | Severity | Effort | Bukti |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
        for gap in plan.gap_analysis:
            ev = f"`{gap.evidence}`" if gap.evidence else "-"
            lines.append(
                f"| {gap.area} | {gap.current_state} | {gap.target_state} | {gap.gap_description} | "
                f"**{gap.severity.upper()}** | {gap.effort} | {ev} |"
            )
        lines.append("")

    if plan.decision_matrix and plan.decision_matrix.criteria and plan.decision_matrix.rows:
        matrix = compute_decision_matrix(plan.decision_matrix)
        lines.append("## 6. Weighted Decision Matrix")
        headers = ["Opsi"] + [f"{c.name} (w={c.weight})" for c in matrix.criteria] + ["Skor Total (/5.0)"]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join([":---"] + [":---:"] * (len(headers) - 1)) + " |")
        for row in matrix.rows:
            total = matrix.weighted_totals.get(row.option_id, 0.0)
            is_winner = matrix.winner == row.option_id
            opt_label = f"**Opsi {row.option_id}** (Winner)" if is_winner else f"Opsi {row.option_id}"
            scores_str = [str(row.scores.get(c.name, "-")) for c in matrix.criteria]
            lines.append(f"| {opt_label} | " + " | ".join(scores_str) + f" | **{total:.2f}** |")
        lines.append("")

    lines.append("## 7. Perbandingan Opsi Solusi (A / B / C)")
    for opt in plan.options:
        lines.append(f"### Opsi {opt.id}: {opt.title}")
        lines.append(f"- **Estimasi Effort:** {opt.estimated_effort}")
        lines.append(f"- **Risiko:** {opt.risks}")
        if opt.affected_files:
            files_fmt = ", ".join(f"`{f}`" for f in opt.affected_files)
            lines.append(f"- **File Terdampak:** {files_fmt}")
        if opt.steps:
            lines.append("- **Langkah:**")
            for s in opt.steps:
                lines.append(f"  - {s}")
        lines.append("")

    lines.append("## 8. Rekomendasi & Strategi Pengujian QA")
    lines.append(f"**Rekomendasi:** {plan.recommendation} — {plan.recommendation_reason}")
    if plan.test_suggestions:
        lines.append("")
        lines.append("**Saran Uji Coba QA:**")
        for t_sugg in plan.test_suggestions:
            lines.append(f"- [ ] {t_sugg}")
    lines.append("")

    filename = f"analysis-{_slugify(task.title)}-{task.id[:8]}.md"
    return "\n".join(lines).strip() + "\n", filename
