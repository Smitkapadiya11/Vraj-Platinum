"""Click every button on the Vraj Platinum site (desktop + phone) and report errors, dead buttons and stuck states.
    python3 scripts/qa-buttons.py <url> <outdir>"""
import sys, os, time, json
from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else 'http://localhost:4173/'
OUT = sys.argv[2] if len(sys.argv) > 2 else '/tmp/qa'
os.makedirs(OUT, exist_ok=True)
ARGS = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist']
report = []


def log(*a):
    s = ' '.join(str(x) for x in a); print(s, flush=True); report.append(s)


def visible_buttons(pg, scope):
    return pg.evaluate("""(scope) => [...document.querySelectorAll(scope + ' button, ' + scope + ' [role=button]')]
        .filter(b => { const r = b.getBoundingClientRect(); const cs = getComputedStyle(b);
                       return r.width > 4 && r.height > 4 && cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity > 0.05; })
        .map(b => (b.id ? '#' + b.id : '') + '|' + (b.innerText || b.getAttribute('aria-label') || '').trim().slice(0, 30))""", scope)


def click_text(pg, sel):
    """hit-test the button centre (is something covering it?) then fire a real click on it"""
    r = pg.evaluate("""(sel) => { const el = document.querySelector(sel); if (!el) return 'MISSING';
        const r = el.getBoundingClientRect(); if (r.width < 2 || r.height < 2) return 'HIDDEN';
        const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
        const top = document.elementFromPoint(cx, cy);
        const cov = top && top !== el && !el.contains(top) ? (top.id ? '#' + top.id : top.className || top.tagName) : '';
        el.click(); return cov ? 'COVERED by ' + String(cov).slice(0, 60) : 'ok'; }""", sel)
    if r != 'ok':
        log('   click', sel, '->', r)
    return r != 'MISSING'


