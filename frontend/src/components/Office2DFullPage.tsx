import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FlaskConical,
  MousePointerClick,
  Play,
  Radio,
  ShieldAlert,
  ShieldCheck,
  Siren,
  Square,
  Terminal,
  X,
} from 'lucide-react';
import type { Task, TaskLogEntry, TaskStatus } from '../types';
import { useLanguage } from '../context/LanguageContext';

export type OfficeRole = 'detective' | 'pm' | 'coder' | 'reviewer';
export type OfficeZone = 'lounge' | 'detective' | 'pm' | 'coder' | 'qa';

type BubbleKey =
  | 'idle'
  | 'detective'
  | 'pmWaiting'
  | 'pmDrafting'
  | 'deliberatingPm'
  | 'deliberatingDev'
  | 'deliberatingQa'
  | 'coder'
  | 'reviewer'
  | 'patchReady'
  | 'rollbackAlert'
  | 'rollbackWatchdog'
  | 'watchdogOk'
  | 'watchdogDeploying';

type WatchdogMode = 'idle' | 'monitoring' | 'verified' | 'rollback';

interface RolePlacement {
  zone: OfficeZone;
  dx?: number;
  dy?: number;
  bubbleKey?: BubbleKey;
}

interface OfficeAnimationState {
  activeRoles: OfficeRole[];
  activeZones: OfficeZone[];
  placements: Partial<Record<OfficeRole, RolePlacement>>;
  watchdogMode: WatchdogMode;
  toolLabel: string | null;
}

interface Office2DFullPageProps {
  activeTask?: Task | null;
  logs: TaskLogEntry[];
  isExploring: boolean;
  onGoToDashboard: () => void;
}

const ZONE_COORDS: Record<OfficeZone, { x: number; y: number }> = {
  lounge: { x: 185, y: 335 },
  detective: { x: 155, y: 138 },
  pm: { x: 450, y: 138 },
  coder: { x: 745, y: 138 },
  qa: { x: 670, y: 335 },
};

