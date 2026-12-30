"""查找本机的局域网 IPv4 地址（与 dafuweng/server.py 中的实现相同）。"""
import ipaddress
import re
import socket
import sys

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