def run(dev):
    name = dev['name']
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch(args=ARGS)
        ctx = b.new_context(viewport=dev['vp'], is_mobile=dev.get('mobile', False), has_touch=dev.get('mobile', False),
                            device_scale_factor=1, user_agent=dev.get('ua'))
        pg = ctx.new_page()
        ctx.on('page', lambda np: (log(f'   popup -> {np.url[:80]}'), np.close()))
        ctx.route('**/wa.me/**', lambda r: r.abort()); ctx.route('**/api.whatsapp.com/**', lambda r: r.abort())
        pg.on('pageerror', lambda e: errs.append('pageerror: ' + str(e)[:200]))
        pg.on('console', lambda m: m.type == 'error' and errs.append('console: ' + m.text[:200]))
        pg.goto(URL, wait_until='load', timeout=120000)
        pg.wait_for_selector('#enterBtn.on', timeout=180000)
        pg.evaluate("document.querySelector('#enterBtn').click()"); time.sleep(5)
        pg.screenshot(path=f'{OUT}/{name}_0_campus.png')
        log(f'[{name}] campus buttons:', visible_buttons(pg, 'body'))
        tabs = pg.evaluate("[...document.querySelectorAll('#tabs button')].map(b => b.dataset.k)")
        for k in tabs:
            if k == 'balcony':
                continue
            t0 = time.time()
            click_text(pg, f'#tabs button[data-k="{k}"]'); time.sleep(2.5)
            pg.screenshot(path=f'{OUT}/{name}_tab_{k}.png')
            on = pg.evaluate("document.querySelector('#tabs button.on')?.dataset.k")
            log(f'[{name}] tab {k}: active={on} modal={pg.evaluate("document.querySelector(\'#modal\').classList.contains(\'on\')")} {time.time()-t0:.1f}s')
            if k == 'more':
                items = pg.evaluate("[...document.querySelectorAll('#sheet [data-i]')].map(b => b.dataset.i + ':' + b.innerText.trim().slice(0, 28))")
                log(f'[{name}]   more items:', items)
                for it in items:
                    i = it.split(':')[0]
                    if not pg.evaluate("document.querySelector('#modal').classList.contains('on')"):
                        click_text(pg, '#tabs button[data-k="more"]'); time.sleep(1.5)
                    click_text(pg, f'#sheet [data-i="{i}"]')
                    time.sleep(2)
                    pg.screenshot(path=f'{OUT}/{name}_more_{i}.png')
                    st = pg.evaluate("({modal: document.querySelector('#modal').classList.contains('on'), walking: document.body.classList.contains('walking'), hash: location.hash})")
                    log(f'[{name}]   more[{it}] -> {st}')
                    if st['walking']:
                        click_text(pg, '.w-x'); time.sleep(2)
                    if st['modal']:
                        click_text(pg, '#mX'); time.sleep(1)
            if k == 'drone':
                click_text(pg, '#tourSkip'); time.sleep(1)
            if pg.evaluate("document.querySelector('#modal').classList.contains('on')"):
                click_text(pg, '#mX'); time.sleep(1)
        # walkthrough
        t0 = time.time()
        click_text(pg, '#tabs button[data-k="balcony"]')
        try:
            pg.wait_for_function("!document.querySelector('.w-load') || getComputedStyle(document.querySelector('.w-load')).display === 'none' || document.querySelector('.w-load').classList.contains('hide')", timeout=240000)
        except Exception:
            log(f'[{name}] walk loader did not finish')
        time.sleep(3)
        log(f'[{name}] walk open in {time.time()-t0:.1f}s, buttons:', visible_buttons(pg, '.walk-ui'))
        pg.screenshot(path=f'{OUT}/{name}_walk_0.png')
        for sel, label in (('.w-btn[data-a="rooms"], #wRooms', 'rooms'),):
            pass
        btns = pg.evaluate("[...document.querySelectorAll('.walk-ui button')].map(b => b.id || b.className)")
        log(f'[{name}] walk button ids:', btns)
        if pg.locator('#wRooms').count():
            click_text(pg, '#wRooms'); time.sleep(1)
            rooms = pg.evaluate("[...document.querySelectorAll('.w-list button')].map(b => b.innerText.trim())")
            log(f'[{name}] room list:', rooms)
            for idx, r in enumerate(rooms):
                if not pg.evaluate("!!document.querySelector('.w-list button') && document.querySelector('.w-list button').getBoundingClientRect().width > 0"):
                    click_text(pg, '#wRooms'); time.sleep(0.8)
                click_text(pg, f'.w-list button:nth-of-type({idx + 1})')
                before = pg.evaluate("document.querySelector('.w-room')?.innerText")
                for _ in range(30):
                    time.sleep(1.5)
                    if pg.evaluate("document.querySelector('.w-room')?.innerText") != before:
                        break
                time.sleep(2)
                room = pg.evaluate("document.querySelector('.w-room')?.innerText.replace(/\\n/g, ' / ')")
                pg.screenshot(path=f'{OUT}/{name}_walk_{idx}.png')
                log(f'[{name}]   go {r!r} -> now in {room!r}')
        if pg.locator('#wBal').count():
            click_text(pg, '#wBal'); time.sleep(9)
            log(f'[{name}]   balcony -> {pg.evaluate("document.querySelector(\'.w-room\')?.innerText.replace(/\\n/g, \' / \')")!r}')
            pg.screenshot(path=f'{OUT}/{name}_walk_balcony_btn.png')
        enq = pg.evaluate("document.querySelector('#wEnq')?.getAttribute('href') || document.querySelector('#wEnq')?.dataset.href")
        log(f'[{name}]   enquire href: {str(enq)[:80]}')
        click_text(pg, '#wX'); time.sleep(3)
        st = pg.evaluate("({walking: document.body.classList.contains('walking'), hash: location.hash, w: innerWidth, h: innerHeight, tab: document.querySelector('#tabs button.on')?.dataset.k})")
        log(f'[{name}] after close: {st}')
        pg.screenshot(path=f'{OUT}/{name}_after_close.png')
        log(f'[{name}] errors ({len(errs)}):'); [log('   ', e) for e in errs[:30]]
        b.close()


DEVICES = [
    dict(name='desktop', vp={'width': 1440, 'height': 900}),
    dict(name='phone', vp={'width': 390, 'height': 844}, mobile=True,
         ua='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1'),
]
only = os.environ.get('DEV')
for d in DEVICES:
    if only and d['name'] != only:
        continue
    try:
        run(d)
    except Exception as e:
        log(f'[{d["name"]}] FATAL', str(e)[:300])
json.dump(report, open(f'{OUT}/report.json', 'w'), indent=1)
