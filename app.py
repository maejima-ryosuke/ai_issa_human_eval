"""
AI一茶くん 人間選句アプリ（Streamlit Community Cloud + Supabase + GitHub Actions）
- 参加者画面: ?token=<participant_token>
- 研究者画面: ?admin=1（パスワード認証）
"""

from __future__ import annotations

import csv
import html
import io
import json
import re
import secrets
from datetime import datetime, timezone
from typing import Any

import requests
import streamlit as st
from supabase import create_client

st.set_page_config(
    page_title="AI一茶くん 人間選句アプリ",
    page_icon="🎋",
    layout="centered",
    initial_sidebar_state="collapsed",
)

MODEL_CHOICES = {
    "OpenAI": ["gpt-5.4-mini", "gpt-5.4", "gpt-5.5"],
    "Anthropic": ["claude-sonnet-4-6", "claude-haiku-4-5-20251001", "claude-opus-4-8"],
}

CUSTOM_CSS = """
<style>
  :root {
    --paper: #faf8f4;
    --surface: #ffffff;
    --ink: #1e242b;
    --muted: #5f666f;
    --border: #e5e0d5;
    --tokusen: #b53b2e;
    --tokusen-bg: #fdf2f0;
    --namisen: #2c5282;
    --namisen-bg: #eff6ff;
    --accent: #3d5a4c;
  }

  /* 全体の和紙トーン背景・文字色 */
  .stApp {
    background-color: var(--paper) !important;
    color: var(--ink) !important;
  }
  .block-container {
    max-width: 820px !important;
    padding-top: 1.5rem !important;
    padding-bottom: 6.5rem !important;
  }

  /* ヘッダーカード */
  .issa-header {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 18px 22px;
    margin-bottom: 16px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
  }
  .issa-subtitle {
    font-size: 0.78rem;
    color: var(--muted);
    margin: 0 0 2px 0;
  }
  .issa-title {
    font-size: 1.3rem;
    font-weight: 700;
    color: var(--ink);
    margin: 0;
    letter-spacing: 0.02em;
  }
  .issa-progress-pill {
    display: inline-block;
    padding: 4px 12px;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 600;
    background: #f3efe6;
    color: var(--accent);
    border: 1px solid var(--border);
  }
  .issa-pulse-dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #d97706;
    margin-right: 6px;
    vertical-align: middle;
    animation: issa-pulse 1.4s ease-in-out infinite;
  }
  @keyframes issa-pulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: 0.35; transform: scale(0.8); }
  }

  /* ガイド・情報カード */
  .issa-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 20px 22px;
    margin-bottom: 14px;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.03);
  }
  .issa-grid-3 {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 12px;
    margin: 14px 0;
  }
  .issa-mini-card {
    background: var(--paper);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 13px 15px;
  }
  .issa-mini-label {
    font-size: 0.74rem;
    font-weight: 600;
    color: var(--muted);
    margin: 0 0 4px 0;
  }
  .issa-mini-val {
    font-size: 0.96rem;
    font-weight: 700;
    color: var(--ink);
    margin: 0 0 3px 0;
  }
  .issa-mini-sub {
    font-size: 0.74rem;
    color: var(--muted);
    margin: 0;
  }
  .issa-note-box {
    background: #f7f4ec;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 13px 16px;
    font-size: 0.82rem;
    color: #4b525a;
    line-height: 1.65;
  }

  /* 兼題バナー */
  .issa-kigo-banner {
    background: var(--surface);
    border: 1px solid var(--border);
    border-left: 5px solid var(--accent);
    border-radius: 14px;
    padding: 14px 18px;
    margin-bottom: 14px;
  }
  .issa-kigo-tag {
    display: inline-block;
    background: var(--accent);
    color: #ffffff;
    font-size: 0.72rem;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 6px;
    margin-right: 8px;
    vertical-align: middle;
  }
  .issa-kigo-word {
    font-family: "Hiragino Mincho ProN", "Yu Mincho", "Noto Serif JP", Georgia, serif;
    font-size: 1.35rem;
    font-weight: 700;
    color: var(--ink);
    vertical-align: middle;
  }

  /* 句カード */
  .haiku-card {
    border-radius: 12px;
    padding: 12px 15px;
    margin-bottom: 4px;
    border: 1px solid var(--border);
    background: var(--surface);
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .haiku-card.is-tokusen {
    background: var(--tokusen-bg);
    border: 1.5px solid var(--tokusen);
    border-left: 5px solid var(--tokusen);
  }
  .haiku-card.is-namisen {
    background: var(--namisen-bg);
    border: 1.5px solid var(--namisen);
    border-left: 5px solid var(--namisen);
  }
  .haiku-num {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.8rem;
    font-weight: 700;
    color: var(--muted);
    min-width: 24px;
  }
  .haiku-badge {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 6px;
    font-size: 0.72rem;
    font-weight: 700;
    min-width: 44px;
    text-align: center;
    flex-shrink: 0;
  }
  .badge-tokusen { background: var(--tokusen); color: #ffffff; }
  .badge-namisen { background: var(--namisen); color: #ffffff; }
  .badge-none { background: #f3efe6; color: #8b9199; }
  .haiku-body {
    font-family: "Hiragino Mincho ProN", "Yu Mincho", "Noto Serif JP", Georgia, serif;
    font-size: 1.12rem;
    letter-spacing: 0.06em;
    line-height: 1.7;
    color: var(--ink);
    word-break: keep-all;
  }

  /* 画面下部 固定ステータスバー */
  .issa-sticky-bar {
    position: fixed;
    left: 0;
    right: 0;
    bottom: 0;
    z-index: 999;
    background: rgba(255, 255, 255, 0.96);
    backdrop-filter: blur(6px);
    border-top: 1px solid var(--border);
    box-shadow: 0 -4px 16px rgba(0, 0, 0, 0.06);
    padding: 10px 16px;
  }
  .issa-sticky-inner {
    max-width: 820px;
    margin: 0 auto;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    font-size: 0.88rem;
  }

  /* Streamlitボタンの微調整 */
  div.stButton > button,
  div.stDownloadButton > button,
  div.stFormSubmitButton > button {
    border-radius: 10px !important;
    font-weight: 600 !important;
    border: 1px solid #d6cfc2 !important;
    background-color: var(--surface) !important;
    color: var(--ink) !important;
  }
  div.stButton > button[kind="primary"],
  div.stButton > button[data-testid="stBaseButton-primary"],
  div.stButton > button[data-testid="baseButton-primary"],
  div.stFormSubmitButton > button[kind="primary"],
  div.stFormSubmitButton > button[data-testid="stBaseButton-primary"],
  div.stFormSubmitButton > button[data-testid="baseButton-primary"] {
    background-color: var(--accent) !important;
    border-color: var(--accent) !important;
    color: #ffffff !important;
  }
  div.stButton > button:disabled,
  div.stDownloadButton > button:disabled,
  div.stFormSubmitButton > button:disabled {
    opacity: 0.45 !important;
    cursor: not-allowed !important;
  }

  /* 管理者KPIカード */
  .admin-kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 10px;
    margin-bottom: 16px;
  }
  .admin-kpi {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px 14px;
  }
  .admin-kpi-label { font-size: 0.75rem; color: var(--muted); margin: 0; }
  .admin-kpi-num { font-size: 1.45rem; font-weight: 700; color: var(--ink); margin: 2px 0 0 0; }
</style>
"""


