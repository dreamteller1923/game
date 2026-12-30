"""大富翁联机服务：仅用 Python 标准库。HTTP POST 操作 + SSE 推送。

局域网：python3 server.py            云端：python3 server.py --mode cloud（设置了 TRUST_PROXY 或在 Render 上会自动识别）
环境变量：MODE、HOST、PORT、DATA_DIR、TRUST_PROXY、MAX_ROOMS。
"""
import argparse, base64, gzip, hashlib, ipaddress, json, os, queue, random, re, secrets, signal, socket, sys, threading, time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import bot
from engine import CHANCE, CHEST, MAPS, RAIL, Game, GameError, need

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get('DATA_DIR', HERE / 'data')); DATA.mkdir(parents=True, exist_ok=True)
def page():
    """把 static/ 下的页面、样式、插画、脚本拼成一个自包含网页，断网的局域网也能用。"""
    rd = lambda n: (HERE / 'static' / n).read_text(encoding='utf-8')
    maps = {k: {x: m[x] for x in ('n', 'go', 'util', 'board')} for k, m in MAPS.items()}
    return (rd('index.html').replace('/*CSS*/', rd('style.css')).replace('/*ART*/', rd('art.js')).replace('/*APP*/', rd('app.js'))
            .replace('/*CARDS*/{}', json.dumps(dict(chance=CHANCE, chest=CHEST), ensure_ascii=False)).replace('/*RAIL*/0', str(RAIL)).replace('/*MAPS*/{}', json.dumps(maps, ensure_ascii=False))).encode()
PAGE = page(); PAGE_GZ = gzip.compress(PAGE)
BIND = []     # 实际监听的 [地址, 端口]，启动后填入
MODE = 'lan'
VERSION = 'v0.013.02'     # v主版本.功能.修复；测试版主版本为 0
MAX_ROOMS = int(os.environ.get('MAX_ROOMS', 60)); MAX_STREAMS, IDLE = MAX_ROOMS * 8, 2 * 3600
ALPHA = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789'
FACES = ['🐼', '🦊', '🐯', '🐸', '🐧', '🦄', '🐙', '🐲', '🐱', '🐶', '🐰', '🐷']
EMOTES = ['😂', '😭', '😡', '👍', '🙏', '🎉', '🤡', '💰']
BOTS = ['阿尔法', '小算盘', '钱多多', '包租婆', '铁公鸡', '赌圣']
ROOMS, RL = {}, threading.Lock()
streams = threading.BoundedSemaphore(MAX_STREAMS)

def clean(x, n): return re.sub(r'[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]', '', str(x or '')).strip()[:n]

FORCE = 60      # 玩家掉线超过这么多秒，房主可以强制让电脑托管；在线的人不计时
HOST_GONE = 180 # 房主掉线超过这么多秒，自动由电脑托管
STALE = 75      # 网页每 20 秒报一次心跳（后台标签页会被浏览器放慢到每分钟一次），超过这么久没有就算离线
AV_SIZE, AV_MAX = 128, 40_000      # 自定义头像：浏览器端已裁成 128×128 的 JPEG

def jpeg_size(b):
    """读取 JPEG 的宽高；不是合法 JPEG 时返回 None。只看文件头，不解码。"""
    if b[:2] != b'\xff\xd8' or b[-2:] != b'\xff\xd9': return None
    i = 2
    while i + 9 <= len(b) and b[i] == 0xff:
        n = int.from_bytes(b[i+2:i+4], 'big')
        if b[i+1] in (0xc0, 0xc1, 0xc2): return int.from_bytes(b[i+7:i+9], 'big'), int.from_bytes(b[i+5:i+7], 'big')
        if b[i+1] == 0xda or n < 2: return None
        i += 2 + n

