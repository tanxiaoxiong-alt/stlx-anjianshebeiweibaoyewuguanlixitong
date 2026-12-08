# 安检设备维保业务管理系统

个人单机自用的维保业务台账与提醒工具（Python + Flet + Peewee + SQLite）。

## 功能概览

- **待办中心**（默认首页）：统计看板 + 聚合合同节点/异常/任务，可跳转处理、标记完成
- **合同管理**：合同台账、模板自动生成履约节点、付款/巡检/保养/培训四类节点、
  五种周期循环滚动、暂停/终止、日历视图、Excel 导入导出、打印/PDF
- **客户管理 / 设备台账**：档案维护、Excel 导入导出、附件管理
- **组织与人员**：区域、办事处、人员档案、人员调派留痕
- **异常管理 / 任务管理**：台账记录、状态跟踪、闹铃提醒、Excel 导入导出、
  附件管理（任务表格含附件数量列，行内“附件”按钮上传/打开/删除）
- **报销管理**：打印费用（合计自动计算）、印刷厂费用、其他费用三个页签；
  报销状态标记为已报销时自动记录报销时间；各页签均支持附件、Excel 导入导出、
  打印/PDF
- **快运管理**：日期、项目名称、物品内容、收货地址、快递单号、付款方式（自费/月结）、
  备注、状态（待处理/已处理）；支持附件、Excel 导入导出、打印/PDF
- **系统设置**：登录密码、数据库/备份加密密码、主题、待办阈值、编号规则、
  自动备份与恢复、开机启动、托盘常驻

## 运行

```bash
pip install -r requirements.txt
python run.py
```

- 登录初始密码：`123456`（可在"系统设置 → 通用设置"中修改）
- 数据库/备份加密密码：`Nas1584131421`（可在"系统设置"中修改，用于备份 zip 加密）

## 网页版（浏览器访问，与 Win 桌面版并存）

```bash
python run_web.py          # 默认 0.0.0.0:8550，局域网内任意设备的浏览器可用
./启动网页版.sh            # Linux/macOS 启动脚本
```

- 同一套代码、同一份数据（`data/vms.db`），桌面版与网页版可同时运行，
  数据库已启用 WAL + busy_timeout，两端同时读写不会锁库
- Excel 导入/导出、打印/PDF、附件在网页版均为**浏览器下载**
- 系统设置中「开机自动启动」「托盘常驻」仅桌面版可用，网页版自动置灰
- 环境变量：`VMS_WEB_HOST`（监听地址，默认 0.0.0.0）、`VMS_WEB_PORT`（端口，
  默认 8550）、`VMS_APP_ROOT`（数据根目录，用于与打包后的 exe 共用数据）

## Linux 部署（网页版）

```bash
# 1. 安装 Python 3.10+
sudo apt update && sudo apt install -y python3 python3-venv git

# 2. 获取代码并创建虚拟环境
cd /opt && sudo git clone <仓库地址> vms && cd vms && sudo chown -R $USER:$USER .
python3 -m venv .venv && source .venv/bin/activate

# 3. 安装依赖（纯服务器无需 flet-desktop/pystray/pillow/pyinstaller，可删后安装）
pip install -r requirements.txt

# 4. 启动
python3 run_web.py
```

用 systemd 常驻（可选）：

```ini
# /etc/systemd/system/vms-web.service
[Unit]
Description=VMS Web
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/vms
Environment=VMS_WEB_HOST=0.0.0.0
Environment=VMS_WEB_PORT=8550
ExecStart=/opt/vms/.venv/bin/python /opt/vms/run_web.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now vms-web
sudo ufw allow 8550/tcp        # 或 firewall-cmd --add-port=8550/tcp --permanent
```

经 Nginx 反向代理对外（建议上 HTTPS；Flet 网页版走 WebSocket，必须放行 Upgrade）：

```nginx
server {
    listen 443 ssl;
    server_name vms.example.com;                 # 换成你的域名
    # ssl_certificate     /etc/nginx/cert/vms.example.com.pem;
    # ssl_certificate_key /etc/nginx/cert/vms.example.com.key;

    location / {
        proxy_pass http://127.0.0.1:8550;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;  # WebSocket 必需
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_read_timeout 86400;
    }
}
```

> 安全提示：登录仅有 6 位动态码，强度有限。暴露公网前请至少做到：
> 不直接映射 8550 端口（只走 Nginx HTTPS）、修改初始登录密码、备份加密密码。

## 打包为 Windows exe

```bash
pyinstaller -F -w -n 安检维保业务管理系统 run.py
```

打包后将 exe 放到任意目录运行，`data/`、`attachments/`、`backups/` 目录会在 exe
同级自动创建。

## 目录结构

```
run.py                 程序入口
database/schema.sql    数据库表结构（参考文档）
app/
  models.py            Peewee 数据模型（建表与初始数据）
  main.py              登录、导航、全局搜索、提醒与托盘
  services/            编号/日志/节点循环/待办聚合/备份/提醒/全局搜索
  ui/                  各业务视图与通用 CRUD 组件
  utils/               开机自启动等
data/vms.db            SQLite 数据库（运行时生成）
attachments/           附件存储（运行时生成）
backups/               默认备份目录（运行时生成）
```
