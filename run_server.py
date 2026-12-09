"""启动 FastAPI 后端（新架构）。

用法：
    python run_server.py                # http://127.0.0.1:8600
    python run_server.py --host 0.0.0.0 --port 8600   # 局域网访问
"""
import argparse

import uvicorn

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8600)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    uvicorn.run("server.main:app", host=args.host, port=args.port,
                reload=args.reload)
