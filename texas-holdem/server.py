"""德州扑克联机服务：仅用 Python 标准库（3.8+）。POST 接收操作，SSE 推送局面。

运行：python server.py [端口]
环境变量：PORT、PASSWORD（房间密码，留空表示不需要）。
"""
import hashlib
import hmac
import json
import os
import queue
import random
import re
import select
import signal
import socketserver
import sys
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from advisor import advise
from bot import NAMES, Brain, decide
from engine import MAX_SEATS, Game, GameError
from lan import lan_ips

PAGE = Path(__file__).resolve().parent / 'index.html'
OFFLINE = 10        # 掉线玩家最多让大家等多少秒
DELAY = {'street': 0.9, 'runout': 2, 'fold': 4, 'showdown': 8, 'start': 1.2}
MAX_STREAMS = 100


def pass_for(password):
    """密码验证通过后发给浏览器的凭证。由密码算出，服务重启后仍有效，改密码后失效。"""
    return hmac.new(password.encode('utf-8', 'replace'), b'holdem-pass', hashlib.sha256).hexdigest()


class Client:
    """一个打开着的网页。"""

    def __init__(self, token):
        self.token, self.last_log, self.queue = token, 0, queue.Queue(200)


class Table:
    """一张牌桌：玩家身份、计时、电脑玩家和消息推送。所有方法都须在持有 lock 时调用。"""

    def __init__(self, password='', urls=()):
        self.lock = threading.RLock()
        self.password, self.urls = password, list(urls)
        self.logs, self.log_id = [], 0
        self.game = Game(log=self.add_log)
        self.tokens = {}            # token -> 玩家 id
        self.clients = []
        self.brains = {}            # 电脑玩家 id -> Brain
        self.configured = False     # 房主完成设置后才能开始
        self.running = False
        self.timer_seq, self.deadline, self.total = -1, 0, 0
        self.bot_seq, self.bot_at = -1, 0
        self.idle_since = None
        self.wrong_since, self.wrong = 0, 0
        self.advice_key = self.advice = None

    def add_log(self, text, sender=None):
        self.log_id += 1
        self.logs = self.logs[-79:] + [{'id': self.log_id, 'text': text, 'from': sender}]

    def player(self, token):
        p = self.game.get(self.tokens.get(token)) if isinstance(token, str) else None
        return p if p and not p.leaving else None

    def host(self):
        """房主：最早加入且在线的真人玩家，掉线时自动顺延。"""
        return next((p for p in self.game.players if not p.bot and p.connected and not p.leaving), None)

    # ---- 密码 ----
    def unlocked(self, credential):
        if not self.password:
            return True
        return isinstance(credential, str) and hmac.compare_digest(credential.encode('utf-8', 'replace'), pass_for(self.password).encode())

    def login(self, password):
        # 全服每分钟最多允许 20 次密码错误，防止暴力猜测；已进入的玩家不受影响
        now = time.monotonic()
        if now - self.wrong_since > 60:
            self.wrong_since, self.wrong = now, 0
        if self.wrong >= 20:
            raise GameError('密码错误次数过多，请一分钟后再试')
        credential = pass_for(str(password or '').strip())
        if not self.unlocked(credential):
            self.wrong += 1
            raise GameError('房间密码不对')
        return {'pass': credential}

    # ---- 推送 ----
    def connect(self, token):
        c = Client(token)
        self.clients.append(c)
        p = self.player(token)
        if p:
            p.connected = True
        self.broadcast()
        return c

    def disconnect(self, client):
        if client in self.clients:
            self.clients.remove(client)
        p = self.player(client.token)
        if p and p.connected and not any(c.token == client.token for c in self.clients):
            p.connected = False
            self.broadcast()

    def sync_timer(self):
        """局面推进到新节点时重设倒计时。"""
        g = self.game
        if self.timer_seq == g.seq:
            return
        self.timer_seq = g.seq
        if g.wait == 'hand':
            self.settle_bots()
        if g.turn:
            self.total = g.config['seconds']
        elif g.wait == 'street':
            self.total = DELAY['runout' if g.runout else 'street']
        elif g.wait == 'hand':
            self.total = DELAY['showdown' if g.result['showdown'] else 'fold']
            if g.result['squid'] and g.result['squid']['settle']:
                self.total += 4                              # 留时间看鱿鱼结算
        else:
            self.total = 0
        self.deadline = time.monotonic() + self.total

    def advice_for(self, p):
        """数学指导：只有其他座位全是电脑时才提供，有真人同桌就停用。"""
        if not p or any(not x.bot and x is not p for x in self.game.players):
            return {'available': False}
        if p.advice and self.advice_key != (p.id, self.game.seq):
            self.advice_key, self.advice = (p.id, self.game.seq), None
            try:
                self.advice = advise(self.game.bot_view(p.id))
            except Exception:
                traceback.print_exc()
        return {'available': True, 'on': p.advice, 'result': self.advice if p.advice else None}

    def broadcast(self):
        self.sync_timer()
        host = self.host()
        left = max(0, self.deadline - time.monotonic())
        for c in self.clients[:]:
            p = self.player(c.token)
            state = self.game.view(p.id if p else None)
            state.update(running=self.running, configured=self.configured, urls=self.urls, seq=self.game.seq, host=host.id if host else None,
                         advice=self.advice_for(p),
                         logs=[x for x in self.logs if x['id'] > c.last_log],      # 只发新增的记录
                         left=round(left * 1000), total=round(self.total * 1000))
            c.last_log = self.log_id
            try:
                c.queue.put_nowait(json.dumps(state).encode())     # 立即转成文本，之后牌局再变也不受影响
            except queue.Full:                                                     # 网络太慢，断开后由网页自动重连
                c.queue = None
                self.clients.remove(c)

    # ---- 电脑玩家 ----
    def add_bot(self):
        used = {p.name for p in self.game.players}
        names = [n for n in NAMES if n not in used] or [f'电脑{len(used) + 1}']
        p = self.game.join(random.choice(names), True)
        self.brains[p.id] = Brain()

    def free_seat(self):
        """满座时请一名电脑给真人让位；牌局进行中则等它打完这一局。"""
        g = self.game
        if len(g.players) < MAX_SEATS:
            return
        yielding = any(p.leaving for p in g.players)
        bot = next((p for p in g.players if p.bot and not p.leaving), None)
        if not bot and not yielding:
            return
        if g.phase == 'idle':
            g.leave(bot.id)
            return
        if not yielding:
            bot.leaving = True
            self.add_log(f'{bot.name} 打完本局后让座')
        raise GameError('座位已满，已请一名电脑让座，请在本局结束后再点入座')

    def end(self, everyone):
        """房主终止牌局：移除所有电脑，或移除自己以外的所有人并重新开桌。"""
        g, host = self.game, self.host()
        g.abort()
        self.running, self.idle_since = False, None
        g.players = [p for p in g.players if p is host or not (everyone or p.bot)]
        self.tidy_bots()
        if everyone:
            g.hand_no, g.button, self.configured, g.squid = 0, -1, False, None
            host.chips = host.buy_in = g.config['stack']
            host.sit_out = False
        self.add_log('房主终止了牌局，' + ('已清空牌桌' if everyone else '已移除所有电脑，未打完的一局退回筹码'))

    def think_time(self, p):
        """思考时间随机，与牌力无关；真人都弃牌后加快节奏。"""
        if all(x.bot for x in self.game.live()):
            return random.uniform(0.4, 0.8)
        big = self.game.legal(p.id)['toCall'] > (p.chips + p.bet) * 0.25
        return random.uniform(0.9, 2.3) + (random.uniform(0.6, 2.1) if big else 0)

    def check_or_fold(self, p):
        self.game.act(p.id, 'check' if self.game.legal(p.id)['canCheck'] else 'fold')

    def bot_act(self, p):
        try:
            self.game.act(p.id, *decide(self.game.bot_view(p.id), self.brains[p.id]))
        except Exception:
            traceback.print_exc()
            if self.game.turn == p.id:
                self.check_or_fold(p)

    def settle_bots(self):
        g = self.game
        winners = {w['id'] for w in g.result['winners']}
        for p in g.players:
            if p.bot and p.in_hand:
                won = p.id in winners
                rivals = [x for x in g.players if x is not p]
                fold_rate = sum((x.folds + 2) / (x.faced + 4) for x in rivals) / len(rivals)
                if self.brains[p.id].after_hand(p.start_chips - p.chips, g.config['bb'], won and not g.result['showdown'], fold_rate=fold_rate):
                    g.show(p.id)

    def tidy_bots(self):
        """局间：清理已离开的电脑，并给输光的电脑补充筹码。"""
        self.brains = {pid: b for pid, b in self.brains.items() if self.game.get(pid)}
        for p in self.game.players:
            if p.bot and p.chips == 0:
                self.game.rebuy(p.id)

    # ---- 计时 ----
    def tick(self):
        """每 0.1 秒调用一次；局面有变化时推送。"""
        g, now = self.game, time.monotonic()
        if g.phase == 'idle':
            if self.running:
                self.tidy_bots()
            if not self.running or not self.host() or len(g.eligible()) < 2:
                self.idle_since = None
                return
            if self.idle_since is None:
                self.idle_since = now
            if now - self.idle_since < DELAY['start']:
                return
            self.idle_since = None
            g.start_hand()
        elif g.turn:
            p = g.get(g.turn)
            if p.bot:
                if self.bot_seq != g.seq:
                    self.bot_seq, self.bot_at = g.seq, now + self.think_time(p)
                if now < self.bot_at:
                    return
                self.bot_act(p)
            else:
                if not p.connected:
                    self.deadline = min(self.deadline, now + OFFLINE)
                if now < self.deadline:
                    return
                if p.connected:
                    p.timeouts += 1
                    if p.timeouts >= 2:
                        p.sit_out = True
                        self.add_log(f'{p.name} 连续超时，自动暂离')
                self.check_or_fold(p)
        elif g.wait and now >= self.deadline:
            g.advance()
            if g.phase == 'idle':
                self.idle_since = now - DELAY['start']       # 局间不再额外等待
        else:
            return
        self.broadcast()

    # ---- 玩家请求 ----
    def handle(self, msg):
        kind = msg.get('type')
        if kind == 'login':
            return self.login(msg.get('password'))
        if not self.unlocked(msg.get('pass')):
            raise GameError('请先输入房间密码')
        g, token, me = self.game, msg.get('token'), self.player(msg.get('token'))
        if kind == 'join':
            if me:
                return {'token': token}
            self.free_seat()
            p = g.join(msg.get('name'))
            p.connected = False                              # 建立推送连接后才算在线
            token = str(uuid.uuid4())
            self.tokens[token] = p.id
            return {'token': token}
        if not me:
            raise GameError('请先入座')
        if kind in ('run', 'config', 'kick', 'addBot', 'end') and self.host() is not me:
            raise GameError('只有房主可以操作')
        if kind == 'act':
            if msg.get('seq') != g.seq:                      # 避免网络延迟时把操作用到下一轮
                raise GameError('局面已变化，请重新操作')
            g.act(me.id, msg.get('action'), msg.get('amount'))
            me.timeouts = 0
        elif kind == 'show':
            g.show(me.id)
        elif kind == 'rebuy':
            g.rebuy(me.id)
        elif kind == 'sit':
            me.sit_out, me.timeouts = bool(msg.get('out')), 0
            self.add_log(f"{me.name} {'暂离（下一局起）' if me.sit_out else '回到牌桌'}")
        elif kind == 'advice':
            me.advice = bool(msg.get('on'))
        elif kind == 'leave':
            g.leave(me.id)
            del self.tokens[token]
        elif kind == 'chat':
            text = str(msg.get('text') or '').strip()[:100]
            if text:
                self.add_log(text, me.name)
        elif kind == 'run':
            on = bool(msg.get('on'))
            if on and not self.configured:
                raise GameError('请先完成牌桌设置')
            if on and g.phase == 'idle':
                self.tidy_bots()
            if on and len(g.eligible()) < 2:
                raise GameError('至少需要 2 名在线且有筹码的玩家')
            self.running = on
            self.add_log('房主开始了牌局' if on else '房主已暂停，本局结束后停止')
        elif kind == 'addBot':
            self.add_bot()
        elif kind == 'config':
            config = msg.get('config')
            g.set_config(config if isinstance(config, dict) else {})
            self.configured = True
        elif kind == 'end':
            self.end(msg.get('scope') == 'all')
        elif kind == 'kick':
            target = g.get(msg.get('id'))
            if target and target is not me:
                g.leave(target.id)
        else:
            raise GameError('未知请求')
        return {}


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def log_message(self, *args):
        pass

    @property
    def table(self):
        return self.server.table

    def reply(self, code, body, kind='application/json'):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, _, query = self.path.partition('?')
        if path == '/':
            self.reply(200, PAGE.read_bytes(), 'text/html')
        elif path == '/health':
            self.reply(200, b'ok', 'text/plain')
        elif path == '/events':
            q = parse_qs(query)
            self.stream(q.get('token', [''])[0], q.get('pass', [''])[0])
        else:
            self.reply(404, {'error': '没有这个页面'})

    def send_event(self, data):
        self.wfile.write(data)
        self.wfile.flush()

    def gone(self):
        """浏览器关闭页面后连接会变为可读且读到空内容。"""
        try:
            return bool(select.select([self.connection], [], [], 0)[0]) and not self.connection.recv(1024)
        except (OSError, ValueError):
            return True

    def stream(self, token, credential):
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('X-Accel-Buffering', 'no')
        self.end_headers()
        table = self.table
        if not table.unlocked(credential):
            return self.send_event(b'data: {"locked":true}\n\n')
        with table.lock:
            if len(table.clients) >= MAX_STREAMS:
                return None
            client = table.connect(token)
            messages = client.queue
        try:
            pinged = time.monotonic()
            while client.queue is not None:
                try:
                    self.send_event(b'data: ' + messages.get(timeout=0.5) + b'\n\n')
                except queue.Empty:
                    if time.monotonic() - pinged > 15:
                        pinged = time.monotonic()
                        self.send_event(b': ping\n\n')
                if self.gone():
                    break
        except OSError:
            pass
        finally:
            with table.lock:
                table.disconnect(client)

    def do_POST(self):
        size = self.headers.get('Content-Length', '')
        if self.path != '/api' or not re.fullmatch(r'\d{1,4}', size) or int(size) > 4096:
            self.close_connection = True
            return self.reply(400, {'error': '请求无效'})
        try:
            msg = json.loads(self.rfile.read(int(size)))
            if not isinstance(msg, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return self.reply(400, {'error': '请求无效'})
        table = self.table
        with table.lock:
            try:
                code, result = 200, table.handle(msg)
            except GameError as e:
                code, result = 400, {'error': str(e)}
            except Exception:
                traceback.print_exc()
                code, result = 500, {'error': '服务器出错了'}
            if code == 200:
                table.broadcast()
        return self.reply(code, result)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64
    allow_reuse_address = os.name != 'nt'       # Windows 上开启会让两个进程同时占用一个端口

    def __init__(self, address, table):
        self.table = table
        super().__init__(address, Handler)

    def server_bind(self):
        # 跳过标准库的反向域名查询，有些网络下它会卡很久
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)

    def start_clock(self):
        def loop():
            while True:
                time.sleep(0.1)
                with self.table.lock:
                    try:
                        self.table.tick()
                    except Exception:
                        traceback.print_exc()
        threading.Thread(target=loop, daemon=True).start()


