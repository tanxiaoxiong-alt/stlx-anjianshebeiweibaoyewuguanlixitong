# -*- mode: python ; coding: utf-8 -*-
import glob as _glob
import os as _os

block_cipher = None

_SHADCN_DIR = (r"C:\Users\Administrator\AppData\Local\Programs\Python\Python311"
               r"\Lib\site-packages\flet_shadcn_ui")

a = Analysis(
    ["run.py"],
    pathex=["."],
    binaries=[],
    datas=[
        ("logo.ico", "."),
        ("logo.png", "."),
        ("logo", "logo"),
        ("attachments", "attachments"),
        ("data", "data"),
        ("database", "database"),
        # Flet 运行时需要的图标数据文件（PyInstaller 不会自动打包）
        (r"C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\site-packages\flet\controls\material\icons.json",
         "flet/controls/material"),
        (r"C:\Users\Administrator\AppData\Local\Programs\Python\Python311\Lib\site-packages\flet\controls\cupertino\cupertino_icons.json",
         "flet/controls/cupertino"),
        # flet_shadcn_ui：widgets.py 的可搜索下拉用到 LucideIcons，
        # lucide_icons.py 运行时按 __file__ 同目录读取 lucide_icons.json，
        # 不手动打包会在使用可搜索下拉时报
        # [Errno 2] No such file or directory: .../_MEIxxx/flet_shadcn_ui/lucide_icons.json
        *[(_p, "flet_shadcn_ui") for _p in _glob.glob(
            _os.path.join(_SHADCN_DIR, "*.json"))],
    ],
    hiddenimports=[
        "flet",
        "flet_desktop",
        "peewee",
        "openpyxl",
        "pyzipper",
        "pystray",
        "PIL",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="安检维保业务管理系统",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="logo.ico",
)
