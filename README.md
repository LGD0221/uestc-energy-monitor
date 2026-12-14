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
- **双路径登录与图形验证码 / 二次认证支持**
  - **浏览器登录（推荐）**：通过本地 CDP 调试端口拉起本机 Edge / Chrome / Chromium，在弹出窗口中手动完成登录、图形验证码或二次认证，自动捕获 `*.uestc.edu.cn` 会话 Cookie 与浏览器指纹（`MULTIFACTOR_BROWSER_FINGERPRINT`）。
  - **面板内置二次认证**：使用学号密码登录若触发短信/邮箱验证，可直接点击用户行的 **「短信认证」**，在弹窗内发送短信或邮件验证码并勾选「信任此设备」。
- **电费趋势图与耗电估算**
  - 每次查询自动落库至 `data/history.db`（SQLite WAL 模式），提供 `24h` / `7天` / `30天` / `全部` 视图与「余额（元）/ 电量（度）」双模式切换。
  - 自动识别并剔除充值跳变，展示带阈值虚线与充值绿点标记的趋势折线图、近 14 日每日消耗柱状图，估算近 7 日日均耗电、预计可用天数与预计触发告警天数，并支持导出 UTF-8 BOM CSV。
- **双模式定时监控**
  - **托盘常驻模式**：按间隔在后台持续倒计时轮询。
  - **零常驻模式（系统定时任务）**：一键注册/取消系统级任务（Windows `schtasks` / Linux `crontab` / macOS `launchd`），关闭程序后依然按间隔静默查询与推送。
- **多渠道告警与本地安全存储**
  - 内置 **Server酱**（自动适配 `SCT...` 与 `sctp...t` 接口）与 **通用 SMTP 邮件**（默认附带 QQ 邮箱模板，支持 SSL/STARTTLS 与逗号分隔多收件人）。
  - 密码、SendKey、SMTP 授权码及会话 Cookie 在 Windows 下通过 DPAPI 加密并收紧文件 ACL，其他平台收紧文件权限至 `0600`。
  - 本地 Web 服务仅监听 `127.0.0.1`，启用 `Host` 校验（`127.0.0.1` / `localhost`）与随机会话令牌（`X-Session-Token` / `?token=`），接口返回的敏感字段全程脱敏。

---

## 工作原理

1. **建立与复用会话**：通过「浏览器登录」或学号密码直连统一身份认证（CAS）获取门户会话 `cookie_vjuid_portal_login`，加密缓存在 `data/state.json`，后续查询直接复用，无需每次重新登录。
2. **查询并落库**：请求 `https://online.uestc.edu.cn/site/bedroom`，读取剩余金额 `syje`、剩余电量 `sydl`、房间号与电表号（兼容签名代理降级响应与门户短时数据缺失自动退避重试），更新 `data/state.json` 并写入 `data/history.db`。
3. **阈值判断与冷却告警**：余额低于阈值且距离上次告警已超过重复提醒间隔时，向匹配的启用渠道发送告警；余额恢复至阈值以上时自动重置冷却状态。

---

## 快速上手

### 1. 下载与启动