const LOUNGE_OFFSETS: Record<OfficeRole, { dx: number; dy: number }> = {
  detective: { dx: -90, dy: 0 },
  pm: { dx: -30, dy: 12 },
  coder: { dx: 30, dy: 0 },
  reviewer: { dx: 90, dy: 12 },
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
    badgeBg: 'bg-warning-container0/15 border-amber-500/40',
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

const DEMO_STEPS: OfficeAnimationState[] = [
  // 1. Exploring: Detective & Developer walk to bookshelf/server rack to read repo
  {
    activeRoles: ['detective', 'coder'],
    activeZones: ['detective'],
    placements: {
      detective: { zone: 'detective', dx: -42, dy: 2, bubbleKey: 'detective' },
      coder: { zone: 'detective', dx: 42, dy: 6, bubbleKey: 'detective' },
    },
    watchdogMode: 'idle',
    toolLabel: 'read_file',
  },
  // 2. Deliberating: PM, Dev, and QA gather around the meeting table with chat bubbles
  {
    activeRoles: ['pm', 'coder', 'reviewer'],
    activeZones: ['pm'],
    placements: {
      pm: { zone: 'pm', dx: 0, dy: -6, bubbleKey: 'deliberatingPm' },
      coder: { zone: 'pm', dx: -68, dy: 12, bubbleKey: 'deliberatingDev' },
      reviewer: { zone: 'pm', dx: 68, dy: 12, bubbleKey: 'deliberatingQa' },
    },
    watchdogMode: 'idle',
    toolLabel: 'deliberating',
  },
  // 3. Coding: Developer synthesizes patch
  {
    activeRoles: ['coder'],
    activeZones: ['coder'],
    placements: {
      coder: { zone: 'coder', dx: 0, dy: 0, bubbleKey: 'coder' },
    },
    watchdogMode: 'idle',
    toolLabel: 'synthesize_patch',
  },
  // 4. Verifying: QA checks AST, Sandbox Test & Policy Gate
  {
    activeRoles: ['reviewer'],
    activeZones: ['qa'],
    placements: {
      reviewer: { zone: 'qa', dx: -20, dy: 0, bubbleKey: 'reviewer' },
    },
    watchdogMode: 'monitoring',
    toolLabel: 'sandbox_test',
  },
  // 5. Auto-Rolled Back: Watchdog red siren flashes, Detective & Dev return to investigation desk
  {
    activeRoles: ['detective', 'coder', 'reviewer'],
    activeZones: ['detective', 'qa'],
    placements: {
      detective: { zone: 'detective', dx: -40, dy: 2, bubbleKey: 'rollbackAlert' },
      coder: { zone: 'detective', dx: 40, dy: 6, bubbleKey: 'rollbackAlert' },
      reviewer: { zone: 'qa', dx: 45, dy: 0, bubbleKey: 'rollbackWatchdog' },
    },
    watchdogMode: 'rollback',
    toolLabel: 'auto_rolled_back',
  },
  // 6. Healed & Verified: Watchdog beacon turns emerald safe
  {
    activeRoles: ['reviewer'],
    activeZones: ['qa'],
    placements: {
      reviewer: { zone: 'qa', dx: 30, dy: 0, bubbleKey: 'watchdogOk' },
    },
    watchdogMode: 'verified',
    toolLabel: 'healed_verified',
  },
];

function deriveActiveOfficeState(
  status: TaskStatus | undefined,
  logs: TaskLogEntry[],
  isExploring: boolean,
): OfficeAnimationState {
  const lastLog = logs.length > 0 ? logs[logs.length - 1] : null;
  const tool = lastLog?.tool_name?.toLowerCase() ?? null;

  // L5 Auto-Rollback: red siren in Watchdog + Detective & Dev return to investigation desk
  if (status === 'auto_rolled_back') {
    return {
      activeRoles: ['detective', 'coder', 'reviewer'],
      activeZones: ['detective', 'qa'],
      placements: {
        detective: { zone: 'detective', dx: -40, dy: 2, bubbleKey: 'rollbackAlert' },
        coder: { zone: 'detective', dx: 40, dy: 6, bubbleKey: 'rollbackAlert' },
        reviewer: { zone: 'qa', dx: 45, dy: 0, bubbleKey: 'rollbackWatchdog' },
      },
      watchdogMode: 'rollback',
      toolLabel: tool ?? 'auto_rolled_back',
    };
  }

  // L5 Watchdog Monitoring (Merged & Deploying)
  if (status === 'merged_deploying') {
    return {
      activeRoles: ['reviewer'],
      activeZones: ['qa'],
      placements: {
        reviewer: { zone: 'qa', dx: 35, dy: 0, bubbleKey: 'watchdogDeploying' },
      },
      watchdogMode: 'monitoring',
      toolLabel: tool ?? 'merged_deploying',
    };
  }

  // L5 Watchdog Verified Safe
  if (status === 'healed_verified') {
    return {
      activeRoles: ['reviewer'],
      activeZones: ['qa'],
      placements: {
        reviewer: { zone: 'qa', dx: 35, dy: 0, bubbleKey: 'watchdogOk' },
      },
      watchdogMode: 'verified',
      toolLabel: tool ?? 'healed_verified',
    };
  }

  // Deliberating / Plan Ready: PM, Developer, and QA gather around the meeting table
  if (
    status === 'plan_ready' ||
    (tool &&
      (tool.includes('deliberat') ||
        tool.includes('meeting') ||
        tool.includes('brainstorm')))
  ) {
    return {
      activeRoles: ['pm', 'coder', 'reviewer'],
      activeZones: ['pm'],
      placements: {
        pm: {
          zone: 'pm',
          dx: 0,
          dy: -6,
          bubbleKey: status === 'plan_ready' ? 'pmWaiting' : 'deliberatingPm',
        },
        coder: { zone: 'pm', dx: -68, dy: 12, bubbleKey: 'deliberatingDev' },
        reviewer: { zone: 'pm', dx: 68, dy: 12, bubbleKey: 'deliberatingQa' },
      },
      watchdogMode: 'idle',
      toolLabel: tool ?? 'plan_ready',
    };
  }

  if (status === 'patch_ready' || status === 'approved' || status === 'pr_created') {
    return {
      activeRoles: ['reviewer'],
      activeZones: ['qa'],
      placements: {
        reviewer: { zone: 'qa', dx: -10, dy: 0, bubbleKey: 'patchReady' },
      },
      watchdogMode: 'idle',
      toolLabel: tool ?? status,
    };
  }

  if (isExploring || status === 'exploring') {
    if (tool === 'pm_plan') {
      return {
        activeRoles: ['pm', 'coder', 'reviewer'],
        activeZones: ['pm'],
        placements: {
          pm: { zone: 'pm', dx: 0, dy: -6, bubbleKey: 'pmDrafting' },
          coder: { zone: 'pm', dx: -68, dy: 12, bubbleKey: 'deliberatingDev' },
          reviewer: { zone: 'pm', dx: 68, dy: 12, bubbleKey: 'deliberatingQa' },
        },
        watchdogMode: 'idle',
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
      // Exploring: Developer & Detective walk to bookshelf/server area to read repo
      return {
        activeRoles: ['detective', 'coder'],
        activeZones: ['detective'],
        placements: {
          detective: { zone: 'detective', dx: -42, dy: 2, bubbleKey: 'detective' },
          coder: { zone: 'detective', dx: 42, dy: 6, bubbleKey: 'detective' },
        },
        watchdogMode: 'idle',
        toolLabel: tool ?? 'exploring',
      };
    }

    if (
      tool.includes('verif') ||
      tool.includes('ast') ||
      tool.includes('review') ||
      tool.includes('sandbox') ||
      tool.includes('policy')
    ) {
      return {
        activeRoles: ['reviewer'],
        activeZones: ['qa'],
        placements: {
          reviewer: { zone: 'qa', dx: -15, dy: 0, bubbleKey: 'reviewer' },
        },
        watchdogMode: 'monitoring',
        toolLabel: tool,
      };
    }

    return {
      activeRoles: ['coder'],
      activeZones: ['coder'],
      placements: {
        coder: { zone: 'coder', dx: 0, dy: 0, bubbleKey: 'coder' },
      },
      watchdogMode: 'idle',
      toolLabel: tool,
    };
  }

  return {
    activeRoles: [],
    activeZones: ['lounge'],
    placements: {},
    watchdogMode: 'idle',
    toolLabel: tool,
  };
}

function logBelongsToRole(log: TaskLogEntry, role: OfficeRole): boolean {
  const tool = (log.tool_name || '').toLowerCase();
  if (role === 'detective') {
    return (
      tool.includes('detective') ||
      tool.includes('read_file') ||
      tool.includes('list_directory') ||
      tool.includes('search_code') ||
      tool.includes('prefetch') ||
      tool.includes('scan')
    );
  }
  if (role === 'pm') {
    return (
      tool.includes('pm_') ||
      tool.includes('plan') ||
      tool.includes('deliberat') ||
      tool.includes('meeting') ||
      tool.includes('owner') ||
      tool.includes('decide')
    );
  }
  if (role === 'coder') {
    return (
      tool.includes('patch') ||
      tool.includes('synth') ||
      tool.includes('coder') ||
      tool.includes('repair') ||
      tool.includes('github') ||
      tool.includes('pr_') ||
      tool.includes('ci_')
    );
  }
  // reviewer / qa / watchdog
  return (
    tool.includes('qa') ||
    tool.includes('review') ||
    tool.includes('ast') ||
    tool.includes('verif') ||
    tool.includes('sandbox') ||
    tool.includes('policy') ||
    tool.includes('watchdog') ||
    tool.includes('rollback')
  );
}

export const Office2DFullPage: React.FC<Office2DFullPageProps> = ({
  activeTask,
  logs,
  isExploring,
  onGoToDashboard,
}) => {
  const { t, format } = useLanguage();
  const [isDemoMode, setIsDemoMode] = useState(false);
  const [demoIndex, setDemoIndex] = useState(0);
  const [tick, setTick] = useState(0);
  const [inspectedRole, setInspectedRole] = useState<OfficeRole | null>(null);
  const [showAllLogsInDrawer, setShowAllLogsInDrawer] = useState(false);
  const [expandedLogIds, setExpandedLogIds] = useState<Record<string, boolean>>({});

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

  // Close inspector drawer on Escape
  useEffect(() => {
    if (!inspectedRole) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setInspectedRole(null);
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [inspectedRole]);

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
    }, 3400);
    return () => window.clearInterval(id);
  }, [isDemoMode]);

  const liveState = useMemo(
    () => deriveActiveOfficeState(activeTask?.status, logs, isExploring),
    [activeTask?.status, logs, isExploring],
  );

  const currentState = useMemo(
    () => (isDemoMode ? DEMO_STEPS[demoIndex] : liveState),
    [isDemoMode, demoIndex, liveState],
  );

  const targetCoords = useMemo(() => {
    const roles: OfficeRole[] = ['detective', 'pm', 'coder', 'reviewer'];
    const map = {} as Record<OfficeRole, { x: number; y: number; zone: OfficeZone }>;
    for (const role of roles) {
      const placement = currentState.placements[role];
      if (placement) {
        const dest = ZONE_COORDS[placement.zone];
        map[role] = {
          x: dest.x + (placement.dx ?? 0),
          y: dest.y + (placement.dy ?? 0),
          zone: placement.zone,
        };
      } else {
        const lounge = ZONE_COORDS.lounge;
        const offset = LOUNGE_OFFSETS[role];
        map[role] = { x: lounge.x + offset.dx, y: lounge.y + offset.dy, zone: 'lounge' };
      }
    }
    return map;
  }, [currentState.placements]);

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
  const recentLogs = useMemo(() => logs.slice(-8).reverse(), [logs]);

  // Derive Policy Gate & Sandbox data from verification_breakdown or logs
  const breakdown = activeTask?.verification_breakdown ?? null;
  const policyLog = useMemo(
    () =>
      [...logs]
        .reverse()
        .find((l) => (l.tool_name || '').toLowerCase().includes('policy')),
    [logs],
  );
  const sandboxLog = useMemo(
    () =>
      [...logs]
        .reverse()
        .find((l) => (l.tool_name || '').toLowerCase().includes('sandbox')),
    [logs],
  );

  const inspectedRoleLogs = useMemo(() => {
    if (!inspectedRole) return [];
    const filtered = logs.filter((l) => logBelongsToRole(l, inspectedRole));
    return (showAllLogsInDrawer ? logs : filtered).slice().reverse();
  }, [inspectedRole, logs, showAllLogsInDrawer]);

  const inspectedRoleFilteredCount = useMemo(() => {
    if (!inspectedRole) return 0;
    return logs.filter((l) => logBelongsToRole(l, inspectedRole)).length;
  }, [inspectedRole, logs]);

  const openInspector = (role: OfficeRole) => {
    setInspectedRole(role);
    setShowAllLogsInDrawer(false);
  };

  const toggleLogExpand = (logId: string) => {
    setExpandedLogIds((prev) => ({ ...prev, [logId]: !prev[logId] }));
  };

  const renderCharacter = (role: OfficeRole) => {
    const pos = positions[role];
    const target = targetCoords[role];
    const isWalking = Math.hypot(target.x - pos.x, target.y - pos.y) > 3;
    const isActive = currentState.activeRoles.includes(role);
    const isSelected = inspectedRole === role;
    const placement = currentState.placements[role];
    const bubbleKey = placement?.bubbleKey;
    const bubbleText = bubbleKey ? t.office2d.bubbles[bubbleKey] : null;
    const colors = ROLE_COLORS[role];
    const bobY = isWalking ? (tick === 0 ? -3 : 0) : isActive && tick === 1 ? -2 : 0;
    const legOffset = isWalking ? (tick === 0 ? -3 : 3) : 0;
    const flipX = facing[role] === 'left' ? -1 : 1;
    const isRollback = currentState.watchdogMode === 'rollback';

    return (
      <g
        key={role}
        transform={`translate(${Math.round(pos.x)}, ${Math.round(pos.y)})`}
        onClick={() => openInspector(role)}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            openInspector(role);
          }
        }}
        role="button"
        tabIndex={0}
        aria-label={`${t.office2d.inspector.title}: ${roleLabel(role)}`}
        className="cursor-pointer group focus:outline-none"
      >
        {/* Interactive Click Hitbox & Selection Ring */}
        <ellipse
          cx="0"
          cy="22"
          rx="22"
          ry="8"
          fill="none"
          stroke={isSelected ? '#ffffff' : colors.accent}
          strokeWidth={isSelected ? '2' : '1.5'}
          strokeDasharray={isSelected ? undefined : '3 3'}
          opacity={isSelected ? 0.95 : 0.35}
          className="transition-opacity group-hover:opacity-100"
        />

        {/* Shadow */}
        <ellipse cx="0" cy="24" rx="14" ry="5" fill="#020617" opacity="0.55" />

        {/* Speech Bubble for active characters */}
        {isActive && bubbleText && (
          <g transform="translate(0, -54)">
            <rect
              x="-82"
              y="-22"
              width="164"
              height="22"
              rx="6"
              fill={isRollback ? '#450a0a' : '#0f172a'}
              stroke={isRollback ? '#f87171' : colors.accent}
              strokeWidth="1.5"
            />
            <polygon points="-5,0 5,0 0,6" fill={isRollback ? '#f87171' : colors.accent} />
            <text
              x="0"
              y="-8"
              textAnchor="middle"
              fill="#f8fafc"
              fontSize="9.5"
              fontFamily="monospace"
            >
              {bubbleText.length > 26 ? `${bubbleText.slice(0, 24)}..` : bubbleText}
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
            x="-38"
            y="-9"
            width="76"
            height="14"
            rx="4"
            fill={isSelected ? colors.body : isActive ? colors.body : '#0f172a'}
            stroke={isSelected ? '#ffffff' : isActive ? colors.accent : '#334155'}
            strokeWidth={isSelected ? '1.5' : '1'}
          />
          <text
            x="0"
            y="1"
            textAnchor="middle"
            fill="#f8fafc"
            fontSize="8.5"
            fontFamily="monospace"
            fontWeight="bold"
          >
            {roleLabel(role)}
          </text>
        </g>
      </g>
    );
  };

  const isRollbackSiren = currentState.watchdogMode === 'rollback';
  const isWatchdogVerified = currentState.watchdogMode === 'verified';
  const isWatchdogMonitoring = currentState.watchdogMode === 'monitoring';

  return (
    <div className="space-y-4">
      {/* Header & Controls */}
      <div className="bg-light-inverse-surface border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4 text-light-inverse-on-surface">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-light-secondary-container0/20 border border-light-primary/40 flex items-center justify-center text-indigo-300">
            <Building2 className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-sm font-bold text-white">{t.office2d.title}</h2>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-code font-semibold border ${
                  isDemoMode
                    ? 'bg-warning-container0/15 text-amber-300 border-amber-500/40'
                    : 'bg-success-container0/15 text-emerald-300 border-emerald-500/40'
                }`}
              >
                {isDemoMode ? t.office2d.modeDemo : t.office2d.modeLive}
              </span>
            </div>
            <p className="text-xs text-light-on-surface-variant mt-0.5">{t.office2d.subtitle}</p>
          </div>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {!isDemoMode && activeTask?.status === 'plan_ready' && (
            <button
              onClick={onGoToDashboard}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-warning-container0/20 text-amber-200 border border-amber-500/40 hover:bg-warning-container0/30 transition-colors cursor-pointer"
            >
              <span>{t.office2d.decisionNeededCta}</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}
          {!isDemoMode && activeTask?.status === 'patch_ready' && (
            <button
              onClick={onGoToDashboard}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-success-container0/20 text-emerald-200 border border-emerald-500/40 hover:bg-success-container0/30 transition-colors cursor-pointer"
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
                ? 'bg-light-error-container0/20 text-rose-200 border-rose-500/40 hover:bg-light-error-container0/30'
                : 'bg-light-primary text-white border-light-primary hover:bg-light-secondary-container0'
            }`}
          >
            {isDemoMode ? <Square className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            <span>{isDemoMode ? t.office2d.demoStop : t.office2d.demoStart}</span>
          </button>
        </div>
      </div>

      {/* Watchdog Rollback Siren Banner */}
      {isRollbackSiren && (
        <div className="bg-rose-950 border border-rose-500/60 text-rose-100 rounded-xl px-4 py-2.5 flex items-center justify-between flex-wrap gap-2 text-xs font-code shadow-sm">
          <div className="flex items-center gap-2">
            <Siren className="w-4 h-4 text-rose-400 animate-pulse shrink-0" />
            <span className="font-bold">{t.office2d.watchdogSirenActive}</span>
          </div>
          <button
            onClick={() => openInspector('reviewer')}
            className="px-2.5 py-1 rounded-lg bg-light-error hover:bg-light-error-container0 text-white text-[11px] font-semibold cursor-pointer transition-colors"
          >
            {t.office2d.inspector.title} →
          </button>
        </div>
      )}

      {/* Active Task Banner + Click Hint */}
      <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
        {activeTask ? (
          <>
            <div className="flex items-center gap-2 font-code">
              <span className="text-light-on-surface-variant uppercase text-[10px] font-bold">
                {t.office2d.activeTaskLabel}:
              </span>
              <span className="px-2 py-0.5 rounded bg-light-surface-container text-light-on-surface font-semibold">
                {activeTask.repo_full_name}
              </span>
              <span className="font-body font-semibold text-light-on-surface">{activeTask.title}</span>
            </div>
            <div className="flex items-center gap-2 font-code">
              <span className="px-2 py-0.5 rounded-full bg-light-secondary-container text-light-primary border border-light-outline-variant text-[11px] font-semibold">
                {activeTask.status}
              </span>
              <button
                onClick={onGoToDashboard}
                className="text-light-primary hover:text-light-on-secondary-container font-semibold inline-flex items-center gap-1 cursor-pointer"
              >
                <span>{t.office2d.backToBoard}</span>
                <ArrowRight className="w-3 h-3" />
              </button>
            </div>
          </>
        ) : (
          <div className="text-light-on-surface-variant font-code">{t.office2d.noTaskSelected}</div>
        )}
      </div>

      {/* Main Layout: 2D Office Floor Plan + Side Roster/SSE Panel */}
      <div className="grid grid-cols-1 xl:grid-cols-4 gap-5">
        {/* 2D Floor Plan Canvas */}
        <div className="xl:col-span-3 bg-light-inverse-surface border border-slate-800 rounded-xl p-3 shadow-sm overflow-hidden space-y-2">
          <div className="flex items-center justify-between px-1 text-[11px] text-light-on-surface-variant">
            <span className="inline-flex items-center gap-1.5">
              <MousePointerClick className="w-3.5 h-3.5 text-indigo-400" />
              <span>{t.office2d.clickHint}</span>
            </span>
            {currentState.toolLabel && (
              <span className="font-code text-[10px] px-2 py-0.5 rounded bg-light-inverse-surface border border-slate-800 text-indigo-300">
                {currentState.toolLabel}
              </span>
            )}
          </div>

          <svg
            viewBox="0 0 900 430"
            className="w-full h-auto rounded-lg bg-light-inverse-surface select-none"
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

            {/* Zone 1: Repo Rack / Bookshelf & Investigation Desk (Top Left) */}
            <g transform="translate(30, 25)">
              <rect
                width="250"
                height="165"
                rx="10"
                fill="#0f172a"
                stroke={
                  isRollbackSiren
                    ? '#ef4444'
                    : currentState.activeZones.includes('detective')
                      ? '#2dd4bf'
                      : '#1e293b'
                }
                strokeWidth={
                  isRollbackSiren || currentState.activeZones.includes('detective') ? '2.5' : '1.5'
                }
              />
              <text x="14" y="24" fill="#5eead4" fontSize="11" fontFamily="monospace" fontWeight="bold">
                {t.office2d.zones.detective}
              </text>
              {/* Server Rack / Bookshelf */}
              <rect x="16" y="36" width="46" height="58" rx="3" fill="#1e293b" stroke="#0f766e" />
              <rect x="21" y="42" width="36" height="6" rx="1" fill="#0f766e" />
              <circle cx="52" cy="45" r="1.5" fill={tick === 0 ? '#2dd4bf' : '#134e4a'} />
              <rect x="21" y="53" width="36" height="6" rx="1" fill="#0f766e" />
              <circle cx="52" cy="56" r="1.5" fill={tick === 1 ? '#38bdf8' : '#0369a1'} />
              <rect x="21" y="64" width="36" height="6" rx="1" fill="#334155" />
              <rect x="21" y="75" width="36" height="6" rx="1" fill="#334155" />
              {/* Investigation Desk & Dual Monitors */}
              <rect x="84" y="56" width="118" height="34" rx="4" fill="#1e293b" stroke="#334155" />
              <rect x="102" y="42" width="30" height="18" rx="2" fill="#0f766e" />
              <rect x="138" y="42" width="26" height="18" rx="2" fill="#134e4a" />
            </g>

            {/* Zone 2: PM & Team Meeting Table (Top Center) */}
            <g transform="translate(325, 25)">
              <rect
                width="250"
                height="165"
                rx="10"
                fill="#0f172a"
                stroke={currentState.activeZones.includes('pm') ? '#fbbf24' : '#1e293b'}
                strokeWidth={currentState.activeZones.includes('pm') ? '2.5' : '1.5'}
              />
              <text x="14" y="24" fill="#fcd34d" fontSize="11" fontFamily="monospace" fontWeight="bold">
                {t.office2d.zones.pm}
              </text>
              {/* Whiteboard A/B/C */}
              <rect x="70" y="34" width="110" height="28" rx="3" fill="#1e293b" stroke="#f59e0b" strokeOpacity="0.45" />
              <text x="125" y="52" textAnchor="middle" fill="#fde68a" fontSize="9.5" fontFamily="monospace">
                PLAN A | B | C
              </text>
              {/* Round/Oval Meeting Table for PM + Dev + QA */}
              <ellipse cx="125" cy="108" rx="58" ry="24" fill="#1e293b" stroke="#f59e0b" strokeOpacity="0.5" strokeWidth="1.5" />
              <text x="125" y="111" textAnchor="middle" fill="#94a3b8" fontSize="8" fontFamily="monospace">
                MEETING TABLE
              </text>
            </g>

            {/* Zone 3: Developer Workstation (Top Right) */}
            <g transform="translate(620, 25)">
              <rect
                width="250"
                height="165"
                rx="10"
                fill="#0f172a"
                stroke={currentState.activeZones.includes('coder') ? '#38bdf8' : '#1e293b'}
                strokeWidth={currentState.activeZones.includes('coder') ? '2.5' : '1.5'}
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
                stroke={currentState.activeZones.includes('lounge') ? '#64748b' : '#1e293b'}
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

            {/* Zone 5: QA, Sandbox & Watchdog Area (Bottom Right) */}
            <g transform="translate(470, 235)">
              <rect
                width="400"
                height="170"
                rx="10"
                fill={isRollbackSiren ? '#1f0b12' : '#0f172a'}
                stroke={
                  isRollbackSiren
                    ? '#ef4444'
                    : isWatchdogVerified
                      ? '#10b981'
                      : currentState.activeZones.includes('qa')
                        ? '#c084fc'
                        : '#1e293b'
                }
                strokeWidth={
                  isRollbackSiren || isWatchdogVerified || currentState.activeZones.includes('qa')
                    ? '2.5'
                    : '1.5'
                }
              />
              <text
                x="14"
                y="24"
                fill={isRollbackSiren ? '#fca5a5' : '#d8b4fe'}
                fontSize="11"
                fontFamily="monospace"
                fontWeight="bold"
              >
                {t.office2d.zones.qa}
              </text>

              {/* QA & Sandbox Bench */}
              <rect x="70" y="48" width="155" height="32" rx="4" fill="#1e293b" stroke="#6d28d9" strokeOpacity="0.6" />
              <rect x="82" y="38" width="48" height="18" rx="3" fill="#312e81" />
              <text x="106" y="50" textAnchor="middle" fill="#c7d2fe" fontSize="7.5" fontFamily="monospace">
                SANDBOX
              </text>
              <rect x="176" y="38" width="36" height="18" rx="3" fill="#581c87" />
              <text x="194" y="50" textAnchor="middle" fill="#f3e8ff" fontSize="8" fontFamily="monospace">
                .patch
              </text>

              {/* Watchdog Siren Beacon Tower */}
              <g transform="translate(320, 56)">
                <rect x="-26" y="10" width="52" height="24" rx="4" fill="#1e293b" stroke="#475569" />
                <text x="0" y="25" textAnchor="middle" fill="#cbd5e1" fontSize="7.5" fontFamily="monospace" fontWeight="bold">
                  WATCHDOG
                </text>
                {/* Siren Glow Rings */}
                {isRollbackSiren && (
                  <>
                    <circle
                      cx="0"
                      cy="-4"
                      r={tick === 0 ? 22 : 14}
                      fill="#ef4444"
                      opacity={tick === 0 ? 0.25 : 0.45}
                    />
                    <circle
                      cx="0"
                      cy="-4"
                      r={tick === 0 ? 12 : 8}
                      fill="#f87171"
                      opacity="0.7"
                    />
                  </>
                )}
                {isWatchdogMonitoring && (
                  <circle
                    cx="0"
                    cy="-4"
                    r={tick === 0 ? 16 : 11}
                    fill="#f59e0b"
                    opacity="0.3"
                  />
                )}
                {isWatchdogVerified && (
                  <circle cx="0" cy="-4" r="14" fill="#10b981" opacity="0.25" />
                )}
                {/* Beacon Dome */}
                <circle
                  cx="0"
                  cy="-4"
                  r="8"
                  fill={
                    isRollbackSiren
                      ? tick === 0
                        ? '#ef4444'
                        : '#fca5a5'
                      : isWatchdogVerified
                        ? '#10b981'
                        : isWatchdogMonitoring
                          ? '#f59e0b'
                          : '#334155'
                  }
                  stroke="#0f172a"
                  strokeWidth="1.5"
                />
              </g>
            </g>

            {/* Walkways */}
            <line x1="210" y1="212" x2="700" y2="212" stroke="#1e293b" strokeDasharray="6 6" strokeWidth="2" />

            {/* Characters */}
            {(['detective', 'pm', 'coder', 'reviewer'] as OfficeRole[]).map(renderCharacter)}
          </svg>
        </div>

        {/* Right Panel: Clickable Roster & Live SSE Feed */}
        <div className="space-y-4">
          {/* Team Roster */}
          <div className="bg-light-inverse-surface border border-slate-800 rounded-xl p-4 space-y-3 text-light-inverse-on-surface">
            <h3 className="text-xs font-code font-bold uppercase tracking-wider text-light-on-surface-variant">
              {t.office2d.rosterTitle}
            </h3>
            <div className="space-y-2">
              {(['detective', 'pm', 'coder', 'reviewer'] as OfficeRole[]).map((role) => {
                const isActive = currentState.activeRoles.includes(role);
                const isSelected = inspectedRole === role;
                const zone = targetCoords[role].zone;
                const colors = ROLE_COLORS[role];
                const bubbleKey = currentState.placements[role]?.bubbleKey;
                const statusLabel = isRollbackSiren && isActive
                  ? t.office2d.statusAlert
                  : isActive
                    ? bubbleKey === 'pmWaiting'
                      ? t.office2d.statusWaiting
                      : t.office2d.statusWorking
                    : t.office2d.statusStandby;

                return (
                  <button
                    key={role}
                    type="button"
                    onClick={() => openInspector(role)}
                    className={`w-full text-left p-2.5 rounded-lg border transition-colors cursor-pointer ${
                      isSelected
                        ? 'bg-light-primary/25 border-indigo-400 ring-1 ring-indigo-400/50'
                        : isActive
                          ? `${colors.badgeBg} hover:brightness-110`
                          : 'bg-light-inverse-surface/60 border-slate-800 hover:border-slate-700'
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className={`font-bold ${isActive ? colors.badgeText : 'text-slate-200'}`}>
                        {roleLabel(role)}
                      </span>
                      <span
                        className={`font-code text-[10px] px-1.5 py-0.5 rounded border ${
                          isRollbackSiren && isActive
                            ? 'bg-rose-950 text-rose-300 border-rose-500/50'
                            : 'bg-light-inverse-surface text-light-on-surface-variant/60 border-slate-700'
                        }`}
                      >
                        {statusLabel}
                      </span>
                    </div>
                    <div className="text-[11px] font-code text-light-on-surface-variant mt-1 flex items-center justify-between">
                      <span>{zoneLabel(zone)}</span>
                      <ChevronRight className="w-3 h-3 text-light-on-surface-variant" />
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Live SSE Feed */}
          <div className="bg-light-inverse-surface border border-slate-800 rounded-xl p-4 space-y-3 text-light-inverse-on-surface">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5">
                <Terminal className="w-3.5 h-3.5 text-indigo-400" />
                <h3 className="text-xs font-code font-bold uppercase tracking-wider text-light-on-surface-variant">
                  {t.office2d.liveFeedTitle}
                </h3>
              </div>
              {isExploring && <Radio className="w-3.5 h-3.5 text-emerald-400 animate-pulse" />}
            </div>

            {recentLogs.length === 0 ? (
              <p className="text-xs font-code text-light-on-surface-variant py-3">{t.office2d.emptyFeed}</p>
            ) : (
              <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                {recentLogs.map((log) => (
                  <div
                    key={log.id}
                    className="p-2 rounded bg-light-inverse-surface border border-slate-800/80 text-[11px] font-code"
                  >
                    <div className="flex items-center justify-between text-indigo-300 font-semibold">
                      <span>{log.tool_name}</span>
                      <span className="text-light-on-surface-variant">#{log.step_number}</span>
                    </div>
                    {log.tool_output && (
                      <div className="text-light-on-surface-variant mt-0.5 truncate">{log.tool_output}</div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Interactive Character Inspector Side Drawer */}
      {inspectedRole && (
        <div
          className="fixed inset-0 z-50 bg-light-inverse-surface/60 backdrop-blur-xs flex justify-end"
          onClick={() => setInspectedRole(null)}
        >
          <div
            className="w-full max-w-md bg-light-surface-container-lowest h-full shadow-2xl border-l border-light-outline-variant flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Drawer Header */}
            <div className="px-5 py-4 bg-light-inverse-surface text-white flex items-center justify-between border-b border-slate-800">
              <div>
                <div className="text-[10px] font-code uppercase tracking-wider text-indigo-300">
                  {t.office2d.inspector.title}
                </div>
                <h3 className="text-sm font-bold flex items-center gap-2 mt-0.5">
                  <span>{roleLabel(inspectedRole)}</span>
                  <span className="text-[10px] font-code px-2 py-0.5 rounded-full bg-slate-800 text-light-on-surface-variant/60 border border-slate-700">
                    {zoneLabel(targetCoords[inspectedRole].zone)}
                  </span>
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setInspectedRole(null)}
                className="p-1.5 rounded-lg text-light-on-surface-variant hover:text-white hover:bg-slate-800 cursor-pointer"
                title={t.office2d.inspector.closeTooltip}
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Drawer Body */}
            <div className="flex-1 overflow-y-auto p-5 space-y-4 text-xs">
              {/* Auto-Rollback Incident Banner (if present) */}
              {breakdown?.auto_rollback && (
                <div className="p-3.5 rounded-xl bg-light-error-container border border-light-error space-y-1.5">
                  <div className="flex items-center gap-1.5 font-bold text-light-on-error-container">
                    <Siren className="w-4 h-4 text-light-error" />
                    <span>{t.office2d.inspector.watchdogRollbackTitle}</span>
                  </div>
                  {breakdown.auto_rollback.error_title && (
                    <p className="text-rose-900 font-code text-[11px]">
                      {breakdown.auto_rollback.error_title}
                    </p>
                  )}
                  {breakdown.auto_rollback.culprit && (
                    <p className="text-light-error font-code text-[10px]">
                      {breakdown.auto_rollback.culprit}
                    </p>
                  )}
                </div>
              )}

              {/* Policy Gate Card */}
              <div className="p-3.5 rounded-xl border border-light-outline-variant bg-light-surface-container-low space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-light-on-surface flex items-center gap-1.5">
                    {breakdown?.policy_decision?.decision === 'blocked' ? (
                      <ShieldAlert className="w-4 h-4 text-light-error" />
                    ) : (
                      <ShieldCheck className="w-4 h-4 text-light-primary" />
                    )}
                    <span>{t.office2d.inspector.policyGateTitle}</span>
                  </span>
                  {breakdown?.policy_decision?.decision && (
                    <span
                      className={`px-2 py-0.5 rounded-full font-code text-[10px] font-bold uppercase ${
                        breakdown.policy_decision.decision === 'auto_approve'
                          ? 'bg-success-container text-on-success-container'
                          : breakdown.policy_decision.decision === 'blocked'
                            ? 'bg-light-error-container text-light-on-error-container'
                            : 'bg-warning-container text-on-warning-container'
                      }`}
                    >
                      {breakdown.policy_decision.decision}
                    </span>
                  )}
                </div>
                {breakdown?.policy_decision ? (
                  <div className="space-y-1 text-[11px] text-light-on-surface-variant">
                    {breakdown.policy_decision.reasons &&
                      breakdown.policy_decision.reasons.length > 0 && (
                        <ul className="list-disc list-inside space-y-0.5">
                          {breakdown.policy_decision.reasons.map((r, idx) => (
                            <li key={idx}>{r}</li>
                          ))}
                        </ul>
                      )}
                  </div>
                ) : policyLog ? (
                  <p className="text-[11px] font-code text-light-on-surface whitespace-pre-wrap break-words">
                    {policyLog.tool_output}
                  </p>
                ) : (
                  <p className="text-[11px] text-light-on-surface-variant italic">
                    {t.office2d.inspector.policyNotRun}
                  </p>
                )}
              </div>

              {/* Sandbox Test & QA Gatekeeper Card */}
              <div className="p-3.5 rounded-xl border border-light-outline-variant bg-light-surface-container-low space-y-2">
                <div className="flex items-center justify-between">
                  <span className="font-bold text-light-on-surface flex items-center gap-1.5">
                    <FlaskConical className="w-4 h-4 text-violet-600" />
                    <span>{t.office2d.inspector.sandboxTitle}</span>
                  </span>
                  {breakdown?.sandbox && (
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-code text-[10px] font-bold ${
                        breakdown.sandbox.passed
                          ? 'bg-success-container text-on-success-container'
                          : 'bg-light-error-container text-light-on-error-container'
                      }`}
                    >
                      {breakdown.sandbox.passed ? (
                        <CheckCircle2 className="w-3 h-3" />
                      ) : (
                        <AlertTriangle className="w-3 h-3" />
                      )}
                      <span>
                        {breakdown.sandbox.passed
                          ? t.office2d.inspector.sandboxPassed
                          : t.office2d.inspector.sandboxFailed}
                      </span>
                    </span>
                  )}
                </div>

                {breakdown?.sandbox || breakdown?.qa_review || sandboxLog ? (
                  <div className="space-y-2 text-[11px]">
                    {breakdown?.sandbox?.command && (
                      <div className="font-code bg-light-inverse-surface text-light-inverse-on-surface px-2.5 py-1.5 rounded-lg overflow-x-auto">
                        $ {breakdown.sandbox.command}
                      </div>
                    )}
                    {breakdown?.sandbox?.summary && (
                      <p className="text-light-on-surface">{breakdown.sandbox.summary}</p>
                    )}
                    {breakdown?.qa_review && (
                      <div className="p-2.5 rounded-lg bg-light-surface-container-lowest border border-light-outline-variant space-y-1">
                        <div className="flex items-center justify-between font-code">
                          <span className="text-light-on-surface-variant">{t.office2d.inspector.qaVerdictLabel}:</span>
                          <span className="font-bold text-light-primary">
                            {breakdown.qa_review.verdict} ({breakdown.qa_review.qa_score}%)
                          </span>
                        </div>
                        {breakdown.qa_review.findings.length > 0 && (
                          <ul className="list-disc list-inside text-light-on-surface-variant space-y-0.5">
                            {breakdown.qa_review.findings.slice(0, 4).map((f, idx) => (
                              <li key={idx}>{f}</li>
                            ))}
                          </ul>
                        )}
                      </div>
                    )}
                    {!breakdown?.sandbox && sandboxLog && (
                      <p className="font-code text-light-on-surface whitespace-pre-wrap break-words">
                        {sandboxLog.tool_output}
                      </p>
                    )}
                  </div>
                ) : (
                  <p className="text-[11px] text-light-on-surface-variant italic">
                    {t.office2d.inspector.sandboxNotRun}
                  </p>
                )}
              </div>

              {/* Tool Logs Section (with expandable tool_input JSON) */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-light-on-surface flex items-center gap-1.5">
                    <Terminal className="w-4 h-4 text-light-on-surface-variant" />
                    <span>{t.office2d.inspector.toolLogsTitle}</span>
                  </span>
                  <button
                    type="button"
                    onClick={() => setShowAllLogsInDrawer((prev) => !prev)}
                    className="text-[11px] font-code text-light-primary hover:text-light-on-secondary-container font-semibold cursor-pointer"
                  >
                    {showAllLogsInDrawer
                      ? format(t.office2d.inspector.showRoleLogs, {
                          count: inspectedRoleFilteredCount,
                        })
                      : format(t.office2d.inspector.showAllLogs, { count: logs.length })}
                  </button>
                </div>

                {inspectedRoleLogs.length === 0 ? (
                  <div className="p-4 rounded-xl border border-dashed border-light-outline-variant text-center text-light-on-surface-variant text-[11px] space-y-2">
                    <p>{t.office2d.inspector.noLogsForRole}</p>
                    {logs.length > 0 && !showAllLogsInDrawer && (
                      <button
                        type="button"
                        onClick={() => setShowAllLogsInDrawer(true)}
                        className="text-light-primary hover:text-light-on-secondary-container font-semibold cursor-pointer"
                      >
                        {format(t.office2d.inspector.showAllLogs, { count: logs.length })}
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="space-y-2">
                    {inspectedRoleLogs.map((log) => {
                      const isExpanded = !!expandedLogIds[log.id];
                      const hasInput =
                        log.tool_input && Object.keys(log.tool_input).length > 0;
                      return (
                        <div
                          key={log.id}
                          className="rounded-xl border border-light-outline-variant bg-light-surface-container-lowest overflow-hidden"
                        >
                          <button
                            type="button"
                            onClick={() => toggleLogExpand(log.id)}
                            className="w-full px-3 py-2 flex items-center justify-between gap-2 bg-light-surface-container-low hover:bg-light-surface-container text-left cursor-pointer transition-colors"
                          >
                            <div className="flex items-center gap-1.5 min-w-0">
                              {isExpanded ? (
                                <ChevronDown className="w-3.5 h-3.5 text-light-on-surface-variant shrink-0" />
                              ) : (
                                <ChevronRight className="w-3.5 h-3.5 text-light-on-surface-variant shrink-0" />
                              )}
                              <span className="font-code font-bold text-light-primary truncate">
                                {log.tool_name}
                              </span>
                            </div>
                            <span className="font-code text-[10px] text-light-on-surface-variant shrink-0">
                              #{log.step_number}
                            </span>
                          </button>

                          {!isExpanded && log.tool_output && (
                            <div className="px-3 py-1.5 text-[11px] font-code text-light-on-surface-variant truncate border-t border-light-outline-variant/40">
                              {log.tool_output}
                            </div>
                          )}

                          {isExpanded && (
                            <div className="p-3 space-y-2 border-t border-light-outline-variant/40 text-[11px]">
                              {hasInput && (
                                <div className="space-y-1">
                                  <span className="font-code text-[10px] font-bold uppercase text-light-on-surface-variant block">
                                    {t.office2d.inspector.toolInputLabel}
                                  </span>
                                  <pre className="p-2 rounded-lg bg-light-inverse-surface text-light-inverse-on-surface font-code text-[10px] overflow-x-auto whitespace-pre-wrap">
                                    {JSON.stringify(log.tool_input, null, 2)}
                                  </pre>
                                </div>
                              )}
                              {log.tool_output && (
                                <div className="space-y-1">
                                  <span className="font-code text-[10px] font-bold uppercase text-light-on-surface-variant block">
                                    {t.office2d.inspector.toolOutputLabel}
                                  </span>
                                  <pre className="p-2 rounded-lg bg-light-surface-container-low border border-light-outline-variant text-light-on-surface font-code text-[10px] overflow-x-auto whitespace-pre-wrap max-h-44">
                                    {log.tool_output}
                                  </pre>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            {/* Drawer Footer */}
            <div className="px-5 py-3 bg-light-surface-container-low border-t border-light-outline-variant flex items-center justify-between">
              <button
                type="button"
                onClick={() => {
                  setInspectedRole(null);
                  onGoToDashboard();
                }}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-light-primary hover:text-light-on-secondary-container cursor-pointer"
              >
                <span>{t.office2d.backToBoard}</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setInspectedRole(null)}
                className="px-3.5 py-1.5 rounded-lg bg-light-inverse-surface hover:bg-slate-800 text-white text-xs font-semibold cursor-pointer"
              >
                {t.common.close}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
