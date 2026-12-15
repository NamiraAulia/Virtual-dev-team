import React, { useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  Building2,
  Play,
  Radio,
  Square,
  Terminal,
} from 'lucide-react';
import type { Task, TaskLogEntry, TaskStatus } from '../types';
import { useLanguage } from '../context/LanguageContext';

export type OfficeRole = 'detective' | 'pm' | 'coder' | 'reviewer';
export type OfficeZone = 'lounge' | 'detective' | 'pm' | 'coder' | 'qa';

interface Office2DFullPageProps {
  activeTask?: Task | null;
  logs: TaskLogEntry[];
  isExploring: boolean;
  onGoToDashboard: () => void;
}

const ZONE_COORDS: Record<OfficeZone, { x: number; y: number }> = {
  lounge: { x: 155, y: 330 },
  detective: { x: 155, y: 135 },
  pm: { x: 450, y: 135 },
  coder: { x: 745, y: 135 },
  qa: { x: 690, y: 330 },
};

const LOUNGE_OFFSETS: Record<OfficeRole, { dx: number; dy: number }> = {
  detective: { dx: -70, dy: 0 },
  pm: { dx: -20, dy: 12 },
  coder: { dx: 30, dy: 0 },
  reviewer: { dx: 80, dy: 12 },
};

const ROLE_COLORS: Record<
  OfficeRole,
  { body: string; accent: string; badgeBg: string; badgeText: string }
> = {
  detective: {
    body: '#0f766e',
    accent: '#2dd4bf',
    badgeBg: 'bg-teal-500/15 border-teal-500/40',
    badgeText: 'text-teal-300',
  },
  pm: {
    body: '#b45309',
    accent: '#fbbf24',
    badgeBg: 'bg-amber-500/15 border-amber-500/40',
    badgeText: 'text-amber-300',
  },
  coder: {
    body: '#0369a1',
    accent: '#38bdf8',
    badgeBg: 'bg-sky-500/15 border-sky-500/40',
    badgeText: 'text-sky-300',
  },
  reviewer: {
    body: '#6d28d9',
    accent: '#c084fc',
    badgeBg: 'bg-violet-500/15 border-violet-500/40',
    badgeText: 'text-violet-300',
  },
};

const DEMO_STEPS: Array<{
  role: OfficeRole;
  zone: OfficeZone;
  bubbleKey: 'detective' | 'pmDrafting' | 'pmWaiting' | 'coder' | 'reviewer' | 'patchReady';
  tool: string;
}> = [
  { role: 'detective', zone: 'detective', bubbleKey: 'detective', tool: 'read_file' },
  { role: 'pm', zone: 'pm', bubbleKey: 'pmDrafting', tool: 'pm_plan' },
  { role: 'pm', zone: 'pm', bubbleKey: 'pmWaiting', tool: 'plan_ready' },
  { role: 'coder', zone: 'coder', bubbleKey: 'coder', tool: 'synthesize_patch' },
  { role: 'reviewer', zone: 'qa', bubbleKey: 'reviewer', tool: 'ast_verifier' },
  { role: 'reviewer', zone: 'qa', bubbleKey: 'patchReady', tool: 'patch_ready' },
];

