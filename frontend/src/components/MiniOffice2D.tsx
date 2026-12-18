import React, { useEffect, useMemo, useState } from 'react';
import { Sparkles, Play, Square, Maximize2 } from 'lucide-react';
import type { TaskLogEntry, TaskStatus } from '../types';
import { useLanguage } from '../context/LanguageContext';

export type AgentRole = 'idle' | 'detective' | 'coder' | 'reviewer';

interface MiniOffice2DProps {
  status: TaskStatus | undefined;
  logs: TaskLogEntry[];
  isExploring: boolean;
  onOpenFullOffice?: () => void;
}

const DUMMY_SEQUENCE: Array<{ role: AgentRole; tool: string; labelId: string; labelEn: string }> = [
  { role: 'detective', tool: 'read_file', labelId: 'Membaca struktur repo & mencari bug...', labelEn: 'Reading repo structure & hunting bug...' },
  { role: 'coder', tool: 'synthesize_patch', labelId: 'Menyusun blok search & replace...', labelEn: 'Drafting search & replace patch...' },
  { role: 'reviewer', tool: 'ast_verifier', labelId: 'Memverifikasi sintaks AST & keunikan...', labelEn: 'Verifying AST syntax & uniqueness...' },
  { role: 'idle', tool: 'done', labelId: 'Selesai! Siap download .patch', labelEn: 'Done! Ready to download .patch' },
];

function deriveAgentRoleFromLogs(
  status: TaskStatus | undefined,
  logs: TaskLogEntry[],
  isExploring: boolean,
): { role: AgentRole; lastTool: string | null } {
  const lastLog = logs.length > 0 ? logs[logs.length - 1] : null;
  const tool = lastLog?.tool_name?.toLowerCase() ?? null;

  if (isExploring || status === 'exploring') {
    if (!tool || ['detective_start', 'prefetch_files', 'list_directory', 'read_file', 'search_code', 'pm_plan', 'owner_feedback'].includes(tool)) {
      return { role: 'detective', lastTool: tool };
    }
    if (tool.includes('verif') || tool.includes('ast') || tool.includes('review')) {
      return { role: 'reviewer', lastTool: tool };
    }
    return { role: 'coder', lastTool: tool };
  }

  if (
    status === 'patch_ready' ||
    status === 'plan_ready' ||
    status === 'approved' ||
    status === 'pr_created' ||
    status === 'merged_deploying' ||
    status === 'healed_verified'
  ) {
    return { role: 'reviewer', lastTool: tool };
  }

  return { role: 'idle', lastTool: tool };
}

