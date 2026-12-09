@echo off
chcp 65001 >nul
cd /d %~dp0web
echo [1/2] 安装前端依赖...
call npm install
echo [2/2] 构建前端...
call npm run build
if %errorlevel% neq 0 (
  echo 构建失败，请检查 Node.js 环境
  pause
  exit /b 1
)
echo.
echo 前端构建完成：web\dist
pause