def main():
    for out in (sys.stdout, sys.stderr):
        out.reconfigure(errors='replace')       # 非中文 Windows 控制台也不会因输出中文而崩溃
    try:
        port = int(sys.argv[1] if len(sys.argv) > 1 else os.environ.get('PORT') or 3000)
        if not 0 < port < 65536:
            raise ValueError
    except ValueError:
        sys.exit('端口应为 1~65535 的数字，例如：python server.py 8080')
    password = os.environ.get('PASSWORD', '').strip()
    public = os.environ.get('RENDER_EXTERNAL_URL')           # 由 Render 自动提供
    if os.environ.get('RENDER') and len(password) < 6:
        sys.exit('公网部署必须设置至少 6 位的房间密码：请在 Render 的 Environment 页面填写 PASSWORD')
    table = Table(password)
    try:
        server = Server(('0.0.0.0', port), table)
    except OSError as e:
        sys.exit(f'无法使用端口 {port}（{e.strerror}），可能已被占用。换一个试试：python server.py 3001')
    table.urls = [public] if public else [f'http://{ip}:{port}' for ip in lan_ips()]
    server.start_clock()
    lines = ['德州扑克已启动', f'  本机打开：http://localhost:{port}',
             '  已启用房间密码' if password else '  未设置房间密码，能打开网页的人都可以加入']
    lines += [f"  {'' if public else '同一局域网的'}朋友打开：{u}" for u in table.urls]
    if not table.urls:
        lines.append(f'  没能自动找到局域网地址，请在 Wi-Fi 设置里查看本机 IP，朋友打开 http://本机IP:{port}')
    print(*lines, '  按 Ctrl+C 结束', sep='\n', flush=True)

    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('已结束', flush=True)


if __name__ == '__main__':
    main()