function deriveActiveOfficeState(
  status: TaskStatus | undefined,
  logs: TaskLogEntry[],
  isExploring: boolean,
): {
  activeRole: OfficeRole | null;
  activeZone: OfficeZone;
  bubbleKey: 'idle' | 'detective' | 'pmDrafting' | 'pmWaiting' | 'coder' | 'reviewer' | 'patchReady';
  toolLabel: string | null;
} {
  const lastLog = logs.length > 0 ? logs[logs.length - 1] : null;
  const tool = lastLog?.tool_name?.toLowerCase() ?? null;

  if (status === 'plan_ready') {
    return {
      activeRole: 'pm',
      activeZone: 'pm',
      bubbleKey: 'pmWaiting',
      toolLabel: 'plan_ready',
    };
  }

  if (
    status === 'patch_ready' ||
    status === 'approved' ||
    status === 'pr_created' ||
    status === 'merged_deploying' ||
    status === 'healed_verified'
  ) {
    return {
      activeRole: 'reviewer',
      activeZone: 'qa',
      bubbleKey: 'patchReady',
      toolLabel: tool ?? status,
    };
  }

  if (isExploring || status === 'exploring') {
    if (tool === 'pm_plan') {
      return {
        activeRole: 'pm',
        activeZone: 'pm',
        bubbleKey: 'pmDrafting',
        toolLabel: tool,
      };
    }
    if (
      !tool ||
      [
        'detective_start',
        'prefetch_files',
        'list_directory',
        'read_file',
        'search_code',
        'owner_feedback',
      ].includes(tool)
    ) {
      return {
        activeRole: 'detective',
        activeZone: 'detective',
        bubbleKey: 'detective',
        toolLabel: tool ?? 'exploring',
      };
    }
    if (tool.includes('verif') || tool.includes('ast') || tool.includes('review')) {
      return {
        activeRole: 'reviewer',
        activeZone: 'qa',
        bubbleKey: 'reviewer',
        toolLabel: tool,
      };
    }
    return {
      activeRole: 'coder',
      activeZone: 'coder',
      bubbleKey: 'coder',
      toolLabel: tool,
    };
  }

  return {
    activeRole: null,
    activeZone: 'lounge',
    bubbleKey: 'idle',
    toolLabel: tool,
  };
}

