@echo off
chcp 65001 >nul
cd /d %~dp0
echo 安检维保业务管理系统（新架构）
echo 本机访问：http://127.0.0.1:8600
echo 局域网访问：http://本机IP:8600
python run_server.py --host 0.0.0.0 --port 8600
pause
