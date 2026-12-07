"""安检维保业务管理系统 - 程序入口"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 单实例守卫：必须在 app.main 导入前完成，避免重复实例初始化数据库/托盘
from app.single_instance import ensure_single_instance

ensure_single_instance()

from app.main import main

if __name__ == "__main__":
    import flet as ft
    ft.run(main)