class Room:
    def __init__(self, code):
        self.code = code; self.lock = threading.RLock(); self.members = []; self.host = None
        self.opts = dict(minutes=60, aid=1, map='auto'); self.game = None; self.chat = []; self.subs = []
        self.touch = time.time(); self.bot_at = 0; self.saved = 0; self.dead = False
        self.off = {}                       # 掉线的玩家 -> 从何时开始掉线
        self.seen = {}; self.was = None      # 心跳时间；上次广播时的在线名单
    def dump(self):
        return dict(code=self.code, members=self.members, host=self.host, opts=self.opts, game=self.game and self.game.s, chat=self.chat, touch=self.touch)
    def save(self):
        f = DATA / f'{self.code}.json'; t = f.with_suffix('.tmp')
        t.write_text(json.dumps(self.dump(), ensure_ascii=False), encoding='utf-8'); os.chmod(t, 0o600); t.replace(f); self.saved = time.time()
    @classmethod
    def load(cls, d):
        r = cls(d['code']); r.members, r.host, r.opts, r.chat, r.touch = d['members'], d['host'], d['opts'], d['chat'], d['touch']
        r.opts.setdefault('map', 'auto')
        r.game = Game(d['game']) if d['game'] else None
        return r
    def by_secret(self, k): return next((m for m in self.members if k and m.get('key') and secrets.compare_digest(m['key'].encode(), k.encode())), None)
    def online(self):
        now = time.time(); on = {s['mid'] for s in self.subs if now - max(s['t'], self.seen.get(s['mid'], 0)) < STALE}
        return on | {m['id'] for m in self.members if m.get('own') in on}
    def seats(self, m): return [x for x in self.members if x is m or x.get('own') == m['id']]      # 同一台设备上的所有玩家
    def seat(self, m, k):
        x = next((x for x in self.seats(m) if x['id'] == (k or m['id'])), None); need(x, '不是这台设备上的玩家'); return x
    def push(self):
        on = self.was = self.online(); self.track(time.time())
        v = dict(off=self.off, force=FORCE, code=self.code, host=self.host, opts=self.opts, chat=self.chat, faces=FACES, emotes=EMOTES,
                 members=[dict(id=m['id'], name=m['name'], face=m['face'], pic=m.get('pic', {}).get('v'), bot=m['bot'], own=m.get('own'), on=m['bot'] or m['id'] in on) for m in self.members],
                 game=self.game and self.game.view(time.time()))
        b = json.dumps(v, ensure_ascii=False, separators=(',', ':')).encode()
        for s in self.subs:
            while s['q'].qsize() > 20:            # 慢客户端：丢弃旧全量状态即可
                try: s['q'].get_nowait()
                except queue.Empty: break
            s['q'].put(b)
    def add(self, name, face, is_bot=False):
        need(len(self.members) < 6, '房间已满（最多 6 人）')
        used = {m['face'] for m in self.members}; names = {m['name'] for m in self.members}
        if face not in FACES or face in used: face = next(f for f in FACES if f not in used)
        name = clean(name, 8) or '玩家'; base, k = name, 2
        while name in names: name = f'{base[:7]}{k}'; k += 1
        m = dict(id=secrets.token_hex(4), name=name, face=face, bot=is_bot, key=None if is_bot else secrets.token_urlsafe(24))
        self.members.append(m); return m
    def set_pic(self, m, img):
        if not img: m.pop('pic', None)
        else:
            need(isinstance(img, str), '图片无效')
            try: b = base64.b64decode(img, validate=True)
            except ValueError: raise GameError('图片无效')
            need(len(b) <= AV_MAX, '图片太大'); need(jpeg_size(b) == (AV_SIZE, AV_SIZE), '图片无效')
            m['pic'] = dict(v=hashlib.sha256(b).hexdigest()[:16], b=img)
        self.touch = time.time(); self.push()
    def idx(self, mid): return next((i for i, p in enumerate(self.game.s['ps']) if p['id'] == mid), None)

    def handle(self, m, a, d):
        now = time.time(); self.touch = now; g = self.game; w = self.seat(m, d.get('as'))      # w：这次操作代表的玩家
        if a == 'chat':
            t = clean(d.get('t'), 80); need(t, '说点什么吧'); self.chat = (self.chat + [dict(id=w['id'], n=w['name'], f=w['face'], t=t)])[-40:]
        elif a == 'emote':
            need(d.get('e') in EMOTES, '无效表情'); need(g, '游戏还没开始'); i = self.idx(w['id'])
            if i is not None: g.ev('emote', p=i, e=d['e'])
        elif a == 'addlocal':
            need(not g, '游戏已开始'); x = self.add(d.get('name'), d.get('face')); x.update(own=m['id'], key=None)
        elif a == 'kick':
            need(not g, '游戏已开始'); x = next((x for x in self.members if x['id'] == d.get('id')), None); need(x and x is not m, '不能移除')
            need(m['id'] == self.host or x.get('own') == m['id'], '只有房主可以操作')
            out = {y['id'] for y in self.seats(x)}; self.members = [y for y in self.members if y['id'] not in out]
        elif a == 'sub':                         # 没有超时，所以断线的人要由别人手动交给电脑
            need(g and g.s['phase'] != 'over', '现在不能操作'); x = next((x for x in self.members if x['id'] == d.get('id')), None); i = x and self.idx(x['id'])
            need(i is not None and not x['bot'] and not g.P(i)['out'], '对象无效')
            free = x in self.seats(m); self.track(now)
            need(free or x['id'] in self.off, '对方还在线，不能托管')
            need(free or m['id'] == self.host or self.host in self.off, '只有房主可以强制托管')      # 房主自己也掉线时，由其他人代劳
            need(free or self.host not in (x['id'], x.get('own')), f'房主掉线满 {HOST_GONE // 60} 分钟会自动托管')
            need(free or now - self.off[x['id']] >= FORCE, f'掉线满 {FORCE} 秒才能强制托管')
            if not g.P(i)['auto']: g.forfeit(i, now); g.log(f"💤 {x['name']} 由电脑托管" if free else f"📴 {x['name']} 掉线太久，{m['name']} 交给电脑托管")
        elif a in ('opts', 'addbot', 'start', 'again'):
            need(m['id'] == self.host, '只有房主可以操作')
            if a == 'again':
                need(g and g.s['phase'] == 'over', '本局还没结束'); self.game = None
            else:
                need(not g, '游戏已开始')
                if a == 'opts':
                    need(d.get('minutes') in (30, 60, 90, 0) and d.get('aid') in (0, 1, 2) and d.get('map') in ('auto', *MAPS), '无效设置')
                    self.opts = dict(minutes=d['minutes'], aid=d['aid'], map=d['map'])
                elif a == 'addbot': self.add('🤖' + random.choice([b for b in BOTS if '🤖'+b not in {x['name'] for x in self.members}]), None, True)
                else:
                    need(len(self.members) >= 2, '至少 2 人，可以添加电脑'); self.game = Game.new(self.members, now=now, **self.opts); self.save()
        elif a == 'leave':
            if g and g.s['phase'] != 'over':
                for x in self.seats(m):
                    i = self.idx(x['id'])
                    if i is not None: g.forfeit(i, now)
            else:
                out = self.seats(m); self.members = [x for x in self.members if x not in out]
                if self.host == m['id']: self.host = next((x['id'] for x in self.members if not x['bot'] and not x.get('own')), None)
        elif a == 'back':
            need(g, '游戏还没开始'); ps = [p for p in g.s['ps'] if p['id'] in {x['id'] for x in self.seats(m)}]; al = all(p['auto'] or p['out'] for p in ps)
            for p in ps:
                if al or p['id'] == w['id']: p['auto'] = False
        else:
            need(g, '游戏还没开始'); i = self.idx(w['id']); need(i is not None, '你是观众'); g.act(i, a, d, now); g.P(i)['auto'] = False
        self.push()

    def track(self, now):
        """更新掉线计时。只有掉线才计时，在线的人想多久都行；所有人都离线时对局暂停，也不计时。"""
        on = self.online(); g = self.game; run = g and g.s['phase'] != 'over' and self.subs
        self.off = {m['id']: self.off.get(m['id'], now) for m in self.members if not m['bot'] and m['id'] not in on} if run else {}
    def host_gone(self, now):
        """房主掉线太久就自动交给电脑托管（含同设备的玩家）。"""
        if now - self.off.get(self.host, now) < HOST_GONE: return
        g = self.game; hit = False
        for x in self.seats(next(m for m in self.members if m['id'] == self.host)):
            i = self.idx(x['id'])
            if i is not None and not g.P(i)['auto'] and not g.P(i)['out']:
                g.forfeit(i, now); g.log(f"💤 房主掉线超过 {HOST_GONE // 60} 分钟，{x['name']} 由电脑托管"); hit = True
        if hit: self.push()
    def tick(self, now):
        g = self.game
        if not g or g.s['phase'] == 'over': return
        self.track(now); self.host_gone(now)
        s = g.s
        if not self.subs and now - self.touch > 120: return   # 没人看就暂停
        robot = lambda i: s['ps'][i]['bot'] or s['ps'][i]['auto']
        did = False
        if s['phase'] == 'auction':
            x = s['auc']
            if now >= max(self.bot_at, s['busy']):
                c = [i for i in g.alive() if robot(i) and i not in x['passed'] and i != x['lead']]
                if c: bot.step(g, random.choice(c), now); did = True
        else:
            i = bot.actor(g)                     # 真人不限时，只有电脑和托管的玩家自动行动
            if robot(i) and now >= max(self.bot_at, s['busy'] + 0.5): bot.step(g, i, now); did = True
        if did:
            self.bot_at = now + random.uniform(0.7, 1.3); self.push()
            if now - self.saved > 10 or s['phase'] == 'over': self.save()

