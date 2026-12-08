"""数据备份与恢复（加密 zip 打包数据库 + 附件目录，支持 WebDAV 上传下载）"""
import base64
import datetime
import os
import shutil
import urllib.error
import urllib.request
import zipfile

from app.models import SysConfig
from app.paths import ATTACH_DIR, BACKUP_DIR_DEFAULT, DB_PATH
from app.services.helpers import log_op


def backup_dir() -> str:
    d = SysConfig.get_value("backup.dir", "") or BACKUP_DIR_DEFAULT
    os.makedirs(d, exist_ok=True)
    return d


def db_password() -> str:
    return SysConfig.get_value("app.db_password", "")


def _checkpoint_wal():
    """WAL 检查点：把 -wal 中已提交的数据合并回主库，保证 zip 拷到完整数据

    Win 桌面版与网页版并存时，任一方刚写入的数据可能还在 -wal 文件里；
    zip 只拷贝 vms.db 主文件，不检查点就会丢掉这部分最新记录。
    失败不阻塞备份（老库非 WAL 模式时该 pragma 无害）。
    """
    try:
        import sqlite3
        conn = sqlite3.connect(DB_PATH, timeout=5)
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            conn.close()
    except Exception:
        pass


def do_backup() -> str:
    """打包数据库与附件到备份目录，时间戳命名；有密码时加密"""
    target_dir = backup_dir()
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(target_dir, f"vms_backup_{ts}.zip")
    pwd = db_password().encode("utf-8") if db_password() else None

    _checkpoint_wal()

    if pwd:
        import pyzipper
        with pyzipper.AESZipFile(path, "w", compression=pyzipper.ZIP_DEFLATED,
                                 encryption=pyzipper.WZ_AES) as zf:
            zf.setpassword(pwd)
            zf.write(DB_PATH, "data/vms.db")
            _add_attachments(zf)
    else:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(DB_PATH, "data/vms.db")
            _add_attachments(zf)

    SysConfig.set_value("backup.last_time", datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    _cleanup_old()
    log_op("settings", "backup", detail=f"备份至 {path}")
    return path


def _add_attachments(zf):
    if os.path.isdir(ATTACH_DIR):
        for root, _dirs, files in os.walk(ATTACH_DIR):
            for f in files:
                full = os.path.join(root, f)
                rel = os.path.relpath(full, os.path.dirname(ATTACH_DIR))
                zf.write(full, rel)


def list_backups() -> list:
    d = backup_dir()
    return sorted([f for f in os.listdir(d) if f.endswith(".zip")], reverse=True)


def _restore_from_zip_path(path: str) -> bool:
    """从指定 zip 路径还原数据库与附件"""
    pwd = db_password().encode("utf-8") if db_password() else None
    if pwd:
        import pyzipper
        opener = pyzipper.AESZipFile(path, "r")
        opener.setpassword(pwd)
    else:
        opener = zipfile.ZipFile(path, "r")

    try:
        with opener as zf:
            names = zf.namelist()
            if "data/vms.db" not in names:
                raise ValueError("备份文件中缺少数据库")
            # 先写临时文件再替换，避免还原失败破坏现有数据
            tmp_db = DB_PATH + ".restore"
            with zf.open("data/vms.db") as src, open(tmp_db, "wb") as dst:
                shutil.copyfileobj(src, dst)
            for name in names:
                if name.startswith("attachments/"):
                    rel = name[len("attachments/"):]
                    if not rel:
                        continue
                    dest = os.path.join(os.path.dirname(ATTACH_DIR), name)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with zf.open(name) as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        shutil.move(tmp_db, DB_PATH)
        return True
    finally:
        if os.path.exists(DB_PATH + ".restore"):
            try:
                os.remove(DB_PATH + ".restore")
            except OSError:
                pass


def restore_backup(filename: str) -> bool:
    """从备份目录还原数据库与附件"""
    path = os.path.join(backup_dir(), filename)
    ok = _restore_from_zip_path(path)
    if ok:
        log_op("settings", "restore", detail=f"从 {filename} 还原")
    return ok


def restore_backup_from_path(path: str) -> bool:
    """从指定 zip 文件路径还原数据库与附件"""
    ok = _restore_from_zip_path(path)
    if ok:
        log_op("settings", "restore", detail=f"从 {path} 还原")
    return ok


def _cleanup_old():
    """自动备份保留份数清理"""
    keep = int(SysConfig.get_value("backup.keep_count", "10") or 10)
    files = list_backups()
    for old in files[keep:]:
        try:
            os.remove(os.path.join(backup_dir(), old))
        except OSError:
            pass


def auto_backup_due() -> bool:
    """按周期判断是否需要自动备份"""
    if SysConfig.get_value("backup.auto_enabled", "0") != "1":
        return False
    last = SysConfig.get_value("backup.last_time", "")
    if not last:
        return True
    last_dt = datetime.datetime.strptime(last, "%Y-%m-%d %H:%M")
    now = datetime.datetime.now()
    if SysConfig.get_value("backup.auto_cycle", "daily") == "weekly":
        return (now - last_dt).days >= 7
    return now.date() > last_dt.date()


# ---------------- WebDAV ----------------

def _webdav_auth(user: str, pwd: str) -> str:
    token = base64.b64encode(f"{user}:{pwd}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def _webdav_request(method: str, addr: str, user: str, pwd: str,
                    path: str = "", data: bytes = None,
                    extra_headers: dict = None):
    """发送 WebDAV 请求，addr 应不带尾部斜杠，path 以 / 开头

    WebDAV PROPFIND 常返回 207 Multi-Status，urllib 会把其当作错误；
    这里对 207 不抛异常，直接返回响应对象供调用方读取 body。
    """
    url = addr.rstrip("/") + path
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", _webdav_auth(user, pwd))
    if extra_headers:
        for k, v in extra_headers.items():
            req.add_header(k, v)
    try:
        return urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as ex:
        if ex.code == 207:
            return ex
        raise


def webdav_test(addr: str, user: str, pwd: str) -> str:
    """测试 WebDAV 连接，成功返回服务器响应摘要，失败抛异常"""
    if not addr or not user:
        raise ValueError("地址和帐号不能为空")
    try:
        resp = _webdav_request("PROPFIND", addr, user, pwd, path="/",
                               extra_headers={"Depth": "0"})
        body = resp.read(200).decode("utf-8", errors="ignore")
        resp.close()
        status = getattr(resp, 'status', getattr(resp, 'code', 0))
        return f"连接成功（HTTP {status}）"
    except urllib.error.HTTPError as ex:
        raise RuntimeError(f"HTTP {ex.code}: {ex.read().decode('utf-8', errors='ignore')[:200]}")
    except Exception as ex:
        raise RuntimeError(f"连接失败：{ex}")


def _ensure_remote_folder(addr: str, user: str, pwd: str, folder: str):
    """确保远程文件夹存在（逐级 MKCOL）"""
    folder = folder.strip("/")
    if not folder:
        return
    parts = folder.split("/")
    cur = ""
    for part in parts:
        cur = f"{cur}/{part}" if cur else f"/{part}"
        try:
            _webdav_request("MKCOL", addr, user, pwd, path=cur)
        except urllib.error.HTTPError as ex:
            if ex.code not in (405,):  # 405 表示已存在
                raise


def webdav_upload(local_path: str, addr: str, user: str, pwd: str,
                  remote_folder: str, remote_name: str = None) -> str:
    """将本地文件上传到 WebDAV 远程文件夹，返回远程文件完整路径"""
    if not os.path.isfile(local_path):
        raise FileNotFoundError(f"本地文件不存在：{local_path}")
    remote_name = remote_name or os.path.basename(local_path)
    _ensure_remote_folder(addr, user, pwd, remote_folder)
    remote_path = f"{remote_folder.rstrip('/')}/{remote_name}"
    with open(local_path, "rb") as f:
        data = f.read()
    try:
        _webdav_request("PUT", addr, user, pwd, path=remote_path, data=data)
    except urllib.error.HTTPError as ex:
        raise RuntimeError(f"上传失败 HTTP {ex.code}: {ex.read().decode('utf-8', errors='ignore')[:200]}")
    return remote_path


def webdav_list(addr: str, user: str, pwd: str, remote_folder: str) -> list:
    """列出远程文件夹下的文件名（仅文件，不含文件夹和回收站）"""
    import re
    import xml.etree.ElementTree as ET

    try:
        resp = _webdav_request("PROPFIND", addr, user, pwd,
                               path=f"/{remote_folder.strip('/')}",
                               extra_headers={"Depth": "1"})
        body = resp.read().decode("utf-8", errors="ignore")
        try:
            resp.close()
        except Exception:
            pass
    except urllib.error.HTTPError as ex:
        if ex.code == 404:
            return []
        raise RuntimeError(f"列出失败 HTTP {ex.code}")

    # WebDAV 响应使用 DAV: 命名空间，用 ElementTree 解析最可靠
    try:
        root = ET.fromstring(body)
    except ET.ParseError as ex:
        raise RuntimeError(f"解析服务器响应失败：{ex}")

    # 逐个 response 元素解析，区分文件与文件夹（collection 表示目录）
    DAV = "{DAV:}"
    result = []
    responses = root.findall(f".//{DAV}response")
    for resp_el in responses:
        href_el = resp_el.find(f"{DAV}href")
        if href_el is None:
            continue
        href = (href_el.text or "").strip()
        if not href:
            continue
        # 判断是否为文件夹（collection 在 resourcetype 下）
        is_folder = False
        propstat = resp_el.find(f"{DAV}propstat")
        if propstat is not None:
            prop = propstat.find(f"{DAV}prop")
            if prop is not None:
                resourcetype = prop.find(f"{DAV}resourcetype")
                if resourcetype is not None and resourcetype.find(f"{DAV}collection") is not None:
                    is_folder = True
        if is_folder:
            continue  # 跳过文件夹
        fname = href.rstrip("/").split("/")[-1]
        if not fname or fname in (".", ".."):
            continue
        # 过滤回收站目录
        if re.match(r"^%23?recycle", fname, re.IGNORECASE):
            continue
        result.append(fname)

    if not result:
        preview = body[:300].replace("\n", " ")
        raise RuntimeError(
            f"未解析到远程文件列表。原始响应：{preview}")
    return result


def webdav_download(addr: str, user: str, pwd: str, remote_folder: str,
                    remote_name: str, local_path: str) -> str:
    """从 WebDAV 下载文件到本地，返回本地路径"""
    remote_path = f"{remote_folder.rstrip('/')}/{remote_name}"
    try:
        resp = _webdav_request("GET", addr, user, pwd, path=remote_path)
        with open(local_path, "wb") as f:
            shutil.copyfileobj(resp, f)
        resp.close()
    except urllib.error.HTTPError as ex:
        raise RuntimeError(f"下载失败 HTTP {ex.code}")
    return local_path


def webdav_auto_upload() -> str:
    """自动备份并上传到 WebDAV（供启动/定时调用）"""
    if SysConfig.get_value("webdav.enabled", "0") != "1":
        return ""
    addr = SysConfig.get_value("webdav.addr", "")
    user = SysConfig.get_value("webdav.user", "")
    pwd = SysConfig.get_value("webdav.pwd", "")
    folder = SysConfig.get_value("webdav.folder", "/备份")
    cycle = SysConfig.get_value("webdav.cycle", "daily")
    last = SysConfig.get_value("webdav.last_upload", "")
    now = datetime.datetime.now()
    due = False
    if not last:
        due = True
    else:
        last_dt = datetime.datetime.strptime(last, "%Y-%m-%d %H:%M")
        if cycle == "daily":
            due = now.date() > last_dt.date()
        elif cycle == "weekly":
            due = (now - last_dt).days >= 7
        elif cycle == "monthly":
            due = now.month != last_dt.month or now.year != last_dt.year
    if not due:
        return ""
    # 先本地备份
    local_path = do_backup()
    # 再上传到 WebDAV
    remote_name = os.path.basename(local_path)
    webdav_upload(local_path, addr, user, pwd, folder, remote_name)
    SysConfig.set_value("webdav.last_upload",
                        now.strftime("%Y-%m-%d %H:%M"))
    log_op("settings", "webdav_upload", detail=f"自动上传 {remote_name} 到 WebDAV")
    return local_path
