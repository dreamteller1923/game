#!/bin/sh
# 安卓 Termux 一键启动：sh start-termux.sh
cd "$(dirname "$0")" || exit 1
if ! command -v python >/dev/null 2>&1; then
  echo "首次运行，正在安装 Python…"
  pkg install -y python || { echo "安装失败，请先运行 pkg update 再试"; exit 1; }
fi
# 保持唤醒，切到浏览器后游戏服务不容易被系统暂停
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock
trap 'command -v termux-wake-unlock >/dev/null 2>&1 && termux-wake-unlock' EXIT
trap : INT
echo "请把 Termux 的电池限制设为“不受限制”。按 Ctrl+C 结束游戏（会自动存档）。"
# 服务启动后自动打开浏览器
command -v termux-open-url >/dev/null 2>&1 && (sleep 3; termux-open-url "http://localhost:${PORT:-8221}") &
python server.py "$@"
