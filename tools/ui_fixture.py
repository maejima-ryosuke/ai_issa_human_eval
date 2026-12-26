"""Local screenshot fixture. No credentials, participant links or writes."""
from pathlib import Path
import runpy
from unittest.mock import MagicMock
import streamlit as st

root = Path(__file__).resolve().parents[1]
app = runpy.run_path(str(root / 'app.py'))
api = app['render_admin'].__globals__
api['get_sb'] = MagicMock()
api['trigger_github_worker'] = MagicMock()
app['inject_css']()
page = st.query_params.get('view', 'vote')
if page == 'admin':
    st.session_state.admin_ok = True
    api['fetch_admin_experiments'] = lambda: [
        dict(id=str(i), anon_participant_id=f'研究用サンプル-{i:02}', status=status,
             participant_token='offline-only', current_round=3, dry_run=True)
        for i, status in enumerate(['waiting_vote','completed','generating','completed'])
    ]
    api['fetch_admin_experiment_details'] = lambda _: dict(
        selection_sets=[], votes=[], logs=[{'処理':'サンプル','状態':'完了'}],
        candidates=[], policies=[])
    app['render_admin']()
elif page == 'intro':
    db = api['get_sb']()
    db.table().select().eq().execute.return_value.data = [
        dict(id='demo',token_active=True,review_kigo=list(range(8)),anon_participant_id='体験用')]
    app['render_participant']('offline-only')
else:
    ids = [str(i) for i in range(40)]
    verses = ['夏の空封を切らずに持ち帰る', '白球の見えなくなりし夏の空',
              '夏空や橋の真ん中で立ち止まり遠くの山の名をひとつずつ思い出す',
              '青空へ水鉄砲のひとしづく', '夏の空洗ひたてなる白い靴']
    app['render_participant_header']('見直し第4回（全8回）', 3, 10)
    app['render_voting_fragment'](
        dict(id='test', anon_participant_id='demo'),dict(id='set', kigo='夏の空'),
        ids, {cid: verses[i % len(verses)] for i,cid in enumerate(ids)})
