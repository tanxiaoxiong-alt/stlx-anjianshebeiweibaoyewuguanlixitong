"""通用工具：密码哈希、编号生成、操作日志、周期日期计算、Excel 导入导出、打印"""
import datetime
import hashlib
import io
import os
import tempfile
import webbrowser
from typing import Optional

import openpyxl
import pyotp
from playhouse.shortcuts import model_to_dict

from app.models import NumberRule, OperationLog, SysConfig, db

APP_VERSION = "V1.0"


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def verify_totp(secret: str, code: str) -> bool:
    """验证 Authenticator 动态验证码（TOTP，6 位数字，30 秒一换）"""
    if not secret or not code:
        return False
    try:
        return pyotp.TOTP(secret.strip()).verify(code.strip())
    except Exception:
        return False


def current_totp(secret: str) -> str:
    """生成当前时刻的 TOTP 动态验证码（仅用于调试/显示）"""
    if not secret:
        return ""
    return pyotp.TOTP(secret.strip()).now()


def _get_encryption_password() -> str:
    """获取加密主密码（基于 app.db_password）"""
    pw = SysConfig.get_value("app.db_password", "Nas1584131421")
    return pw or "Nas1584131421"


def encrypt_secret(plaintext: str) -> str:
    """对称加密密钥，避免数据库明文存储"""
    import base64, hashlib
    pw = _get_encryption_password()
    key = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'),
                              b"anxian_weibaotw_salt", 100000, 32)
    data = plaintext.encode('utf-8')
    encrypted = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
    return base64.b64encode(encrypted).decode('ascii')


# 密钥解密缓存：PBKDF2 10 万次迭代约 200ms，每次打开系统设置都重算
# 是明显的卡顿来源。缓存键含加密密码，改密码后自然失效。
_SECRET_CACHE = {}


def decrypt_secret(ciphertext: str) -> str:
    """解密密钥（兼容旧数据库中的明文密钥）"""
    if not ciphertext:
        return ""
    try:
        pw = _get_encryption_password()
    except Exception:
        return ciphertext
    cache_key = (pw, ciphertext)
    if cache_key in _SECRET_CACHE:
        return _SECRET_CACHE[cache_key]
    import base64, hashlib
    # 先尝试作为加密文本解密
    try:
        key = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'),
                                  b"anxian_weibaotw_salt", 100000, 32)
        data = base64.b64decode(ciphertext.encode('ascii'))
        decrypted = bytes(b ^ key[i % len(key)] for i, b in enumerate(data))
        result = decrypted.decode('utf-8')
        # 解密成功，验证是否为有效基础32编码（TOTP 密钥特征）
        import pyotp
        pyotp.TOTP(result).now()  # 若抛异常说明不是合法密钥，可能是明文
    except Exception:
        # 解密失败或内容不是合法 TOTP 密钥，当作明文返回（兼容旧数据库）
        result = ciphertext
    _SECRET_CACHE[cache_key] = result
    return result


def gen_random_totp_secret() -> str:
    """生成随机基础32编码 TOTP 密钥（160 bits，兼容 Authenticator）"""
    import base64, os
    raw = os.urandom(20)
    return base64.b32encode(raw).decode('ascii')


def gen_totp_qr(secret: str, issuer: str = "安检维保业务管理系统",
                account: str = "admin") -> str:
    """生成 TOTP 扫码二维码图片，返回 PNG 文件路径"""
    import qrcode
    uri = pyotp.TOTP(secret.strip()).provisioning_uri(
        name=account, issuer_name=issuer)
    img = qrcode.make(uri)
    path = os.path.join(tempfile.gettempdir(), f"totp_qr_{secret[:8]}.png")
    img.save(path)
    return path


def gen_code(biz_type: str) -> str:
    """前缀 + 日期 + 流水号 自动编号"""
    rule = NumberRule.get_or_none(NumberRule.biz_type == biz_type)
    if not rule:
        rule = NumberRule.create(biz_type=biz_type, prefix=biz_type[:2].upper())
    with db.atomic():
        rule.current_seq = (rule.current_seq or 0) + 1
        rule.save()
    today = datetime.date.today()
    date_part = today.strftime("%Y%m%d") if rule.date_format.upper() == "YYYYMMDD" \
        else today.strftime("%y%m")
    return f"{rule.prefix}{date_part}{rule.current_seq:04d}"


# 全局数据版本号：写操作后递增。导航切回缓存视图时，只有版本变化才重新
# 渲染，避免「数据没动却每次切页都查库重绘」。
_DATA_REVISION = 0


def data_revision() -> int:
    return _DATA_REVISION


def mark_data_changed():
    global _DATA_REVISION
    _DATA_REVISION += 1


def log_op(module: str, action: str, biz_type: str = "", biz_id=None, detail: str = ""):
    OperationLog.create(module=module, action=action, biz_type=biz_type,
                        biz_id=biz_id, detail=detail)
    mark_data_changed()


def get_setting(key: str, default: str = "") -> str:
    return SysConfig.get_value(key, default)


def set_setting(key: str, value: str, remark: str = ""):
    SysConfig.set_value(key, str(value), remark)
    mark_data_changed()


