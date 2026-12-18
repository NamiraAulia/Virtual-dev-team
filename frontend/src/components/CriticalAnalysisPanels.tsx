import React, { useState } from 'react';
import {
  AlertTriangle,
  Copy,
  Check,
  GitBranch,
  Radar,
  Scale,
  Table2,
  Trophy,
  MessageCircleQuestion,
} from 'lucide-react';
import type { StandardPlan } from '../types';
import { useLanguage } from '../context/LanguageContext';

interface CriticalAnalysisPanelsProps {
  plan: StandardPlan;
}

const SEVERITY_BADGE: Record<string, string> = {
  critical: 'bg-light-error-container text-light-on-error-container border-light-error',
  high: 'bg-warning-container text-on-warning-container border-light-outline-variant',
  medium: 'bg-sky-100 text-sky-800 border-sky-300',
  low: 'bg-light-surface-container text-light-on-surface border-light-outline-variant',
};

export const CriticalAnalysisPanels: React.FC<CriticalAnalysisPanelsProps> = ({ plan }) => {
  const { t } = useLanguage();
  const [copiedQuestions, setCopiedQuestions] = useState(false);

  const criticalQuestions = plan.critical_questions || [];
  const businessFlow = plan.business_process_flow || [];
  const blastRadius = plan.blast_radius || [];
  const gapAnalysis = plan.gap_analysis || [];
  const decisionMatrix = plan.decision_matrix;

  const hasAnySection =
    criticalQuestions.length > 0 ||
    businessFlow.length > 0 ||
    blastRadius.length > 0 ||
    gapAnalysis.length > 0 ||
    Boolean(decisionMatrix && decisionMatrix.criteria?.length && decisionMatrix.rows?.length);

  if (!hasAnySection) return null;

  const handleCopyQuestions = async () => {
    const lines = criticalQuestions.map(
      (q, idx) =>
        `${idx + 1}. [${q.category}] ${q.question}` +
        (q.why_it_matters ? `\n   - ${t.criticalAnalysis.whyItMatters}: ${q.why_it_matters}` : '')
    );
    try {
      await navigator.clipboard.writeText(lines.join('\n\n'));
      setCopiedQuestions(true);
      setTimeout(() => setCopiedQuestions(false), 2000);
    } catch {
      // Clipboard API may be unavailable in restricted contexts
    }
  };

  return (
    <div className="space-y-4">
      {/* 1. Critical Questions (Before saying "Yes Sir") */}
      {criticalQuestions.length > 0 && (
        <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-5 pixel-shadow space-y-3">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="flex items-center gap-2">
              <div className="w-7 h-7 rounded-lg bg-warning-container border border-light-outline-variant flex items-center justify-center text-warning">
                <MessageCircleQuestion className="w-4 h-4" />
              </div>
              <div>
                <h4 className="text-xs font-bold text-light-on-surface uppercase tracking-wider font-code">
                  {t.criticalAnalysis.criticalQuestionsTitle}
                </h4>
                <p className="text-[11px] text-light-on-surface-variant">
                  {t.criticalAnalysis.criticalQuestionsSubtitle}
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={handleCopyQuestions}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-warning-container hover:bg-warning-container text-on-warning-container border border-light-outline-variant text-[11px] font-semibold transition-colors cursor-pointer"
            >
              {copiedQuestions ? (
                <>
                  <Check className="w-3.5 h-3.5 text-success" />
                  <span>{t.criticalAnalysis.copiedBtn}</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" />
                  <span>{t.criticalAnalysis.copyQuestionsBtn}</span>
                </>
              )}
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {criticalQuestions.map((cq, idx) => (
              <div
                key={idx}
                className="p-3.5 rounded-lg bg-warning-container/60 border border-light-outline-variant space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[10px] font-code font-bold uppercase px-2 py-0.5 rounded bg-light-surface-container-lowest border border-light-outline-variant text-on-warning-container">
                    {cq.category}
                  </span>
                  <span className="text-[10px] font-code text-light-on-surface-variant">#{idx + 1}</span>
                </div>
                <p className="text-xs font-bold text-light-on-surface leading-snug">{cq.question}</p>
                {cq.why_it_matters && (
                  <p className="text-[11px] text-light-on-surface leading-relaxed">
                    <span className="font-semibold text-light-on-surface">
                      {t.criticalAnalysis.whyItMatters}:{' '}
                    </span>
                    {cq.why_it_matters}
                  </p>
                )}
                {cq.if_ignored_risk && (
                  <p className="text-[11px] text-light-error leading-relaxed">
                    <span className="font-semibold">{t.criticalAnalysis.ifIgnoredRisk}: </span>
                    {cq.if_ignored_risk}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 2. Business Process Flow + 3. Blast Radius side-by-side */}
      {(businessFlow.length > 0 || blastRadius.length > 0) && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {businessFlow.length > 0 && (
            <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-5 pixel-shadow space-y-3">
              <div className="flex items-center gap-2">
                <div className="w-7 h-7 rounded-lg bg-light-secondary-container border border-light-outline-variant flex items-center justify-center text-light-primary">
                  <GitBranch className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="text-xs font-bold text-light-on-surface uppercase tracking-wider font-code">
                    {t.criticalAnalysis.businessFlowTitle}
                  </h4>
                  <p className="text-[11px] text-light-on-surface-variant">
                    {t.criticalAnalysis.businessFlowSubtitle}
                  </p>
                </div>
              </div>

              <ol className="space-y-2.5">
                {businessFlow.map((step) => (
                  <li
                    key={step.step_number}
                    className="flex items-start gap-2.5 p-2.5 rounded-lg bg-light-surface-container-low border border-light-outline-variant"
                  >
                    <span className="w-5 h-5 rounded-full bg-light-primary text-white text-[10px] font-bold flex items-center justify-center shrink-0 mt-0.5">
                      {step.step_number}
                    </span>
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex items-center justify-between gap-2 flex-wrap">
                        <span className="text-[11px] font-bold text-light-on-surface">{step.actor}</span>
                        {step.code_ref && (
                          <code className="text-[10px] font-code px-1.5 py-0.5 rounded bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface-variant">
                            {step.code_ref}
                          </code>
                        )}
                      </div>
                      <p className="text-xs text-light-on-surface leading-snug">{step.action}</p>
                      {step.data_touched && (
                        <p className="text-[10px] text-light-on-surface-variant font-code">
                          {t.criticalAnalysis.dataTouched}: {step.data_touched}
                        </p>
                      )}
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          )}

          {blastRadius.length > 0 && (
            <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-5 pixel-shadow space-y-3">
              <div className="flex items-center gap-2">
                <div className="w-7 h-7 rounded-lg bg-light-error-container border border-light-error flex items-center justify-center text-light-error">
                  <Radar className="w-4 h-4" />
                </div>
                <div>
                  <h4 className="text-xs font-bold text-light-on-surface uppercase tracking-wider font-code">
                    {t.criticalAnalysis.blastRadiusTitle}
                  </h4>
                  <p className="text-[11px] text-light-on-surface-variant">
                    {t.criticalAnalysis.blastRadiusSubtitle}
                  </p>
                </div>
              </div>

              <div className="space-y-2.5">
                {blastRadius.map((item, idx) => {
                  const sevClass =
                    SEVERITY_BADGE[item.severity?.toLowerCase()] || SEVERITY_BADGE.medium;
                  return (
                    <div
                      key={idx}
                      className="p-3 rounded-lg bg-light-surface-container-low border border-light-outline-variant space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2 flex-wrap">
                        <span className="text-xs font-bold text-light-on-surface flex items-center gap-1.5">
                          <AlertTriangle className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                          {item.component}
                        </span>
                        <div className="flex items-center gap-1.5">
                          <span className="text-[10px] font-code px-1.5 py-0.5 rounded bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface-variant">
                            {item.impact_type}
                          </span>
                          <span
                            className={`text-[10px] font-code font-bold uppercase px-1.5 py-0.5 rounded border ${sevClass}`}
                          >
                            {item.severity}
                          </span>
                        </div>
                      </div>
                      <p className="text-[11px] text-light-on-surface leading-relaxed">{item.reason}</p>
                      {item.code_ref && (
                        <code className="inline-block text-[10px] font-code px-1.5 py-0.5 rounded bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface-variant">
                          {item.code_ref}
                        </code>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}

      {/* 4. Gap Analysis Table (As-Is vs To-Be) */}
      {gapAnalysis.length > 0 && (
        <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-5 pixel-shadow space-y-3">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-sky-50 border border-sky-200 flex items-center justify-center text-sky-600">
              <Table2 className="w-4 h-4" />
            </div>
            <div>
              <h4 className="text-xs font-bold text-light-on-surface uppercase tracking-wider font-code">
                {t.criticalAnalysis.gapAnalysisTitle}
              </h4>
              <p className="text-[11px] text-light-on-surface-variant">
                {t.criticalAnalysis.gapAnalysisSubtitle}
              </p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-light-outline-variant bg-light-surface-container-low text-[10px] font-code uppercase text-light-on-surface-variant">
                  <th className="py-2 px-3">{t.criticalAnalysis.colArea}</th>
                  <th className="py-2 px-3">{t.criticalAnalysis.colCurrentState}</th>
                  <th className="py-2 px-3">{t.criticalAnalysis.colTargetState}</th>
                  <th className="py-2 px-3">{t.criticalAnalysis.colGap}</th>
                  <th className="py-2 px-3">{t.criticalAnalysis.colSeverity}</th>
                  <th className="py-2 px-3">{t.criticalAnalysis.colEffort}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant/40">
                {gapAnalysis.map((gap, idx) => {
                  const sevClass =
                    SEVERITY_BADGE[gap.severity?.toLowerCase()] || SEVERITY_BADGE.medium;
                  return (
                    <tr key={idx} className="align-top hover:bg-light-surface-container-low">
                      <td className="py-2.5 px-3 font-semibold text-light-on-surface">
                        <div>{gap.area}</div>
                        {gap.evidence && (
                          <code className="inline-block mt-1 text-[10px] font-code px-1.5 py-0.5 rounded bg-light-surface-container text-light-on-surface-variant">
                            {gap.evidence}
                          </code>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-[11px] text-light-on-surface-variant">{gap.current_state}</td>
                      <td className="py-2.5 px-3 text-[11px] text-light-on-surface">{gap.target_state}</td>
                      <td className="py-2.5 px-3 text-[11px] text-light-on-surface font-medium">
                        {gap.gap_description}
                      </td>
                      <td className="py-2.5 px-3">
                        <span
                          className={`text-[10px] font-code font-bold uppercase px-1.5 py-0.5 rounded border ${sevClass}`}
                        >
                          {gap.severity}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-[11px] font-code text-light-on-surface-variant">
                        {gap.effort}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 5. Weighted Decision Matrix */}
      {decisionMatrix && decisionMatrix.criteria?.length > 0 && decisionMatrix.rows?.length > 0 && (
        <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-5 pixel-shadow space-y-3">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <div className="flex items-center gap-2">
              <div className="w-7 h-7 rounded-lg bg-success-container border border-light-outline-variant flex items-center justify-center text-success">
                <Scale className="w-4 h-4" />
              </div>
              <div>
                <h4 className="text-xs font-bold text-light-on-surface uppercase tracking-wider font-code">
                  {t.criticalAnalysis.decisionMatrixTitle}
                </h4>
                <p className="text-[11px] text-light-on-surface-variant">
                  {t.criticalAnalysis.decisionMatrixSubtitle}
                </p>
              </div>
            </div>
            {decisionMatrix.winner && (
              <span className="inline-flex items-center gap-1 text-[11px] font-code font-bold px-2.5 py-1 rounded-full bg-success-container text-on-success-container border border-light-outline-variant">
                <Trophy className="w-3.5 h-3.5 text-success" />
                {t.criticalAnalysis.winnerLabel}: Option {decisionMatrix.winner}
              </span>
            )}
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-light-outline-variant bg-light-surface-container-low text-[10px] font-code uppercase text-light-on-surface-variant">
                  <th className="py-2 px-3">{t.criticalAnalysis.colOption}</th>
                  {decisionMatrix.criteria.map((c) => (
                    <th key={c.name} className="py-2 px-3 text-center">
                      <div>{c.name}</div>
                      <span className="text-[9px] text-light-primary font-bold">w={c.weight}</span>
                    </th>
                  ))}
                  <th className="py-2 px-3 text-center">{t.criticalAnalysis.colWeightedScore}</th>
                  <th className="py-2 px-3">{t.criticalAnalysis.colProsCons}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant/40">
                {decisionMatrix.rows.map((row) => {
                  const isWinner = decisionMatrix.winner === row.option_id;
                  const total = decisionMatrix.weighted_totals?.[row.option_id] ?? 0;
                  return (
                    <tr
                      key={row.option_id}
                      className={isWinner ? 'bg-success-container/40' : 'hover:bg-light-surface-container-low'}
                    >
                      <td className="py-2.5 px-3 font-code font-bold text-light-on-surface">
                        <span className="inline-flex items-center gap-1.5">
                          Option {row.option_id}
                          {isWinner && (
                            <span className="text-[9px] px-1.5 py-0.5 rounded bg-success text-white uppercase">
                              Top
                            </span>
                          )}
                        </span>
                      </td>
                      {decisionMatrix.criteria.map((c) => (
                        <td
                          key={c.name}
                          className="py-2.5 px-3 text-center font-code text-light-on-surface"
                        >
                          {row.scores?.[c.name] ?? '-'} / 5
                        </td>
                      ))}
                      <td className="py-2.5 px-3 text-center font-code font-bold text-on-success-container">
                        {Number(total).toFixed(2)} / 5.0
                      </td>
                      <td className="py-2.5 px-3 text-[11px] space-y-0.5">
                        {row.pros && <div className="text-on-success-container">+ {row.pros}</div>}
                        {row.cons && <div className="text-light-error">- {row.cons}</div>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
