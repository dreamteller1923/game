# 联机小游戏

两个可以在同一 Wi-Fi 下联机玩的网页游戏，缺人时都能用电脑玩家补位。一台设备启动，其他人用手机或电脑的浏览器打开终端里显示的地址即可。

| 文件夹 | 游戏 | 人数 | 需要安装 | 启动方式 | 端口 |
|---|---|---|---|---|---|
| [`dafuweng/`](dafuweng/README.md) | 环游大富翁 | 2–6 | Python 3.8+ | `cd dafuweng`，再运行 `python3 server.py` | 8221 |
| [`texas-holdem/`](texas-holdem/README.md) | 德州扑克 | 2–9 | Python 3.8+ | `cd texas-holdem`，再运行 `python3 server.py` | 3000 |

Windows 上把 `python3` 换成 `python`，也可以双击文件夹里的 `start-lan.bat`。两个游戏端口不同，可以同时运行。规则、安卓手机当主机和云端部署的方法见各自文件夹里的说明。
