# 环游大富翁
2–6 人联机网页大富翁，缺人由电脑补位。只用 Python 标准库。

- 运行：`python3 server.py`，打开 http://localhost:8221
- 平衡性模拟：`python3 sim.py 1000 4`
- 界面测试（需要 playwright）：`python test_ui.py 截图目录`
- 部署：Render 读取 `render.yaml`。免费实例休眠或重启后，进行中的对局会丢失。

骰子由 HMAC-SHA256(种子, 序号) 产生：开局公布种子的 SHA-256，结束后公开种子，可在结算页核对。
