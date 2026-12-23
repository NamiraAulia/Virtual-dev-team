export type ExecutionMode = 'analysis_only' | 'plan_then_patch' | 'autonomous';

export type AnalysisType =
  | 'bug_rca'
  | 'feature_analysis'
  | 'gap_analysis'
  | 'codebase_onboarding';

export type TaskStatus =
  | 'proposed'
  | 'pending'
  | 'exploring'
  | 'plan_ready'
  | 'analysis_completed'
  | 'patch_ready'
  | 'needs_review'
  | 'approved'
  | 'pr_created'
  | 'merged_deploying'
  | 'healed_verified'
  | 'auto_rolled_back'
  | 'rejected'
  | 'failed';

export interface QAReviewReport {
  passed: boolean;
  verdict: 'approved' | 'approved_with_warnings' | 'changes_requested';
  qa_score: number;
  plan_alignment_passed: boolean;
  security_passed: boolean;
  hygiene_passed: boolean;
  findings: string[];
  suggested_tests: string[];
  health_delta?: {
    category: string;
    before_count: number;
    after_count: number;
    resolved: boolean;
    files_checked: string[];
  } | null;
}

export interface VerificationBreakdown {
  passed: boolean;
  confidence_score: number;
  exact_match_score: number;
  ast_score: number;
  safety_score: number;
  checked_files: string[];
  checks_passed: number;
  checks_total: number;
  error_message?: string | null;
  qa_review?: QAReviewReport | null;
  auto_merge?: {
    merged_sha?: string;
    branch?: string;
    check_name?: string;
    pr_number?: number;
    merged_at?: string;
  } | null;
  auto_rollback?: {
    reverted_sha?: string;
    revert_sha?: string;
    error_title?: string;
    culprit?: string;
    match_reason?: string;
    rolled_back_at?: string;
  } | null;
  watchdog_verified?: {
    verified_at?: string;
    window_minutes?: number;
    merged_sha?: string;
  } | null;
  policy_decision?: {
    decision?: 'auto_approve' | 'human_review' | 'blocked' | string;
    risk_level?: string;
    reasons?: string[];
    policy_version?: string;
  } | null;
  sandbox?: {
    passed?: boolean;
    command?: string;
    exit_code?: number;
    duration_ms?: number;
    summary?: string;
    repair_attempts?: number;
  } | null;
  sandbox_test?: {
    passed?: boolean;
    stage?: string;
    command?: string[];
    exit_code?: number;
    duration_ms?: number;
    error_summary?: string | null;
    applied_files?: string[];
  } | null;
}

export interface Task {
  id: string;
  title: string;
  description: string;
  repo_full_name: string;
  project_id?: string | null;
  source?: string;
  fingerprint?: string | null;
  execution_mode?: ExecutionMode;
  analysis_type?: AnalysisType;
  business_context?: string | null;
  status: TaskStatus;
  pr_number?: number | string | null;
  pr_url?: string | null;
  summary?: string | null;
  confidence_score?: number | null;
  verification_breakdown?: VerificationBreakdown | null;
  created_at: string;
  updated_at: string;
}

export interface PatchRecord {
  id: string;
  task_id: string;
  file_path: string;
  search_block: string;
  replace_block: string;
  explanation: string;
  summary?: string;
  actions?: PatchAction[];
  status: 'pending' | 'approved' | 'rejected';
  created_at: string;
}

export interface PatchAction {
  file_path: string;
  search_block: string;
  replace_block: string;
  explanation: string;
}

// Aliases for convenience
export type Patch = PatchRecord;
export type TaskLog = TaskLogEntry;

export interface TaskLogEntry {
  id: string;
  task_id: string;
  step_number: number;
  tool_name: string;
  tool_input: Record<string, unknown>;
  tool_output: string;
  created_at: string;
}

export interface TaskDetail {
  task: Task;
  patches: PatchRecord[];
}

export interface TaskCreateInput {
  title: string;
  description: string;
  repo_full_name: string;
  project_id?: string;
  execution_mode?: ExecutionMode;
  analysis_type?: AnalysisType;
  business_context?: string;
}

export type ProjectAutonomyLevel = 'analysis_only' | 'pr_only' | 'auto_merge';