- **Windows / Linux（推荐下载 Release 预编译包）**：前往 [Releases](https://github.com/LGD0221/uestc-energy-monitor/releases) 下载对应产物，放入一个独立文件夹中运行：
  - Windows 单文件：`uestc-energy-windows.exe`
  - Windows 目录版：`uestc-energy-windows-onedir.zip`（解压后运行 `uestc-energy.exe`，不易触发杀软误报）
  - Linux 单文件：`uestc-energy-linux`（添加执行权限 `chmod +x` 后运行）
  - Linux 目录版：`uestc-energy-linux-onedir.zip`（解压后运行 `uestc-energy`）
- **macOS**：暂未提供预编译安装包，请参考下方 [从源码运行与打包](#从源码运行与打包) 启动（同样支持 Web 面板与 `launchd` 定时任务）。

双击（或无参数启动）后，程序会驻留系统托盘并在默认浏览器自动打开本地 Web 面板；同时在程序同级目录创建 `config.json` 与 `data/`。

### 2. 添加用户并完成首次登录

1. 在 **「用户列表」** 卡片点击 **「+ 添加用户」**，填写备注名、学号与统一身份认证密码后保存。
   - **建议填写密码**：即使后续主要使用「浏览器登录」，保留密码也能在会话 Cookie 过期时优先尝试静默自动重登；密码亦可留空，留空时若会话过期再点击一次「浏览器登录」即可。
2. 点击该用户操作列的 **「浏览器登录」**，在弹出的 Edge / Chrome 窗口中手动完成登录、图形验证码或短信/邮件验证；进入「云中成电」后窗口自动关闭，程序会自动保存会话与浏览器指纹并立即查询一次电费。
   - 若账号未触发图形验证码、仅需短信/邮件二次认证，也可直接点击用户行的 **「短信认证」**，在弹窗内发送验证码并勾选「信任此设备」。

### 3. 配置通知渠道

1. 在 **「通知渠道」** 卡片编辑默认的 `serverchan` 渠道，填入 Server酱 SendKey（`SCT...` 或 `sctp...t` 均可）并保存。
2. 如需邮件通知，可启用预设的 `qqmail` 渠道或点击 **「+ 添加渠道」** 新建 `SMTP 邮件` 渠道：
   - **QQ 邮箱示例**：`smtpHost` 填 `smtp.qq.com`、`smtpPort` 填 `465`（SSL）、`username` 填发件邮箱、`authCode` 填在 QQ 邮箱「设置 → 账号」中生成的 SMTP 授权码。
   - **其他 SMTP / 多收件人**：可修改任意 `smtpHost` 与 `smtpPort`（非 `465` 端口自动走 STARTTLS）；`to` 留空默认发给自己，填多个邮箱时用逗号分隔。
3. 点击 **「测试推送」**，确认收到自检消息。

### 4. 选择监控方式

- **方式 A：托盘常驻** —— 点击面板顶部的 **「开始监控」**（或右键托盘图标选择「开始监控」），关闭浏览器标签页后程序会在后台托盘继续倒计时轮询。
- **方式 B：零常驻模式** —— 在 **「零常驻模式（系统定时任务）」** 卡片点击 **「一键注册定时任务」**，程序会向系统注册定时任务并在到达检查间隔时静默执行 `check`；即使完全退出托盘程序，定时检查与低余额告警依然有效。

---

## 常见问题与排障

### 打不开 / 双击没反应怎么办

单文件可执行程序在启动时需要先将内置 Python 运行时解压到临时目录，Windows Defender 或第三方杀毒软件偶尔会拦截该步骤，表现为双击无反应或窗口闪退。

1. **改用目录版**：下载并解压 Release 中的 `uestc-energy-windows-onedir.zip` 或 `uestc-energy-linux-onedir.zip`，直接运行目录内的 `uestc-energy.exe` / `uestc-energy`。
2. **排查日志**：启动异常堆栈记录在 `data/logs/startup.log`，日常运行日志记录在 `data/logs/app.log`。

### 会话过期与免短信（浏览器指纹）

- 通过 **「浏览器登录」** 或面板 **「短信认证（勾选信任此设备）」** 均可自动保存 `MULTIFACTOR_BROWSER_FINGERPRINT`，后续自动重登时通常无需再次短信验证。
- 如遇特殊情况需手动提取指纹，可从浏览器 F12 → Application → Cookies → `https://idas.uestc.edu.cn` 复制 `MULTIFACTOR_BROWSER_FINGERPRINT` 的值，粘贴到用户编辑表单的「浏览器指纹」字段中。

---

## 命令行

源码运行（`python main.py ...` / `python -m uestc_energy ...`）与打包后的可执行文件均支持以下子命令（下例以源码运行为例；若使用目录版或单文件版，将 `python main.py` 替换为 `.\uestc-energy.exe`、`.\uestc-energy-windows.exe` 或 `./uestc-energy-linux` 即可）：

```bash
python main.py                              # 启动系统托盘并在默认浏览器打开本地 Web 面板
python main.py web [--port N] [--no-browser] [--dev]  # 仅启动本地 Web 面板（无托盘）
python main.py dev [--port N] [--no-browser]          # 开发热更新模式（默认端口 18420）
python main.py check [学号/备注...]          # 查询一次电费并记录历史/告警（系统定时任务默认调用）
python main.py login [--browser] [学号/备注...] # 登录并保存会话（--browser 拉起浏览器过验证码）
python main.py run                          # 前台持续轮询
python main.py notify                       # 向所有已启用的通知渠道发送自检消息
python main.py schedule [status|enable|disable]       # 查看、启用或取消系统定时任务（默认 status）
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
python -m compileall -q src/uestc_energy main.py
python -m unittest discover -t . -s tests -v
```

使用 PyInstaller 打包（产物默认位于 `dist/`，建议优先使用目录模式以降低杀软误报）：

```bash
python -m pip install pyinstaller

# 目录模式（推荐）
python -m PyInstaller --noconfirm --onedir --console --name uestc-energy --paths src --collect-submodules uestc_energy --collect-data uestc_energy --add-data "src/uestc_energy/web/static:uestc_energy/web/static" --distpath dist-onedir --workpath build-onedir main.py

# 单文件模式
python -m PyInstaller --noconfirm --onefile --console --name uestc-energy --paths src --collect-submodules uestc_energy --collect-data uestc_energy --add-data "src/uestc_energy/web/static:uestc_energy/web/static" main.py
```

推送 `v*` 标签后，GitHub Actions（`.github/workflows/build.yml`）会在 Windows 与 Linux 上自动完成编译检查、单元测试、双形态打包、产物冒烟测试并发布 Release。

---

## 配置文件与数据目录

`config.json` 与 `data/` 均位于程序同级目录（打包版为可执行文件所在目录；源码运行为仓库根目录）。迁移机器时可整个文件夹打包拷贝（Windows 下 DPAPI 加密字段换机后需重新填写一次密码/秘钥）。

- **全局配置**：`intervalMinutes`（默认 `30`，最小 `1`）、`thresholdYuan`（默认 `10.0`）、`repeatNotifyHours`（默认 `12`，设为 `0` 表示每次超阈值均告警）、`channelTags`（默认 `[]`，全局默认推送渠道标签列表）。
- **用户项（`users[]`）**：`name`、`username`、`password`、`enabled`（默认 `true`），以及可选覆盖项 `thresholdYuan`、`channelTags`、`fingerprint`。
- **渠道项（`channels[]`）**：通用字段 `tag`、`type`（`serverchan` / `email`）、`enabled`；`serverchan` 使用 `sendKey`；`email` 使用 `smtpHost`（默认 `smtp.qq.com`）、`smtpPort`（默认 `465`）、`username`、`authCode`、`to`。
- **运行时数据（`data/`）**：包含最新余额与加密会话快照 `data/state.json`、SQLite 历史库 `data/history.db` 以及日志 `data/logs/app.log`（1 MB × 3 滚动）与 `data/logs/startup.log`。从旧版本升级时，根目录遗留的 `state.json`、`app.log`、`startup.log` 会在首次运行时自动迁移入 `data/`。

---

## 项目结构

```text
uestc-energy-monitor/
├── main.py                      # 程序入口（挂载 src/，支持托盘/Web 与 CLI 子命令）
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
│   ├── storage/                 # 数据模型、配置/状态读写、DPAPI/0600 保护、历史统计、日志
│   ├── runtime/                 # 轮询告警、系统定时任务、系统托盘、热重载、CLI/App 入口
│   └── web/                     # 本地 REST/SSE 服务与 static/ 前端资源
└── tests/                       # 单元测试套件
```

---

## 已知限制

- 若学校调整统一身份认证页面或「云中成电」电费接口字段，需同步更新 `src/uestc_energy/core/auth.py` 与 `api.py`。
- 会话 Cookie 存在有效期；若触发图形验证码且未保留密码，或指纹失效，需在面板点击 **「浏览器登录」** 或 **「短信认证」** 重新续期。
- 门户住宿信息偶尔出现短时缺失，单次查询会自动指数退避重试 90 秒；若官网首页同样不显示电费卡片，需等待学校服务恢复。
- 本工具仅提供电费查询、耗电估算与告警通知，不涉及任何充值操作。

## 免责声明

本项目仅用于查询本人宿舍电费与学习交流，请勿用于批量扫描或他人账号。

## 致谢（Credits）

本项目的核心统一身份认证链路、电费接口兼容逻辑、双渠道告警及 DPAPI 本地安全存储均源自 [@richard297779](https://github.com/richard297779) 创建并维护的 [richard297779/UESTC-Energyfy](https://github.com/richard297779/UESTC-Energyfy)（`v0.1.0` – `v0.1.4`）。在此基础上，`v0.2.0` 完成了 `src/` 包结构重构，并新增本地 Web 控制面板、系统托盘、CDP 浏览器登录、SQLite 历史趋势分析与跨平台系统定时任务。

## 许可证

本项目基于 [MIT License](LICENSE) 开源。
