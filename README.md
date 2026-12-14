# UESTC 电费监控

> [!NOTE]
> 本项目基于 [@richard297779](https://github.com/richard297779) 的原项目 [richard297779/UESTC-Energyfy](https://github.com/richard297779/UESTC-Energyfy) 重构，保留原始提交历史与 MIT 许可。

电子科技大学「云中成电」宿舍电费监控：定时查询寝室剩余电费与电量，低于阈值时通过 Server酱或 QQ 邮件提醒，避免欠费自动断电。

采用 **系统托盘 + 本地 Web 面板 + SQLite 历史分析** 的轻量架构，既支持托盘常驻倒计时，也支持在面板内 **一键注册系统定时任务（零后台常驻）**。

## 核心特性

- **现代本地 Web 面板 + 系统托盘**：基于 Python 标准库 `ThreadingHTTPServer` + SSE 实时推送，无重型前端构建链与外网 CDN 依赖，支持亮/暗色主题；托盘驻留后台，无桌面环境自动降级为纯 Web 模式。
- **浏览器手动登录（解决图形验证码 / 二次认证）**：复用本机 Edge / Chrome（通过本地 CDP 调试端口），在弹出窗口中手动完成登录、图形验证码或短信认证后，自动提取 `*.uestc.edu.cn` 会话 Cookie 与浏览器指纹（`MULTIFACTOR_BROWSER_FINGERPRINT`）并加密保存。
- **历史趋势图与耗电估算**：使用标准库 `sqlite3` 持久化每次检查记录（`data/history.db`），自动识别并剔除充值跳变，展示余额/电量双模式折线图（含阈值虚线与充值绿点标记）、近 14 日每日消耗柱状图、近 7 日日均耗电、预计可用天数与距阈值天数，并支持导出 UTF-8 BOM CSV。
- **双模式定时监控**：既可托盘常驻内置倒计时，也可一键注册/取消本机系统定时任务（Windows `schtasks` / Linux `crontab` / macOS `launchd`），关闭程序后依然定时静默查询。
- **本地安全存储**：密码、SendKey、授权码与会话 Cookie 在 Windows 下使用 DPAPI 加密，其他平台收紧文件权限至 `0600`；Web API 全程脱敏且启用 `127.0.0.1` Host 校验与随机 `X-Session-Token`。

## 它怎么工作

1. **获取会话**：支持「浏览器登录」（推荐，兼容图形验证码）或学号 + 密码直连统一身份认证（CAS），获取门户会话 Cookie（`cookie_vjuid_portal_login`）
2. **复用会话**：会话 Cookie 加密保存在 `data/state.json`，后续查询直接复用，**不需要每次登录**
3. **查询并落库**：`GET https://online.uestc.edu.cn/site/bedroom` → 读取剩余金额 `syje` / 剩余电量 `sydl`，写入 `data/state.json` 与 `data/history.db`
4. **低余额告警**：余额低于阈值且不在重复提醒冷却窗口内 → 推送到启用的渠道（默认 Server酱）

## 最少只要三项配置

| 配置 | 说明 |
| --- | --- |
| 学号 | 统一身份认证账号，如 `2023000000000` |
| 密码 | 统一身份认证密码（本地 DPAPI 加密保存，Windows；使用「浏览器登录」时也可留空） |
| Server酱 SendKey | `SCT...` 或 `sctp...t` 均可，自动选择接口 |

其余全部有默认值或可留空：房间号/电表号从接口返回中读取，阈值默认 10 元，间隔默认 30 分钟，重复提醒默认 12 小时。

> QQ 邮件是可选的第二个渠道：选类型 `email`，填发件邮箱与 SMTP 授权码（QQ 邮箱 → 设置 → 账号 → 生成授权码）。收件人留空即发给自己。

## 三分钟上手

1. 从 Releases 下载对应平台的文件（Windows：`uestc-energy-windows.exe` 或目录版 `uestc-energy-windows-onedir.zip`；Linux：`uestc-energy-linux`），放到一个独立文件夹中
2. 双击运行：程序会驻留系统托盘并在默认浏览器自动打开本地 Web 控制面板（同时在根目录生成 `config.json`，运行时数据收纳在 `data/`）
3. 在「用户列表」点「+ 添加用户」，填写备注名、学号（和密码）→ 保存
4. 点击该用户的 **「浏览器登录」**，在弹出的 Edge/Chrome 窗口中完成登录与图形验证码/短信验证；进入「云中成电」后窗口自动关闭，程序会自动保存会话与指纹并立即查一次电费
5. 在「通知渠道」编辑 `serverchan` 渠道，填入 Server酱 SendKey 并点击「测试推送」确认收到消息
6. 选择监控方式：
   - **托盘常驻**：点击顶部「开始监控」，关闭浏览器标签页后程序会在托盘继续倒计时；
   - **零常驻模式**：在「系统定时任务」卡片点击「一键注册定时任务」，即使退出托盘程序，系统也会按检查间隔自动静默执行查询。

配置文件与 `data/` 都在程序同目录，换机器时整个文件夹一起拷走即可（Windows 下 DPAPI 加密字段换机后需重新填写一次）。

### 打不开 / 双击没反应怎么办

单文件 exe 每次启动要先把内置的 Python 运行时解压到临时目录，杀毒软件（Defender、卡巴斯基等）常把这一步拦掉，表现为“双击没反应”或窗口一闪而过。

1. **改用文件夹版**：Release 里的 `uestc-energy-windows-onedir.zip` / `uestc-energy-linux-onedir.zip`，解压后运行里面的 `uestc-energy.exe`（Windows）或 `uestc-energy`（Linux）。不需要解压到临时目录，启动更快且不易误报。
2. **查看启动日志**：程序启动日志与崩溃堆栈记录在 `data/logs/startup.log`，运行日志在 `data/logs/app.log`。

### 免短信（浏览器指纹）

通过面板的 **「浏览器登录」** 完成一次登录后，程序会自动捕获并保存 `MULTIFACTOR_BROWSER_FINGERPRINT`；如需手动填写，也可从浏览器 F12 → Application → Cookies → `https://idas.uestc.edu.cn` 复制该 Cookie 值粘贴到用户编辑表单中。

## 项目目录结构

```text
uestc-energy-monitor/
├── main.py                      # 程序入口（自动挂载 src/，支持 GUI/托盘 与 CLI）
├── config.json                  # 用户配置（保留在根目录，方便查看与编辑）
├── pyproject.toml               # 项目元数据、src 包配置与 ruff 规范
├── requirements.txt             # 运行时依赖
├── data/                        # 运行时数据收纳目录（旧版根目录文件首次运行自动迁移）
│   ├── state.json               # 最新余额快照与加密会话 Cookie
│   ├── history.db               # SQLite 历史电费记录（WAL 模式）
│   └── logs/
│       ├── app.log              # 滚动运行日志（1 MB × 3）
│       └── startup.log          # 启动诊断日志
├── src/uestc_energy/
│   ├── core/                    # 认证、电费接口、会话管理、浏览器登录、通知推送
│   ├── storage/                 # dataclass 模型、配置/状态存储、DPAPI 机密保护、历史统计、日志
│   ├── runtime/                 # 轮询调度、系统定时任务、系统托盘、开发热重载、CLI/App 入口
│   └── web/                     # ThreadingHTTPServer REST/SSE 服务与拆分后的 static/ 前端资源
└── tests/                       # 单元测试套件
```

## 命令行

```bash
python main.py                    # 启动系统托盘并在浏览器打开本地 Web 面板
python main.py dev                # 开发热更新模式（改 .py 自动重启后端，改 static/ 秒刷浏览器）
python main.py web                # 仅启动本地 Web 面板（无托盘，可选 --port N / --no-browser）
python main.py check              # 查一次（使用已保存会话并记录历史，适合系统定时任务）
python main.py login              # 交互式登录并保存会话（支持 --browser 弹出浏览器过验证码）
python main.py run                # 持续前台轮询
python main.py notify             # 向所有启用渠道发送一条自检消息
python main.py schedule status    # 查看系统定时任务状态（可用 enable / disable 一键开关）
python main.py version            # 查看程序版本
```

打包后的可执行文件同样支持以上子命令，例如 `uestc-energy.exe check` 或 `uestc-energy-linux run`。

## 从源码运行 / 开发 / 打包

安装依赖并运行：

```bash
python -m pip install -r requirements.txt
python main.py
```

开发热更新模式（类似 Vite，改前端静态文件秒刷，改后端 `.py` 自动重启并保持固定端口与 Token）：

```bash
python main.py dev
```

运行单元测试：

```bash
python -m unittest discover -t . -s tests -v
```

打包单文件或目录版可执行程序（产物在 `dist/`）：

```bash
python -m pip install pyinstaller

# 单文件模式
python -m PyInstaller --noconfirm --onefile --console --name uestc-energy --paths src --collect-submodules uestc_energy --collect-data uestc_energy main.py

# 目录模式（推荐，降低杀软误报）
python -m PyInstaller --noconfirm --onedir --console --name uestc-energy --paths src --collect-submodules uestc_energy --collect-data uestc_energy main.py
```

仓库自带 GitHub Actions（`.github/workflows/build.yml`），推送 `v*` 标签会在 Windows 与 Linux 上自动执行编译检查、单元测试与双形态打包并发布 Release。

## 配置项

`config.json` 顶层字段：

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `intervalMinutes` | 30 | 检查间隔（分钟） |
| `thresholdYuan` | 10 | 全局告警阈值（元） |
| `repeatNotifyHours` | 12 | 持续低于阈值时的重复提醒间隔（小时） |
| `channelTags` | 空 | 全局默认接收渠道标签 |
| `users` | 空 | 用户列表，各自可设 `thresholdYuan` / `channelTags` / `fingerprint` |
| `channels` | Server酱 + QQ 邮件 | `tag` 是渠道标签，`type` 取 `serverchan` 或 `email` |
| `logLines` | 500 | 内存中保留的实时日志条数上限 |

机密字段（密码、SendKey、授权码）在 Windows 上用 DPAPI 加密（文件中形如 `dpapi:...`），在其它平台写入后把权限收紧到 `0600`。

## 已知限制

- 学校改版登录页或电费接口时，需要同步更新 `src/uestc_energy/core/auth.py` / `api.py`
- 会话 Cookie 会过期；过期后程序会尝试自动重登，若触发图形验证码或二次认证，可在面板点击「浏览器登录」一键续期
- `/site/bedroom` 偶尔返回带签名的降级代理响应，程序会自动兼容处理
- 门户住宿数据偶尔短时缺失，程序会在单次检查中指数退避重试 90 秒；若官网首页同样不显示电费卡片，需等待学校侧恢复
- 程序只做查询、趋势分析与告警提醒，不代充值

## 免责

仅用于查询自己的宿舍电费。请勿用于批量扫描或他人账号。

## 致谢（Credits）

本项目的核心认证与电费查询链路来自 [@richard297779](https://github.com/richard297779) 创建并维护的 [richard297779/UESTC-Energyfy](https://github.com/richard297779/UESTC-Energyfy)（`v0.1.0` – `v0.1.4`）：

- **统一身份认证与指纹复用**：打通 CAS 自动登录流程，并支持通过 `MULTIFACTOR_BROWSER_FINGERPRINT` 跳过二次短信验证
- **电费接口与异常兼容**：对接「云中成电」`/site/bedroom` 接口，处理带签名的降级代理响应、门户住宿数据短时缺失重试以及业务错误提示
- **告警与本地机密存储**：实现 Server酱与 QQ 邮件双渠道推送、重复提醒冷却，以及 Windows DPAPI 加密和 `0600` 文件权限收紧
- **桌面端原型与自动打包**：搭建初始 Tkinter 界面、CLI 子命令及 Windows / Linux 双平台 PyInstaller 构建发布流水线

`v0.2.0` 在上述基础上重构为 `src/` 包结构，补充了本地 Web 面板、系统托盘、CDP 浏览器登录捕获、SQLite 历史趋势分析与跨平台系统定时任务。

## 许可证

本项目采用 [MIT License](LICENSE) 开源。
