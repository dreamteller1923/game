"""局域网地址识别测试：python3 -m unittest test_lan"""
import os, socket, sys, tempfile, unittest
from unittest import mock
os.environ.setdefault('DATA_DIR', tempfile.mkdtemp())
import server

def deny(*a, **k): raise PermissionError(13, 'Permission denied')
class Lan(unittest.TestCase):
    def ips(self, cards):
        with mock.patch.object(server, 'net_cards', lambda: cards), mock.patch.object(socket.socket, 'connect', deny), mock.patch.object(socket, 'gethostbyname_ex', deny): return server.lan_ips()
    def test_choice(self):
        self.assertEqual(self.ips([('lo', '127.0.0.1'), ('rmnet0', '10.9.8.7'), ('tun0', '172.19.0.1'), ('wlan0', '10.0.0.5')]), ['10.0.0.5', '10.9.8.7', '172.19.0.1'])
        self.assertEqual(self.ips([('wlan0', '100.70.1.2'), ('tun0', '198.18.0.1')]), ['100.70.1.2'])
        self.assertEqual(self.ips([('rmnet0', '100.70.1.2')]), [])                 # 蜂窝网络的地址别人连不上
        self.assertEqual(self.ips([('rmnet0', '10.1.1.1'), ('ap0', '192.168.43.1')])[0], '192.168.43.1')
        self.assertEqual(self.ips([]), [])
    @unittest.skipUnless(sys.platform.startswith(('linux', 'android')), '仅 Linux / 安卓')
    def test_android_restrictions(self):
        want = {ip for _, ip in server.net_cards()}
        with mock.patch.object(socket, 'if_nameindex', deny): self.assertEqual({ip for _, ip in server.net_cards()}, want)

if __name__ == '__main__': unittest.main()