export const MiniOffice2D: React.FC<MiniOffice2DProps> = ({
  status,
  logs,
  isExploring,
  onOpenFullOffice,
}) => {
  const { t, language } = useLanguage();
  const [isDemoMode, setIsDemoMode] = useState(false);
  const [demoStep, setDemoStep] = useState(0);
  const [tick, setTick] = useState(0);

  // Subtle 2-frame pixel animation ticker (500ms)
  useEffect(() => {
    const id = window.setInterval(() => setTick((v) => (v + 1) % 2), 500);
    return () => window.clearInterval(id);
  }, []);

  // Dummy demo sequence cycling (2.4s per stage)
  useEffect(() => {
    if (!isDemoMode) return;
    const id = window.setInterval(() => {
      setDemoStep((prev) => (prev + 1) % DUMMY_SEQUENCE.length);
    }, 2400);
    return () => window.clearInterval(id);
  }, [isDemoMode]);

  const liveState = useMemo(
    () => deriveAgentRoleFromLogs(status, logs, isExploring),
    [status, logs, isExploring],
  );

  const activeRole: AgentRole = isDemoMode ? DUMMY_SEQUENCE[demoStep].role : liveState.role;

  const bubbleText = useMemo(() => {
    if (isDemoMode) {
      const step = DUMMY_SEQUENCE[demoStep];
      return language === 'id' ? step.labelId : step.labelEn;
    }
    if (activeRole === 'detective') {
      return liveState.lastTool
        ? `${t.miniOffice.detectiveAction} (${liveState.lastTool})`
        : t.miniOffice.detectiveAction;
    }
    if (activeRole === 'coder') {
      return t.miniOffice.coderAction;
    }
    if (activeRole === 'reviewer') {
      return status === 'patch_ready' ? t.miniOffice.reviewerDone : t.miniOffice.reviewerAction;
    }
    return t.miniOffice.idleAction;
  }, [isDemoMode, demoStep, language, activeRole, liveState.lastTool, status, t]);

  const roleBadge = useMemo(() => {
    switch (activeRole) {
      case 'detective':
        return { label: t.miniOffice.roleDetective, cls: 'bg-warning-container text-on-warning-container border-light-outline-variant' };
      case 'coder':
        return { label: t.miniOffice.roleCoder, cls: 'bg-light-secondary-container text-light-on-secondary-container border-light-outline-variant' };
      case 'reviewer':
        return { label: t.miniOffice.roleReviewer, cls: 'bg-success-container text-on-success-container border-light-outline-variant' };
      default:
        return { label: t.miniOffice.roleIdle, cls: 'bg-light-surface-container text-light-on-surface border-light-outline-variant' };
    }
  }, [activeRole, t]);

  const bobY = activeRole !== 'idle' && tick === 1 ? -1 : 0;

  return (
    <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl p-4 pixel-shadow">
      {/* Header */}
      <div className="flex items-center justify-between flex-wrap gap-2 mb-3">
        <div className="flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-light-primary" />
          <h3 className="text-xs font-code font-bold uppercase tracking-wider text-light-on-surface">
            {t.miniOffice.title}
          </h3>
          <span className={`px-2 py-0.5 rounded-full text-[10px] font-code font-bold border ${roleBadge.cls}`}>
            {roleBadge.label}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] font-code text-light-on-surface-variant hidden sm:inline">
            {isDemoMode ? t.miniOffice.modeDemo : t.miniOffice.modeLive}
          </span>
          <button
            onClick={() => {
              setIsDemoMode((prev) => !prev);
              setDemoStep(0);
            }}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-code font-semibold border transition-colors cursor-pointer ${
              isDemoMode
                ? 'bg-warning-container text-on-warning-container border-light-outline-variant hover:bg-warning-container'
                : 'bg-light-surface-container-low text-light-on-surface border-light-outline-variant hover:bg-light-surface-container'
            }`}
          >
            {isDemoMode ? <Square className="w-3 h-3" /> : <Play className="w-3 h-3" />}
            <span>{isDemoMode ? t.miniOffice.stopDemo : t.miniOffice.startDemo}</span>
          </button>
          {onOpenFullOffice && (
            <button
              onClick={onOpenFullOffice}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-code font-semibold border bg-light-secondary-container text-light-primary border-light-outline-variant hover:bg-light-secondary-container transition-colors cursor-pointer"
            >
              <Maximize2 className="w-3 h-3" />
              <span>{t.miniOffice.openFullOffice}</span>
            </button>
          )}
        </div>
      </div>

      {/* Pixel Art 2D Mini Office Canvas */}
      <div className="relative rounded-xl border border-light-outline-variant bg-gradient-to-b from-slate-900 to-slate-800 overflow-hidden p-3">
        {/* Speech Bubble */}
        <div className="mb-2 flex items-center justify-between gap-2">
          <div className="inline-flex items-center gap-2 bg-light-surface-container-lowest/95 text-light-on-surface text-xs font-code px-3 py-1.5 rounded-lg pixel-shadow border border-light-outline-variant max-w-full">
            <span className="w-2 h-2 rounded-full bg-success-container0 animate-pulse shrink-0" />
            <span className="truncate">{bubbleText}</span>
          </div>
          <div className="text-[10px] font-code text-light-on-surface-variant shrink-0">
            {logs.length} SSE events
          </div>
        </div>

        <svg
          viewBox="0 0 320 96"
          className="w-full h-36 sm:h-40 select-none"
          shapeRendering="crispEdges"
          role="img"
          aria-label="2D Pixel Art Mini Office"
        >
          {/* Office Wall & Floor */}
          <rect x="0" y="0" width="320" height="72" fill="#1e293b" />
          <rect x="0" y="72" width="320" height="24" fill="#334155" />
          <rect x="0" y="72" width="320" height="2" fill="#475569" />

          {/* Window */}
          <rect x="16" y="10" width="44" height="30" fill="#0f172a" />
          <rect x="18" y="12" width="18" height="26" fill="#1d4ed8" opacity="0.45" />
          <rect x="40" y="12" width="18" height="26" fill="#1d4ed8" opacity="0.45" />
          {/* Moon / Stars */}
          <rect x="22" y="16" width="4" height="4" fill="#fde68a" />
          <rect x="48" y="20" width="2" height="2" fill="#e2e8f0" />
          <rect x="30" y="28" width="2" height="2" fill="#e2e8f0" />

          {/* Bookshelf */}
          <rect x="268" y="16" width="38" height="56" fill="#78350f" />
          <rect x="271" y="20" width="32" height="14" fill="#451a03" />
          <rect x="271" y="38" width="32" height="14" fill="#451a03" />
          <rect x="273" y="23" width="5" height="11" fill="#ef4444" />
          <rect x="279" y="25" width="4" height="9" fill="#3b82f6" />
          <rect x="284" y="22" width="6" height="12" fill="#10b981" />
          <rect x="274" y="41" width="6" height="11" fill="#f59e0b" />
          <rect x="282" y="42" width="5" height="10" fill="#a855f7" />

          {/* Potted Plant */}
          <rect x="242" y="58" width="14" height="14" fill="#b45309" />
          <rect x="240" y="56" width="18" height="3" fill="#d97706" />
          <rect x="246" y="46" width="4" height="10" fill="#16a34a" />
          <rect x="242" y="48" width="4" height="6" fill="#22c55e" />
          <rect x="250" y="44" width="4" height="8" fill="#22c55e" />

          {/* Central Desk */}
          <rect x="76" y="52" width="152" height="6" fill="#92400e" />
          <rect x="82" y="58" width="8" height="16" fill="#78350f" />
          <rect x="214" y="58" width="8" height="16" fill="#78350f" />

          {/* Monitor 1 (Detective / Search) */}
          <rect x="92" y="30" width="36" height="20" fill="#0f172a" />
          <rect x="94" y="32" width="32" height="14" fill={activeRole === 'detective' ? '#064e3b' : '#1e293b'} />
          <rect x="108" y="50" width="4" height="2" fill="#64748b" />
          <rect x="97" y="35" width={tick === 0 ? 18 : 24} height="2" fill="#34d399" />
          <rect x="97" y="39" width={tick === 1 ? 22 : 12} height="2" fill="#38bdf8" />

          {/* Monitor 2 (Coder / Patch) */}
          <rect x="142" y="28" width="40" height="22" fill="#0f172a" />
          <rect x="144" y="30" width="36" height="16" fill={activeRole === 'coder' ? '#1e1b4b' : '#1e293b'} />
          <rect x="160" y="50" width="4" height="2" fill="#64748b" />
          <rect x="147" y="33" width={tick === 0 ? 26 : 16} height="2" fill="#a78bfa" />
          <rect x="147" y="37" width={tick === 1 ? 28 : 20} height="2" fill="#fbbf24" />
          <rect x="147" y="41" width="14" height="2" fill="#34d399" />

          {/* Coffee Mug with Steam */}
          <rect x="200" y="44" width="8" height="8" fill="#f8fafc" />
          <rect x="208" y="46" width="2" height="4" fill="#e2e8f0" />
          <rect x={tick === 0 ? 202 : 204} y="38" width="2" height="3" fill="#cbd5e1" opacity="0.7" />
          <rect x={tick === 1 ? 205 : 203} y="35" width="2" height="2" fill="#cbd5e1" opacity="0.5" />

          {/* === CHARACTER 1: DETEKTIF (x=96) === */}
          <g transform={`translate(96, ${activeRole === 'detective' ? 48 + bobY : 50})`}>
            {/* Detective Hat */}
            <rect x="2" y="0" width="16" height="3" fill="#b45309" />
            <rect x="4" y="-3" width="12" height="3" fill="#d97706" />
            {/* Head */}
            <rect x="4" y="3" width="12" height="10" fill="#fde68a" />
            <rect x="6" y="7" width="2" height="2" fill="#0f172a" />
            <rect x="12" y="7" width="2" height="2" fill="#0f172a" />
            {/* Coat */}
            <rect x="3" y="13" width="14" height="11" fill="#92400e" />
            {/* Magnifying Glass when active */}
            {activeRole === 'detective' && (
              <g transform={`translate(${tick === 0 ? 16 : 18}, 6)`}>
                <rect x="0" y="0" width="6" height="6" fill="#38bdf8" />
                <rect x="1" y="1" width="4" height="4" fill="#bae6fd" />
                <rect x="5" y="5" width="3" height="3" fill="#cbd5e1" />
              </g>
            )}
          </g>

          {/* === CHARACTER 2: CODER (x=152) === */}
          <g transform={`translate(152, ${activeRole === 'coder' ? 48 + bobY : 50})`}>
            {/* Headset */}
            <rect x="3" y="1" width="14" height="2" fill="#6366f1" />
            <rect x="2" y="3" width="2" height="6" fill="#4f46e5" />
            <rect x="16" y="3" width="2" height="6" fill="#4f46e5" />
            {/* Head + Glasses */}
            <rect x="4" y="3" width="12" height="10" fill="#fed7aa" />
            <rect x="5" y="6" width="4" height="3" fill="#0f172a" />
            <rect x="11" y="6" width="4" height="3" fill="#0f172a" />
            <rect x="9" y="7" width="2" height="1" fill="#334155" />
            {/* Hoodie */}
            <rect x="3" y="13" width="14" height="11" fill="#4f46e5" />
            {/* Typing Spark when active */}
            {activeRole === 'coder' && (
              <rect x={tick === 0 ? 6 : 12} y="15" width="3" height="2" fill="#fbbf24" />
            )}
          </g>

          {/* === CHARACTER 3: REVIEWER (x=196) === */}
          <g transform={`translate(196, ${activeRole === 'reviewer' ? 48 + bobY : 50})`}>
            {/* Hair */}
            <rect x="4" y="0" width="12" height="4" fill="#0f172a" />
            {/* Head */}
            <rect x="4" y="3" width="12" height="10" fill="#fde68a" />
            <rect x="6" y="7" width="2" height="2" fill="#0f172a" />
            <rect x="12" y="7" width="2" height="2" fill="#0f172a" />
            {/* Vest */}
            <rect x="3" y="13" width="14" height="11" fill="#059669" />
            {/* Checklist Badge when active */}
            {activeRole === 'reviewer' && (
              <g transform="translate(15, 7)">
                <rect x="0" y="0" width="7" height="9" fill="#ffffff" />
                <rect x="1" y="2" width="5" height="1" fill="#10b981" />
                <rect x="1" y="4" width="5" height="1" fill="#10b981" />
                <rect x="1" y="6" width="3" height="1" fill="#10b981" />
              </g>
            )}
          </g>
        </svg>
      </div>
    </div>
  );
};
