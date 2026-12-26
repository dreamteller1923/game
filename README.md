# 环游大富翁
2–6 人联机网页大富翁，环游世界各地城市，缺人由电脑补位。服务端只用 Python 标准库（3.8+），插画全部是内嵌 SVG，断网的局域网也能玩。

## 局域网运行
```
python3 server.py
```
启动后会打印局域网地址，同一 Wi-Fi 的手机、电脑直接打开即可；房主用 localhost 打开时，“复制邀请链接”也会自动换成局域网地址。Windows 可双击 `start-lan.bat`。
手机上不要打开 `127.0.0.1` 或 `localhost`，它们指的是手机自己。其他情况打不开时，检查防火墙是否放行 8221 端口，以及路由器是否开启了“AP 隔离”。

## 云端运行
- **Render**：New → Blueprint，关联本仓库，自动读取 `render.yaml`。免费实例没有持久磁盘，休眠或重启后对局会丢失。
- **Docker**：`docker build -t dafuweng . && docker run -d -p 8221:8221 -v dafuweng:/data dafuweng`
- **自己的服务器**：`HOST=127.0.0.1 TRUST_PROXY=1 python3 server.py --mode cloud`，前面用 Nginx 提供 HTTPS：
  ```
  location / {
      proxy_pass http://127.0.0.1:8221;
      proxy_set_header X-Forwarded-For $remote_addr;
      proxy_buffering off;
      proxy_read_timeout 1h;
  }
  ```

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `MODE` / `--mode` | `auto` | `lan` 显示局域网地址；`cloud` 不暴露内网地址。设置了 `TRUST_PROXY` 或在 Render 上运行时自动视为云端 |
| `HOST` / `--host` | `0.0.0.0` | 监听地址 |
| `PORT` / `--port` | `8221` | 端口 |
| `DATA_DIR` | `./data` | 存档目录；正常退出时自动存档，重启后继续 |
| `TRUST_PROXY` | 空 | 仅在可信反向代理后面设为 `1` |
| `MAX_ROOMS` | `60` | 最多房间数 |

只能运行一个进程：房间保存在内存里，不支持多实例负载均衡。

## 规则要点
- **金额**：地价都是整百（800–5000），初始现金 15000。
- **地图**：标准 40 格（2–3 人默认），环游 52 格（4–6 人默认），房主可以自选。
- **座位补偿**：每晚一位出手，开局多 500。
- **东山再起**：首次破产带 7500 现金重来一次，第二次才出局。
- **破产清算**：债主只拿变现所得，地产重新开放，避免滚雪球。
- **扶弱**：只帮明显落后的最后一名，在场 5 人以上时帮最后两名；不影响骰子和抽牌。

六人局模拟（各 1500 局，全电脑，扶弱“轻微”）：

| | 旧规则 | 新规则 |
|---|---|---|
| 各座位胜率（均等为 16.7%） | 14.9%–18.2% | 15.3%–17.8% |
| 平均出局人数 | 4.6 | 3.5 |

## 自定义头像
在首页点“上传图片作为头像”，或在等待开局时点“换头像”。图片在浏览器里居中裁成 128×128 再上传，原图和照片里的位置信息不会离开设备；头像随房间保存，房间失效后一起删除。

## 开发
- 规则与头像测试：`python3 -m unittest test_rules test_avatar`
- 平衡模拟：`python3 sim.py 1000 6 big`
- 界面测试（需要 playwright）：`python test_ui.py 截图目录`，可用 `CHROMIUM` 指定浏览器路径
- 前端源文件在 `static/`，启动时拼成一个网页，修改后需要重启。

骰子由 HMAC-SHA256(种子, 序号) 产生：开局公布种子的 SHA-256，结束后公开种子，可在结算页核对。

世界地图海岸线来自 [Natural Earth](https://www.naturalearthdata.com/)（公有领域）。