# ---------- 列表分页 ----------
PAGE_SIZE_KEY = "list.page_size"
PAGE_SIZE_DEFAULT = 50
PAGE_SIZE_MIN = 5
PAGE_SIZE_MAX = 1000


def get_page_size() -> int:
    """列表每页显示条数：取 SysConfig 配置（5~1000），缺省/非法值回退默认 50"""
    raw = str(SysConfig.get_value(PAGE_SIZE_KEY, str(PAGE_SIZE_DEFAULT))).strip()
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return PAGE_SIZE_DEFAULT
    return n if PAGE_SIZE_MIN <= n <= PAGE_SIZE_MAX else PAGE_SIZE_DEFAULT


# ---------- 列宽自适应 ----------
CHROME_W = 130


def avail_width(page) -> int:
    """列表容器可用宽度 = 窗口宽 - 侧边栏/分隔线/内边距等固定占用"""
    w = 0
    try:
        w = int(getattr(page.window, "width", 0) or 0)
    except Exception:
        w = 0
    if w <= 0:
        w = 1280
    return max(320, w - CHROME_W)


def fit_widths(page, weights: list, reserved: int = 0) -> list:
    """把可用宽度按权重顺序分配给每一列，保证总宽不超出容器宽度"""
    if not weights:
        return []
    budget = max(160, avail_width(page) - reserved - 24)
    total = sum(weights)
    return [max(48, int(budget * w / total)) for w in weights]


# ---------- 周期日期计算 ----------
def month_add(d: datetime.date, n: int) -> datetime.date:
    total = d.month - 1 + n
    year = d.year + total // 12
    month = total % 12 + 1
    day = min(d.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
                      else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return datetime.date(year, month, day)


def next_cycle_date(d: datetime.date, cycle: str) -> datetime.date:
    if cycle == "weekly":
        return d + datetime.timedelta(days=7)
    if cycle == "monthly":
        return month_add(d, 1)
    if cycle == "quarterly":
        return month_add(d, 3)
    if cycle == "half_year":
        return month_add(d, 6)
    if cycle == "yearly":
        return month_add(d, 12)
    return d


def fmt_date(v) -> str:
    if not v:
        return ""
    if isinstance(v, (datetime.date, datetime.datetime)):
        fmt = "%Y-%m-%d %H:%M" if isinstance(v, datetime.datetime) and \
            (v.hour or v.minute) else "%Y-%m-%d"
        return v.strftime(fmt)
    return str(v)


def days_until(d: datetime.date) -> int:
    return (d - datetime.date.today()).days


# ---------- Excel 导出 ----------
def export_excel_bytes(headers: list, rows: list) -> bytes:
    """在内存中生成 xlsx 字节流（网页版下载/桌面版共用）"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "导出数据"
    ws.append(headers)
    for row in rows:
        ws.append([fmt_date(c) if isinstance(c, (datetime.date, datetime.datetime)) else c
                   for c in row])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_excel(path: str, headers: list, rows: list) -> str:
    print(f"[EXPORT] path={path}, headers={headers}, rows={len(rows)}")
    data = export_excel_bytes(headers, rows)
    if not data:
        raise RuntimeError("Excel 生成结果为空")
    with open(path, "wb") as f:
        f.write(data)
    size = os.path.getsize(path)
    print(f"[EXPORT] saved size={size}")
    if size == 0:
        raise RuntimeError(f"Excel 文件保存后大小为 0：{path}")
    return path


def export_print_html_bytes(title: str, headers: list, rows: list) -> bytes:
    """内存中生成可打印 HTML 字节流（网页版下载后打印/另存 PDF）"""
    th = "".join(f"<th>{h}</th>" for h in headers)
    trs = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{title}</title>
<style>body{{font-family:'Microsoft YaHei';padding:24px}}h2{{text-align:center}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{border:1px solid #666;padding:6px 8px}}th{{background:#eee}}</style></head>
<body><h2>{title}</h2><table><tr>{th}</tr>{trs}</table>
<p style="text-align:right;font-size:12px">导出时间：{datetime.datetime.now():%Y-%m-%d %H:%M}</p>
<script>window.onload=()=>window.print()</script></body></html>"""
    return html.encode("utf-8")


def export_print_html(title: str, headers: list, rows: list) -> str:
    """生成可打印 HTML 并用默认浏览器打开（桌面版专用）"""
    safe_title = "".join("_" if ch in r'\/:*?"<>|' else ch for ch in title)
    path = os.path.join(tempfile.gettempdir(), f"{safe_title}.html")
    with open(path, "wb") as f:
        f.write(export_print_html_bytes(title, headers, rows))
    webbrowser.open(f"file:///{path}")
    return path


def model_values(instance, keys: list, formatters: Optional[dict] = None) -> list:
    """按字段 key 列表取值，外键解析为其 __str__，并应用可选的 formatter"""
    formatters = formatters or {}
    vals = []
    for k in keys:
        v = getattr(instance, k, "")
        if hasattr(v, "__str__") and not isinstance(v, (str, int, float, datetime.date,
                                                        datetime.datetime, type(None))):
            v = str(v)
        fmt = formatters.get(k)
        if fmt:
            v = fmt(instance)
        vals.append(v)
    return vals
