# UESTC 电费监控

> [!NOTE]
> 本项目基于 [@richard297779](https://github.com/richard297779) 的 [richard297779/UESTC-Energyfy](https://github.com/richard297779/UESTC-Energyfy) 重构而来，保留原始提交历史与 MIT 许可。

电子科技大学「云中成电」宿舍电费监控工具：定时查询寝室剩余电费与电量，提供趋势估算与低余额多渠道告警，避免欠费自动断电。

`v0.2.0` 采用 **系统托盘 + 本地 Web 面板 + SQLite 历史分析** 的轻量零依赖前端架构（纯 Python 标准库提供 HTTP/SSE 服务，无 Node 构建链与外网 CDN 依赖），既可托盘常驻倒计时，也支持在面板内 **一键注册系统定时任务（零后台常驻）**。

---

## 核心特性

- **本地 Web 控制面板 + 系统托盘**
  - 单页卡片式本地面板，基于 `ThreadingHTTPServer` + SSE 实时推送状态、倒计时与运行日志，支持亮/暗色主题切换（`🌓`）。
  - 托盘菜单支持 `打开控制面板`、`立即检查`、`开始监控` / `停止监控`、`打开配置目录`、`退出`；无桌面环境时自动降级为纯 Web 模式。
- **浏览器登录 + 纯 Cookie 静默续期 + 过期推送提醒**
  - **免存密码**：无需在本地填写或保存统一身份认证密码，通过本地 CDP 调试端口拉起本机 Edge / Chrome / Chromium，在弹出窗口中手动完成登录、图形验证码或二次认证，自动捕获 `*.uestc.edu.cn` 会话 Cookie 并加密存储。
  - **静默续期与过期告警**：门户 Cookie 过期但 CAS 会话仍有效时自动纯 Cookie 静默续期；若会话彻底过期，则在面板标记「登录已过期」并通过已配置通知渠道推送提醒（遵循重复提醒间隔，避免刷屏）。
- **电费趋势图与耗电估算**
  - 每次查询自动落库至 `data/history.db`（SQLite WAL 模式），提供 `24h` / `7天` / `30天` / `全部` 视图与「余额（元）/ 电量（度）」双模式切换。
  - 自动识别并剔除充值跳变，展示带阈值虚线与充值绿点标记的趋势折线图、近 14 日每日消耗柱状图，估算近 7 日日均耗电、预计可用天数与预计触发告警天数，并支持导出 UTF-8 BOM CSV。
- **双模式定时监控**
  - **托盘常驻模式**：按间隔在后台持续倒计时轮询。
  - **零常驻模式（系统定时任务）**：一键注册/取消 Windows 计划任务（支持按分钟 / 小时 / 天配置单一任务，通过任务 XML 默认开启「错过自动补执行」「仅在网络连接可用时启动」「电池供电可用」与无黑框静默执行），关闭程序后依然按间隔自动查询与推送。
- **多渠道告警与本地安全存储**
  - 内置 5 种通知渠道：**Server酱**（自动适配 `SCT...` 与 `sctp...t` 接口）、**PushPlus 推送加**（支持个人与群组编码）、**企业微信群机器人**（支持完整 Webhook URL 或仅填 `key`）、**通用 Webhook**（支持 `POST`/`PUT`、自定义请求头与 `{title}`/`{body}` JSON 模板）以及 **通用 SMTP 邮件**（默认附带 QQ 邮箱模板，支持 SSL/STARTTLS 与逗号分隔多收件人）。
  - SendKey、PushPlus Token、Webhook URL、自定义请求头、SMTP 授权码及会话 Cookie 均通过 Windows DPAPI 加密并收紧文件 ACL。
  - 本地 Web 服务仅监听 `127.0.0.1`，启用 `Host` 校验（`127.0.0.1` / `localhost`）与随机会话令牌（`X-Session-Token` / `?token=`），接口返回的敏感字段全程脱敏。

---

## 工作原理

1. **建立与复用会话**：通过「浏览器登录」捕获 `*.uestc.edu.cn` 会话 Cookie（含 `cookie_vjuid_portal_login` 与 CAS 会话）并加密缓存在 `data/state.json`；门户会话失效时优先用已有 CAS Cookie 静默续期，彻底过期时通过已配置渠道推送过期提醒。
2. **查询并落库**：请求 `https://online.uestc.edu.cn/site/bedroom`，读取剩余金额 `syje`、剩余电量 `sydl`、房间号与电表号（兼容签名代理降级响应与门户短时数据缺失自动退避重试），更新 `data/state.json` 并写入 `data/history.db`。
3. **阈值判断与冷却告警**：余额低于阈值且距离上次告警已超过重复提醒间隔时，向匹配的启用渠道发送告警；余额恢复至阈值以上时自动重置冷却状态。

---

## 快速上手

### 1. 下载与启动

- **仅支持 Windows 平台（推荐下载 Release 便携版）**：前往 [Releases](https://github.com/LGD0221/uestc-energy-monitor/releases) 下载 `uestc-energy-v<版本号>-windows-portable.zip`，解压到任意独立文件夹后双击运行 `uestc-energy.exe`（内嵌官方 Embeddable Python 运行时，无需本地安装 Python，几乎不触发杀软误报）。后续可在 Web 面板顶栏或托盘菜单点击 **「检查更新」**，直接从 GitHub Releases 一键下载并自动替换重启（完整保留 `config.json` 与 `data/`）。

双击（或无参数启动）后，程序会驻留系统托盘并在默认浏览器自动打开本地 Web 面板；同时在程序同级目录创建 `config.json` 与 `data/`。

### 2. 添加用户并完成首次登录

1. 在 **「用户列表」** 卡片点击 **「+ 添加用户」**，填写备注名后保存（学号可选，留空自动分配本地标识，无需填写统一身份认证密码）。
2. 点击该用户操作列的 **「浏览器登录」**，在弹出的 Edge / Chrome 窗口中手动完成登录、图形验证码或二次认证；进入「云中成电」后窗口自动关闭，程序会自动保存会话 Cookie 并立即查询一次电费。

### 3. 配置通知渠道

1. 首次启动默认预置了一个未启用的 `qqmail`（QQ 邮箱）渠道；在 **「通知渠道」** 卡片编辑并启用它，或点击 **「+ 添加渠道」** 新建以下任一类型：
   - **Server酱 (`serverchan`)**：填入 SendKey（`SCT...` 或 `sctp...t` 均可）。
   - **PushPlus 推送加 (`pushplus`)**：填入 Token；如需同时通知宿舍群，可额外填写群组编码 `topic`。
   - **企业微信群机器人 (`wecom`)**：填入群机器人的完整 Webhook URL 或仅填 `key`。
   - **通用 Webhook (`webhook`)**：填入目标 URL，可选设置 `POST` / `PUT`、自定义请求头 JSON 与请求体 JSON 模板（支持 `{title}` 和 `{body}` 占位符，留空默认发送 `{"title", "body", "content", "text"}`）。
   - **SMTP 邮件 (`email`)**：
     - **QQ 邮箱示例**：`smtpHost` 填 `smtp.qq.com`、`smtpPort` 填 `465`（SSL）、`username` 填发件邮箱、`authCode` 填在 QQ 邮箱「设置 → 账号」中生成的 SMTP 授权码。
     - **其他 SMTP / 多收件人**：可修改任意 `smtpHost` 与 `smtpPort`（非 `465` 端口自动走 STARTTLS）；`to` 留空默认发给自己，填多个邮箱时用逗号分隔。
2. 点击 **「测试推送」**，确认收到自检消息。

### 4. 选择监控方式

- **方式 A：托盘常驻** —— 点击面板顶部的 **「开始监控」**（或右键托盘图标选择「开始监控」），关闭浏览器标签页后程序会在后台托盘继续倒计时轮询。
- **方式 B：零常驻模式** —— 在 **「零常驻模式（系统定时任务）」** 卡片点击 **「一键注册定时任务」**，程序会向系统注册定时任务并在到达检查间隔时静默执行 `check`；即使完全退出托盘程序，定时检查与低余额告警依然有效。

---

## 常见问题与排障

### 打不开 / 双击没反应怎么办

1. **检查解压完整性**：请先将 `uestc-energy-v<版本号>-windows-portable.zip` 完整解压到独立文件夹（勿在压缩包预览窗口中直接双击），确保同级目录存在 `uestc-energy.exe`、`app/` 与 `runtime/`。
2. **排查日志**：启动异常堆栈记录在 `data/logs/startup.log`，日常运行日志记录在 `data/logs/app.log`。

### 会话过期怎么办

- 当门户会话过期但 CAS 会话仍有效时，程序会自动进行纯 Cookie 静默续期，无需人工介入。
- 当会话彻底过期时，程序会在面板将对应用户标记为「登录已过期」，并通过已启用的通知渠道推送提醒；此时在面板点击 **「浏览器登录」**（或执行 `uestc-energy login`）重新登录一次即可恢复。

---

## 命令行

源码运行（`python main.py ...` / `python -m uestc_energy ...`）与便携版启动器均支持以下子命令（下例以源码运行为例；便携版直接将 `python main.py` 替换为 `.\uestc-energy.exe` 即可）：

```bash
python main.py                              # 启动系统托盘并在默认浏览器打开本地 Web 面板
python main.py web [--port N] [--no-browser] [--dev]  # 仅启动本地 Web 面板（无托盘）
python main.py dev [--port N] [--no-browser]          # 开发热更新模式（默认端口 18420）
python main.py check [学号/备注...]          # 查询一次电费并记录历史/告警（系统定时任务默认调用）
python main.py login [学号/备注...]          # 弹出浏览器完成登录并保存会话
python main.py run                          # 前台持续轮询
python main.py notify                       # 向所有已启用的通知渠道发送自检消息
python main.py schedule [status|enable [间隔] [minute|hour|day]|disable]  # 管理本机系统定时任务（默认 status）
python main.py version                      # 查看版本号（亦支持 --version / -V）
python main.py help                         # 查看命令行帮助（亦支持 -h / --help）
```

---

## 从源码运行与打包

要求 Python `>= 3.10`。安装依赖并启动：

```bash
python -m pip install -r requirements.txt
python main.py
```

开发热更新模式（改 `src/uestc_energy/web/static/` 下前端资源浏览器秒刷；改 `main.py` 或 `src/uestc_energy/` 下 `.py` 文件自动重启后端并保持固定端口与会话令牌）：

```bash
python main.py dev
```

运行编译检查与单元测试：

```bash
python -m compileall -q src/uestc_energy main.py scripts/build_portable.py
python -m unittest discover -t . -s tests -v
```

构建 Windows 便携版（基于官方 Embeddable Python + 极简启动器，无需 PyInstaller 或额外 C 编译器，产物位于 `dist-portable/`）：

```bash
python scripts/build_portable.py --zip
```

推送 `v*` 标签后，GitHub Actions（`.github/workflows/build.yml`）会在 Windows 上自动完成编译检查、单元测试、便携版构建、冒烟测试并发布 Release（`uestc-energy-v<版本号>-windows-portable.zip`）。

---

## 配置文件与数据目录

`config.json` 与 `data/` 均位于程序同级目录（打包版为可执行文件所在目录；源码运行为仓库根目录）。如需升级版本、更换目录或迁移到新电脑，推荐直接在 Web 面板顶栏点击 **「数据迁移」** 一键导出/导入 `.zip` 迁移包（内置 `config.json`、`data/state.json` 与 SQLite 在线备份的 `data/history.db`，全程不含明文密钥；同机换目录或升级版本导入后 DPAPI 密钥与登录态可直接复用，换机导入后仅需补填渠道密钥并重新登录，历史记录会自动按时间去重合入）。

- **全局配置**：`intervalMinutes`（应用内轮询间隔，默认 `30`，最小 `1`）、`scheduleUnit`（定时任务单位：`minute` / `hour` / `day`，默认 `minute`）、`scheduleInterval`（定时任务间隔，默认 `30`）、`thresholdYuan`（默认 `10.0`）、`repeatNotifyHours`（默认 `12`，设为 `0` 表示每次超阈值均告警）、`channelTags`（默认 `[]`，全局默认推送渠道标签列表）。
- **用户项（`users[]`）**：`name`、`username`、`enabled`（默认 `true`），以及可选覆盖项 `thresholdYuan`、`channelTags`（旧配置中的 `password` / `fingerprint` 字段会被自动忽略）。
- **渠道项（`channels[]`）**：通用字段 `tag`、`type`（`serverchan` / `pushplus` / `wecom` / `webhook` / `email`）、`enabled`；各类型专属字段为：`serverchan`（`sendKey`）、`pushplus`（`token`、可选 `topic`）、`wecom`（`webhookUrl`）、`webhook`（`webhookUrl`、`method`、可选 `headers`、`bodyTemplate`）、`email`（`smtpHost`、`smtpPort`、`username`、`authCode`、`to`）。
- **运行时数据（`data/`）**：包含最新余额与加密会话快照 `data/state.json`、SQLite 历史库 `data/history.db` 以及日志 `data/logs/app.log`（1 MB × 3 滚动）与 `data/logs/startup.log`。从旧版本升级时，根目录遗留的 `state.json`、`app.log`、`startup.log` 会在首次运行时自动迁移入 `data/`。

---

## 项目结构

```text
uestc-energy-monitor/
├── main.py                      # 程序入口（挂载 src/，支持托盘/Web 与 CLI 子命令）
├── android/                     # 原生 Android 客户端（Kotlin + Jetpack Compose + 2×1 桌面小组件）
├── scripts/                     # Windows 便携版极简启动器源码与构建脚本
├── config.json                  # 用户配置（运行后生成于根目录）
├── pyproject.toml               # 项目元数据、src 包配置与 ruff 规范
├── requirements.txt             # 运行时依赖
├── data/                        # 运行时数据目录
│   ├── state.json               # 最新电费快照与加密会话 Cookie
│   ├── history.db               # SQLite 历史趋势数据库（WAL 模式）
│   └── logs/
│       ├── app.log              # 滚动运行日志
│       └── startup.log          # 启动诊断与异常日志
├── src/uestc_energy/
│   ├── core/                    # CAS 登录、电费 API、会话管理、CDP 浏览器登录、通知推送
│   ├── storage/                 # 数据模型、配置/状态读写、DPAPI 加密保护、历史统计、日志
│   ├── runtime/                 # 轮询告警、系统定时任务、系统托盘、热重载、CLI/App 入口
│   └── web/                     # 本地 REST/SSE 服务与 static/ 前端资源
└── tests/                       # 单元测试套件
```

---

## Android 客户端

本仓库 `android/` 目录提供了原生 Android 客户端（Kotlin + Jetpack Compose + Material 3，支持 Android 8.0+），完整复用本项目核心查询与静默续期逻辑，无需电脑常开：

- 内置 WebView 统一身份认证登录（免存密码 + 多寝室隔离 + Android Keystore 加密）；
- 基于 `WorkManager` 联网定时监测（无状态栏常驻通知），支持低余额/会话过期系统通知、夜间免打扰与 PushPlus / Server酱 / 企业微信 / Webhook 外部推送；
- 内置 SQLite 历史趋势折线图、12 日耗电柱状图、CSV 导出、氛围壁纸切换及 2×1 迷你桌面小组件。

详见 [android/README.md](android/README.md)。

---

## 已知限制

- 若学校调整统一身份认证页面或「云中成电」电费接口字段，需同步更新 `src/uestc_energy/core/auth.py` 与 `api.py`。
- 会话 Cookie 存在有效期；当纯 Cookie 静默续期无法恢复时，程序会通过已配置通知渠道推送过期提醒，需在面板点击 **「浏览器登录」** 重新续期。
- 门户住宿信息偶尔出现短时缺失，单次查询会自动指数退避重试 90 秒；若官网首页同样不显示电费卡片，需等待学校服务恢复。
- 本工具仅提供电费查询、耗电估算与告警通知，不涉及任何充值操作。

## 免责声明

本项目仅用于查询本人宿舍电费与学习交流，请勿用于批量扫描或他人账号。

## 致谢（Credits）

本项目的核心统一身份认证链路、电费接口兼容逻辑、双渠道告警及 DPAPI 本地安全存储均源自 [@richard297779](https://github.com/richard297779) 创建并维护的 [richard297779/UESTC-Energyfy](https://github.com/richard297779/UESTC-Energyfy)（`v0.1.0` – `v0.1.4`）。在此基础上，`v0.2.0` 完成了 `src/` 包结构重构，并新增本地 Web 控制面板、系统托盘、CDP 浏览器登录、SQLite 历史趋势分析与 Windows 系统定时任务。

## 许可证

本项目基于 [MIT License](LICENSE) 开源。
