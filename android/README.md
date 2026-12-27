# UESTC 电费监控 · Android 原生客户端

基于本仓库核心链路（`auth.py` / `api.py` / `monitor.py` / `history.py` / `notify.py`）移植实现的原生 Android 应用（Kotlin + Jetpack Compose + Material 3，支持 Android 8.0+ / API 26–35），无需电脑常开。

## 核心特性

- **内置 WebView 登录（免存密码 + 多寝室隔离）**：在应用内完成统一身份认证（支持滑块验证码视口居中修复与手机/电脑版 UA 一键切换），自动捕获 `*.uestc.edu.cn` 会话凭证并经 **Android Keystore (AES-256-GCM)** 加密保存。
- **1:1 复刻查询与静默续期**：请求 `GET https://online.uestc.edu.cn/site/bedroom`，兼容签名代理降级响应、`"失败{...}"` 解包与短时异常指数退避重试；门户 Cookie 过期时优先使用 CAS Cookie 纯 Cookie 静默续期。
- **轻量无常驻后台监测**：基于 `WorkManager` 仅在联网时按间隔自动检查（默认 1 小时，支持 `15分 / 30分 / 1 / 2 / 4 / 6 小时`），**不在状态栏常驻通知**；支持开机自恢复、告警冷却窗口与夜间免打扰。
- **趋势统计与 CSV 导出**：SQLite（WAL）记录历史读数，自动识别并剔除充值跳变，自绘平滑贝塞尔趋势图与近 12 日耗电柱状图，估算近 7 日日均耗电与预计可用天数，支持导出 UTF-8 BOM CSV。
- **沉浸风景磨砂界面 & 2×1 迷你小组件**：内置 3 套低饱和氛围壁纸并支持相册自定义背景，搭配同色系磨砂玻璃卡片/按钮与 2×1 迷你桌面小组件（仅显示余额、预计可用天数与刷新按钮）。
- **本机通知 + 多渠道外部推送**：支持低余额与会话过期系统通知，另可选配置 PushPlus、Server酱、企业微信机器人、通用 Webhook 同步提醒室友。

## 模块结构

```text
android/app/src/main/java/com/uestc/energymonitor/
├── core/network/   # OkHttp CookieJar、CAS 静默续期、电费 API、外部推送
├── core/monitor/   # 巡检编排、告警冷却与夜间免打扰策略
├── data/crypto/    # Android Keystore AES-GCM 加密封装
├── data/model/     # 多寝室、渠道、配置与统计模型
├── data/storage/   # 原子 JSON 存储、SQLite 历史库、趋势分析引擎
├── notify/         # 低余额与登录过期通知渠道
├── worker/         # WorkManager 定时任务与开机恢复
├── widget/         # 2×1 迷你风景桌面小组件
└── ui/             # Compose 四标签页界面、自绘图表与内置 WebView 登录页
```

## 编译与测试

要求 JDK 17 与 Android SDK（compileSdk 35）：

```bash
cd android
./gradlew testDebugUnitTest assembleDebug
```

编译产物位于 `android/app/build/outputs/apk/debug/app-debug.apk`。

## 已知说明

- 本客户端与桌面端共用「云中成电」`/site/bedroom` 数据源；若账号在云中成电右上角个人卡片未绑定寝室或返回“失败”（如部分未同步映射的研究生公寓），需联系学校信息中心核对绑定。
- 在荣耀 / 华为 / 小米等国产系统上，建议在「设置 → 后台防杀自检」中关闭电池优化并允许自启动/后台活动，以保证定时监测稳定触发。
