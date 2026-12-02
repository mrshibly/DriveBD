-- DrivBD PostgreSQL Schema (v1)

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    auth_provider TEXT NOT NULL DEFAULT 'magic_link',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    map_name TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('road', 'area')),
    corridor_half_width_m INTEGER NOT NULL DEFAULT 300,
    geometry_json JSONB NOT NULL,
    options_json JSONB NOT NULL,
    terrain_source TEXT NOT NULL DEFAULT 'copernicus_glo30',
    game_target TEXT NOT NULL DEFAULT 'beamng',
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'retrying', 'completed', 'failed')),
    progress_step TEXT NOT NULL DEFAULT 'queued',
    retry_count INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    zip_key TEXT,
    zip_size_bytes BIGINT,
    log_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    expires_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_jobs_user_created ON jobs(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_jobs_expires_at ON jobs(expires_at) WHERE expires_at IS NOT NULL;

CREATE TABLE IF NOT EXISTS reports (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_id TEXT REFERENCES jobs(id) ON DELETE SET NULL,
    category TEXT NOT NULL CHECK (category IN ('roads', 'terrain', 'buildings', 'wont_load', 'other')),
    description TEXT NOT NULL,
    screenshot_keys_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

