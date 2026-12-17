"""
AI一茶くん 人間選句アプリ（Streamlit Community Cloud + Supabase + GitHub Actions）
- 参加者画面: ?token=<participant_token>
- 研究者画面: ?admin=1（パスワード認証）
"""

from __future__ import annotations

import csv
import io
import json
import secrets
from datetime import datetime, timezone
from typing import Any

import requests
import streamlit as st
from supabase import create_client

st.set_page_config(page_title="AI一茶くん 人間選句アプリ", layout="centered")

MODEL_CHOICES = {
    "OpenAI": ["gpt-5.4-mini", "gpt-5.4", "gpt-5.5"],
    "Anthropic": ["claude-sonnet-4-6", "claude-haiku-4-5-20251001", "claude-opus-4-8"],
}


@st.cache_resource
def get_sb():
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_SERVICE_ROLE_KEY"])


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def trigger_github_worker(experiment_id: str, job_type: str) -> None:
    repo = st.secrets["GITHUB_REPO"]
    token = st.secrets["GITHUB_WORKFLOW_TOKEN"]
    branch = st.secrets.get("GITHUB_BRANCH", "main")
    url = f"https://api.github.com/repos/{repo}/actions/workflows/async_worker.yml/dispatches"
    res = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        },
        json={"ref": branch, "inputs": {"experiment_id": experiment_id, "job_type": job_type}},
        timeout=15,
    )
    res.raise_for_status()


def compute_final_summary(sb: Any, exp: dict[str, Any]) -> tuple[list[dict[str, Any]], float | None]:
    final_sets = (
        sb.table("selection_sets")
        .select("*")
        .eq("experiment_id", exp["id"])
        .eq("purpose", "final")
        .order("round_no")
        .execute()
        .data
    )
    if not final_sets:
        return [], None

    cands = sb.table("candidates").select("*").eq("experiment_id", exp["id"]).execute().data
    cand_by_id = {c["id"]: c for c in cands}

    stats = {
        "B": {"condition": "B 固定", "candidates": 0, "tokusen": 0, "namisen": 0, "adopted": 0},
        "D": {"condition": "D 毎回見直し", "candidates": 0, "tokusen": 0, "namisen": 0, "adopted": 0},
    }
    completed_final_sets = 0
    for ss in final_sets:
        for cid in ss["display_order"]:
            cond = cand_by_id[cid]["condition"]
            if cond in stats:
                stats[cond]["candidates"] += 1
        vote_rows = (
            sb.table("votes")
            .select("*")
            .eq("selection_set_id", ss["id"])
            .eq("status", "finalized")
            .execute()
            .data
        )
        if not vote_rows:
            continue
        completed_final_sets += 1
        v = vote_rows[0]
        t_cond = cand_by_id[v["tokusen_candidate_id"]]["condition"]
        if t_cond in stats:
            stats[t_cond]["tokusen"] += 1
            stats[t_cond]["adopted"] += 1
        for nid in v.get("namisen_candidate_ids") or []:
            n_cond = cand_by_id[nid]["condition"]
            if n_cond in stats:
                stats[n_cond]["namisen"] += 1
                stats[n_cond]["adopted"] += 1

    rows = []
    for key in ("B", "D"):
        s = stats[key]
        rate = round((s["adopted"] / s["candidates"]) * 100, 1) if s["candidates"] else 0.0
        rows.append({**s, "rate_pct": rate})

    diff_pt = round(rows[1]["rate_pct"] - rows[0]["rate_pct"], 1) if completed_final_sets >= 2 else None
    return rows, diff_pt


def build_summary_csv(exp: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["anon_id", "kigo", "condition", "candidates", "tokusen", "namisen", "adopted", "rate_pct"])
    for r in rows:
        writer.writerow(
            [
                exp["anon_participant_id"],
                exp["final_kigo"],
                r["condition"],
                r["candidates"],
                r["tokusen"],
                r["namisen"],
                r["adopted"],
                r["rate_pct"],
            ]
        )
    return buf.getvalue()