def inject_css() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


@st.cache_resource
def get_sb():
    url = str(st.secrets.get("SUPABASE_URL") or "").strip()
    key = str(st.secrets.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    if not url or not key:
        raise RuntimeError("Secrets に SUPABASE_URL または SUPABASE_SERVICE_ROLE_KEY が設定されていません。")
    return create_client(url, key)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_candidates_map(selection_set_id: str, order_ids: tuple[str, ...]) -> dict[str, str]:
    if not order_ids:
        return {}
    cand_res = get_sb().table("candidates").select("id, haiku_text").in_("id", list(order_ids)).execute()
    return {c["id"]: str(c.get("haiku_text") or "") for c in (cand_res.data or [])}


@st.cache_data(ttl=15, show_spinner=False)
def fetch_admin_experiments() -> list[dict[str, Any]]:
    return get_sb().table("experiments").select("*").order("created_at", desc=True).execute().data or []


@st.cache_data(ttl=30, show_spinner=False)
def fetch_admin_experiment_details(experiment_id: str) -> dict[str, list[dict[str, Any]]]:
    sb = get_sb()
    return {
        "selection_sets": (
            sb.table("selection_sets")
            .select("*")
            .eq("experiment_id", experiment_id)
            .order("round_no")
            .execute()
            .data
            or []
        ),
        "votes": sb.table("votes").select("*").eq("experiment_id", experiment_id).execute().data or [],
        "candidates": sb.table("candidates").select("*").eq("experiment_id", experiment_id).execute().data or [],
        "logs": (
            sb.table("execution_logs")
            .select("job_type, status, input_tokens, output_tokens, duration_ms, error_message, created_at")
            .eq("experiment_id", experiment_id)
            .order("created_at", desc=True)
            .limit(5)
            .execute()
            .data
            or []
        ),
        "policies": sb.table("policy_versions").select("*").eq("experiment_id", experiment_id).execute().data or [],
    }


def clear_admin_cache() -> None:
    fetch_admin_experiments.clear()
    fetch_admin_experiment_details.clear()


def _safe_filename_part(value: Any) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "")).strip("_")
    return cleaned or "unknown"


def _toggle_tokusen(cid: str) -> None:
    tokusen_id = st.session_state.setdefault("tokusen_id", None)
    namisen_ids = st.session_state.setdefault("namisen_ids", [])
    if tokusen_id == cid:
        st.session_state.tokusen_id = None
    else:
        st.session_state.tokusen_id = cid
        if cid in namisen_ids:
            namisen_ids.remove(cid)
    st.session_state.draft_saved = False


def _toggle_namisen(cid: str) -> None:
    tokusen_id = st.session_state.setdefault("tokusen_id", None)
    namisen_ids = st.session_state.setdefault("namisen_ids", [])
    if cid in namisen_ids:
        namisen_ids.remove(cid)
        st.session_state.draft_saved = False
    elif len(namisen_ids) < 4:
        if tokusen_id == cid:
            st.session_state.tokusen_id = None
        namisen_ids.append(cid)
        st.session_state.draft_saved = False
    else:
        st.session_state.namisen_limit_toast = True


def _set_confirm_mode(enabled: bool) -> None:
    st.session_state.confirm_mode = enabled


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def trigger_github_worker(experiment_id: str, job_type: str) -> None:
    repo = str(st.secrets.get("GITHUB_REPO") or "").strip().strip("/")
    token = str(st.secrets.get("GITHUB_WORKFLOW_TOKEN") or "").strip()
    branch = str(st.secrets.get("GITHUB_BRANCH") or "main").strip() or "main"
    if not repo or not token:
        raise RuntimeError("Secrets に GITHUB_REPO または GITHUB_WORKFLOW_TOKEN が設定されていません。")
    url = f"https://api.github.com/repos/{repo}/actions/workflows/async_worker.yml/dispatches"
    res = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json={"ref": branch, "inputs": {"experiment_id": experiment_id, "job_type": job_type}},
        timeout=15,
    )
    res.raise_for_status()


