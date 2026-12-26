"""Run from project root. Save deterministic local-only visual evidence."""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from PIL import Image, ImageOps
from playwright.sync_api import sync_playwright, Error

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '.ui-review'
OUT.mkdir(exist_ok=True)
T = json.loads((ROOT/'tokens.json').read_text(encoding='utf8'))
C = T['css']
SIZES = [(1440,900), (820,1180), (390,844)]
FIXES = {
    'review-gap': '.st-key-review .pick-section:has(.badge-namisen) {margin-bottom:var(--s16)}',
    'card-gap': '.block-container:not(:has(.st-key-feed)) .haiku-card {margin-bottom:var(--s16)}',
    'overflow': '.block-container :is(.haiku-body,.picked,.issa-mini-val,.issa-title){min-width:0;overflow-wrap:anywhere}',
    'target': '.block-container .stButton button, #issa-sound {min-height:var(--target)!important}',
    'gap': '.issa-header {margin-bottom:var(--s16)!important}',
    'overlap': '.block-container:has(.st-key-review){padding-bottom:calc(var(--bar-space) + env(safe-area-inset-bottom))!important}',
}
CHECK = """({wide,target,gap}) => {
 const q=s=>document.querySelector(s), all=s=>Array.from(document.querySelectorAll(s));
 const rect=e=>e.getBoundingClientRect(), issues=[];
 const main=q('[data-testid="stMain"]');
 if(main.scrollWidth>main.clientWidth+1 || all('.haiku-body,.picked,.issa-mini-val,.issa-title,.admin-kpi,.issa-card,.st-key-feed .stButton button').some(e=>e.scrollWidth>e.clientWidth+1 || rect(e).right>innerWidth+1 || rect(e).left<0)) issues.push('overflow');
 if(all('.stButton button,#issa-sound').some(e=>rect(e).width && rect(e).height<target-1)) issues.push('target');
 const header=q('.issa-header'), banner=q('.issa-kigo-banner');
 if(header && banner && rect(banner).top-rect(header).bottom<gap-1) issues.push('gap');
 if(header && parseFloat(getComputedStyle(q('.issa-title')).fontSize)<=parseFloat(getComputedStyle(q('.issa-subtitle')).fontSize)) issues.push('hierarchy');
 const cards=all('.haiku-card');
 if(!banner && cards.length>1 && rect(cards[1]).top-rect(cards[0]).bottom<gap-1) issues.push('card-gap');
 if(banner){
   const last=q('.st-key-review .pick-section:has(.badge-namisen)'), save=q('.st-key-review .stButton button');
   if(last && save && rect(save).top-rect(last).bottom<gap-1) issues.push('review-gap');
   const feed=rect(q('.st-key-feed')), review=rect(q('.st-key-review'));
   if(innerWidth>=wide ? review.left<feed.right-1 : review.top<feed.bottom-1) issues.push('panes');
   const pair=all('.st-key-feed .stButton button').slice(0,2).map(rect);
   if(Math.abs(pair[0].top-pair[1].top)>1 || Math.abs(pair[0].width-pair[1].width)>2) issues.push('alignment');
 }
 return issues;
}"""


