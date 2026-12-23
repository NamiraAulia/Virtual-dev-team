-- ============================================================
-- Autonomous AI Dev Engine — Supabase Schema Migration
-- Sprint 1: Core tables for tasks, patches, and task_logs
-- ============================================================

-- Enable UUID generation
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ------------------------------------------------------------ --
-- 1. Tasks table
-- ------------------------------------------------------------ --

CREATE TABLE IF NOT EXISTS tasks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    repo_full_name TEXT NOT NULL,
    project_id UUID,
    source TEXT NOT NULL DEFAULT 'manual',
    fingerprint TEXT,
    execution_mode TEXT NOT NULL DEFAULT 'plan_then_patch',
    analysis_type TEXT NOT NULL DEFAULT 'bug_rca',
    business_context TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('proposed', 'pending', 'exploring', 'plan_ready', 'analysis_completed', 'patch_ready', 'needs_review', 'approved', 'pr_created', 'merged_deploying', 'healed_verified', 'auto_rolled_back', 'rejected')),
    pr_number INTEGER,
    pr_url TEXT,
    summary TEXT,
    confidence_score DOUBLE PRECISION,
    verification_breakdown JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE tasks ADD COLUMN IF NOT EXISTS project_id UUID;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'manual';
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS fingerprint TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS execution_mode TEXT NOT NULL DEFAULT 'plan_then_patch';
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS analysis_type TEXT NOT NULL DEFAULT 'bug_rca';
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS business_context TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS pr_number INTEGER;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS pr_url TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS summary TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS confidence_score DOUBLE PRECISION;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS verification_breakdown JSONB;

-- Ensure existing databases allow 'needs_review' and 'failed' statuses
ALTER TABLE tasks DROP CONSTRAINT IF EXISTS tasks_status_check;
ALTER TABLE tasks ADD CONSTRAINT tasks_status_check
    CHECK (status IN ('proposed', 'pending', 'exploring', 'plan_ready', 'analysis_completed', 'patch_ready', 'needs_review', 'failed', 'approved', 'pr_created', 'merged_deploying', 'healed_verified', 'auto_rolled_back', 'rejected'));

-- Index for listing tasks by status
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks (status);
CREATE INDEX IF NOT EXISTS idx_tasks_project_id ON tasks (project_id);
CREATE INDEX IF NOT EXISTS idx_tasks_created_at ON tasks (created_at DESC);


-- ------------------------------------------------------------ --
-- 2. Patches table
-- ------------------------------------------------------------ --

CREATE TABLE IF NOT EXISTS patches (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    search_block TEXT NOT NULL,
    replace_block TEXT NOT NULL,
    explanation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Index for fetching patches by task
CREATE INDEX IF NOT EXISTS idx_patches_task_id ON patches (task_id);


-- ------------------------------------------------------------ --
-- 3. Task Logs table (audit trail)
-- ------------------------------------------------------------ --

CREATE TABLE IF NOT EXISTS task_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    step_number INTEGER NOT NULL,
    tool_name TEXT NOT NULL,
    tool_input JSONB NOT NULL DEFAULT '{}',
    tool_output TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Index for fetching logs by task, ordered by step
CREATE INDEX IF NOT EXISTS idx_task_logs_task_id ON task_logs (task_id, step_number);


-- ------------------------------------------------------------ --
-- Row Level Security (RLS) & Policies (Safe Re-run)
-- ------------------------------------------------------------ --

ALTER TABLE tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE patches ENABLE ROW LEVEL SECURITY;
ALTER TABLE task_logs ENABLE ROW LEVEL SECURITY;

-- Drop policy if exists before recreating
DROP POLICY IF EXISTS "Service role full access on tasks" ON tasks;
CREATE POLICY "Service role full access on tasks"
    ON tasks FOR ALL
    USING (true)
    WITH CHECK (true);

DROP POLICY IF EXISTS "Service role full access on patches" ON patches;
CREATE POLICY "Service role full access on patches"
    ON patches FOR ALL
    USING (true)
    WITH CHECK (true);

DROP POLICY IF EXISTS "Service role full access on task_logs" ON task_logs;
CREATE POLICY "Service role full access on task_logs"
    ON task_logs FOR ALL
    USING (true)
    WITH CHECK (true);


-- ------------------------------------------------------------ --
-- 4. Projects & Agent States tables (Multi-Project Workspace)
-- ------------------------------------------------------------ --

CREATE TABLE IF NOT EXISTS projects (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name TEXT NOT NULL,
    repo_full_name TEXT NOT NULL UNIQUE,
    default_branch TEXT NOT NULL DEFAULT 'main',
    last_scanned_commit_sha TEXT,
    daily_token_limit INTEGER NOT NULL DEFAULT 50000,
    tokens_used_today INTEGER NOT NULL DEFAULT 0,
    max_proposed_tasks INTEGER NOT NULL DEFAULT 10,
    discord_webhook_url TEXT,
    autonomy_level TEXT NOT NULL DEFAULT 'pr_only'
        CHECK (autonomy_level IN ('analysis_only', 'pr_only', 'auto_merge')),
    last_health_report JSONB,
    last_business_logic JSONB,
    is_active BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE projects ADD COLUMN IF NOT EXISTS autonomy_level TEXT NOT NULL DEFAULT 'pr_only';
ALTER TABLE projects ADD COLUMN IF NOT EXISTS last_health_report JSONB;
ALTER TABLE projects ADD COLUMN IF NOT EXISTS last_business_logic JSONB;

CREATE TABLE IF NOT EXISTS agent_states (
    project_id TEXT NOT NULL,
    role TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'idle',
    current_task_id TEXT,
    message TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (project_id, role)
);

ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_states ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Service role full access on projects" ON projects;
CREATE POLICY "Service role full access on projects"
    ON projects FOR ALL
    USING (true)
    WITH CHECK (true);

DROP POLICY IF EXISTS "Service role full access on agent_states" ON agent_states;
CREATE POLICY "Service role full access on agent_states"
    ON agent_states FOR ALL
    USING (true)
    WITH CHECK (true);