def render_participant(token: str) -> None:
    sb = get_sb()
    exp_res = sb.table("experiments").select("*").eq("participant_token", token).execute()
    if not exp_res.data or not exp_res.data[0]["token_active"]:
        st.error("この参加リンクは無効か、期限切れです。研究担当者にお問い合わせください。")
        return

    exp = exp_res.data[0]
    st.title("AI一茶くん 選句協力ページ")

    # 1. 参加案内・同意確認
    if not exp.get("consent_accepted_at"):
        st.subheader("参加のご案内")
        st.markdown(
            f"""
- **目的**: あなたの選句を手がかりにAIの作句方針を見直すと、新しい兼題でも採りたい句が増えるかを検証します。
- **行うこと**: 提示される40句から **特選1句・並選4句** をご自身の基準でお選びください（全5組・途中保存可）。
- **データの扱い**: 匿名ID（`{exp['anon_participant_id']}`）で記録し、氏名や連絡先とは分離して管理します。
- **ご注意**: 作者や条件は画面に表示されません。提出前なら選び直し・中断が可能です。
            """
        )
        agreed = st.checkbox("上記の内容を確認し、選句を開始します。")
        if st.button("選句を開始する", type="primary", disabled=not agreed):
            sb.table("experiments").update({"consent_accepted_at": now_iso()}).eq("id", exp["id"]).execute()
            st.rerun()
        return

    # 2. 非同期ステータス表示
    if exp["status"] in ("generating", "updating"):
        st.info(
            "ご選句を受け付けました。現在、裏側で次の候補句を準備しています（通常1〜3分程度）。\n\n"
            "少し待ってから下のボタンを押すか、後日同じリンクから再開してください。"
        )
        if st.button("最新状態を確認する", type="primary"):
            st.rerun()
        return

    if exp["status"] == "completed":
        st.success("全5組の選句が完了しました。ご協力ありがとうございました。")
        return

    if exp["status"] == "error":
        st.warning("ただいま準備処理の確認中です。恐れ入りますが研究担当者からのご連絡をお待ちください。")
        return

    # 3. 現在の選句組を取得
    ss = (
        sb.table("selection_sets")
        .select("*")
        .eq("experiment_id", exp["id"])
        .eq("round_no", exp["current_round"])
        .single()
        .execute()
        .data
    )
    order_ids: list[str] = ss["display_order"]
    cand_res = sb.table("candidates").select("id, haiku_text").in_("id", order_ids).execute()
    cand_map = {c["id"]: c["haiku_text"] for c in cand_res.data}

    vote_res = sb.table("votes").select("*").eq("selection_set_id", ss["id"]).execute()
    draft = vote_res.data[0] if vote_res.data else None

    if st.session_state.get("loaded_set_id") != ss["id"]:
        st.session_state.loaded_set_id = ss["id"]
        st.session_state.tokusen_id = draft["tokusen_candidate_id"] if draft else None
        st.session_state.namisen_ids = list(draft["namisen_candidate_ids"]) if draft else []
        st.session_state.confirm_mode = False

    round_label = (
        f"見直し第{ss['round_no']}回（全{len(exp['review_kigo'])}回）"
        if ss["purpose"] == "review"
        else f"最終評価（組{ss['round_no'] - len(exp['review_kigo'])}／全2組）"
    )
    st.subheader(f"{round_label} ｜ 兼題「{ss['kigo']}」")

    # 4. 提出確認画面
    if st.session_state.get("confirm_mode"):
        st.markdown("### 提出内容の確認")
        st.caption("以下の内容で確定します。確定後はこの回の選句内容を変更できません。")
        t_idx = order_ids.index(st.session_state.tokusen_id) + 1
        st.error(f"**【特選】 {t_idx:02d}**　{cand_map[st.session_state.tokusen_id]}")
        for nid in st.session_state.namisen_ids:
            n_idx = order_ids.index(nid) + 1
            st.info(f"**【並選】 {n_idx:02d}**　{cand_map[nid]}")

        col_back, col_submit = st.columns(2)
        with col_back:
            if st.button("選句画面に戻る"):
                st.session_state.confirm_mode = False
                st.rerun()
        with col_submit:
            if st.button("この内容で確定する", type="primary"):
                # サーバー側検証（件数・重複・所属・二重確定防止）
                chosen = {st.session_state.tokusen_id, *st.session_state.namisen_ids}
                if len(chosen) != 5 or not chosen.issubset(set(order_ids)):
                    st.error("選択内容の検証に失敗しました。")
                    return
                already = (
                    sb.table("votes")
                    .select("status")
                    .eq("selection_set_id", ss["id"])
                    .execute()
                    .data
                )
                if already and already[0]["status"] == "finalized":
                    st.rerun()
                    return

                sb.table("votes").upsert(
                    {
                        "selection_set_id": ss["id"],
                        "experiment_id": exp["id"],
                        "anon_participant_id": exp["anon_participant_id"],
                        "status": "finalized",
                        "tokusen_candidate_id": st.session_state.tokusen_id,
                        "namisen_candidate_ids": st.session_state.namisen_ids,
                        "finalized_at": now_iso(),
                    },
                    on_conflict="selection_set_id",
                ).execute()

                if ss["purpose"] == "review":
                    sb.table("experiments").update({"status": "updating", "updated_at": now_iso()}).eq(
                        "id", exp["id"]
                    ).execute()
                    trigger_github_worker(exp["id"], "update_and_next")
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

                st.session_state.confirm_mode = False
                st.rerun()
        return

    # 5. 選句画面（40句）
    st.caption("40句から「特選」1句・「並選」4句をお選びください。提出前なら下書き保存・変更が可能です。")
    show_selected_only = st.toggle("選択中の句だけを表示", value=False)

    for idx, cid in enumerate(order_ids, start=1):
        is_tokusen = st.session_state.tokusen_id == cid
        is_namisen = cid in st.session_state.namisen_ids
        if show_selected_only and not (is_tokusen or is_namisen):
            continue

        badge = "**【特選】**" if is_tokusen else ("**【並選】**" if is_namisen else "")
        col1, col2, col3 = st.columns([6, 1.6, 1.6])
        with col1:
            st.markdown(f"`{idx:02d}` {badge}　{cand_map.get(cid, '')}")
        with col2:
            if st.button("特選解除" if is_tokusen else "特選", key=f"t_{cid}"):
                if is_tokusen:
                    st.session_state.tokusen_id = None
                else:
                    st.session_state.tokusen_id = cid
                    if cid in st.session_state.namisen_ids:
                        st.session_state.namisen_ids.remove(cid)
                st.rerun()
        with col3:
            if st.button("並選解除" if is_namisen else "並選", key=f"n_{cid}"):
                if is_namisen:
                    st.session_state.namisen_ids.remove(cid)
                elif len(st.session_state.namisen_ids) < 4:
                    if st.session_state.tokusen_id == cid:
                        st.session_state.tokusen_id = None
                    st.session_state.namisen_ids.append(cid)
                else:
                    st.toast("並選は4句までです。")
                st.rerun()

    t_count = 1 if st.session_state.tokusen_id else 0
    n_count = len(st.session_state.namisen_ids)
    st.markdown(f"**現在の選択状況**: 特選 `{t_count}/1` ・ 並選 `{n_count}/4`")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("下書きを保存"):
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
            st.success("下書きを保存しました（同じリンクから再開できます）。")
    with c2:
        if st.button("提出確認へ進む", type="primary", disabled=not (t_count == 1 and n_count == 4)):
            st.session_state.confirm_mode = True
            st.rerun()