def inspect(browser, url, folder):
    folder.mkdir(exist_ok=True)
    results = {}
    for width,height in SIZES:
        page = browser.new_page(viewport=dict(width=width,height=height),locale='ja-JP',reduced_motion='reduce')
        page.set_default_timeout(35000)
        def shot(name):
            page.locator('.issa-title').wait_for()
            page.locator('[data-testid=stStatusWidget] button').first.wait_for(state='hidden')
            page.evaluate("document.fonts.ready")
            assert not page.locator('[data-testid=stException]').count()
            key = f'{name}-{width}'
            results[key] = page.evaluate(CHECK,dict(wide=T['breakpoints']['wide'],target=int(C['target'][:-2]),gap=int(C['s16'][:-2])))
            page.screenshot(path=folder/f'{key}.png',animations='disabled')
            return results[key]
        page.goto(url)
        page.locator('.st-key-review').wait_for()
        page.locator('#issa-sound').wait_for()
        page.locator('.st-key-poem-40 .stButton button').last.wait_for()
        assert page.locator('.st-key-feed .stButton button').count()==80
        shot('vote')
        assert page.locator('.haiku-body').first.inner_text().startswith('夏の空')
        assert not page.get_by_role('button',name='提出確認へ進む').is_enabled()
        for i in range(5):
            card=page.locator(f'.st-key-poem-{i+1}')
            kind='特選' if i==0 else '並選'
            card.get_by_text(kind+'にする',exact=True).click()
            page.get_by_text(f'選んだ句 {i+1} / 5',exact=True).wait_for()
        page.get_by_text('5句そろいました。提出前に確認できます。',exact=True).wait_for()
        issues=shot('selected')
        submit=page.get_by_role('button',name='提出確認へ進む')
        submit.scroll_into_view_if_needed()
        page.locator('.st-key-review').evaluate('e=>e.parentElement.scrollTop=e.parentElement.scrollHeight')
        if width<T['breakpoints']['wide']:
            page.locator('[data-testid=stMain]').evaluate('e=>e.scrollTop=e.scrollHeight')
            if submit.bounding_box()['y']+submit.bounding_box()['height']>page.locator('.issa-sticky-bar').bounding_box()['y']+1:
                issues.append('overlap')
        results[f'end-{width}']=page.evaluate(CHECK,dict(wide=T['breakpoints']['wide'],target=int(C['target'][:-2]),gap=int(C['s16'][:-2])))
        page.screenshot(path=folder/f'end-{width}.png')
        submit.click()
        page.get_by_text('この内容で確定する',exact=True).wait_for()
        page.locator('[data-testid=stMain]').evaluate('e=>e.scrollTop=0')
        shot('confirm')
        page.locator('.stButton button').first.click()
        page.locator('.st-key-review').wait_for()
        page.get_by_text('5句そろいました。提出前に確認できます。',exact=True).wait_for()
        for view,selector in [('intro','.issa-note-box'),('admin','[data-testid=stDownloadButton]')]:
            page.goto(url+'?view='+view)
            page.locator(selector).first.wait_for()
            shot(view)
        page.close()
    return results


def sheet():
    files = ['vote','selected','end','confirm','intro','admin']
    board=Image.new('RGB',(1080,300*len(files)),'#ddd')
    for j,name in enumerate(files):
        for i,(width,_) in enumerate(SIZES):
            with Image.open(OUT/f'{name}-{width}.png') as im:
                thumb=ImageOps.contain(im,(356,296))
                board.paste(thumb,(360*i,300*j))
    board.save(OUT/'review.png')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--fix',action='store_true')
    fix=parser.parse_args().fix
    config=ROOT/'.streamlit/config.toml'
    theme={'primaryColor':'accent','backgroundColor':'paper','secondaryBackgroundColor':'header','textColor':'ink'}
    import tomllib,re
    text=config.read_text(encoding='utf8')
    for key,token in theme.items():
        if tomllib.loads(text)['theme'][key]!=C[token]:
            if not fix: raise ValueError('Theme drift: '+key)
            text=re.sub(rf'(?m)^{key} *=.*$',f'{key} = "{C[token]}"',text)
            config.write_text(text,encoding='utf8')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}/'
    server=subprocess.Popen([sys.executable,'-m','streamlit','run','tools/ui_fixture.py',
        '--server.address=127.0.0.1',f'--server.port={port}','--server.headless=true',
        '--server.fileWatcherType=none','--browser.gatherUsageStats=false'],cwd=ROOT,
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(120):
            try:
                with urlopen(url+'_stcore/health',timeout=1): break
            except OSError: time.sleep(.25)
        else: raise RuntimeError('fixture did not start')
        with sync_playwright() as pw:
            try: browser=pw.chromium.launch(channel='chrome')
            except Error: browser=pw.chromium.launch()
            for attempt in range(2):
                try: report=inspect(browser,url,OUT)
                except Exception:
                    browser.contexts[-1].pages[-1].screenshot(path=OUT/'failure.png')
                    raise
                (OUT/'report.json').write_text(json.dumps(report,indent=2),encoding='utf8')
                sheet()
                issues={item for errors in report.values() for item in errors}
                print(report,flush=True)
                if not issues: return
                if attempt or not fix: break
                css=ROOT/'layout.css'
                source=css.read_text(encoding='utf8')
                rules=[FIXES[k] for k in sorted(issues & FIXES.keys()) if FIXES[k] not in source]
                if not rules: break
                import shutil
                before=OUT/'before'
                before.mkdir(exist_ok=True)
                for file in [*OUT.glob('*.png'),OUT/'report.json']: shutil.copy2(file,before/file.name)
                css.write_text(source+'\n'+'\n'.join(rules)+'\n',encoding='utf8')
            raise SystemExit('Manual correction needed: '+str(issues))
    finally:
        server.terminate()
        server.wait(timeout=15)


if __name__=='__main__':
    main()
