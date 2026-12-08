#!/usr/bin/env bash
# 安检维保业务管理系统 · 网页版启动脚本（Linux/macOS）
# 用法：
#   ./启动网页版.sh                          # 默认 0.0.0.0:8550
#   VMS_WEB_PORT=9000 ./启动网页版.sh        # 自定义端口
#   VMS_APP_ROOT=/data/vms ./启动网页版.sh   # 指定数据根目录
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
    echo "未找到 python3，请先安装 Python 3.10+" >&2
    exit 1
fi

PORT="${VMS_WEB_PORT:-8550}"
LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
[ -z "$LAN_IP" ] && LAN_IP="127.0.0.1"

echo "===================================================="
echo "  安检维保业务管理系统 · 网页版"
echo "  本机访问   : http://127.0.0.1:${PORT}"
echo "  局域网访问 : http://${LAN_IP}:${PORT}"
echo "  停止服务   : Ctrl+C"
echo "===================================================="

exec python3 run_web.py