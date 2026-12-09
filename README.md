# 安检设备维保业务管理系统

个人单机自用的维保业务台账与提醒系统。

**技术栈**：FastAPI + Vue 3 + Element Plus + AG Grid + Peewee + SQLite

## 目录结构

```
server/          FastAPI 后端
  main.py        应用入口、鉴权中间件、前端静态托管
  api.py         通用 CRUD（导入/导出/打印/附件/标记）
  auth.py        动态口令登录、会话
  business.py    合同节点、报销统计、异常解析、待办、提醒
  features.py    搜索、日志、备份、自定义字段、选项
  settings_api.py 系统设置（通用/密码/提醒/WebDAV）
  schema.py      模块与字段注册表（列表列、表单、导入导出）
  scheduler.py   WebDAV 周期自动备份
app/             数据模型与业务服务（被 server 复用）
  models.py      Peewee 模型与建表
  paths.py       数据目录（data / attachments / backups）
  services/      合同计划、备份、提醒、搜索、待办、自定义字段
  utils/         开机自启等系统集成
web/             Vue 3 前端（构建产物 web/dist）
desktop.py       桌面模式：内置服务 + WebView 窗口
run_server.py    只启动后端服务
data/            vms.db（运行后生成）
attachments/     附件文件
backups/         备份文件
```

## 运行（开发）

```bash
pip install -r requirements.txt
cd web && npm install && npm run build && cd ..
python run_server.py                 # http://127.0.0.1:8600
python run_server.py --host 0.0.0.0  # 局域网访问
```

也可以双击 `start_web.bat`。

- 登录初始密码：`123456`（系统设置 → 登录密码 中修改）
- 数据库/备份加密密码：`Nas1584131421`（系统设置 → WebDAV/备份 中修改）

## 桌面模式

```bash
pip install pywebview
python desktop.py
```

窗口内嵌本机服务（127.0.0.1:8600），数据目录可执行文件同级的 `data/`。

## 打包 exe

```bat
build.bat
```

1. 构建前端（`web/dist`）
2. PyInstaller 按 `build.spec` 打包

产物：`dist\VMS_Web\VMS_Web.exe`（单目录）。首次运行会在 exe 同级创建 `data/`、`attachments/`、`backups/`。

**exe 的数据目录是它自己所在文件夹**，与源码运行的 `data/` 不是同一份。切换时把源码目录的 `data/`、`attachments/`、`backups/` 复制到 `dist\VMS_Web\` 下即可。

重新打包会清空 `dist`，若里面有 `dist\VMS_Web\data\vms.db`，`build.bat` 会先备份到 `backups\dist_data_backup\`。

启动异常看 `dist\VMS_Web\logs\desktop.log`。

只改前端时可单独跑 `build_web.bat`。

## 前端开发（热更新）

```bash
cd web
npm run dev        # http://127.0.0.1:5180，/api 代理到 8600
```

## 环境变量

| 变量 | 说明 |
|---|---|
| `VMS_APP_ROOT` | 数据根目录（默认项目根 / exe 所在目录） |
| `VMS_WEB_PORT` | 端口（`start_web.bat` 默认 8600） |

## 功能概览

- **待办中心**：统计卡筛选、聚合合同节点/异常/任务、标记完成、闹铃
- **合同管理**：台账 / 履约节点 / 日历三视图；按巡检、保养、培训频率自动生成节点并滚动下一期；回款期次；暂停、终止
- **客户管理 / 设备台账**：档案维护、Excel 导入导出、附件
- **组织与人员**：区域、办事处、人员、调派留痕
- **异常管理**：粘贴文本自动解析填充、状态流转、完成时间自动记录
- **任务管理**：台账、提醒、附件
- **报销管理**：打印费用 / 印刷厂费用 / 其他费用；统计卡、项目维度汇总、批量报销、印刷编号联动
- **快运管理**：快递台账、状态跟踪
- **操作日志**：筛选、导出、按天数清理
- **系统设置**：通用、登录密码（动态口令 + 二维码）、待办提醒、WebDAV 备份、自定义字段、关于
