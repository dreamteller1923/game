"""头像校验测试：python3 -m unittest test_avatar"""
import base64, json, os, tempfile, unittest
os.environ['DATA_DIR'] = tempfile.mkdtemp()
import server
from engine import GameError

def jpg(w=128, h=128, pad=0):
    seg = lambda m, b: bytes([255, m]) + (len(b) + 2).to_bytes(2, 'big') + b
    return b'\xff\xd8' + seg(0xe0, b'JFIF\0' + bytes(9)) + seg(0xc0, b'\x08' + h.to_bytes(2, 'big') + w.to_bytes(2, 'big') + b'\x01\x01\x11\0') + bytes(pad) + b'\xff\xd9'
b64 = lambda b: base64.b64encode(b).decode()

class Avatar(unittest.TestCase):
    def setUp(self): self.r = server.Room('ABCDE'); self.m = self.r.add('a', None)
    def test_ok_and_saved(self):
        self.r.set_pic(self.m, b64(jpg())); v = self.m['pic']['v']
        r = server.Room.load(json.loads(json.dumps(self.r.dump()))); self.assertEqual(r.members[0]['pic']['v'], v)
        self.r.set_pic(self.m, ''); self.assertNotIn('pic', self.m)
    def test_rejected(self):
        for bad in (b64(b'<svg onload=alert(1)>'), b64(jpg(30000, 30000)), b64(jpg(pad=server.AV_MAX)), b64(jpg()[:-2]), b64(b'\xff\xd8\xff\xd9'), '%%%', '中文', 5, ['x']):
            with self.assertRaises(GameError): self.r.set_pic(self.m, bad)
        self.assertNotIn('pic', self.m)

if __name__ == '__main__': unittest.main()
