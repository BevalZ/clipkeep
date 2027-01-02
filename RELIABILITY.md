# 可靠性修复与验证

本轮修复数据库恢复、图片文件生命周期、Android 图片分享地址、输入法按键、容量不足时的保存结果及设置并发更新。Windows v0.19.0 增加局域网接收端的会话防重放检查，继续使用 LAN 0.4。

## 数据恢复与图片

- 桌面端只有确认数据库损坏时才创建新历史。旧数据库、WAL/SHM、原图和缩略图一起移动到数据目录下的 `recovery-*` 目录；新库的垃圾回收不会访问该目录。
- `recovery-pending.json` 记录未完成的归档。启动时先恢复归档，遇到错误停止启动并保留进度，不创建可能触发误清理的新库。不要删除恢复目录或进度文件来绕过错误；应先保留副本并检查错误原因。
- 图片写入返回的 `Saved` 在入库完成前保护对应文件。并发删除会跳过正在保存的图片；写入失败可能留下无引用文件，由下次启动时的垃圾回收处理。
- 保存后若容量清理无法保留本次内容，整个写入和清理事务回滚，接收端不会返回成功确认。收藏等受保护记录仍不计入普通历史容量。

**图片与已保存文字的换版检查**　在含 v0.20.0 和 v0.21.0 两个发布提交的仓库运行 [`bash scripts/verify_image_upgrade.sh`](scripts/verify_image_upgrade.sh)。脚本分别编译两版存储代码，在同一临时目录升级、回退、再升级。每次清理后解码仍有引用的原图和缩略图，并核对已保存文字、搜索和容量。[四步验证与故障对照](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md#p1-图片与已保存文字的升级回退)记录了 SQLite 完整性检查无法发现的七种异常。日常 [storage CI](.github/workflows/ci.yml#L85-L103) 用当前代码重复开库，复用[相同断言](native/core-tests/src/image_upgrade.rs)。

## Android 分享

图片 URI 同时包含记录 ID 和图片哈希文件名，解析时核对两者。删除最大 ID 后即使 SQLite 复用该 ID，旧 URI 也不能读取不同的新图片。升级前复制的 ID-only 图片 URI 将失效，需要从历史重新复制或分享；原图本身不受影响。

## 桌面交互

- 输入法组合输入期间不处理应用快捷键，兼容 `isComposing` 和 WebView 的 `keyCode=229`。
- 设置命令只发送修改字段。后端在写锁内合并最新值、更新热键、保存配置并同步图片采集开关。保存失败时尝试恢复原热键，保留内存中的设置和采集开关。容量清理在取得数据库锁后复核当前上限。前端按顺序提交、忽略过期响应，设置页重新打开时等待排队写入完成。

## C5 故障注入

使用临时目录、合成图片和独立 SQLite 数据库。运行方法和五类故障的预期结果见 [C5 验收记录](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md#c5-故障注入回归)。

- [损坏与恢复中断](native/core-tests/tests/reliability_contract.rs)覆盖无效库头、分组表根页损坏和归档目录冲突。恢复测试直接构造中断后的文件状态，不模拟物理断电。[已有回归](native/src/recovery.rs)另检查多次重启及较新 schema 不被误判为损坏。
- [容量不足](native/src/db.rs)分别测试应用配额和 SQLite 页数上限。后者用 `PRAGMA max_page_count` 触发真实的 `SQLITE_FULL`，无需填满主机磁盘。断言保留原错误码、事务结束、历史和统计不变，解除限制后重试成功。
- [并发删除与保存、设置并发](native/src/consistency_tests.rs)用通道控制同图存储与旧文件清理顺序，用屏障同时启动两个设置写入者。设置替换失败时检查热键回滚请求和图片采集回调。实际热键能否重新注册仍取决于系统。

## P3 Windows 安装版升级与回退

[公开 v0.21.0 和 v0.22.0 的五组 Windows 实窗](https://github.com/BevalZ/clipkeep/actions/runs/52898846116)通过。设置页下载的安装包与独立校验的公开包逐字节一致。设置页更新及运行中直接覆盖两条路径都在原目录自动启动，卸载项保持唯一。回退、再升级后，图片与缩略图的像素、文件摘要和已保存的 OCR 文字保持一致，搜索可打开对应文字。取消下载或安装前摘要复核失败后，原进程仍能采集与搜索。全新安装不自动显示更新说明。[命令、进程记录、数据断言和限制](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md#p3-windows-设置页更新与运行中覆盖)

## C6 升级、回滚与备份

Windows x64 的[安装版与便携版演练](https://github.com/BevalZ/clipkeep/actions/runs/52481964059)和[复测](https://github.com/BevalZ/clipkeep/actions/runs/52482720002)使用公开程序、临时用户和合成历史。运行程序前先核对下载的安装版、便携版和 `SHA256SUMS`。只对下列路径给出结论。

| 路径 | 结果 |
| --- | --- |
| v0.19.0 → v0.19.1 → v0.19.0 → v0.19.1 安装版 | 三次覆盖安装后均自动启动，安装位置和卸载键不变。每次采集一条新文字，四条记录的 ID、正文和时间戳完整。 |
| 同一路径，启用 `portable.flag` 的便携版 | 同一数据目录由 260 条增至 262 条，两次新增都保留。退出进程后恢复整目录快照，可分别回到 261 和 260 条。 |
| 两版间用 `.ckbak` 往返并重复合并 | 130 条文本、130 张图片、65 份已保存的图片文字和一个分组均保留。再次合并冲突文字时，本机修正优先。 |
| v0.19.1 导出 → v0.17.0 导入并重新导出 → v0.19.1 导入 | 原图保留，旧版忽略 `meta.ocrText` 且预览不提示损失。65 份文字全部缺失。再合并保留的新版原始备份，预览识别 260 条重复记录，恢复全部 65 份文字，记录数仍为 260。 |

**v0.19.2 发布前候选版**　[独立 Windows CI](https://github.com/BevalZ/clipkeep/actions/runs/52522821630)把上表中的 v0.19.0、v0.19.1 分别换为 v0.19.1、v0.19.2，保留 v0.17.0，四条路径均通过。[设置页](ui/src/components/SettingsView.vue)在导出前说明 v0.17.0 重新导出的风险。导入预览依据备份实际内容显示带文字的图片数或缺失提示，无法判断备份来自哪个版本。[浏览器回归](ui/tests/clipboard_actions_smoke.py)覆盖最小窗口内的提示可见性、原始备份重选、纯文本备份及重选失败后清除过期预览。

**v0.19.2 正式发布**　负责人授权后，[Release 52533136687](https://github.com/BevalZ/clipkeep/actions/runs/52533136687)以 Windows-only 范围完成构建、发布和公开下载校验。安装版、便携版和 `SHA256SUMS` 通过严格 SHA-256 校验，两个 EXE 与同次构建 artifact 逐字节一致。Android 继续使用 v0.15.0。

**回退前**　先[单独保留新版原始备份](README.md#数据备份与升级)。如需按原状态回退，请在程序完全退出后保留整份数据目录，包括图片和数据库旁的 WAL、SHM 文件（如有）。退回程序版本与恢复目录快照效果不同。恢复先前快照会让此后的新增记录退出当前历史，请先另存后来数据。合并备份仍受本机容量设置约束。备份与目录均含明文，妥善保管。v0.17.0 仅演练备份导入导出。

## C6 公开下载校验

[Release 工作流](.github/workflows/release.yml)发布前检查版本和标签，拒绝覆盖已有清单。发布后单独运行 `verify`，从同一次构建重新获取产物，按平台[重新计算清单](scripts/release_assets.py)，通过只读 API 读取版本信息，再用不带登录凭据的 curl 下载公开文件。核对正式版标签名、完整文件列表、下载地址、大小、GitHub 摘要、清单原文与每个文件的 SHA-256。Windows 单独发布时需两个 EXE 和清单。联合发布还需 APK、AAB 和 `android-signature.txt`。

**校验失败时**　版本可能已经公开。先查失败步骤，网络问题解决后仅重跑失败的 `verify` 作业。若文件内容不符，保留证据并暂停分发，勿覆盖已有发布或移动标签。仅构建时跳过发布和校验。未执行新发布时，可按[复核命令](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md#续接)比较公开文件与历史构建。

从仓库根目录执行离线测试，需 Python 3.11 或更高版本。核对公开版还需 curl、已登录的 GitHub CLI、对应版本的源码和同次 Actions 构建产物。下例使用临时目录，避免将公开文件误作构建基准。原构建产物过期后，可用[独立演练脚本](https://github.com/BevalZ/clipkeep/blob/bdddc3bc9969209193a1fce8224c40c07d408919/native/tests/c6/assets.py)中固定的三份清单摘要复核历史下载。

```sh
python3 -B scripts/test_release_assets.py -v
(
  set -eu
  temp=$(mktemp -d)
  trap 'rm -rf -- "$temp"' EXIT
  mkdir "$temp/scripts"
  cp scripts/release.py scripts/release_assets.py "$temp/scripts/"
  git archive v0.19.1 native/tauri.conf.json native/Cargo.toml native/Cargo.lock ui/package.json ui/package-lock.json | tar -x -C "$temp"
  gh run download 52472545047 --name release-windows-x64 --dir "$temp/release-assets"
  GITHUB_REPOSITORY=BevalZ/clipkeep python3 -B "$temp/scripts/release.py" verify --windows-only
)
```

## 回归检查

早期 Linux 回归中，桌面 Rust 测试 54 项、便携核心测试 35 项（两者有重叠）通过，两个目标的 Clippy 及前端构建通过；浏览器可靠性和虚拟列表检查通过。Android 主程序与测试 APK 构建、10 项单元测试及 Lint 通过。

后续性能优化中已完成 Android 15 独立模拟器的 20 项存储回归，包含新增 URI 复用检查。软件模拟启动超时的问题通过延长系统启动超时、关闭模拟器蓝牙并预编译测试代码绕过。详细结果见 [性能优化与基准](PERFORMANCE.md)。

## Android 预览生命周期

**clip-10 环境限制**　[原始记录](PERFORMANCE.md#功能验证)中，无 KVM 的 Android 15 软件模拟器按 Home 返回桌面后，[`queuedPreviewDoesNotReappearAfterBackgroundAndReturn`](android/app/src/androidTest/java/com/clipkeep/android/PreviewLifecycleTest.java#L263) 等待 Activity 停止的三秒断言超时。换回优化前的 `ClipStore` 后仍在同一行超时。保留失败记录和原断言。

**独立复核**　[Android v0.15.0 CI 日志](https://github.com/BevalZ/clipkeep/actions/runs/52200810038/job/161421920994)显示，隔离的 Android 15 模拟器在 2026-12-28 01:17:38 UTC 启动该用例，01:17:47 返回 `OK (1 test)`。该类四个方法均通过。`git diff --exit-code v0.15.0 v0.19.1 -- android` 确认源码未变。v0.19.1 的常规 CI 依据[变更范围](.github/workflows/ci.yml#L125)跳过设备测试。本次未运行 Android 真机测试。

## 名称与升级兼容性

保持数据库位置、备份头、Android 应用身份和传输标识。品牌检查与运行方法见 [名称与兼容说明](BRANDING.md)。[Windows 安装升级测试](https://github.com/BevalZ/clipkeep/actions/runs/52325389187/job/161830432811)在独立桌面从公开 v0.18.2 覆盖到候选版，检查安装身份和历史连续性。该测试未发布新版本。

## Windows 桌面验收

Windows 原生剪贴板和 WebView2 已有手工验收登记。[v0.18.1 公开版测试](https://github.com/BevalZ/clipkeep/actions/runs/52298519163)、[v0.18.2 复测](https://github.com/BevalZ/clipkeep/actions/runs/52321715905)和 [N3 独立桌面验收](https://github.com/BevalZ/clipkeep/actions/runs/52431626636/job/162192299363)另有自动化记录。原生 EDIT 焦点恢复、正常粘贴、外部改写、再次复制相同文字、文件和 OCR 路径已有覆盖，保留[既有结果](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md#c4-windows-实机路径补测)。

**发送前的保证**　[写入端](native/src/clipboard/paste.rs)关闭剪贴板后核对所属窗口及非零序号。[粘贴路径](native/src/lib.rs)恢复目标、等待修饰键释放，在调用 `send_paste` 前再次检查[目标焦点](native/src/focus.rs)和剪贴板。检查发现焦点已丢失或剪贴板已改变时取消发送，即使新文字相同。检查、发送按键和接收程序读取是分开的操作。检查后仍可能发生焦点切换或剪贴板改写，无法保证其他程序何时读取或读到什么。

**C4 已验收**　[Windows 实测 52465512154](https://github.com/BevalZ/clipkeep/actions/runs/52465512154)覆盖微软拼音选「票」、真实资源管理器 F2 重命名、原生 EDIT 粘贴前四组对照。关闭自动化工具的焦点模拟后，重命名输入框在两轮面板开合期间保持焦点，第二轮 Home 到达文件名开头。结果与[引导脚本和验收表](native/tests/README.md#c4-中文输入法与资源管理器实机补测)一致。主分支常规 CI 不运行交互式用例。

## 搜索与互通复核

- [C7 回归](native/core-tests/tests/search_contract.rs)在合成数据库上检查 schema 6、表清单及正文、备注、来源、预览和 OCR 列上的索引。只读查询覆盖大小写、重音、LIKE 转义、精确匹配、排除词与跨字段组合。没有增加全文索引或额外明文副本。原数据库、预览和备份的[隐私边界](README.md)不变。
- [C8 复核](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md#c7-搜索与-c8-互通复核)在 v0.19.1 候选版重新运行以下 C3 用例，包含旧 Android 互通。

## C3 局域网接收与旧版互通

[接收会话](native/src/lan/receive.rs)由本机 `LanService` 持有。认证、完整组装后才检查标识，成功保存后登记，最后发回执。保护仅适用于当前密钥下仍在缓存内的请求。详见[协议、威胁边界和回退步骤](LAN_PROTOCOL.md#c3-桌面接收端防重放)。

[桌面回归](native/src/lan/replay_tests.rs)使用真实收发逻辑、内存 SQLite、临时图片目录及配对文件。通过记录复制和通知请求检查副作用，不操作日常剪贴板。覆盖待删除状态、已删图片、移除配对后更换来源地址、数据库拒写、回执写入失败、分块中断与损坏、同一 ID 重新封装、探测和异常响应、并发重复提交及换码失败恢复。另在[队列测试](native/src/lan/receive.rs)验证满载淘汰顺序和失败不占位。

从仓库根目录执行常规检查。桌面测试已包含核心的部分相同用例。

```sh
cargo test --locked --manifest-path native/core-tests/Cargo.toml --lib lan
cargo test --locked --manifest-path native/Cargo.toml --lib lan
```

[双向 TCP 互通检查](native/tests/lan/android.rs)独立运行，需要 JDK 17 或更新版本、Android SDK 35、包含 v0.15.0 提交的 Git 历史，以及可用的 `127.0.0.3:45788` 和 `127.0.0.4:45788`。在隔离测试环境运行，不需要手机或模拟器。若 SDK 未设置在 `ANDROID_HOME`，将 `ANDROID_JAR` 指向实际文件。命令应报告 **1 项通过**。

```sh
export ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar"
git rev-parse 'v0.15.0^{commit}'
cargo test --locked --manifest-path native/Cargo.toml --lib android_015_loopback -- --ignored --nocapture
```

测试从 [v0.15.0 源码](https://github.com/BevalZ/clipkeep/tree/2eacb15be819c2812688a47f8658843aa6d1cd26/android/app/src/main/java/com/clipkeep/android)提取 `LanProtocol`、`Transfer` 和编译所需的 `ClipStore`、`Images`。[Java 测试端](native/tests/lan/LegacyPeer.java)以原发送方法发出 10 条连接，在反向的 9 条连接中用原编解码器模拟接收，含探测无响应时回退单帧。测试覆盖 Java 与 Rust 的协议互通，不涵盖 Android 后台服务、手机存储或 Windows 系统剪贴板。旧 Android 接收端自身仍没有此缓存。

## 复现命令

```sh
cargo test --manifest-path native/Cargo.toml --locked
cargo clippy --manifest-path native/Cargo.toml --locked --all-targets -- -D warnings
cargo test --manifest-path native/core-tests/Cargo.toml --locked
npm --prefix ui run build
```

启动 Vite，在专用 Playwright CLI 会话打开页面，然后执行：

```sh
playwright-cli run-code --filename ui/checks/reliability.js
playwright-cli run-code --filename ui/checks/virtual-list.js
```

浏览器检查使用模拟 IPC，覆盖输入法确认/导航、正常快捷键、快速修改设置、失败后继续保存以及保存途中退出再返回；不代替 Windows WebView2 和原生剪贴板实测。

Android 使用专用模拟器，设备测试会重置测试安装的历史：

```sh
cd android
./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :app:connectedDebugAndroidTest
```

新增 `testImageUriCannotReadReplacementAfterRowIdReuse` 检查旧 URI、删除后的 URI、复用 ID 的新图片和旧版 ID-only URI，调用图片 Provider 实际使用的解析路径。