export interface Project {
  id: string;
  name: string;
  repo_full_name: string;
  default_branch: string;
  last_scanned_commit_sha?: string | null;
  daily_token_limit: number;
  tokens_used_today: number;
  max_proposed_tasks: number;
  autonomy_level?: ProjectAutonomyLevel;
  last_health_report?: CodeHealthReport | null;
  last_business_logic?: BusinessLogicReport | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreateInput {
  name: string;
  repo_full_name: string;
  default_branch?: string;
  last_scanned_commit_sha?: string;
  daily_token_limit?: number;
  autonomy_level?: ProjectAutonomyLevel;
}

export interface StaticSignal {
  file_path: string;
  line_number: number;
  category: string;
  severity: "low" | "medium" | "high" | "critical";
  message: string;
  snippet: string;
}

export interface CodeHealthReport {
  health_score: number;
  grade: string;
  files_analyzed: number;
  total_functions: number;
  total_loc: number;
  issue_counts: Record<string, number>;
  issues: StaticSignal[];
}

export interface FlowNode {
  id: string;
  label: string;
  subtitle: string;
  cluster_id?: string;
  category: "entry" | "logic" | "state" | "workflow" | "infra";
  items: string[];
}

export interface FlowCluster {
  id: string;
  label: string;
  category: "entry" | "logic" | "state" | "workflow" | "infra";
  node_ids: string[];
}

export interface FlowEdge {
  source: string;
  target: string;
  label: string;
}

export interface BusinessLogicReport {
  project_type: "web_backend" | "uipath_rpa" | "mixed";
  source?: "github" | "local";
  files_analyzed: number;
  endpoints_count: number;
  rules_count: number;
  workflows_count: number;
  tokens_used: number;
  markdown: string;
  flow_clusters?: FlowCluster[];
  flow_nodes?: FlowNode[];
  flow_edges?: FlowEdge[];
  warnings: string[];
}

export interface ScanResult {
  project_id: string;
  status: string;
  head_commit_sha?: string | null;
  files_scanned: number;
  static_signals_found: number;
  tasks_proposed: number;
  tokens_used: number;
  proposed_task_ids: string[];
  message: string;
  health_report?: CodeHealthReport | null;
}

export interface AgentStateRecord {
  project_id: string;
  role: string;
  status: string;
  current_task_id?: string | null;
  message?: string | null;
  updated_at: string;
}

export interface ApproveResponse {
  task: Task;
  pr_url?: string;
  pr_number?: number | string;
}

export interface PlanOption {
  id: string; // 'A', 'B', 'C'
  title: string;
  steps: string[];
  affected_files: string[];
  estimated_effort: string;
  risks: string;
}

export interface ImpactAssessment {
  functionality: string;
  data_integrity: string;
  performance: string;
  security: string;
}

export interface CriticalQuestion {
  category: string;
  question: string;
  why_it_matters: string;
  if_ignored_risk: string;
}

export interface BusinessFlowStep {
  step_number: number;
  actor: string;
  action: string;
  data_touched: string;
  code_ref: string;
}

export interface BlastRadiusItem {
  component: string;
  impact_type: string;
  severity: string;
  reason: string;
  code_ref: string;
}

export interface GapAnalysisItem {
  area: string;
  current_state: string;
  target_state: string;
  gap_description: string;
  severity: string;
  effort: string;
  evidence: string;
}

export interface DecisionCriterion {
  name: string;
  weight: number;
}

export interface DecisionMatrixRow {
  option_id: string;
  scores: Record<string, number>;
  pros: string;
  cons: string;
}

export interface DecisionMatrix {
  criteria: DecisionCriterion[];
  rows: DecisionMatrixRow[];
  weighted_totals: Record<string, number>;
  winner?: string | null;
}

export interface PlanExportResponse {
  task_id: string;
  filename: string;
  markdown: string;
}

export interface StandardPlan {
  task_id: string;
  problem_summary: string;
  knowns: string[];
  unknowns: string[];
  options: PlanOption[];
  impact: ImpactAssessment;
  recommendation: string;
  recommendation_reason: string;
  test_suggestions: string[];
  questions_for_owner: string[];
  critical_questions?: CriticalQuestion[];
  business_process_flow?: BusinessFlowStep[];
  blast_radius?: BlastRadiusItem[];
  gap_analysis?: GapAnalysisItem[];
  decision_matrix?: DecisionMatrix | null;
  is_fallback?: boolean;
  fallback_reason?: string | null;
  prompt_tokens?: number;
  completion_tokens?: number;
  total_tokens?: number;
  model_used?: string | null;
  selected_option?: string | null;
  created_at: string;
}

export interface MeetingTurn {
  role: 'pm' | 'developer' | 'qa';
  speaker_name: string;
  round_number: number;
  statement: string;
}

export interface MeetingSummary {
  task_id: string;
  topic: string;
  turns: MeetingTurn[];
  consensus_summary: string;
  recommended_action: string;
  created_at: string;
}

export interface MorningDigest {
  date: string;
  metrics: {
    total_active_tasks: number;
    tasks_waiting_decision: number;
    new_issues_24h: number;
    stale_prs_count: number;
  };
  greeting: string;
  narrative_summary: string;
  top_action_today: string;
  formatted_markdown: string;
  created_at: string;
}

export interface EpisodicMemoryRecord {
  id: string;
  repo_full_name: string;
  source: string;
  task_id?: string | null;
  lesson: string;
  tags: string[];
  created_at: string;
}

export interface KPIMetrics {
  total_tasks: number;
  decided_tasks: number;
  accepted_tasks: number;
  rejected_tasks: number;
  acceptance_rate_pct: number;
  acceptance_target_met: boolean;
  avg_turnaround_minutes: number;
  turnaround_target_met: boolean;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  ci_self_heal_events: number;
  pr_review_events: number;
  episodic_memories_count: number;
  auto_merged_count?: number;
  healed_verified_count?: number;
  auto_rolled_back_count?: number;
  autonomous_success_rate_pct?: number;
}

export interface KPISummaryResponse {
  metrics: KPIMetrics;
  episodic_memories: EpisodicMemoryRecord[];
  generated_at: string;
}
