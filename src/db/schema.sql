CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS daily_runs (
    run_id TEXT PRIMARY KEY,
    run_date DATE NOT NULL,
    episode_num INT NOT NULL,
    legend_name TEXT NOT NULL,
    blueprint_version TEXT NOT NULL DEFAULT '2.1.0',
    status TEXT NOT NULL DEFAULT 'queued', -- queued | collecting_news | waiting_news_approval | running | completed | partial | failed
    current_step TEXT DEFAULT 'init',
    thread_id TEXT NOT NULL,
    release_dir TEXT,
    auto_triggered BOOLEAN NOT NULL DEFAULT FALSE,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    total_duration_sec DOUBLE PRECISION DEFAULT 0,
    total_cost_usd DOUBLE PRECISION DEFAULT 0
);

CREATE TABLE IF NOT EXISTS step_executions (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES daily_runs(run_id) ON DELETE CASCADE,
    step_key TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', -- pending | running | recovered | completed | failed | skipped
    attempt_count INT NOT NULL DEFAULT 1,
    recovered_from_error BOOLEAN NOT NULL DEFAULT FALSE,
    duration_sec DOUBLE PRECISION DEFAULT 0,
    output_path TEXT,
    error_message TEXT,
    logs TEXT DEFAULT '',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    UNIQUE(run_id, step_key)
);

CREATE TABLE IF NOT EXISTS news_candidates (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES daily_runs(run_id) ON DELETE CASCADE,
    news_hash TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_url TEXT DEFAULT '',
    published_at TEXT DEFAULT '',
    selected BOOLEAN NOT NULL DEFAULT TRUE,
    edited_text TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(run_id, news_hash)
);

CREATE TABLE IF NOT EXISTS media_assets (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT REFERENCES daily_runs(run_id) ON DELETE SET NULL,
    episode_num INT NOT NULL,
    asset_id TEXT NOT NULL,
    media_type TEXT NOT NULL, -- video | photo
    source_name TEXT DEFAULT '',
    semantic_tag TEXT DEFAULT '',
    verdict TEXT NOT NULL, -- approved | rejected
    confidence DOUBLE PRECISION DEFAULT 0,
    rejection_reason TEXT DEFAULT '',
    is_poisoned_source BOOLEAN NOT NULL DEFAULT FALSE,
    file_path TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(episode_num, asset_id)
);

CREATE TABLE IF NOT EXISTS shield_audit_events (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT REFERENCES daily_runs(run_id) ON DELETE SET NULL,
    episode_num INT NOT NULL,
    start_sec DOUBLE PRECISION NOT NULL,
    end_sec DOUBLE PRECISION NOT NULL,
    shield_kind TEXT NOT NULL,
    detected_label TEXT NOT NULL,
    box_desc TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(episode_num, start_sec, end_sec, detected_label)
);

CREATE TABLE IF NOT EXISTS llm_telemetry (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT REFERENCES daily_runs(run_id) ON DELETE SET NULL,
    agent_name TEXT NOT NULL,
    model_name TEXT NOT NULL,
    prompt_tokens INT NOT NULL DEFAULT 0,
    completion_tokens INT NOT NULL DEFAULT 0,
    latency_ms INT NOT NULL DEFAULT 0,
    cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ok',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS published_outputs (
    id BIGSERIAL PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES daily_runs(run_id) ON DELETE CASCADE,
    slot_key TEXT NOT NULL, -- longform | short_01..05 | thumb_a | thumb_b | short_cover_01..05 | publish_pack
    title TEXT NOT NULL,
    media_kind TEXT NOT NULL, -- video | image | markdown | html
    file_path TEXT NOT NULL,
    duration_sec DOUBLE PRECISION DEFAULT 0,
    resolution TEXT DEFAULT '',
    size_mb DOUBLE PRECISION DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(run_id, slot_key)
);

CREATE INDEX IF NOT EXISTS idx_daily_runs_date ON daily_runs(run_date DESC);
CREATE INDEX IF NOT EXISTS idx_media_assets_ep_verdict ON media_assets(episode_num, verdict);
CREATE INDEX IF NOT EXISTS idx_step_exec_run ON step_executions(run_id, step_key);

-- ================= MULTI-CHANNEL & EXPLAINER TABLES =================
CREATE TABLE IF NOT EXISTS channels (
    channel_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'ar',
    blueprint_path TEXT NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO channels (channel_id, display_name, language, blueprint_path)
VALUES
    ('newsroom_hitl', 'استوديو الأخبار', 'ar', 'config/presets/newsroom.json'),
    ('explainer', 'Explainer', 'en', 'config/presets/explainer.json')
ON CONFLICT (channel_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS competitor_videos (
    video_id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL DEFAULT 'explainer' REFERENCES channels(channel_id) ON DELETE CASCADE,
    playlist_key TEXT NOT NULL,
    competitor_name TEXT NOT NULL,
    title_orig TEXT NOT NULL,
    video_url TEXT NOT NULL,
    view_count BIGINT NOT NULL DEFAULT 0,
    duration_sec INT NOT NULL DEFAULT 0,
    outlier_score DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    status TEXT NOT NULL DEFAULT 'discovered',
    discovered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS explainer_episodes (
    id BIGSERIAL PRIMARY KEY,
    episode_code TEXT UNIQUE NOT NULL,
    playlist_key TEXT NOT NULL,
    title_en TEXT NOT NULL,
    hook_en TEXT DEFAULT '',
    source_video_id TEXT REFERENCES competitor_videos(video_id) ON DELETE SET NULL,
    source_title_orig TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planned',
    script_path TEXT DEFAULT '',
    video_path TEXT DEFAULT '',
    thumbnail_path TEXT DEFAULT '',
    critic_score DOUBLE PRECISION DEFAULT 0,
    notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Pilot episode auto-seeder removed for clean Day 1 Production

CREATE INDEX IF NOT EXISTS idx_comp_videos_playlist_outlier ON competitor_videos(playlist_key, outlier_score DESC);
CREATE INDEX IF NOT EXISTS idx_explainer_ep_playlist ON explainer_episodes(playlist_key, created_at DESC);
