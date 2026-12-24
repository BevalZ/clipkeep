# 拾贴 ClipFerry 项目归档与复现指南

桌面端 **v0.13.0**，Android **v0.6.3**。归档基线为 [8abf353](https://github.com/BevalZ/clipkeep/tree/8abf353c87d1a45a3af4023f0ec9bb24f5b7cef7)，与 Windows 正式版标签 [v0.13.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.13.0) 一致。此文档随源码一起归档。版本号分别取自 [Tauri 配置](native/tauri.conf.json) 和 [Android 构建配置](android/app/build.gradle)。

本仓库基于 [Fomovet/clipkeep](https://github.com/Fomovet/clipkeep) 二次开发，保留 [MIT 许可证](LICENSE) 和原作者声明。现由 [BevalZ/clipkeep](https://github.com/BevalZ/clipkeep) 维护。应用名为拾贴 ClipFerry，构建文件和更新脚本沿用 `clipkeep`。[上游对比](UPSTREAM_COMPARISON.md) · [移植记录](UPSTREAM_INTEGRATION.md)

## 给接手 Agent 的指南

**当前状态：已归档，等待用户提出新需求。** 桌面端为 Windows x64 v0.13.0，Android 为 v0.6.3。恢复工作时先查最新分支和标签。本文记录的是归档时的状态，后续提交以实际检出的代码为准。

### 交接记录

- **产品基线**　[8abf353](https://github.com/BevalZ/clipkeep/commit/8abf353c87d1a45a3af4023f0ec9bb24f5b7cef7) 对应 Windows v0.13.0。最后一次功能修改为图片 OCR 恢复换行与多栏阅读顺序。Android 的发布记录见 [v0.6.3](https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3)。
- **已验证范围**　[首次归档提交 682cdee](https://github.com/BevalZ/clipkeep/commit/682cdeea0891c12e257ad4f0b819a3b4d6097281) 的存储、浏览器、Android、Windows 四项 [CI](https://github.com/BevalZ/clipkeep/actions/runs/51592903268) 均通过。[Release 打包验证](https://github.com/BevalZ/clipkeep/actions/runs/51592902487) 生成 Windows 安装版与便携版。已下载 [v0.13.0 正式版](https://github.com/BevalZ/clipkeep/releases/tag/v0.13.0) 的两个 EXE 并通过 SHA256SUMS 校验。
- **验证边界**　OCR 排版测试使用模拟坐标，覆盖单栏、两栏和三栏。真实 Windows 截图的复杂排版仍待实机验证。当前算法按整行外框寻找栏间空白，跨栏标题或被识别为同一行的左右两栏可能打乱顺序。若用户反馈此问题，先用对应截图复现，再给 `ocr_layout_tests` 补回归样例。
- **本地环境**　归档时清理了项目内的 Rust、npm、Gradle 构建缓存与测试输出。重新构建需要按下文恢复依赖。源码 ZIP 含本指南及文末清单中的文件。Git 历史从远程克隆获取，机器上的临时工具目录可随时失效。

### 接手顺序

1. **确认任务和工作区。** 先读用户最新要求、当前目录及目标子目录适用的 `AGENTS.md`，再读本指南。仅询问现状或建议时直接答复。在 Git 克隆中执行下方命令，核对本地修改、分支、远程和近期提交。保留用户已有的改动，按本次任务范围提交。

   ```sh
   git status --short --branch
   git log -5 --oneline
   git remote -v
   git ls-remote origin refs/heads/main refs/tags/v0.13.0
   ```

2. **沿用现有实现。** 从下方功能表定位入口，先查现有行为和调用方。桌面操作从 `App.vue`、`api.ts` 跟到 `lib.rs`，Android 从 `MainActivity.java` 跟到对应模块。优先复用现有依赖，控制常驻内存和包体积。保留上游来源、许可证、应用标识、历史数据兼容性与跨端协议兼容性。
3. **按影响范围验证。** 前端先运行 `npm --prefix ui ci`，再执行 `npm --prefix ui run build`。修改 Rust 时按下方步骤做格式检查、测试和 Clippy。涉及窗口焦点、粘贴、OCR 时记录 Windows 真机验证情况。涉及存储时用隔离的临时数据验证升级和备份恢复。跨端变更同时核对 Rust 和 Java 的协议测试。执行 `git diff --check` 并复查差异。
4. **交付。** 用户当次安排优先。项目默认在功能开发或修复完成后更新相关平台版本、发布说明及受影响的文档，提交并推送，通过 GitHub Actions 的 Release 工作流远程构建和正式发布。跟进至完成，核对标签指向、发布状态、下载文件和 SHA256SUMS，报告提交、版本、链接、验证结果及待实测项。仅归档或文档整理沿用现有产品版本。

### 复用这份归档

下次可直接把这段话交给 Agent，将最后一行替换成实际任务。

> 先阅读仓库根目录的 ARCHIVE.md 和适用的 AGENTS.md，核对当前分支、工作区与最近提交。基于现有实现做最小必要改动，重视内存、包体积、用户数据和旧版兼容。按影响范围测试，遵循本次发布安排，交付时列明已经验证的内容和仍需实测的部分。
>
> 本次任务：［填写需求和期望结果］

## 下次从哪里继续

- **继续维护**　克隆仓库后从 `main` 建分支。要复现此处的产品源码，使用 `git switch -c resume-013 v0.13.0`。要连本指南一起恢复，可用下方含本文件的归档提交或直接解压源码包。
- **只拿到 ZIP**　解压后进入含 `native/`、`ui/`、`android/` 的目录即可构建。ZIP 保存 Git 跟踪的文件快照。需要提交历史和远程推送时使用 Git 克隆。
- **恢复依赖**　首次构建需要联网下载依赖、工具链和打包工具。前端用 `npm ci`，Rust 用 `--locked`，Android 用随仓库提供的 Gradle Wrapper。完整清单见文末。Node、Rust stable 和托管构建镜像会更新，复现目标是从同一源码构建可运行的包。

```sh
git clone https://github.com/BevalZ/clipkeep.git
cd clipkeep
git switch -c resume-013 v0.13.0
```

## 当前功能与维护入口

| 功能 | 当前行为 | 主要源码 |
| --- | --- | --- |
| 桌面启动与面板 | 单实例、托盘、全局快捷键、默认 Win+V、固定窗口、失焦收起、位置和主题、列表密度、开机启动 | [main.rs](native/src/main.rs)、[lib.rs](native/src/lib.rs)、[win.rs](native/src/win.rs)、[托盘菜单](ui/src/components/TrayMenu.vue)、[设置](ui/src/components/SettingsView.vue) |
| 采集与浏览 | 本机文本、截图和图片文件，来源应用、去重、缩略图、分页、键盘导航、全文编辑与大图预览 | [clipboard.rs](native/src/clipboard.rs)、[dib.rs](native/src/dib.rs)、[images.rs](native/src/images.rs)、[App.vue](ui/src/App.vue) |
| 查找 | 多词、排除词、引号短语、精确匹配、标签补全和高亮。按内容类型、时间、大小、应用、收藏、置顶、备注、模板过滤。支持常用、最早和最大排序 | [search.rs](native/src/search.rs)、[commands.ts](ui/src/commands.ts)、[高亮](ui/src/components/HighlightText.vue) |
| 整理 | 收藏、置顶拖动排序、分组管理、备注与标签、多选、连续选择、反序、全选已加载记录、反选、批量移动与删除、5 秒撤销 | [db.rs](native/src/db.rs)、[App.vue](ui/src/App.vue) |
| 复制与粘贴 | 回到原输入框、仅复制、粘贴并删除、按顺序逐条粘贴、合并文本与自定义分隔符、导出 TXT、另存 PNG、Windows 粘贴为 TXT 文件 | [focus.rs](native/src/focus.rs)、[paste_files.rs](native/src/paste_files.rs)、[lib.rs](native/src/lib.rs) |
| Windows 图片 OCR | 右键「识别并粘贴为文字」，用原图和系统语言组件识别，按文字行的位置恢复换行。有明显栏间空白时逐栏从左至右、栏内从上至下输出纯文本。跨栏标题和表格可能影响顺序 | [lib.rs](native/src/lib.rs) 的 `ocr_and_paste_image`、`recognize_image_text`、`format_ocr_layout` |
| 智能处理 | 处理空白、空行、重复行、大小写、数字、外层引号、URL 编解码和追踪参数，打开链接、预览与转换 HEX / RGB / HSL | [smartPaste.ts](ui/src/smartPaste.ts)、[utils.ts](ui/src/utils.ts)、[App.vue](ui/src/App.vue) |
| 文本模板 | 日期、时间、日期时间、剪贴板和光标变量，展开预览、敏感内容处理、粘贴时展开 | [template.rs](native/src/template.rs)、[App.vue](ui/src/App.vue) |
| 隐私与保留 | 手动或定时暂停、跳过下一次复制、忽略应用、敏感预览遮罩、忽略敏感文本或拦截自动发送。普通记录按容量或天数清理，支持条件清理预览 | [settings.rs](native/src/settings.rs)、[pause.ts](ui/src/pause.ts)、[db.rs](native/src/db.rs) |
| 数据维护 | 便携数据目录、历史库迁移、损坏恢复、图片引用回收、备份导出与导入预览、去重合并、清空数据 | [backup.rs](native/src/backup.rs)、[atomic_file.rs](native/src/atomic_file.rs)、[recovery.rs](native/src/recovery.rs)、[recover.rs](native/src/recover.rs) |
| 跨端传送 | 局域网发现、手动与双向配对、私网 IPv4 和 Tailscale / MagicDNS、连接测试、加密分块、单条收发、收到后复制、自动发送。桌面支持批量逐条发送及发送到上次设备 | [lan.rs](native/src/lan.rs)、[lan_address.rs](native/src/lan_address.rs)、[lan_wire.rs](native/src/lan_wire.rs)、[协议](LAN_PROTOCOL.md) |
| 更新 | 检查新版本、托盘提示、Windows 安装版下载校验与更新，便携版手动替换 | [update.rs](native/src/update.rs)、[update.ts](ui/src/update.ts)、[发布脚本](scripts/release.py) |
| Android | 原生 Java 界面、粘贴保存、系统分享、图片选择与预览、文本图片复制、搜索、收藏、置顶、删除和容量管理。支持前台监听、指定目标自动发送、后台接收服务和网络恢复 | [Android 源码](android/app/src/main/java/com/clipkeep/android)、[手机端说明](android/README.md) |

详细操作、搜索指令、快捷键与截图见 [README](README.md)。历次版本变化见 [发布记录](RELEASE_NOTES.md)。

## 修改现有代码

桌面启动从 `native/src/main.rs` 进入 `lib.rs`。Windows 窗口、焦点和剪贴板逻辑按平台编译，其他桌面平台适配见 [platform_unix.rs](native/src/platform_unix.rs)。前端从 [main.ts](ui/src/main.ts) 挂载主面板或托盘视图，经 [api.ts](ui/src/api.ts) 调用 Tauri 命令。改动一个操作时可从菜单文字定位 `App.vue` 中的事件，再查 `api.ts` 对应命令和 `lib.rs` 的处理函数及注册表。

Android 的 `MainActivity.java` 管理界面，`ClipkeepApp.java` 管理应用初始化。`ClipStore.java` 负责 SQLite，`ClipboardActions.java` 负责剪贴板，`Images.java`、`ImagePreviews.java`、`ImageProvider.java` 负责图片处理、预览和分享。网络逻辑分布在 `Discovery.java`、`LanSettings.java`、`LanProtocol.java`、`LanReceiver.java`、`ReceiveService.java` 和 `Transfer.java`。

桌面库 schema 6，普通历史默认 500 MiB，收藏、置顶和分组受自动清理保护。Android 普通历史默认 50 MiB。默认 Windows 数据目录为 `%APPDATA%\com.clipkeep.clipboard\`。程序旁放置 `portable.flag` 后，历史和常规设置改用旁边的 `data/`，配对配置放在本机默认目录下的 `portable-lan/`。用户历史、备份、配对密钥和签名凭据独立于源码归档。桌面历史迁移可用设置页导出和导入 `.ckbak`。

## 干净构建

### Windows x64

准备 Node.js 24、Rust stable 的 Windows x64 MSVC 工具链、Visual Studio C++ 桌面构建工具、Windows SDK、WebView2 和 Python 3。参见 [Tauri 2 环境要求](https://v2.tauri.app/start/prerequisites/)。在 Windows x64 的 PowerShell 中从仓库根目录执行。使用默认 MSVC 目标。

```powershell
npm --prefix ui ci
npm --prefix ui run build
python scripts/release.py version --windows-only
cd native
cargo fmt --all -- --check
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
node ../ui/node_modules/@tauri-apps/cli/tauri.js build -- --locked
```

本地默认目标的可执行文件在 `native/target/release/`，安装包在 `native/target/release/bundle/nsis/`。工作流显式指定目标，产物位于 `native/target/<目标>/release/`。日常开发可在 `native/` 执行 `node ../ui/node_modules/@tauri-apps/cli/tauri.js dev`。

### Android 9 及以上

准备 JDK 17 或 21、Android SDK Platform 35 和 Build Tools 35.0.0，用 `ANDROID_HOME` 或 `android/local.properties` 指定 SDK。进入 `android/` 后执行，Windows 下使用 `.\gradlew.bat`。

```sh
./gradlew :app:assembleDebug :app:assembleDebugAndroidTest :app:testDebugUnitTest :app:lintDebug
```

调试包在 `android/app/build/outputs/apk/debug/`。正式签名需在构建环境中提供原证书路径、别名及密码，执行 `:app:assembleRelease :app:bundleRelease`。签名变量及设备测试见 [Android 构建说明](android/README.md)。

### 验证与远程打包

从根目录执行 `cargo test --manifest-path native/core-tests/Cargo.toml --locked` 可单独验证核心逻辑。浏览器和 Android 验证入口见 [CI](.github/workflows/ci.yml)，Windows 焦点回归见 [测试指南](native/tests/README.md)。另有 [性能基准](PERFORMANCE.md)、[内存说明](MEMORY.md) 和 [可靠性记录](RELIABILITY.md)。

当前两个平台版本独立。将归档提交推到 `main` 后，在有仓库工作流权限且已登录 GitHub CLI 的克隆中执行以下命令，取回 Windows 构建产物。

```sh
gh workflow run release.yml --ref main -f publish=false -f include_android=false
gh run list --workflow release.yml --limit 3
gh run watch <运行编号> --exit-status
gh run download <运行编号> -n release-windows-x64 -D artifacts/windows
```

后续发布新功能时同步桌面 Cargo 包和锁文件、Tauri 版本、UI 包和锁文件，更新 `RELEASE_NOTES.md`。使用新版本号执行 [Release](.github/workflows/release.yml)，将 `publish` 设为 `true`。联合发布还需将 Android 的 `versionName` 与桌面对齐、递增 `versionCode` 并配置原签名 Secrets。正式发布后下载两个 EXE 和 `SHA256SUMS`，在下载目录执行 `sha256sum -c SHA256SUMS`。

## 文件清单

下列路径由归档基线的 Git 清单生成，均相对仓库根目录。压缩包还包含本指南 `ARCHIVE.md`。还原时保留源码的目录结构、构建配置、锁文件、Gradle Wrapper、资源、许可证和测试。`target/`、`node_modules/`、`dist/`、Gradle 构建缓存、Tauri 生成的 schemas 和本地测试输出可在构建或验证时重新生成。

### 根目录与自动化（15 个文件）

```text
.gitattributes
.github/workflows/ci.yml
.github/workflows/release.yml
.gitignore
.vscode/extensions.json
LAN_PROTOCOL.md
LICENSE
MEMORY.md
PERFORMANCE.md
README.md
RELEASE_NOTES.md
RELIABILITY.md
UPSTREAM_COMPARISON.md
UPSTREAM_INTEGRATION.md
scripts/release.py
```

### native（48 个文件）

```text
native/.gitignore
native/Cargo.lock
native/Cargo.toml
native/app.manifest
native/build.rs
native/capabilities/default.json
native/core-tests/Cargo.lock
native/core-tests/Cargo.toml
native/core-tests/src/bin/import_memory.rs
native/core-tests/src/bin/storage_perf.rs
native/core-tests/src/lib.rs
native/examples/focus_probe.rs
native/icons/128x128.png
native/icons/128x128@2x.png
native/icons/32x32.png
native/icons/icon.icns
native/icons/icon.ico
native/icons/icon.png
native/installer-hooks.nsh
native/src/atomic_file.rs
native/src/backup.rs
native/src/clipboard.rs
native/src/db.rs
native/src/dib.rs
native/src/focus.rs
native/src/images.rs
native/src/lan.rs
native/src/lan_address.rs
native/src/lan_wire.rs
native/src/lib.rs
native/src/main.rs
native/src/paste_files.rs
native/src/platform_unix.rs
native/src/recover.rs
native/src/recovery.rs
native/src/search.rs
native/src/settings.rs
native/src/template.rs
native/src/update.rs
native/src/win.rs
native/tauri.conf.json
native/tauri.linux.conf.json
native/tauri.macos.conf.json
native/tauri.windows.conf.json
native/tests/README.md
native/tests/focus_app_regression.py
native/tests/focus_regression.py
native/tests/focus_release_smoke.py
```

### ui（26 个文件）

```text
ui/checks/reliability.js
ui/checks/virtual-list.js
ui/index.html
ui/package-lock.json
ui/package.json
ui/public/brand/clipferry.svg
ui/src/App.vue
ui/src/api.ts
ui/src/commands.ts
ui/src/components/ClipIcon.vue
ui/src/components/HighlightText.vue
ui/src/components/SettingsView.vue
ui/src/components/TrayMenu.vue
ui/src/main.ts
ui/src/pause.ts
ui/src/smartPaste.ts
ui/src/styles.css
ui/src/update.ts
ui/src/utils.ts
ui/src/vite-env.d.ts
ui/tests/clipboard_actions_smoke.py
ui/tests/focus_ipc_smoke.py
ui/tests/upstream_smoke.py
ui/tsconfig.json
ui/tsconfig.node.json
ui/vite.config.ts
```

### android（36 个文件）

```text
android/README.md
android/app/build.gradle
android/app/src/androidTest/java/com/clipkeep/android/ImagePreviewsTest.java
android/app/src/androidTest/java/com/clipkeep/android/PreviewLifecycleTest.java
android/app/src/androidTest/java/com/clipkeep/android/ServiceRecoveryTest.java
android/app/src/androidTest/java/com/clipkeep/android/StorageTest.java
android/app/src/main/AndroidManifest.xml
android/app/src/main/java/com/clipkeep/android/ClipStore.java
android/app/src/main/java/com/clipkeep/android/ClipboardActions.java
android/app/src/main/java/com/clipkeep/android/ClipkeepApp.java
android/app/src/main/java/com/clipkeep/android/Discovery.java
android/app/src/main/java/com/clipkeep/android/ImagePreviews.java
android/app/src/main/java/com/clipkeep/android/ImageProvider.java
android/app/src/main/java/com/clipkeep/android/Images.java
android/app/src/main/java/com/clipkeep/android/LanProtocol.java
android/app/src/main/java/com/clipkeep/android/LanReceiver.java
android/app/src/main/java/com/clipkeep/android/LanSettings.java
android/app/src/main/java/com/clipkeep/android/MainActivity.java
android/app/src/main/java/com/clipkeep/android/ReceiveService.java
android/app/src/main/java/com/clipkeep/android/Transfer.java
android/app/src/main/res/drawable/ic_clipferry.xml
android/app/src/main/res/mipmap-anydpi/ic_launcher.xml
android/app/src/main/res/values/strings.xml
android/app/src/main/res/values/styles.xml
android/app/src/main/res/xml/backup_rules.xml
android/app/src/main/res/xml/data_extraction_rules.xml
android/app/src/test/java/com/clipkeep/android/LanProtocolTest.java
android/app/src/test/java/com/clipkeep/android/TransferTest.java
android/build.gradle
android/checks/e2e.py
android/gradle.properties
android/gradle/wrapper/gradle-wrapper.jar
android/gradle/wrapper/gradle-wrapper.properties
android/gradlew
android/gradlew.bat
android/settings.gradle
```

### assets（16 个文件）

```text
assets/brand/clipferry-512.png
assets/screenshots/clipferry-android-lan.png
assets/screenshots/clipferry-android.png
assets/screenshots/clipferry-batch.png
assets/screenshots/clipferry-clean.png
assets/screenshots/clipferry-lan.png
assets/screenshots/clipferry-main.png
assets/screenshots/clipferry-notes.png
assets/screenshots/clipferry-privacy.png
assets/screenshots/clipferry-settings.png
assets/screenshots/clipferry-template.png
assets/screenshots/hero.png
assets/screenshots/lan.png
assets/screenshots/main.png
assets/screenshots/organize.png
assets/screenshots/settings.png
```
