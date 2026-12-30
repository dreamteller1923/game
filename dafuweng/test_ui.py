"""进程内端到端测试（不开端口）：socketpair 驱动真实 Handler，浏览器请求由 route 转交。"""
import json, os, queue, socket, sys, tempfile, threading, time
D = tempfile.mkdtemp(); os.environ['DATA_DIR'] = D
import server
from playwright.sync_api import sync_playwright
OUT = sys.argv[1]; U = 'https://game.test/'; errs = []; streams = []

def http(method, path, body=b'', keep=False):
    a, b = socket.socketpair()
    def run():
        try: server.H(b, ('10.0.0.1', 1), None)
        finally: b.close()
    threading.Thread(target=run, daemon=True).start()
    a.sendall(f'{method} {path} HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n'.encode() + body)
    f = a.makefile('rb'); st = int(f.readline().split()[1]); h = {}
    while (l := f.readline().strip()): k, v = l.decode().split(': ', 1); h[k] = v
    return (st, h, f, a) if keep else (st, h, f.read())
def raw(p, b): r = http('POST', p, json.dumps(b).encode()); return r[0], r[2].decode()[:90]

class Page:
    def __init__(s, br, name, **kw):
        s.n = name; s.p = br.new_context(**kw).new_page(); s.q = queue.Queue(); s.gen = 0; s.sock = None
        s.p.on('pageerror', lambda e: errs.append(name + ' ' + str(e)))
        s.p.on('console', lambda m: m.type == 'error' and errs.append(name + ' ' + m.text))
        s.p.on('dialog', lambda d: d.accept()); s.p.route('**/*', s.route)
        s.p.add_init_script("window.EventSource=class{constructor(u){this.readyState=0;window.__es=this;fetch('/__sub',{method:'POST',body:u})}close(){this.readyState=2}}")
    def route(s, r):
        q = r.request; path = q.url[len(U)-1:].split('#')[0]
        if path == '/__sub':
            s.gen += 1; g = s.gen; st, h, f, a = http('GET', q.post_data, keep=True); s.sock = a
            def rd():
                try:
                    for l in f:
                        if l.startswith(b'data: ') and g == s.gen: s.q.put((g, l[6:].decode()))
                except Exception: pass
            threading.Thread(target=rd, daemon=True).start(); return r.fulfill(status=200, body='')
        st, h, b = http(q.method, path, (q.post_data or '').encode()); r.fulfill(status=st, headers=h, body=b)
    def pump(s):
        while not s.q.empty():
            g, d = s.q.get()
            if g == s.gen: s.p.evaluate("d=>window.__es&&window.__es.onmessage&&window.__es.onmessage({data:d})", d)
def spin(sec, cond=None):
    t = time.time()
    while time.time() - t < sec:
        for x in (A, B): x.pump(); x.p.wait_for_timeout(25)
        if cond and cond(): return True
    return not cond
shot = lambda x, n, **k: x.p.screenshot(path=f'{OUT}/{n}.png', **k)

threading.Thread(target=server.loop, daemon=True).start()
with sync_playwright() as pw:
    br = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'))
    A = Page(br, 'A', viewport=dict(width=390, height=844), is_mobile=True, has_touch=True, device_scale_factor=2); B = Page(br, 'B', viewport=dict(width=1280, height=800))
    a, b = A.p, B.p
    a.goto(U); shot(A, 1); a.fill('#nm', '小明<b>'); a.click('#mk'); assert spin(5, lambda: a.is_visible('#lobby'))
    code = a.inner_text('#lc'); b.goto(U + '#' + code); b.fill('#nm', '小红'); b.click('#jn'); assert spin(5, lambda: b.is_visible('#lobby'))
    [(a.click('#ab'), spin(.3)) for _ in range(4)]; spin(.3); shot(A, 2, full_page=True); a.click('#go'); assert spin(5, lambda: a.is_visible('#game')); spin(1)
    shot(A, 3, full_page=True); shot(B, 4); acts = {}; t0 = time.time()
    while time.time() - t0 < 45:
        spin(.1)
        for x in (a, b):
            for k in ('buy', 'roll', 'reject', 'end', 'pass'):
                e = x.query_selector(f'#act [data-a={k}]:not([disabled])')
                if e:
                    try: e.click(timeout=500); acts[k] = acts.get(k, 0) + 1
                    except Exception: pass
                    break
    R = server.ROOMS[code]; print('acts', acts, 'round', R.game.s['round'], 'log', R.game.s['log'][-3:])
    shot(A, 5); shot(B, 6); a.fill('#ci', '<img src=x onerror=alert(1)>'); a.click('#cf button'); spin(.6); assert not a.query_selector('#log img')
    a.evaluate('trade()'); shot(A, 7); a.evaluate('close_()'); a.evaluate('tile(39)'); shot(A, 8); a.evaluate('close_()'); b.evaluate('person(0)'); shot(B, 9); b.evaluate('close_()')
    a.reload(); assert spin(5, lambda: a.is_visible('#game')); print('重连 OK')
    R.save(); q = server.Room.load(json.loads((server.DATA / f'{code}.json').read_text())); assert q.game.s['pr'] == R.game.s['pr']; print('存档恢复 OK')
    print(raw('/act', dict(room=code, key='é')), raw('/join', dict(room=code)), raw('/act', dict(room=[], key=1)), raw('/x', []), http('GET', '/../engine.py')[0], http('GET', '/events?room=x')[0])
    with R.lock:
        n = 0
        while R.game.s['phase'] != 'over':       # 快进到终局
            i = server.bot.actor(R.game); s = R.game.s; n += 1
            if i is None: i = next(j for j in R.game.alive() if j not in s['auc']['passed'] and j != s['auc']['lead'])
            if n > 300: s['end_at'] = 1
            server.bot.step(R.game, i, time.time())
        R.push()
    assert spin(20, lambda: b.query_selector('#vf')); b.evaluate("document.querySelector('#dlg details').open=true"); b.click('#vf'); spin(1); print(b.inner_text('#vr')); shot(B, 10)
    spin(20, lambda: a.query_selector('#vf')); a.evaluate('close_()'); a.click('#act [data-a=again]'); assert spin(5, lambda: a.is_visible('#lobby') and b.is_visible('#lobby')); print('再来一局 OK')
print('页面错误', errs)