def render_admin() -> None:
    st.title("研究者向け 実験管理画面")
    if not st.session_state.get("admin_ok"):
        pwd = st.text_input("管理者パスワード", type="password")
        if st.button("ログイン", type="primary"):
            if pwd == st.secrets["ADMIN_PASSWORD"]:
                st.session_state.admin_ok = True
                st.rerun()
            else:
                st.error("パスワードが違います。")
        return

    sb = get_sb()
    tab1, tab2 = st.tabs(["進行確認・リンク・結果", "新規実験の作成"])

    with tab1:
        if st.button("一覧を更新"):
            st.rerun()
        exps = sb.table("experiments").select("*").order("created_at", desc=True).execute().data
        if not exps:
            st.info("まだ実験がありません。「新規実験の作成」から作成してください。")
        for e in exps:
            mode_tag = " [模擬テスト]" if e.get("dry_run") else ""
            with st.expander(f"{e['anon_participant_id']}{mode_tag} ｜ 状態: {e['status']} ｜ Round {e['current_round']}"):
                st.markdown("**参加者用リンクパラメータ**（アプリURLの末尾に付けて案内）")
                st.code(f"?token={e['participant_token']}")

                b1, b2 = st.columns(2)
                with b1:
                    next_active = not e["token_active"]
                    if st.button("リンクを失効" if e["token_active"] else "リンクを再有効化", key=f"act_{e['id']}"):
                        sb.table("experiments").update({"token_active": next_active}).eq("id", e["id"]).execute()
                        st.rerun()
                with b2:
                    if e["status"] == "error":
                        if st.button("エラーから非同期再実行", key=f"retry_{e['id']}"):
                            job = "generate_initial" if e["current_round"] == 1 else "update_and_next"
                            trigger_github_worker(e["id"], job)
                            st.success("再実行をリクエストしました。")

                # 直近の実行ログ
                logs = (
                    sb.table("execution_logs")
                    .select("job_type, status, input_tokens, output_tokens, duration_ms, error_message, created_at")
                    .eq("experiment_id", e["id"])
                    .order("created_at", desc=True)
                    .limit(5)
                    .execute()
                    .data
                )
                if logs:
                    st.caption("直近の非同期実行ログ")
                    st.dataframe(logs, use_container_width=True)

                # 最終評価の集計と書き出し
                rows, diff_pt = compute_final_summary(sb, e)
                if rows:
                    st.markdown("**最終評価 集計（B固定 vs D毎回見直し）**")
                    st.dataframe(rows, use_container_width=True)
                    if diff_pt is not None:
                        st.metric("採用率差（D − B）", f"{diff_pt:+.1f} pt")

                d1, d2, d3 = st.columns(3)
                with d1:
                    st.download_button(
                        "manifest.json",
                        data=json.dumps(e, ensure_ascii=False, indent=2),
                        file_name=f"manifest_{e['anon_participant_id']}.json",
                        mime="application/json",
                        key=f"dl_m_{e['id']}",
                    )
                with d2:
                    st.download_button(
                        "summary.csv",
                        data=build_summary_csv(e, rows),
                        file_name=f"summary_{e['anon_participant_id']}.csv",
                        mime="text/csv",
                        key=f"dl_s_{e['id']}",
                        disabled=not bool(rows),
                    )
                with d3:
                    trial_payload = {
                        "experiment": e,
                        "policies": sb.table("policy_versions").select("*").eq("experiment_id", e["id"]).execute().data,
                        "selection_sets": sb.table("selection_sets").select("*").eq("experiment_id", e["id"]).execute().data,
                        "votes": sb.table("votes").select("*").eq("experiment_id", e["id"]).execute().data,
                    }
                    st.download_button(
                        f"trial_{e['anon_participant_id']}.json",
                        data=json.dumps(trial_payload, ensure_ascii=False, indent=2),
                        file_name=f"trial_{e['anon_participant_id']}.json",
                        mime="application/json",
                        key=f"dl_t_{e['id']}",
                    )

    with tab2:
        provider = st.selectbox("LLMプロバイダー", list(MODEL_CHOICES.keys()))
        with st.form("new_exp"):
            anon_id = st.text_input("協力者の匿名ID", value="P-01")
            model_id = st.selectbox("モデルID", MODEL_CHOICES[provider])
            review_kigo = st.text_input("見直し用の兼題（カンマ区切り3題）", value="初霜,冬夕焼,寒椿")
            final_kigo = st.text_input("最終評価の兼題（未使用の1題）", value="雪催")
            seed = st.number_input("乱数シード", value=42, step=1)
            dry_run = st.checkbox("模擬データモード（API課金なしで全工程テスト）", value=True)
            submitted = st.form_submit_button("実験を確定して初回40句を非同期生成", type="primary")
            if submitted:
                kigo_list = [s.strip() for s in review_kigo.split(",") if s.strip()]
                if len(kigo_list) < 1 or not final_kigo.strip():
                    st.error("兼題を入力してください。")
                else:
                    token = secrets.token_urlsafe(16)
                    created = (
                        sb.table("experiments")
                        .insert(
                            {
                                "anon_participant_id": anon_id.strip(),
                                "participant_token": token,
                                "provider": provider,
                                "model_id": model_id,
                                "dry_run": dry_run,
                                "review_kigo": kigo_list,
                                "final_kigo": final_kigo.strip(),
                                "random_seed": int(seed),
                                "status": "generating",
                            }
                        )
                        .execute()
                        .data[0]
                    )
                    trigger_github_worker(created["id"], "generate_initial")
                    st.success(f"実験を作成し、非同期生成を開始しました。参加トークン: `?token={token}`")


params = st.query_params
if "token" in params:
    render_participant(params["token"])
elif params.get("admin") == "1":
    render_admin()
else:
    st.info("研究担当者から案内された専用リンク（`?token=...`）からアクセスしてください。")