export const Office2DFullPage: React.FC<Office2DFullPageProps> = ({
  activeTask,
  logs,
  isExploring,
  onGoToDashboard,
}) => {
  const { t } = useLanguage();
  const [isDemoMode, setIsDemoMode] = useState(false);
  const [demoIndex, setDemoIndex] = useState(0);
  const [tick, setTick] = useState(0);

  const [positions, setPositions] = useState<Record<OfficeRole, { x: number; y: number }>>(() => ({
    detective: {
      x: ZONE_COORDS.lounge.x + LOUNGE_OFFSETS.detective.dx,
      y: ZONE_COORDS.lounge.y + LOUNGE_OFFSETS.detective.dy,
    },
    pm: {
      x: ZONE_COORDS.lounge.x + LOUNGE_OFFSETS.pm.dx,
      y: ZONE_COORDS.lounge.y + LOUNGE_OFFSETS.pm.dy,
    },
    coder: {
      x: ZONE_COORDS.lounge.x + LOUNGE_OFFSETS.coder.dx,
      y: ZONE_COORDS.lounge.y + LOUNGE_OFFSETS.coder.dy,
    },
    reviewer: {
      x: ZONE_COORDS.lounge.x + LOUNGE_OFFSETS.reviewer.dx,
      y: ZONE_COORDS.lounge.y + LOUNGE_OFFSETS.reviewer.dy,
    },
  }));

  const [facing, setFacing] = useState<Record<OfficeRole, 'left' | 'right'>>({
    detective: 'right',
    pm: 'right',
    coder: 'left',
    reviewer: 'left',
  });

  // 2-frame animation ticker
  useEffect(() => {
    const id = window.setInterval(() => setTick((v) => (v + 1) % 2), 350);
    return () => window.clearInterval(id);
  }, []);

  // Demo tour cycle
  useEffect(() => {
    if (!isDemoMode) return;
    const id = window.setInterval(() => {
      setDemoIndex((prev) => (prev + 1) % DEMO_STEPS.length);
    }, 3200);
    return () => window.clearInterval(id);
  }, [isDemoMode]);

  const liveState = useMemo(
    () => deriveActiveOfficeState(activeTask?.status, logs, isExploring),
    [activeTask?.status, logs, isExploring],
  );

  const currentState = useMemo(() => {
    if (isDemoMode) {
      const step = DEMO_STEPS[demoIndex];
      return {
        activeRole: step.role,
        activeZone: step.zone,
        bubbleKey: step.bubbleKey,
        toolLabel: step.tool,
      };
    }
    return liveState;
  }, [isDemoMode, demoIndex, liveState]);

  const targetCoords = useMemo(() => {
    const roles: OfficeRole[] = ['detective', 'pm', 'coder', 'reviewer'];
    const map = {} as Record<OfficeRole, { x: number; y: number; zone: OfficeZone }>;
    for (const role of roles) {
      if (currentState.activeRole === role) {
        const dest = ZONE_COORDS[currentState.activeZone];
        map[role] = { x: dest.x, y: dest.y, zone: currentState.activeZone };
      } else {
        const lounge = ZONE_COORDS.lounge;
        const offset = LOUNGE_OFFSETS[role];
        map[role] = { x: lounge.x + offset.dx, y: lounge.y + offset.dy, zone: 'lounge' };
      }
    }
    return map;
  }, [currentState.activeRole, currentState.activeZone]);

  // Smooth walking interpolation toward target coordinates
  useEffect(() => {
    const id = window.setInterval(() => {
      setPositions((prev) => {
        let changed = false;
        const next = { ...prev };
        const nextFacing: Partial<Record<OfficeRole, 'left' | 'right'>> = {};
        const roles: OfficeRole[] = ['detective', 'pm', 'coder', 'reviewer'];

        for (const role of roles) {
          const cur = prev[role];
          const target = targetCoords[role];
          const dx = target.x - cur.x;
          const dy = target.y - cur.y;
          const dist = Math.hypot(dx, dy);
          if (dist > 2) {
            changed = true;
            const speed = Math.min(8, dist);
            next[role] = {
              x: cur.x + (dx / dist) * speed,
              y: cur.y + (dy / dist) * speed,
            };
            if (Math.abs(dx) > 1) {
              nextFacing[role] = dx > 0 ? 'right' : 'left';
            }
          } else if (dist > 0) {
            changed = true;
            next[role] = { x: target.x, y: target.y };
          }
        }

        if (Object.keys(nextFacing).length > 0) {
          setFacing((f) => ({ ...f, ...nextFacing }));
        }
        return changed ? next : prev;
      });
    }, 40);
    return () => window.clearInterval(id);
  }, [targetCoords]);

  const roleLabel = (role: OfficeRole) => t.office2d.roles[role];
  const zoneLabel = (zone: OfficeZone) => t.office2d.zones[zone];
  const bubbleText = t.office2d.bubbles[currentState.bubbleKey];
  const recentLogs = useMemo(() => logs.slice(-8).reverse(), [logs]);

  const renderCharacter = (role: OfficeRole) => {
    const pos = positions[role];
    const target = targetCoords[role];
    const isWalking = Math.hypot(target.x - pos.x, target.y - pos.y) > 3;
    const isActive = currentState.activeRole === role;
    const colors = ROLE_COLORS[role];
    const bobY = isWalking ? (tick === 0 ? -3 : 0) : isActive && tick === 1 ? -2 : 0;
    const legOffset = isWalking ? (tick === 0 ? -3 : 3) : 0;
    const flipX = facing[role] === 'left' ? -1 : 1;

    return (
      <g key={role} transform={`translate(${Math.round(pos.x)}, ${Math.round(pos.y)})`}>
        {/* Shadow */}
        <ellipse cx="0" cy="24" rx="14" ry="5" fill="#020617" opacity="0.55" />

        {/* Speech Bubble for active character */}
        {isActive && (
          <g transform="translate(0, -56)">
            <rect
              x="-86"
              y="-22"
              width="172"
              height="24"
              rx="6"
              fill="#0f172a"
              stroke={colors.accent}
              strokeWidth="1.5"
            />
            <polygon points="-5,2 5,2 0,8" fill={colors.accent} />
            <text
              x="0"
              y="-6"
              textAnchor="middle"
              fill="#f8fafc"
              fontSize="10"
              fontFamily="monospace"
            >
              {bubbleText.length > 28 ? `${bubbleText.slice(0, 26)}..` : bubbleText}
            </text>
          </g>
        )}

        {/* Pixel Character Sprite */}
        <g transform={`translate(0, ${bobY}) scale(${flipX}, 1)`}>
          {/* Head */}
          <rect x="-10" y="-32" width="20" height="16" rx="3" fill="#fde68a" />
          {/* Hair / Hat */}
          <rect x="-11" y="-35" width="22" height="6" rx="2" fill={colors.body} />
          {/* Eyes */}
          <rect x="2" y="-26" width="3" height="3" fill="#0f172a" />
          <rect x="-5" y="-26" width="3" height="3" fill="#0f172a" />
          {/* Torso */}
          <rect x="-11" y="-15" width="22" height="20" rx="3" fill={colors.body} />
          <rect x="-4" y="-15" width="8" height="20" fill={colors.accent} opacity="0.35" />
          {/* Role Prop */}
          {role === 'detective' && (
            <circle cx="14" cy="-8" r="4" fill="none" stroke="#5eead4" strokeWidth="2" />
          )}
          {role === 'pm' && (
            <rect x="11" y="-12" width="6" height="9" rx="1" fill="#fef3c7" />
          )}
          {role === 'coder' && (
            <rect x="11" y="-10" width="8" height="6" rx="1" fill="#38bdf8" />
          )}
          {role === 'reviewer' && (
            <rect x="11" y="-11" width="7" height="8" rx="1" fill="#e9d5ff" />
          )}
          {/* Legs */}
          <rect x={-8 + legOffset} y="6" width="6" height="14" rx="1" fill="#1e293b" />
          <rect x={2 - legOffset} y="6" width="6" height="14" rx="1" fill="#1e293b" />
        </g>

        {/* Nameplate */}
        <g transform="translate(0, 36)">
          <rect
            x="-34"
            y="-9"
            width="68"
            height="14"
            rx="4"
            fill={isActive ? colors.body : '#0f172a'}
            stroke={isActive ? colors.accent : '#334155'}
            strokeWidth="1"
          />
          <text
            x="0"
            y="1"
            textAnchor="middle"
            fill="#f8fafc"
            fontSize="9"
            fontFamily="monospace"
            fontWeight="bold"
          >
            {roleLabel(role)}
          </text>
        </g>
      </g>
    );
  };

  return (
    <div className="space-y-5">
      {/* Header & Controls */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4 text-slate-100">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-500/20 border border-indigo-500/40 flex items-center justify-center text-indigo-300">
            <Building2 className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-bold text-white">{t.office2d.title}</h2>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold border ${
                  isDemoMode
                    ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                    : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                }`}
              >
                {isDemoMode ? t.office2d.modeDemo : t.office2d.modeLive}
              </span>
            </div>
            <p className="text-xs text-slate-400 mt-0.5">{t.office2d.subtitle}</p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {!isDemoMode && activeTask?.status === 'plan_ready' && (
            <button
              onClick={onGoToDashboard}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-amber-500/20 text-amber-200 border border-amber-500/40 hover:bg-amber-500/30 transition-colors cursor-pointer"
            >
              <span>{t.office2d.decisionNeededCta}</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}
          {!isDemoMode && activeTask?.status === 'patch_ready' && (
            <button
              onClick={onGoToDashboard}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-emerald-500/20 text-emerald-200 border border-emerald-500/40 hover:bg-emerald-500/30 transition-colors cursor-pointer"
            >
              <span>{t.office2d.patchReadyCta}</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            onClick={() => {
              setDemoIndex(0);
              setIsDemoMode((prev) => !prev);
            }}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
              isDemoMode
                ? 'bg-rose-500/20 text-rose-200 border-rose-500/40 hover:bg-rose-500/30'
                : 'bg-indigo-600 text-white border-indigo-500 hover:bg-indigo-500'
            }`}
          >
            {isDemoMode ? <Square className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            <span>{isDemoMode ? t.office2d.demoStop : t.office2d.demoStart}</span>
          </button>
        </div>
      </div>

      {/* Active Task Banner */}
      <div className="bg-white border border-slate-200 rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
        {activeTask ? (
          <>
            <div className="flex items-center gap-2 font-mono">
              <span className="text-slate-400 uppercase text-[10px] font-bold">
                {t.office2d.activeTaskLabel}:
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-semibold">
                {activeTask.repo_full_name}
              </span>
              <span className="font-sans font-semibold text-slate-900">{activeTask.title}</span>
            </div>
            <div className="flex items-center gap-2 font-mono">
              <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200 text-[11px] font-semibold">
                {activeTask.status}
              </span>
              <button
                onClick={onGoToDashboard}
                className="text-indigo-600 hover:text-indigo-800 font-semibold inline-flex items-center gap-1 cursor-pointer"
              >
                <span>{t.office2d.backToBoard}</span>
                <ArrowRight className="w-3 h-3" />
              </button>
            </div>
          </>
        ) : (
          <div className="text-slate-500 font-mono">{t.office2d.noTaskSelected}</div>
        )}
      </div>

      {/* Main Layout: 2D Office Floor Plan + Side Roster/SSE Panel */}
      <div className="grid grid-cols-1 xl:grid-cols-4 gap-5">
        {/* 2D Floor Plan Canvas */}
        <div className="xl:col-span-3 bg-slate-950 border border-slate-800 rounded-xl p-3 shadow-sm overflow-hidden">
          <svg
            viewBox="0 0 900 430"
            className="w-full h-auto rounded-lg bg-slate-950 select-none"
            style={{ imageRendering: 'pixelated' }}
          >
            {/* Floor Grid Pattern */}
            <defs>
              <pattern id="office-grid" width="30" height="30" patternUnits="userSpaceOnUse">
                <path
                  d="M 30 0 L 0 0 0 30"
                  fill="none"
                  stroke="#1e293b"
                  strokeWidth="1"
                  opacity="0.6"
                />
              </pattern>
            </defs>
            <rect width="900" height="430" fill="#090d16" />
            <rect width="900" height="430" fill="url(#office-grid)" />

            {/* Zone 1: Detective Desk (Top Left) */}
            <g transform="translate(30, 25)">
              <rect
                width="250"
                height="165"
                rx="10"
                fill="#0f172a"
                stroke={currentState.activeZone === 'detective' ? '#2dd4bf' : '#1e293b'}
                strokeWidth={currentState.activeZone === 'detective' ? '2.5' : '1.5'}
              />
              <text x="14" y="24" fill="#5eead4" fontSize="11" fontFamily="monospace" fontWeight="bold">
                {t.office2d.zones.detective}
              </text>
              {/* Desk & Monitor */}
              <rect x="75" y="55" width="100" height="34" rx="4" fill="#1e293b" stroke="#334155" />
              <rect x="98" y="42" width="28" height="18" rx="2" fill="#0f766e" />
              <rect x="132" y="42" width="22" height="18" rx="2" fill="#134e4a" />
            </g>

            {/* Zone 2: PM & Decision Table (Top Center) */}
            <g transform="translate(325, 25)">
              <rect
                width="250"
                height="165"
                rx="10"
                fill="#0f172a"
                stroke={currentState.activeZone === 'pm' ? '#fbbf24' : '#1e293b'}
                strokeWidth={currentState.activeZone === 'pm' ? '2.5' : '1.5'}
              />
              <text x="14" y="24" fill="#fcd34d" fontSize="11" fontFamily="monospace" fontWeight="bold">
                {t.office2d.zones.pm}
              </text>
              {/* Whiteboard A/B/C */}
              <rect x="70" y="38" width="110" height="32" rx="3" fill="#1e293b" stroke="#f59e0b" strokeOpacity="0.45" />
              <text x="125" y="58" textAnchor="middle" fill="#fde68a" fontSize="10" fontFamily="monospace">
                PLAN A | B | C
              </text>
              <rect x="85" y="76" width="80" height="22" rx="4" fill="#334155" />
            </g>

            {/* Zone 3: Coder Workstation (Top Right) */}
            <g transform="translate(620, 25)">
              <rect
                width="250"
                height="165"
                rx="10"
                fill="#0f172a"
                stroke={currentState.activeZone === 'coder' ? '#38bdf8' : '#1e293b'}
                strokeWidth={currentState.activeZone === 'coder' ? '2.5' : '1.5'}
              />
              <text x="14" y="24" fill="#7dd3fc" fontSize="11" fontFamily="monospace" fontWeight="bold">
                {t.office2d.zones.coder}
              </text>
              {/* Dual Monitors */}
              <rect x="75" y="55" width="100" height="34" rx="4" fill="#1e293b" stroke="#334155" />
              <rect x="88" y="40" width="32" height="20" rx="2" fill="#0284c7" />
              <rect x="126" y="40" width="32" height="20" rx="2" fill="#0369a1" />
            </g>

            {/* Zone 4: Lounge & Coffee Corner (Bottom Left) */}
            <g transform="translate(30, 235)">
              <rect
                width="360"
                height="170"
                rx="10"
                fill="#0f172a"
                stroke={currentState.activeZone === 'lounge' ? '#64748b' : '#1e293b'}
                strokeWidth="1.5"
              />
              <text x="14" y="24" fill="#94a3b8" fontSize="11" fontFamily="monospace" fontWeight="bold">
                {t.office2d.zones.lounge}
              </text>
              {/* Coffee Machine & Sofa */}
              <rect x="24" y="48" width="30" height="38" rx="4" fill="#334155" />
              <rect x="30" y="56" width="18" height="12" rx="2" fill="#92400e" />
              <rect x="90" y="48" width="160" height="28" rx="6" fill="#1e293b" stroke="#334155" />
            </g>

            {/* Zone 5: QA & Patch Bench (Bottom Right) */}
            <g transform="translate(470, 235)">
              <rect
                width="400"
                height="170"
                rx="10"
                fill="#0f172a"
                stroke={currentState.activeZone === 'qa' ? '#c084fc' : '#1e293b'}
                strokeWidth={currentState.activeZone === 'qa' ? '2.5' : '1.5'}
              />
              <text x="14" y="24" fill="#d8b4fe" fontSize="11" fontFamily="monospace" fontWeight="bold">
                {t.office2d.zones.qa}
              </text>
              {/* QA Bench & .patch box */}
              <rect x="145" y="48" width="150" height="32" rx="4" fill="#1e293b" stroke="#6d28d9" strokeOpacity="0.6" />
              <rect x="255" y="38" width="32" height="20" rx="3" fill="#581c87" />
              <text x="271" y="51" textAnchor="middle" fill="#f3e8ff" fontSize="8" fontFamily="monospace">
                .patch
              </text>
            </g>

            {/* Walkways */}
            <line x1="210" y1="212" x2="700" y2="212" stroke="#1e293b" strokeDasharray="6 6" strokeWidth="2" />

            {/* Characters */}
            {(['detective', 'pm', 'coder', 'reviewer'] as OfficeRole[]).map(renderCharacter)}
          </svg>
        </div>

        {/* Right Panel: Roster & Live SSE Feed */}
        <div className="space-y-4">
          {/* Team Roster */}
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3 text-slate-100">
            <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-slate-400">
              {t.office2d.rosterTitle}
            </h3>
            <div className="space-y-2">
              {(['detective', 'pm', 'coder', 'reviewer'] as OfficeRole[]).map((role) => {
                const isActive = currentState.activeRole === role;
                const zone = targetCoords[role].zone;
                const colors = ROLE_COLORS[role];
                const statusLabel = isActive
                  ? currentState.bubbleKey === 'pmWaiting'
                    ? t.office2d.statusWaiting
                    : t.office2d.statusWorking
                  : t.office2d.statusStandby;

                return (
                  <div
                    key={role}
                    className={`p-2.5 rounded-lg border transition-colors ${
                      isActive ? colors.badgeBg : 'bg-slate-950/60 border-slate-800'
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className={`font-bold ${isActive ? colors.badgeText : 'text-slate-200'}`}>
                        {roleLabel(role)}
                      </span>
                      <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-900 text-slate-300 border border-slate-700">
                        {statusLabel}
                      </span>
                    </div>
                    <div className="text-[11px] font-mono text-slate-400 mt-1">
                      {zoneLabel(zone)}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Live SSE Feed */}
          <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3 text-slate-100">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Terminal className="w-3.5 h-3.5 text-indigo-400" />
                <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-slate-400">
                  {t.office2d.liveFeedTitle}
                </h3>
              </div>
              {isExploring && <Radio className="w-3.5 h-3.5 text-emerald-400 animate-pulse" />}
            </div>

            {recentLogs.length === 0 ? (
              <p className="text-xs font-mono text-slate-500 py-3">{t.office2d.emptyFeed}</p>
            ) : (
              <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                {recentLogs.map((log) => (
                  <div
                    key={log.id}
                    className="p-2 rounded bg-slate-950 border border-slate-800/80 text-[11px] font-mono"
                  >
                    <div className="flex items-center justify-between text-indigo-300 font-semibold">
                      <span>{log.tool_name}</span>
                      <span className="text-slate-500">#{log.step_number}</span>
                    </div>
                    {log.tool_output && (
                      <div className="text-slate-400 mt-0.5 truncate">{log.tool_output}</div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
