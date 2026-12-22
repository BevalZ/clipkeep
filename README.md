<p align="center">
  <img src="assets/brand/clipferry-512.png" width="96" alt="拾贴的蓝绿色双页纸飞机图标">
</p>
<h1 align="center">拾贴 ClipFerry</h1>
<p align="center">按 Win+V 找回复制过的文字和图片，在 Windows 与 Android 之间加密互传。</p>
<p align="center">
  <a href="https://github.com/BevalZ/clipkeep/releases/latest">下载 Windows 版</a> ·
  <a href="https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3">下载 Android 版</a> ·
  <a href="RELEASE_NOTES.md">更新说明</a> ·
  <a href="https://github.com/BevalZ/clipkeep/issues">反馈问题</a>
</p>

> **二次开发说明**　拾贴由 [BevalZ](https://github.com/BevalZ) 基于 [Fomovet/clipkeep](https://github.com/Fomovet/clipkeep) 二次开发，沿用 [MIT 许可证](LICENSE)。本项目新增原生 Android 客户端和跨设备加密互传，并优化存储、内存占用和数据恢复。[上游对比](UPSTREAM_COMPARISON.md) · [移植记录](UPSTREAM_INTEGRATION.md)

<p align="center">
  <img src="assets/screenshots/clipferry-main.png" width="50%" alt="Windows 历史面板中的置顶便签、图片缩略图、色值和链接">
  &nbsp;
  <img src="assets/screenshots/clipferry-android.png" width="37.5%" alt="Android 历史列表中的置顶、收藏、搜索和粘贴保存入口">
</p>

截图展示当前源码中的界面。桌面端在浏览器中使用模拟数据，手机端在 Android 15 模拟器中使用示例记录。从 v0.6.3 起，clipkeep 更名为拾贴 ClipFerry。

## 开始使用

历史记录保存在本机，无需注册账号。两端可以独立使用，配对后可以按条发送文字和图片。

| 平台 | 下载文件 | 第一次使用 |
| --- | --- | --- |
| Windows x64 安装版 | `clipkeep-<版本>-windows-x64-setup.exe` | 安装后复制一段文字，按 `Win+V` 呼出面板，点击记录即可粘贴。支持应用内更新。 |
| Windows x64 便携版 | `clipkeep-<版本>-windows-x64-portable.exe` | 直接运行，点击托盘图标打开面板。更新时退出应用并替换程序文件。 |
| Android 9 及以上 | `clipkeep-<版本>-android.apk` | 复制内容后点「粘贴保存」，或从其他应用分享给拾贴。点记录复制，长按可预览、收藏、置顶或发送。 |

Windows 需要 WebView2 Runtime，启动时会请求管理员权限，以便向管理员窗口粘贴。当前 Windows 发布包未做 Authenticode 签名。Android 的 `.aab` 用于商店分发，手机安装请选择 APK。两端分别发布，部分版本只包含 Windows。校验文件 `SHA256SUMS` 随安装包提供。[全部版本](https://github.com/BevalZ/clipkeep/releases) · [Android 签名指纹](RELEASE_NOTES.md#安装包)

## 在 Windows 上查找和整理记录

按 `Win+V` 或点击托盘图标打开面板。常用内容可以置顶或收藏，同一项目的记录可以放进分组。点击标题栏的图钉固定面板，方便连续粘贴。右键托盘图标可以暂停记录。

### Windows v0.7.0 新功能

- **多选与合并**　按 `Ctrl` 点击记录，或右键选「多选」。继续点击可增减条目，按 `Shift` 点击可连续选择。卡片上的数字表示选择顺序，可点「反序」倒过来。选中至少两条纯文本后，可以用换行、空格、逗号或自定义字符分隔，也可以直接拼接。合并复制上限为 2 MiB。
- **顺序粘贴**　在 Windows 上选中多条文字或图片，点「顺序粘贴」送出第一条。把光标移到下一个输入位置，按呼出面板的快捷键（默认 `Win+V`）或点「粘贴下一条」。失败时可以重试当前条目。点击多选栏的关闭按钮，或在面板内按 `Esc` 退出。
- **智能粘贴**　右键文本选择「智能粘贴」，可以去空白、合为一行、去空行、去重复行、转换大小写、提取数字、去外层引号，或进行 URL 编解码。处理只作用于本次粘贴，历史保留原文。
- **定时暂停**　点击标题栏的暂停按钮，选择 5、15、30 或 60 分钟，到期自动恢复。也可以手动暂停，点击面板提示条提前恢复。重启应用会恢复记录。
- **快速发送**　按 `Ctrl+E` 或右键选「发送到上次设备」，目标为上次手动发送成功的设备。首次使用时，只有一台已配对设备就直接发送，多台则打开设备列表。自动同步独立设置。
- **按大小查找和清理**　用 `/size>1mb` 查找大于 1 MiB 的记录，或用 `/size>1kb /size<10kb` 组合上下限。大小使用整数，默认单位为字节，KB、MB、GB 逐级按 1024 换算。输入 `/img /size>1mb clean` 可以预览可清理的大图。

### 搜索与清理

在搜索框输入关键词查找正文或图片文件名。输入 `/` 打开指令列表，用方向键选择，按 `Tab` 或 `Enter` 补全。可以组合多个条件。

| 想做什么 | 输入示例 |
| --- | --- |
| 找到今天的会议记录 | `/today 会议` |
| 找最近 7 天文件名含「截图」的图片 | `/7d /img 截图` |
| 找收藏过的 GitHub 链接 | `/fav /link github` |
| 按月份查找发票 | `/2026-01to2026-03 发票` |
| 搜索字面文本 `/img` | `//img` |
| 预览近 7 天可清理的链接 | `/7d /link clean` |

还可以用 `/text`、`/pin`、`/git`、`/cmd`、`/ip`、`/json`、`/path`、`/email`、`/color` 和 `/key` 筛选。选中 HEX 色值后可预览颜色，复制为 HEX、RGB 或 HSL。

**批量清理**需要在筛选条件后追加 `clean` 或 `/clean`。面板会显示待删条数、图片数量、预计释放空间和受保护条数。点击「确认清理」或按 `Ctrl+Enter` 会永久删除全部匹配的普通记录，包括尚未滚动加载的记录。收藏、置顶和已分组的记录会保留。按 `Esc` 可取消清理并保留筛选条件。

<p align="center">
  <img src="assets/screenshots/clipferry-clean.png" width="46%" alt="深色模式下预览近七天链接的清理范围，三条待删，两条保留">
  &nbsp;
  <img src="assets/screenshots/clipferry-settings.png" width="44%" alt="常规设置中的主题、开机自启、窗口位置、图片记录与删除确认">
</p>

### 常用快捷键

| 按键 | 操作 |
| --- | --- |
| `↑` / `↓`、`PageUp` / `PageDown` | 选择记录或翻页 |
| `Enter` / `Shift+Enter` | 粘贴到原输入位置 / 仅复制 |
| `Ctrl+1` ～ `Ctrl+9` | 按卡片上的数字粘贴第 1～9 条 |
| `Space` / `Ctrl+Space` | 预览全文或图片，在搜索框输入关键词时用 `Ctrl+Space` |
| `Ctrl+O` | 用默认浏览器打开记录中的首个 HTTP 或 HTTPS 链接 |
| `Ctrl+P` / `Ctrl+S` | 切换置顶 / 收藏 |
| `Delete` / `Ctrl+D` | 删除选中记录。`Delete` 默认弹窗确认，`Ctrl+D` 直接删除 |
| `Tab` / `Shift+Tab` | 切换剪贴板、收藏和分组 |
| `Esc` | 关闭当前菜单、清空搜索或收起面板 |

## 在电脑和手机之间传送

1. 在电脑上打开「设置 → 局域网传送」，启用「接收其他设备的文本和图片」。在「本机配对码」下选择手机可访问的地址，点击复制。
2. 让手机和电脑连上同一 Wi-Fi。在手机上点「设备 → 扫描响应设备」，选中电脑，粘贴完整配对码，勾选「建立双向配对」并点「添加」。手机接收内容时需开启「后台接收」。
3. 在电脑上右键点击记录，或在手机上长按记录，选择「发送到设备」并选中对方。收到的内容默认存入历史。开启「收到后复制」后，可直接在目标应用中粘贴。

<p align="center">
  <img src="assets/screenshots/clipferry-lan.png" width="52%" alt="电脑端的局域网传送设置，包含接收、自动发送和本机配对码">
  &nbsp;
  <img src="assets/screenshots/clipferry-android-lan.png" width="33.4%" alt="手机端的设备菜单，包含后台接收、扫描、手动添加和配对管理">
</p>

- **自动发送**默认关闭。电脑可以指定「本机复制后自动发送」的目标，手机可在「设备 → 复制与同步设置」中开启前台监听。收到的内容不会自动回传。Android 10 及以上限制后台读取剪贴板，省电策略或强制停止也可能中断后台接收。
- **连接方式**支持局域网和可达的私网 IPv4。防火墙需允许 TCP 和 UDP 端口 `45788`。使用 Tailscale 时，在手机扫描框填入目标设备的 Tailscale IPv4 或 MagicDNS 名称。[Android 配对指南](android/README.md)
- **传输范围**为单条文本或图片，文本上限 2 MiB，PNG 上限 8 MiB 和 1600 万像素。支持 256 KiB 加密分块，完整校验后保存。当前不支持断点续传、任意文件或整库同步。[传输协议](LAN_PROTOCOL.md)
- **配对码含接收密钥**，请通过可信渠道传递。设备发现仅广播发现请求，配对码由用户提供。若配对码泄露，可重置本机配对码并重新配对。

## 数据、备份与升级

| | Windows | Android |
| --- | --- | --- |
| 数据位置 | 安装版和便携版共用 `%APPDATA%\com.clipkeep.clipboard\` | 应用私有目录 |
| 普通历史容量 | 默认 500 MiB，可调整，设为 `0` 表示不限容量 | 默认 50 MiB |
| 自动清理时保留 | 收藏、置顶、已分组的记录 | 收藏、置顶的记录 |
| 备份 | 在设置中导出或合并导入 `.ckbak`，包含记录、图片、收藏和分组 | 暂不支持桌面备份格式 |

两端按完整文本和图片内容去重，超出容量时从最早的普通记录开始清理。本地数据库和备份文件均为明文，跨设备传输采用认证加密。

拾贴沿用原应用标识、数据目录和备份格式。Windows 安装目录、程序文件和发布包名称中仍可见 `clipkeep`，应用内更新来源为本仓库。Android 正式版可覆盖同签名旧版。上游程序与本项目可能共用 Windows 数据目录，切换前请退出旧实例并导出备份。当前桌面数据库为 schema 4，旧程序可能拒绝打开升级后的数据库。

## 从源码构建

### 桌面端

需要 Node.js 24、Rust stable 和 [Tauri 2 平台依赖](https://v2.tauri.app/start/prerequisites/)。前端使用 Vue 3、TypeScript 和 Vite，历史存储使用 SQLite。以下命令从仓库根目录运行。

```sh
npm --prefix ui ci
cd native
node ../ui/node_modules/@tauri-apps/cli/tauri.js dev
```

退出开发模式后，在 `native` 目录执行 `node ../ui/node_modules/@tauri-apps/cli/tauri.js build -- --locked` 构建发布包。仅检查前端时，在仓库根目录运行 `npm --prefix ui run build`。

### Android

需要 JDK 17 或 21、Android SDK Platform 35 和 Build Tools 35.0.0。从仓库根目录运行以下命令，调试包生成在 `android/app/build/outputs/apk/debug/`。

```sh
cd android
./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
```

[Android 构建与测试](android/README.md) · [持续集成](.github/workflows/ci.yml) · [发布流程](.github/workflows/release.yml) · [性能基准](PERFORMANCE.md) · [内存说明](MEMORY.md) · [可靠性记录](RELIABILITY.md)

## 许可证与致谢

本项目保留上游版权声明，按 [MIT 许可证](LICENSE) 开源。感谢 [Fomovet/clipkeep](https://github.com/Fomovet/clipkeep) 的原作者及所有上游贡献者。