def record_dispatch_failure(sb: Any, exp: dict[str, Any], job_type: str, exc: Exception) -> None:
    ts = now_iso()
    try:
        sb.table("experiments").update({"status": "error", "updated_at": ts}).eq("id", exp["id"]).execute()
    except Exception:
        pass
    try:
        sb.table("execution_logs").insert(
            {
                "experiment_id": exp["id"],
                "job_type": job_type,
                "status": "failed",
                "model_id": f"{exp.get('provider', 'OpenAI')}:{exp.get('model_id', '')}",
                "error_message": f"GitHub Actions dispatch failed: {exc}"[:1000],
                "finished_at": ts,
            }
        ).execute()
    except Exception:
        pass


def resolve_retry_job_type(
    exp: dict[str, Any],
    selection_sets: list[dict[str, Any]],
    votes: list[dict[str, Any]],
) -> str:
    if int(exp.get("current_round", 1)) > 1:
        return "update_and_next"
    r1_set = next((ss for ss in selection_sets if ss["round_no"] == 1), None)
    if r1_set:
        has_finalized_r1 = any(
            v["selection_set_id"] == r1_set["id"] and v.get("status") == "finalized"
            for v in votes
        )
        if has_finalized_r1:
            return "update_and_next"
    return "generate_initial"


def compute_final_summary(
    sb: Any,
    exp: dict[str, Any],
    *,
    selection_sets: list[dict[str, Any]] | None = None,
    candidates: list[dict[str, Any]] | None = None,
    votes: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], float | None]:
    if selection_sets is None:
        final_sets = (
            sb.table("selection_sets")
            .select("*")
            .eq("experiment_id", exp["id"])
            .eq("purpose", "final")
            .order("round_no")
            .execute()
            .data
            or []
        )
    else:
        final_sets = sorted(
            (ss for ss in selection_sets if ss.get("purpose") == "final"),
            key=lambda ss: ss["round_no"],
        )
    if not final_sets:
        return [], None

    if candidates is None:
        candidates = sb.table("candidates").select("*").eq("experiment_id", exp["id"]).execute().data or []
    cand_by_id = {c["id"]: c for c in candidates}

    if votes is None:
        final_set_ids = [ss["id"] for ss in final_sets]
        finalized_votes = (
            sb.table("votes")
            .select("*")
            .in_("selection_set_id", final_set_ids)
            .eq("status", "finalized")
            .execute()
            .data
            or []
        )
    else:
        finalized_votes = [v for v in votes if v.get("status") == "finalized"]
    vote_by_set_id = {v["selection_set_id"]: v for v in finalized_votes}

    stats = {
        "B": {"条件": "B 固定（初期方針）", "候補句数": 0, "特選数": 0, "並選数": 0, "採用合計": 0},
        "D": {"条件": "D 毎回見直し", "候補句数": 0, "特選数": 0, "並選数": 0, "採用合計": 0},
    }
    completed_final_sets = 0
    for ss in final_sets:
        v = vote_by_set_id.get(ss["id"])
        if not v:
            continue
        completed_final_sets += 1
        for cid in ss.get("display_order") or []:
            cand = cand_by_id.get(cid)
            if cand and cand["condition"] in stats:
                stats[cand["condition"]]["候補句数"] += 1
        t_cand = cand_by_id.get(v.get("tokusen_candidate_id"))
        if t_cand and t_cand["condition"] in stats:
            stats[t_cand["condition"]]["特選数"] += 1
            stats[t_cand["condition"]]["採用合計"] += 1
        for nid in v.get("namisen_candidate_ids") or []:
            n_cand = cand_by_id.get(nid)
            if n_cand and n_cand["condition"] in stats:
                stats[n_cand["condition"]]["並選数"] += 1
                stats[n_cand["condition"]]["採用合計"] += 1

    if completed_final_sets == 0:
        return [], None

    rows = []
    for key in ("B", "D"):
        s = stats[key]
        rate = round((s["採用合計"] / s["候補句数"]) * 100, 1) if s["候補句数"] else 0.0
        rows.append({**s, "採用率(%)": rate})

    diff_pt = round(rows[1]["採用率(%)"] - rows[0]["採用率(%)"], 1) if completed_final_sets >= len(final_sets) else None
    return rows, diff_pt


def build_summary_csv(exp: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["anon_id", "kigo", "condition", "candidates", "tokusen", "namisen", "adopted", "rate_pct"])
    for r in rows:
        writer.writerow(
            [
                exp.get("anon_participant_id", ""),
                exp.get("final_kigo", ""),
                r["条件"],
                r["候補句数"],
                r["特選数"],
                r["並選数"],
                r["採用合計"],
                r["採用率(%)"],
            ]
        )
    return "\ufeff" + buf.getvalue()