def loop():
    while True:
        time.sleep(0.2); now = time.time()
        for r in list(ROOMS.values()):
            try:
                with r.lock:
                    r.tick(now)
                    if r.subs and r.was != r.online(): r.push()
                    if r.subs: r.touch = now
                    elif now - r.touch > IDLE:
                        with RL: ROOMS.pop(r.code, None)
                        r.dead = True; (DATA / f'{r.code}.json').unlink(missing_ok=True)
            except Exception as e:
                print('tick error', r.code, repr(e), flush=True)
                r.bot_at = now + 5

class Limiter:
    def __init__(self): self.h = defaultdict(deque); self.l = threading.Lock()
    def ok(self, key, n, sec):
        now = time.time()
        with self.l:
            if len(self.h) > 5000: self.h.clear()
            q = self.h[key]
            while q and q[0] < now - sec: q.popleft()
            if len(q) >= n: return False
            q.append(now); return True
LIM = Limiter()

class H(BaseHTTPRequestHandler):
    timeout = 30; server_version = 'dafuweng'; sys_version = ''
    def log_message(self, *a): pass
    def ip(self):
        # 只有部署在可信代理后面（TRUST_PROXY=1）才读这些头，否则客户端可伪造
        if os.environ.get('TRUST_PROXY'):
            x = self.headers.get('CF-Connecting-IP') or self.headers.get('X-Forwarded-For', '').split(',')[-1]
            if x.strip(): return x.strip()
        return self.client_address[0]
    def send(self, code, body, ct='application/json; charset=utf-8', extra=()):
        if not isinstance(body, bytes): body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type', ct); self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff'); self.send_header('Cache-Control', 'no-cache')
        for k, v in extra: self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)
    def do_HEAD(self): self.do_GET()
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == '/':
            gz = 'gzip' in self.headers.get('Accept-Encoding', '')
            return self.send(200, PAGE_GZ if gz else PAGE, 'text/html; charset=utf-8', [*([('Content-Encoding', 'gzip')] if gz else []), ('Vary', 'Accept-Encoding'),('Referrer-Policy', 'no-referrer'), ('X-Frame-Options', 'DENY'),
                ('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'")])
        if u.path == '/health': return self.send(200, dict(ok=True))
        if u.path == '/info': 
            # 云端不对外暴露内网地址；但在本机直接打开时一律给出，避免复制出别人打不开的链接
            local = self.client_address[0].startswith('127.') and not os.environ.get('TRUST_PROXY')
            return self.send(200, dict(lan=lan_urls() if MODE == 'lan' or local else [], v=VERSION))
        if u.path.startswith('/avatar/'):
            a = u.path.split('/')[2:]; r = ROOMS.get(a[0]) if len(a) == 3 else None
            p = r and next((m['pic'] for m in list(r.members) if m['id'] == a[1] and m.get('pic')), None)
            if p and p['v'] == a[2]: return self.send(200, base64.b64decode(p['b']), 'image/jpeg', [('Content-Security-Policy', "default-src 'none'")])
        if u.path == '/events' and self.command == 'GET': return self.stream({k: v[0] for k, v in parse_qs(u.query).items()})
        self.send(404, dict(err='没有这个页面'))
    def stream(self, q):
        r = ROOMS.get(q.get('room', '').upper()); m = r and r.by_secret(q.get('key', ''))
        if not m: return self.send(403, dict(err='房间不存在或已失效'))
        if not streams.acquire(blocking=False): return self.send(503, dict(err='服务器满了'))
        s = dict(q=queue.Queue(), mid=m['id'], t=time.time(), tab=q.get('tab', '')[:16])
        try:
            with r.lock:
                for x in [x for x in r.subs if s['tab'] and x['mid'] == m['id'] and x['tab'] == s['tab']]:
                    r.subs.remove(x); x['q'].put(None)          # 同一个网页重连：旧连接可能已经假死，直接替换
                if sum(x['mid'] == m['id'] for x in r.subs) >= 4: return self.send(429, dict(err='打开的页面太多'))
                r.subs.append(s); r.push()
            self.send_response(200); self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache, no-transform'); self.send_header('X-Accel-Buffering', 'no'); self.end_headers()
            while not r.dead:
                try: b = s['q'].get(timeout=5)
                except queue.Empty: b = b': ping\n\n'
                else:
                    if b is None: break
                    b = b'data: ' + b + b'\n\n'
                self.wfile.write(b); self.wfile.flush()
        except OSError: pass
        finally:
            streams.release()
            with r.lock:
                if s in r.subs: r.subs.remove(s); r.push()
    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length') or 0); need(0 < n <= (AV_MAX * 4 // 3 + 500 if self.path == '/avatar' else 4096), '请求过大')
            need('application/json' in self.headers.get('Content-Type', ''), '格式错误')
            d = json.loads(self.rfile.read(n)); need(isinstance(d, dict), '格式错误')
            need(LIM.ok(('all', self.ip()), 120, 10), '操作太快了')
            self.send(200, self.api(self.path, d))
        except GameError as e: self.send(400, dict(err=str(e)))
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError): self.send(400, dict(err='请求无效'))
    def api(self, path, d):
        if path == '/create':
            need(LIM.ok(('new', self.ip()), 8, 600), '创建太频繁，稍后再试')
            with RL:
                need(len(ROOMS) < MAX_ROOMS, '房间已满，稍后再试')
                code = next(c for c in iter(lambda: ''.join(secrets.choice(ALPHA) for _ in range(5)), None) if c not in ROOMS)
                r = Room(code); m = r.add(d.get('name'), d.get('face')); r.host = m['id']; ROOMS[code] = r
            return dict(room=code, key=m['key'], id=m['id'])
        need(LIM.ok(('look', self.ip()), 40, 60) if path == '/join' else True, '尝试太频繁')
        r = ROOMS.get(str(d.get('room', '')).upper()); need(r, '没有这个房间')
        with r.lock:
            if path == '/join':
                need(not r.game, '游戏已经开始，无法加入'); m = r.add(d.get('name'), d.get('face'))
                if not r.host: r.host = m['id']
                r.touch = time.time(); r.push(); return dict(room=r.code, key=m['key'], id=m['id'])
            need(path in ('/act', '/avatar'), '未知接口'); m = r.by_secret(str(d.get('key', ''))); need(m, '身份失效，请重新加入')
            if path == '/avatar':
                need(LIM.ok(('pic', m['id']), 6, 60), '换得太快了'); r.set_pic(r.seat(m, d.get('as')), d.get('img')); return dict(ok=1)
            r.seen[m['id']] = time.time()
            if d.get('a') == 'ping': return dict(ok=1)
            if d.get('a') in ('chat', 'emote'): need(LIM.ok(('chat', m['id']), 8, 10), '说得太快了')
            r.handle(m, str(d.get('a')), d); return dict(ok=1)

class S(ThreadingHTTPServer):
    daemon_threads = True; request_queue_size = 64
    allow_reuse_address = os.name != 'nt'        # Windows 上开启会让新旧两个进程同时占用端口，浏览器仍连到旧版
    def handle_error(self, *a): pass

VIRTUAL = re.compile(r'^(docker|br-|veth|virbr|vmnet|vbox|utun|tun|tap|wg|ppp|rmnet|ccmni|zt|tailscale)', re.I)   # 虚拟网卡、VPN、手机蜂窝网络
REAL = re.compile(r'^(wlan|wlp|wlx|wifi|ap\d|swlan|softap|eth|en[ospx\d]|rndis|bridge)', re.I)                          # Wi-Fi、热点、有线网卡
def net_cards():
    """逐个网卡读取 [(网卡名, IPv4)]；仅限 Linux / macOS / 安卓。"""
    try: import array, fcntl, struct
    except ImportError: return []
    found = []; mac = sys.platform == 'darwin'
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as x:
        names = []
        try: names = [n for _, n in socket.if_nameindex()]
        except (OSError, AttributeError): pass   # 安卓 11 起不允许普通应用这样枚举网卡
        if not mac:
            try:                                 # SIOCGIFCONF：安卓允许，直接列出有地址的网卡
                buf = array.array('B', bytes(8192)); n = struct.unpack('iP', fcntl.ioctl(x.fileno(), 0x8912, struct.pack('iP', len(buf), buf.buffer_info()[0])))[0]
                step = 16 + (24 if struct.calcsize('P') == 8 else 16); raw = buf.tobytes()
                found += [(raw[i:i+16].split(b'\0')[0].decode(errors='replace'), socket.inet_ntoa(raw[i+20:i+24])) for i in range(0, n, step)]
            except (OSError, struct.error): pass
            names += ['wlan0', 'wlan1', 'wlan2', 'ap0', 'swlan0', 'softap0', 'eth0', 'rndis0']      # 还不行就按常见名字逐个问
        for n in names:
            try: found.append((n, socket.inet_ntoa(fcntl.ioctl(x.fileno(), 0xc0206921 if mac else 0x8915, struct.pack('256s', n[:15].encode()))[20:24])))
            except OSError: pass
    return list(dict.fromkeys(found))
def lan_ips():
    """本机的局域网 IPv4 地址，最可能可用的排在最前。每次现查，换 Wi-Fi 后不用重启。"""
    try: found = net_cards()                     # [(网卡名, ip)]；名字为空表示不知道是哪块网卡
    except Exception: found = []
    for dst in ('192.168.255.255', '10.255.255.255', '172.31.255.255', '223.5.5.5'):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as x: x.connect((dst, 53)); found.append(('', x.getsockname()[0]))   # UDP connect 不会真的发包
        except OSError: pass
    try: found += [('', ip) for ip in socket.gethostbyname_ex(socket.gethostname())[2]]      # Windows 主要靠这一步
    except OSError: pass
    virt = {ip for n, ip in found if VIRTUAL.match(n)}; real = {ip for n, ip in found if REAL.match(n)}
    def ok(ip):
        a = ipaddress.ip_address(ip)
        if a.is_loopback or a.is_link_local or a.is_unspecified or a.is_multicast or ip.startswith(('198.18.', '198.19.')): return False   # 198.18/15 是代理软件的虚拟网卡
        return a.is_private or ip in real        # 有些学校、公司的 Wi-Fi 用 100.64 或公网网段
    return sorted((ip for ip in dict.fromkeys(ip for _, ip in found) if ok(ip)), key=lambda ip: (ip in virt, ip not in real, not ip.startswith('192.168.')))
def lan_urls(): return [f'http://{ip}:{BIND[1]}' for ip in lan_ips()] if BIND and BIND[0] in ('0.0.0.0', '') else []

def save_all():
    for r in list(ROOMS.values()):
        try:
            with r.lock: r.save()
        except Exception as e: print('save error', r.code, repr(e), flush=True)

def main():
    sys.stdout.reconfigure(errors='replace')     # 非中文 Windows 控制台也不会因输出中文而崩溃
    env = os.environ.get; ap = argparse.ArgumentParser(description='环游大富翁联机服务')
    ap.add_argument('--mode', choices=['auto', 'lan', 'cloud'], default=env('MODE', 'auto'), help='lan 会显示并分享局域网地址；cloud 不会暴露内网地址')
    ap.add_argument('--host', default=env('HOST', '0.0.0.0'), help='监听地址；放在本机反向代理后面时用 127.0.0.1')
    ap.add_argument('--port', type=int, default=int(env('PORT', 8221)))
    a = ap.parse_args()
    mode = a.mode if a.mode in ('lan', 'cloud') else 'cloud' if env('TRUST_PROXY') or env('RENDER') else 'lan'
    for f in DATA.glob('*.json'):
        try:
            r = Room.load(json.loads(f.read_text(encoding='utf-8'))); ROOMS[r.code] = r
        except Exception as e: print('skip', f.name, repr(e))
    try: srv = S((a.host, a.port), H)
    except OSError as e: sys.exit(f'无法监听 {a.host}:{a.port}（{e.strerror}）。可用 --port 换一个端口。')
    global MODE; MODE = mode; BIND[:] = [a.host, a.port]; lan = lan_urls() if mode == 'lan' else []
    threading.Thread(target=loop, daemon=True).start()
    def stop(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)          # 云端重新部署、docker stop 时先存档
    print(f'环游大富翁 {VERSION} 已启动（{mode}）', f'本机打开  http://localhost:{a.port}', *(f'手机等其他设备打开  {u}' for u in lan),
          *(['提示：localhost 和 127.0.0.1 只能在这台设备上用，不要发给别人'] if lan else ['没有找到局域网地址，请确认已连上 Wi-Fi 或开启热点。也可以在系统的 Wi-Fi 详情里查看 IP，点“复制邀请链接”时填入', f'（诊断信息：{sys.platform} {net_cards()}）'] if mode == 'lan' else []), sep='\n', flush=True)
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
    finally: save_all(); print('已保存对局并退出', flush=True)

if __name__ == '__main__': main()
