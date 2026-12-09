# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：单文件 exe（FastAPI 后端 + 已构建的 web/dist 前端）

入口 desktop.py（内置 uvicorn 服务 + pywebview 窗口 + 系统托盘）。
产物：dist/安检维保业务管理系统.exe —— 单个文件，双击即用，可直接拷到任意位置/换名字。

单文件模式下运行时先解压到 %TEMP%_MEIxxxxx，所以首次启动约 3-8 秒；
业务数据（data / attachments / backups）始终落在 exe 所在目录，不随
临时目录被清理。
"""
from PyInstaller.utils.hooks import collect_submodules

# exe 名称（中文）。build.bat 通过读取本文件常量获取，保持 bat 为纯 ASCII。
APP_NAME = "安检维保业务管理系统"

hiddenimports = (
    collect_submodules("uvicorn")
    + collect_submodules("server")
    + collect_submodules("app")
    + collect_submodules("playhouse")
    + [
        "webview",
        "webview.platforms.edgechromium",
        "webview.platforms.winforms",
        "pystray",
        "pystray._win32",
        "PIL",
        "PIL.Image",
        "PIL.ImageDraw",
        "clr",
        "peewee",
        "openpyxl",
        "pyotp",
        "qrcode",
        "pyzipper",
        "multipart",
        "anyio",
    ]
)

a = Analysis(
    ["desktop.py"],
    pathex=["."],
    binaries=[],
    datas=[
        ("web/dist", "web/dist"),   # 前端构建产物，server/main.py 按此路径托管
        ("logo.ico", "."),
        ("logo.png", "."),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "flet", "flet_desktop"],
    noarchive=False,
)

pyz = PYZ(a.pure)

# 单文件：binaries / datas 全部塞进 EXE，不再生成 COLLECT 目录
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon="logo.ico",
)