def render_participant_header(title: str, completed_sets: int, total_sets: int) -> None:
    st.markdown(
        f"""
        <div class="issa-header">
          <div>
            <p class="issa-subtitle">AI一茶くん 選句協力ページ</p>
            <h1 class="issa-title">{html.escape(title)}</h1>
          </div>
          <span class="issa-progress-pill">完了 {completed_sets} / {total_sets} 組</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


@st.fragment(run_every=5)
def render_preparing_status_fragment(exp_id: str, status: str) -> None:
    poll_failed = False
    if not st.session_state.pop("_prep_skip_first_poll", False):
        try:
            res = get_sb().table("experiments").select("status, token_active").eq("id", exp_id).execute()
            row = res.data[0] if res.data else None
        except Exception:
            row = None
            poll_failed = True
        if row is not None:
            latest_status = row.get("status")
            if not row.get("token_active") or (latest_status and latest_status not in ("generating", "updating")):
                st.rerun(scope="app")
                return

    if status == "generating":
        pill_text = "初回を準備中"
        heading = "候補句を準備しています"
    else:
        pill_text = "送信済み・次の回を準備中"
        heading = "ご選句を受け付けました"

    st.markdown(
        f"""
        <div class="issa-card" style="text-align:center;padding:32px 24px;">
          <span class="issa-progress-pill" style="background:#fef3c7;color:#92400e;border-color:#fde68a;">
            <span class="issa-pulse-dot"></span>{pill_text}
          </span>
          <h2 style="font-size:1.2rem;margin:16px 0 8px 0;">{heading}</h2>
          <p style="font-size:0.9rem;color:#5f666f;line-height:1.75;max-width:460px;margin:0 auto;">
            現在、裏側で候補句を準備しています（通常1〜3分程度）。準備が完了すると自動的に次の選句画面へ切り替わります。このままお待ちいただくか、後日同じリンクから再開してください。
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("今すぐ最新状態を確認する", type="primary", use_container_width=True):
        if poll_failed:
            st.toast("通信エラーが発生しました。少し待ってから再度お試しください。")
        else:
            st.toast("現在も準備中です。完了すると自動で切り替わります。")


@st.fragment
def render_voting_fragment(
    exp: dict[str, Any],
    ss: dict[str, Any],
    order_ids: list[str],
    cand_map: dict[str, str],
) -> None:
    st.session_state.setdefault("tokusen_id", None)
    st.session_state.setdefault("namisen_ids", [])

    if st.session_state.pop("namisen_limit_toast", False):
        st.toast("並選は4句までです。他の並選を解除してから選んでください。")

    kigo_escaped = html.escape(str(ss.get("kigo") or ""))
    order_id_set = set(order_ids)

    # 4. 提出確認画面
    if st.session_state.get("confirm_mode"):
        tokusen_id = st.session_state.get("tokusen_id")
        namisen_ids = st.session_state.get("namisen_ids") or []
        chosen = {tokusen_id, *namisen_ids} if tokusen_id else set()
        if not tokusen_id or len(namisen_ids) != 4 or len(chosen) != 5 or not chosen.issubset(order_id_set):
            st.session_state.confirm_mode = False
        else:
            st.markdown(
                f"""
                <div class="issa-card">
                  <h3 style="margin:0 0 6px 0;font-size:1.05rem;">提出内容の確認（兼題：{kigo_escaped}）</h3>
                  <p style="margin:0;font-size:0.86rem;color:#5f666f;">
                    以下の内容で確定します。確定後はこの回の選句内容を変更できません。
                  </p>
                </div>
                """,
                unsafe_allow_html=True,
            )

            t_idx = order_ids.index(tokusen_id) + 1
            t_text = html.escape(cand_map.get(tokusen_id, ""))
            st.markdown(
                f"""
                <div class="haiku-card is-tokusen">
                  <span class="haiku-num">{t_idx:02d}</span>
                  <span class="haiku-badge badge-tokusen">特選</span>
                  <span class="haiku-body">{t_text}</span>
                </div>
                """,
                unsafe_allow_html=True,
            )
            for nid in namisen_ids:
                n_idx = order_ids.index(nid) + 1
                n_text = html.escape(cand_map.get(nid, ""))
                st.markdown(
                    f"""
                    <div class="haiku-card is-namisen">
                      <span class="haiku-num">{n_idx:02d}</span>
                      <span class="haiku-badge badge-namisen">並選</span>
                      <span class="haiku-body">{n_text}</span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            st.write("")
            col_back, col_submit = st.columns(2)
            with col_back:
                st.button(
                    "選句画面に戻る",
                    on_click=_set_confirm_mode,
                    args=(False,),
                    use_container_width=True,
                )
            with col_submit:
                if st.button("この内容で確定する", type="primary", use_container_width=True):
                    if not tokusen_id or len(namisen_ids) != 4 or len(chosen) != 5 or not chosen.issubset(order_id_set):
                        st.error("選択内容の検証に失敗しました。")
                        return
                    try:
                        sb = get_sb()
                        already = (
                            sb.table("votes")
                            .select("status")
                            .eq("selection_set_id", ss["id"])
                            .execute()
                            .data
                            or []
                        )
                        already_finalized = bool(already and already[0].get("status") == "finalized")
                        if already_finalized:
                            exp_now = (
                                sb.table("experiments")
                                .select("status, current_round")
                                .eq("id", exp["id"])
                                .execute()
                                .data
                                or []
                            )
                            if exp_now and (
                                exp_now[0].get("status") != "waiting_vote"
                                or exp_now[0].get("current_round") != ss["round_no"]
                            ):
                                st.session_state.confirm_mode = False
                                st.rerun(scope="app")
                                return
                        else:
                            sb.table("votes").upsert(
                                {
                                    "selection_set_id": ss["id"],
                                    "experiment_id": exp["id"],
                                    "anon_participant_id": exp["anon_participant_id"],
                                    "status": "finalized",
                                    "tokusen_candidate_id": tokusen_id,
                                    "namisen_candidate_ids": namisen_ids,
                                    "finalized_at": now_iso(),
                                },
                                on_conflict="selection_set_id",
                            ).execute()

                        if ss["purpose"] == "review":
                            sb.table("experiments").update({"status": "updating", "updated_at": now_iso()}).eq(
                                "id", exp["id"]
                            ).execute()
                            try:
                                trigger_github_worker(exp["id"], "update_and_next")
                            except Exception as exc:
                                record_dispatch_failure(sb, exp, "update_and_next", exc)
                        else:
                            next_ss = (
                                sb.table("selection_sets")
                                .select("round_no")
                                .eq("experiment_id", exp["id"])
                                .eq("round_no", ss["round_no"] + 1)
                                .execute()
                            )
                            if next_ss.data:
                                sb.table("experiments").update(
                                    {"current_round": ss["round_no"] + 1, "updated_at": now_iso()}
                                ).eq("id", exp["id"]).execute()
                            else:
                                sb.table("experiments").update({"status": "completed", "updated_at": now_iso()}).eq(
                                    "id", exp["id"]
                                ).execute()
                    except Exception:
                        st.error("送信中に通信エラーが発生しました。少し待ってからもう一度「この内容で確定する」を押してください。")
                        return

                    clear_admin_cache()
                    st.session_state.confirm_mode = False
                    st.rerun(scope="app")
            return

    # 5. 選句画面（40句）
    saved_note = "下書き保存済" if st.session_state.get("draft_saved") else "提出前なら下書き保存・変更が可能です"
    st.markdown(
        f"""
        <div class="issa-kigo-banner">
          <div>
            <span class="issa-kigo-tag">兼題</span>
            <span class="issa-kigo-word">{kigo_escaped}</span>
          </div>
          <p style="margin:6px 0 0 0;font-size:0.84rem;color:#4b525a;">
            全{len(order_ids)}句から最も良い句を<strong>「特選」1句</strong>、次に良い句を<strong>「並選」4句</strong>お選びください。（{saved_note}）
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    show_selected_only = st.toggle("選択中の句だけを表示", value=False, key=f"show_selected_{ss['id']}")
    shown_count = 0

    for idx, cid in enumerate(order_ids, start=1):
        is_tokusen = st.session_state.tokusen_id == cid
        is_namisen = cid in st.session_state.namisen_ids
        if show_selected_only and not (is_tokusen or is_namisen):
            continue
        shown_count += 1

        card_cls = "is-tokusen" if is_tokusen else ("is-namisen" if is_namisen else "")
        badge_cls = "badge-tokusen" if is_tokusen else ("badge-namisen" if is_namisen else "badge-none")
        badge_txt = "特選" if is_tokusen else ("並選" if is_namisen else "未選択")
        haiku_escaped = html.escape(cand_map.get(cid, ""))

        st.markdown(
            f"""
            <div class="haiku-card {card_cls}">
              <span class="haiku-num">{idx:02d}</span>
              <span class="haiku-badge {badge_cls}">{badge_txt}</span>
              <span class="haiku-body">{haiku_escaped}</span>
            </div>
            """,
            unsafe_allow_html=True,
        )
        b_sp, b_t, b_n = st.columns([5.6, 2.2, 2.2])
        with b_t:
            st.button(
                "特選を解除" if is_tokusen else "特選にする",
                key=f"t_{ss['id']}_{idx}_{cid}",
                on_click=_toggle_tokusen,
                args=(cid,),
                use_container_width=True,
            )
        with b_n:
            st.button(
                "並選を解除" if is_namisen else "並選にする",
                key=f"n_{ss['id']}_{idx}_{cid}",
                on_click=_toggle_namisen,
                args=(cid,),
                use_container_width=True,
            )

    if show_selected_only and shown_count == 0:
        st.info("まだ選択中の句がありません。「選択中の句だけを表示」をオフにして句をお選びください。")

    t_count = 1 if st.session_state.tokusen_id else 0
    n_count = len(st.session_state.namisen_ids)
    ready = t_count == 1 and n_count == 4

    # 画面下部の固定選択数バー
    ready_hint = (
        '<span style="color:#3d5a4c;font-weight:700;">✓ 5句選択済み・下のボタンから提出確認へ進めます</span>'
        if ready
        else '<span style="color:#5f666f;">特選1句・並選4句を選ぶと提出確認へ進めます</span>'
    )
    st.markdown(
        f"""
        <div class="issa-sticky-bar">
          <div class="issa-sticky-inner">
            <div>
              <span class="haiku-badge badge-tokusen" style="margin-right:4px;">特選</span>
              <strong style="margin-right:14px;">{t_count} / 1</strong>
              <span class="haiku-badge badge-namisen" style="margin-right:4px;">並選</span>
              <strong>{n_count} / 4</strong>
            </div>
            <div>{ready_hint}</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.write("")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("下書きを保存", use_container_width=True):
            try:
                sb = get_sb()
                existing_vote = (
                    sb.table("votes")
                    .select("status")
                    .eq("selection_set_id", ss["id"])
                    .execute()
                    .data
                    or []
                )
                if existing_vote and existing_vote[0].get("status") == "finalized":
                    st.warning("この回はすでに確定済みです。最新状態を読み込みます。")
                    st.rerun(scope="app")
                else:
                    sb.table("votes").upsert(
                        {
                            "selection_set_id": ss["id"],
                            "experiment_id": exp["id"],
                            "anon_participant_id": exp["anon_participant_id"],
                            "status": "draft",
                            "tokusen_candidate_id": st.session_state.tokusen_id,
                            "namisen_candidate_ids": st.session_state.namisen_ids,
                            "draft_saved_at": now_iso(),
                        },
                        on_conflict="selection_set_id",
                    ).execute()
                    st.session_state.draft_saved = True
                    st.success("下書きを保存しました（同じリンクから再開できます）。")
            except Exception:
                st.error("下書きの保存中に通信エラーが発生しました。少し待ってから再度お試しください。")
    with c2:
        st.button(
            "提出確認へ進む",
            type="primary",
            disabled=not ready,
            on_click=_set_confirm_mode,
            args=(True,),
            use_container_width=True,
        )


def render_participant(token: str) -> None:
    token = token.strip()
    if not token:
        st.error("この参加リンクは無効か、期限切れです。研究担当者にお問い合わせください。")
        return
    try:
        sb = get_sb()
        exp_res = sb.table("experiments").select("*").eq("participant_token", token).execute()
    except Exception:
        st.error("サーバーとの通信に失敗しました。少し待ってからページを再読み込みしてください。")
        return
    if not exp_res.data or not exp_res.data[0].get("token_active"):
        st.error("この参加リンクは無効か、期限切れです。研究担当者にお問い合わせください。")
        return

    exp = exp_res.data[0]
    review_kigo = exp.get("review_kigo") or []
    total_sets = len(review_kigo) + 2
    try:
        all_votes = (
            sb.table("votes")
            .select("id, selection_set_id, status, tokusen_candidate_id, namisen_candidate_ids, draft_saved_at")
            .eq("experiment_id", exp["id"])
            .execute()
            .data
            or []
        )
    except Exception:
        st.error("選句データの読み込みに失敗しました。少し待ってからページを再読み込みしてください。")
        return
    completed_sets = sum(1 for v in all_votes if v.get("status") == "finalized")

    # 1. 参加案内・同意確認
    if not exp.get("consent_accepted_at"):
        render_participant_header("参加のご案内", completed_sets, total_sets)
        anon_escaped = html.escape(str(exp.get("anon_participant_id") or ""))
        st.markdown(
            f"""
            <div class="issa-card">
              <h3 style="margin-top:0;font-size:1.05rem;">研究の目的とお願いすること</h3>
              <p style="font-size:0.9rem;line-height:1.75;color:#3a4048;">
                本実験では、あなたの選句をもとにAIの作句方針を見直すことで、新しい兼題でもあなたが採りたいと感じる句が増えるかを検証します。
              </p>
              <div class="issa-grid-3">
                <div class="issa-mini-card">
                  <p class="issa-mini-label">選句ルール</p>
                  <p class="issa-mini-val">40句から 特選1句・並選4句</p>
                  <p class="issa-mini-sub">ご自身の基準でお選びください</p>
                </div>
                <div class="issa-mini-card">
                  <p class="issa-mini-label">予定回数</p>
                  <p class="issa-mini-val">計{total_sets}組（通常{len(review_kigo)}組＋最終2組）</p>
                  <p class="issa-mini-sub">途中保存・別日の再開が可能です</p>
                </div>
                <div class="issa-mini-card">
                  <p class="issa-mini-label">データの扱い</p>
                  <p class="issa-mini-val">匿名ID（{anon_escaped}）で記録</p>
                  <p class="issa-mini-sub">氏名や連絡先は実験ログと分離します</p>
                </div>
              </div>
              <div class="issa-note-box">
                <strong>ご注意</strong><br>
                ・選句画面には作者や生成条件は表示されません。提出前であれば何度でも選び直せます。<br>
                ・ご不明点や中断のご連絡は、このリンクをご案内した研究担当者までお知らせください。
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        agreed = st.checkbox("上記の内容（目的・選句方法・匿名での記録）を確認し、選句を開始します。")
        if st.button("選句画面へ進む", type="primary", disabled=not agreed, use_container_width=True):
            try:
                ts = now_iso()
                sb.table("experiments").update({"consent_accepted_at": ts, "updated_at": ts}).eq("id", exp["id"]).execute()
            except Exception:
                st.error("同意の記録中に通信エラーが発生しました。もう一度お試しください。")
                return
            clear_admin_cache()
            st.rerun()
        return

    # 2. 非同期ステータス表示（5秒ごとに自動確認し、完了したら自動で次画面へ遷移）
    if exp.get("status") in ("generating", "updating"):
        header_title = "初回を準備中" if exp.get("status") == "generating" else "次の回を準備中"
        render_participant_header(header_title, completed_sets, total_sets)
        st.session_state["_prep_skip_first_poll"] = True
        render_preparing_status_fragment(exp["id"], str(exp.get("status")))
        return

    if exp.get("status") == "completed":
        render_participant_header("選句完了", completed_sets, total_sets)
        st.markdown(
            f"""
            <div class="issa-card" style="text-align:center;padding:36px 24px;">
              <span class="issa-progress-pill" style="background:#ecfdf5;color:#065f46;border-color:#a7f3d0;">
                全{total_sets}組の選句が完了しました
              </span>
              <h2 style="font-size:1.25rem;margin:16px 0 8px 0;">ご協力ありがとうございました</h2>
              <p style="font-size:0.9rem;color:#5f666f;line-height:1.75;">
                すべての選句を記録しました。このページを閉じていただいて問題ありません。
              </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    if exp.get("status") != "waiting_vote":
        render_participant_header("確認中", completed_sets, total_sets)
        st.warning("ただいま準備処理の確認中です。恐れ入りますが研究担当者からのご連絡をお待ちください。")
        return

    # 3. 現在の選句組を取得
    try:
        ss_rows = (
            sb.table("selection_sets")
            .select("*")
            .eq("experiment_id", exp["id"])
            .eq("round_no", exp["current_round"])
            .execute()
            .data
            or []
        )
    except Exception:
        st.error("選句データの読み込みに失敗しました。少し待ってからページを再読み込みしてください。")
        return
    if not ss_rows:
        render_participant_header("準備中", completed_sets, total_sets)
        st.warning("選句データの読み込みに失敗しました。少し待ってから再度お試しください。")
        st.button("最新状態を確認する", type="primary", use_container_width=True)
        return
    ss = ss_rows[0]
    order_ids: list[str] = list(ss.get("display_order") or [])
    if not order_ids:
        render_participant_header("準備中", completed_sets, total_sets)
        st.warning("候補句データがまだ準備されていません。少し待ってから再度お試しください。")
        st.button("最新状態を確認する", type="primary", use_container_width=True)
        return

    try:
        cand_map = fetch_candidates_map(ss["id"], tuple(order_ids))
    except Exception:
        st.error("候補句の読み込みに失敗しました。少し待ってからページを再読み込みしてください。")
        return
    if len(cand_map) < len(set(order_ids)):
        fetch_candidates_map.clear()
        render_participant_header("準備中", completed_sets, total_sets)
        st.warning("一部の候補句データを取得できませんでした。下のボタンから再度お試しください。")
        st.button("最新状態を確認する", type="primary", use_container_width=True)
        return

    draft = next((v for v in all_votes if v["selection_set_id"] == ss["id"]), None)

    if draft and draft.get("status") == "finalized":
        render_participant_header("確認中", completed_sets, total_sets)
        st.info("この回の選句はすでに確定済みです。下のボタンから最新状態を確認するか、研究担当者へお問い合わせください。")
        st.button("最新状態を確認する", type="primary", use_container_width=True)
        return

    if st.session_state.get("loaded_set_id") != ss["id"]:
        order_id_set = set(order_ids)
        raw_tokusen = draft.get("tokusen_candidate_id") if draft else None
        tokusen_id = raw_tokusen if raw_tokusen in order_id_set else None
        raw_namisen = (draft.get("namisen_candidate_ids") or []) if draft else []
        namisen_ids: list[str] = []
        for nid in raw_namisen:
            if nid in order_id_set and nid != tokusen_id and nid not in namisen_ids and len(namisen_ids) < 4:
                namisen_ids.append(nid)
        st.session_state.loaded_set_id = ss["id"]
        st.session_state.tokusen_id = tokusen_id
        st.session_state.namisen_ids = namisen_ids
        st.session_state.confirm_mode = False
        st.session_state.draft_saved = bool(draft and draft.get("draft_saved_at"))

    round_label = (
        f"見直し第{ss['round_no']}回（全{len(review_kigo)}回）"
        if ss.get("purpose") == "review"
        else f"最終評価（組{ss['round_no'] - len(review_kigo)}／全2組）"
    )
    render_participant_header(round_label, completed_sets, total_sets)
    render_voting_fragment(exp, ss, order_ids, cand_map)


def render_admin() -> None:
    st.markdown(
        """
        <div class="issa-header">
          <div>
            <p class="issa-subtitle">研究者向け管理画面（Supabase + GitHub Actions 非同期連携）</p>
            <h1 class="issa-title">AI一茶くん 実験進行・リンク・集計管理</h1>
          </div>
          <span class="issa-progress-pill">ADMIN</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not st.session_state.get("admin_ok"):
        admin_password = str(st.secrets.get("ADMIN_PASSWORD") or "")
        if not admin_password:
            st.error("Secrets に ADMIN_PASSWORD が設定されていません。")
            return
        with st.form("admin_login"):
            pwd = st.text_input("管理者パスワード", type="password")
            if st.form_submit_button("ログイン", type="primary", use_container_width=True):
                if secrets.compare_digest(pwd, admin_password):
                    st.session_state.admin_ok = True
                    st.rerun()
                else:
                    st.error("パスワードが違います。")
        return

    try:
        sb = get_sb()
        exps = fetch_admin_experiments()
    except Exception as exc:
        st.error(f"Supabase からのデータ取得に失敗しました: {exc}")
        return

    # KPIサマリー
    n_total = len(exps)
    n_wait = sum(1 for e in exps if e.get("status") == "waiting_vote")
    n_busy = sum(1 for e in exps if e.get("status") in ("generating", "updating"))
    n_done = sum(1 for e in exps if e.get("status") == "completed")
    st.markdown(
        f"""
        <div class="admin-kpi-grid">
          <div class="admin-kpi"><p class="admin-kpi-label">全試行</p><p class="admin-kpi-num">{n_total}</p></div>
          <div class="admin-kpi"><p class="admin-kpi-label">回答待ち</p><p class="admin-kpi-num" style="color:#2c5282;">{n_wait}</p></div>
          <div class="admin-kpi"><p class="admin-kpi-label">非同期処理中</p><p class="admin-kpi-num" style="color:#b45309;">{n_busy}</p></div>
          <div class="admin-kpi"><p class="admin-kpi-label">完了</p><p class="admin-kpi-num" style="color:#3d5a4c;">{n_done}</p></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab1, tab2 = st.tabs(["進行確認・リンク・結果", "新規実験の作成"])

    with tab1:
        st.button("最新状態に更新", on_click=clear_admin_cache)
        if not exps:
            st.info("まだ実験がありません。「新規実験の作成」タブから1件作成してください。")

        status_jp = {
            "generating": "初回生成中",
            "waiting_vote": "回答待ち",
            "updating": "方針更新・次回生成中",
            "completed": "完了",
            "error": "エラー",
        }

        for idx, e in enumerate(exps):
            mode_tag = " [模擬テスト]" if e.get("dry_run") else ""
            st_label = status_jp.get(e.get("status", ""), str(e.get("status", "")))
            safe_id = _safe_filename_part(e.get("anon_participant_id"))
            with st.expander(
                f"{e.get('anon_participant_id', '')}{mode_tag} ｜ {st_label} ｜ Round {e.get('current_round', '-')}",
                expanded=(idx == 0),
            ):
                try:
                    details = fetch_admin_experiment_details(e["id"])
                except Exception as exc:
                    st.error(f"詳細データの取得に失敗しました: {exc}")
                    continue
                exp_sets = details["selection_sets"]
                exp_votes = details["votes"]
                exp_cands = details["candidates"]
                logs = details["logs"]

                st.markdown("**参加者用リンクパラメータ**（アプリURLの末尾に付けて案内）")
                st.code(f"?token={e.get('participant_token', '')}")

                b1, b2 = st.columns(2)
                with b1:
                    next_active = not e.get("token_active", False)
                    if st.button(
                        "リンクを失効する" if e.get("token_active") else "リンクを再有効化する",
                        key=f"act_{e['id']}",
                        use_container_width=True,
                    ):
                        try:
                            sb.table("experiments").update({"token_active": next_active, "updated_at": now_iso()}).eq(
                                "id", e["id"]
                            ).execute()
                        except Exception as exc:
                            st.error(f"リンク状態の更新に失敗しました: {exc}")
                        else:
                            clear_admin_cache()
                            st.rerun()
                with b2:
                    if e.get("status") == "error":
                        if st.button("エラーから非同期再実行", key=f"retry_{e['id']}", use_container_width=True):
                            job = resolve_retry_job_type(e, exp_sets, exp_votes)
                            next_status = "generating" if job == "generate_initial" else "updating"
                            try:
                                sb.table("experiments").update(
                                    {"status": next_status, "updated_at": now_iso()}
                                ).eq("id", e["id"]).execute()
                                trigger_github_worker(e["id"], job)
                            except Exception as exc:
                                record_dispatch_failure(sb, e, job, exc)
                                clear_admin_cache()
                                st.error(f"再実行のリクエストに失敗しました: {exc}")
                            else:
                                clear_admin_cache()
                                st.rerun()

                if logs:
                    st.caption("直近の非同期実行ログ")
                    st.dataframe(logs, use_container_width=True)

                rows, diff_pt = compute_final_summary(
                    sb, e, selection_sets=exp_sets, candidates=exp_cands, votes=exp_votes
                )
                if rows:
                    st.markdown("**最終評価 集計（B固定 vs D毎回見直し）**")
                    st.dataframe(rows, use_container_width=True)
                    if diff_pt is not None:
                        st.metric("採用率差（D − B）", f"{diff_pt:+.1f} pt")

                d1, d2, d3 = st.columns(3)
                with d1:
                    st.download_button(
                        "manifest.json",
                        data=json.dumps(e, ensure_ascii=False, indent=2, default=str),
                        file_name=f"manifest_{safe_id}.json",
                        mime="application/json",
                        key=f"dl_m_{e['id']}",
                        use_container_width=True,
                    )
                with d2:
                    st.download_button(
                        "summary.csv",
                        data=build_summary_csv(e, rows),
                        file_name=f"summary_{safe_id}.csv",
                        mime="text/csv",
                        key=f"dl_s_{e['id']}",
                        disabled=not bool(rows),
                        use_container_width=True,
                    )
                with d3:
                    trial_payload = {
                        "experiment": e,
                        "policies": details["policies"],
                        "candidates": exp_cands,
                        "selection_sets": exp_sets,
                        "votes": exp_votes,
                    }
                    st.download_button(
                        f"trial_{safe_id}.json",
                        data=json.dumps(trial_payload, ensure_ascii=False, indent=2, default=str),
                        file_name=f"trial_{safe_id}.json",
                        mime="application/json",
                        key=f"dl_t_{e['id']}",
                        use_container_width=True,
                    )

    with tab2:
        provider = st.selectbox("LLMプロバイダー", list(MODEL_CHOICES.keys()))
        with st.form("new_exp"):
            c1, c2 = st.columns(2)
            with c1:
                anon_id = st.text_input("協力者の匿名ID", value="P-01")
                review_kigo = st.text_input("見直し用の兼題（カンマ区切り3題）", value="初霜,冬夕焼,寒椿")
                seed = st.number_input("乱数シード", value=42, min_value=0, max_value=2147483647, step=1)
            with c2:
                model_id = st.selectbox("モデルID", MODEL_CHOICES[provider])
                final_kigo = st.text_input("最終評価の兼題（未使用の1題）", value="雪催")
                dry_run = st.checkbox("模擬データモード（API課金なしで全工程テスト）", value=True)

            submitted = st.form_submit_button(
                "実験を確定して初回40句を非同期生成", type="primary", use_container_width=True
            )
            if submitted:
                normalized_review = review_kigo.replace("、", ",").replace("，", ",")
                kigo_list = [s.strip() for s in normalized_review.split(",") if s.strip()]
                clean_anon_id = anon_id.strip()
                clean_final_kigo = final_kigo.strip()
                if not clean_anon_id:
                    st.error("協力者の匿名IDを入力してください。")
                elif len(kigo_list) < 1 or not clean_final_kigo:
                    st.error("兼題を入力してください。")
                elif len(set(kigo_list)) != len(kigo_list):
                    st.error("見直し用の兼題が重複しています。別の兼題を指定してください。")
                elif clean_final_kigo in kigo_list:
                    st.error("最終評価の兼題には、見直し用の兼題と重複しない未使用の1題を指定してください。")
                else:
                    token = secrets.token_urlsafe(16)
                    try:
                        insert_res = (
                            sb.table("experiments")
                            .insert(
                                {
                                    "anon_participant_id": clean_anon_id,
                                    "participant_token": token,
                                    "provider": provider,
                                    "model_id": model_id,
                                    "dry_run": dry_run,
                                    "review_kigo": kigo_list,
                                    "final_kigo": clean_final_kigo,
                                    "random_seed": int(seed),
                                    "status": "generating",
                                }
                            )
                            .execute()
                        )
                        if not insert_res.data:
                            raise RuntimeError("実験レコードの作成結果が空でした。")
                        created = insert_res.data[0]
                    except Exception as exc:
                        st.error(f"実験の作成に失敗しました: {exc}")
                    else:
                        try:
                            trigger_github_worker(created["id"], "generate_initial")
                        except Exception as exc:
                            record_dispatch_failure(sb, created, "generate_initial", exc)
                            clear_admin_cache()
                            st.error(
                                f"実験は作成されましたが、GitHub Actions の起動に失敗しました: {exc}（一覧タブから再実行できます）"
                            )
                        else:
                            clear_admin_cache()
                            st.success(
                                f"実験を作成し、非同期生成を開始しました。参加トークン: `?token={token}`（一覧タブへ反映するには「最新状態に更新」を押してください）"
                            )


inject_css()
params = st.query_params
if "token" in params:
    render_participant(str(params["token"]))
elif params.get("admin") == "1":
    render_admin()
else:
    st.markdown(
        """
        <div class="issa-card" style="text-align:center;padding:36px 24px;margin-top:24px;">
          <p class="issa-subtitle">AI一茶くん 人間選句アプリ</p>
          <h2 style="margin:6px 0 10px 0;font-size:1.25rem;">専用リンクからアクセスしてください</h2>
          <p style="font-size:0.9rem;color:#5f666f;">
            研究担当者から案内された URL（末尾に <code>?token=...</code> が付いたリンク）を開くと選句画面が表示されます。
          </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
