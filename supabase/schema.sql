-- AI一茶くん 人間選句アプリ Supabase (PostgreSQL) スキーマ
-- 仕様書 第6章「保存データと集計」に準拠

create extension if not exists "pgcrypto";

-- 1. 実験設定
create table if not exists experiments (
  id uuid primary key default gen_random_uuid(),
  anon_participant_id text not null,
  participant_token text unique not null,
  token_active boolean not null default true,
  consent_accepted_at timestamptz,
  conditions jsonb not null default '["B","D"]'::jsonb,
  provider text not null default 'OpenAI', -- OpenAI | Anthropic
  model_id text not null default 'gpt-5.4-mini',
  dry_run boolean not null default false,  -- trueならAPIを呼ばず模擬句で全工程テスト可能
  prompt_version text not null default 'haiku_loop_v2.2',
  review_kigo jsonb not null,              -- 例: ["初霜", "冬夕焼", "寒椿"]
  final_kigo text not null,                -- 例: "雪催"
  random_seed integer not null default 42,
  status text not null default 'generating', -- generating | waiting_vote | updating | completed | error
  current_round integer not null default 1,  -- 1..3 (review), 4..5 (final set 1 & 2)
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 2. 作句方針の版管理
create table if not exists policy_versions (
  id uuid primary key default gen_random_uuid(),
  experiment_id uuid not null references experiments(id) on delete cascade,
  poet_id text not null,            -- 例: "A01" .. "A10"
  condition text not null,          -- "B" | "D"
  version_no integer not null,      -- 0 (初期), 1..3 (更新後)
  policy_text text not null,
  source_vote_id uuid,
  source_set_id uuid,
  created_at timestamptz not null default now(),
  unique (experiment_id, poet_id, condition, version_no)
);

-- 3. 候補句
create table if not exists candidates (
  id uuid primary key default gen_random_uuid(),
  experiment_id uuid not null references experiments(id) on delete cascade,
  round_no integer not null,
  kigo text not null,
  condition text not null,          -- "B" | "D"
  poet_id text not null,            -- "A01" .. "A10"
  policy_version_id uuid references policy_versions(id),
  haiku_text text not null,
  created_at timestamptz not null default now()
);

-- 4. 選句組（匿名提示順を固定保存・再抽選禁止）
create table if not exists selection_sets (
  id uuid primary key default gen_random_uuid(),
  experiment_id uuid not null references experiments(id) on delete cascade,
  round_no integer not null,        -- 1..3: review, 4: final_1, 5: final_2
  purpose text not null,            -- "review" | "final"
  kigo text not null,
  compared_conditions jsonb not null,
  display_order jsonb not null,     -- 候補ID(uuid)の配列（40要素）
  duplicate_count integer not null default 0,
  published_at timestamptz,
  unique (experiment_id, round_no)
);

-- 5. 投票（下書き＋確定。1選句組につき有効票は1件のみ）
create table if not exists votes (
  id uuid primary key default gen_random_uuid(),
  selection_set_id uuid not null references selection_sets(id) on delete cascade,
  experiment_id uuid not null references experiments(id) on delete cascade,
  anon_participant_id text not null,
  status text not null default 'draft', -- draft | finalized | missing | aborted
  tokusen_candidate_id uuid references candidates(id),
  namisen_candidate_ids jsonb not null default '[]'::jsonb,
  first_shown_at timestamptz not null default now(),
  draft_saved_at timestamptz,
  finalized_at timestamptz,
  unique (selection_set_id)
);

-- 6. 非同期実行ログ（入出力トークン・所要時間・エラー復旧用）
create table if not exists execution_logs (
  id uuid primary key default gen_random_uuid(),
  experiment_id uuid not null references experiments(id) on delete cascade,
  job_type text not null,           -- generate_initial | update_and_next
  status text not null,             -- running | succeeded | failed
  model_id text,
  input_tokens integer not null default 0,
  output_tokens integer not null default 0,
  duration_ms integer,
  error_message text,
  github_run_id text,
  created_at timestamptz not null default now(),
  finished_at timestamptz
);

create index if not exists idx_experiments_token on experiments(participant_token);
create index if not exists idx_selection_sets_exp on selection_sets(experiment_id, round_no);
create index if not exists idx_votes_exp on votes(experiment_id);
create index if not exists idx_exec_logs_exp on execution_logs(experiment_id, created_at desc);
