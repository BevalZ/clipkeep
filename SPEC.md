# 拾贴 ClipFerry 开发规格

从 [§5.2 的 AI Ready 任务表](#52-桌面适配与-mcp)选一行。先读该行的前置条件，再按 [§3](#3-可运行的检查)和 [§4](#4-只读验收用例)验证。[交接](HANDOFF.md)只记最近一次实测和接手入口。

## 1. 目标与交付范围

Agent 应能发现当前平台的能力，了解哪些操作需要用户确认，并核对每次调用的结果。按操作族和字段路径分别统计覆盖情况。已登记、已实现、已在安装包上验证、已公开发布是四种不同的事实。

当前只交付 P0 的本机只读工具 `history_read_selected`。Linux 两种内部包已通过安装与移除验证。Windows 使用本机命名管道，Windows 和 macOS 的实包验收分别见 P0-5、P0-6。扩大权限前停在 [§5.3 的对应决策](#53-需要另行授权的能力)。

## 2. 每个实现都要保持的约束

- **六项授权均为 A。** 默认关闭。只读手选历史文本，每次在本机确认。禁止写入和整理。限本机离线客户端。脱敏审计只留最近 100 项，退出清空。详见[授权表](MCP_SERVER.md#六项授权)。
- **权限由桌面进程检查。** 桥、CLI 或 Skill 不直接开库，不转发任意桌面命令。用户身份、客户端自报信息均不能证明离线。接收程序、模型或插件无法确认离线时保持关闭。不得返回密钥、令牌或配对码。
- **保护现有数据。** 使用隔离账号、空库和合成内容。保留[安装标识](BRANDING.md)、资料目录和旧备份可读性。改 schema 前写明旧程序开新库、中断恢复及回退行为。保留明文备份与删除残留提示。
- **保持查询和互通语义。** 保留[全文子串扫描](PERFORMANCE.md#n3-c1--全文搜索评估)、大小写、转义、精确匹配、排除词、备注和 OCR 语义。维持 [LAN 0.4 与有界防重放](LAN_PROTOCOL.md#c3-桌面接收端防重放)，旧 Android 仍能互通，重放不重复保存或写剪贴板。

## 3. 可运行的检查

在仓根运行。先检查工作区、分支、提交和已有作业。依赖未安装时先执行 `npm --prefix ui ci`。本机使用已准备好的构建缓存，只跑定向测试和分钟级冒烟。干净环境的完整构建交给 [CI](.github/workflows/ci.yml)。

### 3.1 能力清单

```sh
git status --short --branch
git log -1 --oneline
node scripts/check_ai_coverage.mjs --self-test
```

自检会在内存中模拟新增入口和字段。发现差异时，用 `node scripts/check_ai_coverage.mjs --observed` 定位，再对照 [清单](ai-coverage.json)审查平台、操作、字段、权限、限制、失败码与测试。现有函数内的新分支需要人工核对。用 `node scripts/check_ai_coverage.mjs --json` 导出分类结果，分别报告直接可用、逐次确认、仅应用内、禁止、未实现及总数。

### 3.2 协议与界面

在有 Rust、Tauri 系统依赖及 Node 的 Linux x64 环境执行。以下命令使用默认主机目标。先构建前端，确保桌面程序内嵌本次界面。

```bash
(
	set -e
	npm --prefix ui run build
	cargo test --manifest-path native/Cargo.toml --locked --features tauri/custom-protocol --lib mcp
	cargo build --manifest-path native/Cargo.toml --locked --features tauri/custom-protocol --bins
	python3 -B native/tests/mcp_stdio_smoke.py "${CARGO_TARGET_DIR:-native/target}/debug/clipferry-mcp"
)
```

Rust 定向用例、旧客户端及协商客户端均须通过。改确认框时，安装 Playwright 与 Chromium，用 `npm --prefix ui run dev -- --host 127.0.0.1` 启动 Vite。另开终端在仓根运行 `python3 -B ui/tests/clipboard_actions_smoke.py`。检查拒绝默认聚焦、Esc、超时消失及下一次申请。

### 3.3 Linux deb 隔离回归

使用同一提交打出的内部候选包。记录来源、提交和包摘要。将 `DEB` 设为该文件的路径。公开 v0.25.0 仅用于复现旧版握手断连。先准备 Python MCP SDK 1.30.0、PyGObject、AT-SPI、Xvfb、xauth、D-Bus、xfwm4、xdotool、xclip、dpkg-deb 和允许创建用户及网络命名空间的 Linux 环境。

```bash
(
	set -eu
	: "${DEB:?请先指定内部候选 deb 的路径}"
	root=$(mktemp -d)
	trap 'rm -rf "$root"' EXIT
	sha256sum "$DEB"
	dpkg-deb -x "$DEB" "$root"
	bash native/tests/mcp-client-smoke.sh "$root/usr/bin/clipkeep"
)
```

[入口脚本](native/tests/mcp-client-smoke.sh)隔离 HOME、XDG、X11、D-Bus 和网络。[X11 适配器](native/tests/mcp_desktop_x11.py)从 `/usr/lib`、`/usr/libexec` 或 `/usr/lib/at-spi2-core` 查找 `at-spi2-registryd`。隔离失败就停止。解包通过只能证明包内程序可用。

### 3.4 Linux 安装、移除与重装

在 GitHub Actions 手动运行 [Linux MCP packages](.github/workflows/linux-mcp.yml)。确认目标提交已推到 `main`，核对返回的运行 ID 和 `headSha`。工作流只读仓库，不发布安装包。

```sh
gh workflow run linux-mcp.yml --ref main
gh run list --workflow linux-mcp.yml --limit 1 --json databaseId,headSha,status
```

[验收脚本](native/tests/linux-mcp-packages.sh)只在一次性 Ubuntu x64 托管机运行。在两个新账号里分别测试 deb 和 AppImage。每个账号先断网再启动 X11，重装时沿用首次安装的资料。检查日志中的两个包摘要、桥路径、协议、重启及两轮移除结果。挂载失败须保留失败步骤，不能以解包代替。

### 3.5 Windows 本机管道与实窗

推送后手动运行 [Windows MCP desktop](.github/workflows/windows-mcp.yml)，核对返回的运行 ID、`headSha` 和两个程序的 SHA-256。只在一次性 Windows 托管机运行。该工作流构建同一提交的调试桌面与桥，不打安装包。

```sh
gh workflow run windows-mcp.yml --ref main
gh run list --workflow windows-mcp.yml --limit 1 --json databaseId,headSha,status
```

[Windows 适配器](native/tests/mcp_desktop_windows.py)使用空的临时资料目录，阻止桌面、桥和 Python 客户端出站后运行[共用 SDK 用例](native/tests/mcp_client_smoke.py)。在首次开启和关闭再开启后，各检查一次身份。

- 另建临时普通账号，即使已知管道名也须在打开时被系统拒绝。同一登录下的 Python 测试进程能打开管道，桌面须在发送挑战前断开。随后配套桥仍能正常握手。
- 对照同一提交的 [Windows CI](.github/workflows/ci.yml)。两端分别改动预期用户 SID、登录 SID 和会话号，须得到 `PermissionDenied`。在同一登录下同时监听两个临时资料目录，反序连接，核对各自收到的标记字节。关闭一边，另一边的原连接及新连接仍须可用。
- 按 R6 核对关闭撤权、托盘退出和重启后的数据。由 Rust 定向测试补验延迟握手、待批请求、已批准但尚未取用的授权以及 R7 边界。

## 4. 只读验收用例

准备两条不同的合成文本 A、B，只手选 A。在内存中保留调用前的快照，用只读连接核对调用后和重启后的所有列。协议、Rust 和真实桌面分别记录结果。各包型复用同一组预期。

| 编号 | 操作 | 通过条件 |
| --- | --- | --- |
| R1 | 空库启动，先连桥，再显式开启 | 默认无端点，桥退出 3 且标准输出为空。开启后仅本机对应用户可连，Unix 目录 0700、套接字 0600 |
| R2 | 发送含版本、能力、客户端信息的初始化，再发无 ID 的 `notifications/initialized`，列工具 | 支持 `2025-11-25` 和 `2025-06-18`。通知前列工具报 `-32000 not_initialized`。通知无回复，随后仅列出只读工具及输入、输出 schema。旧空参数握手仍可取 `result.items` |
| R3 | 无选集读取，再请求未开放工具、传入伪批准参数 | 空选集按 R5 拒绝。后两次返回 `-32602`，同一连接仍可调用。完整错误表见[协议说明](MCP_SERVER.md#传输与身份) |
| R4 | 手选 A，批准一次，再申请 | 首次 `isError=false`。单个文本块的 JSON 等于 `structuredContent`，每项仅含随机 `itemRef` 和 `text`，不含 B。再次读取须重新确认 |
| R5 | 分别拒绝、等待满 60 秒、重新批准 | 前两次均为 `isError=true` 与 `mcp_unavailable`，无结构化正文。过期框消失，新请求可批准，引用更新 |
| R6 | 关闭、再开启、退出重启 | 关闭即移除端点，撤销待确认请求。重开后旧会话仍报 `-32000`。重启保留开关偏好，清空选集和批准。两条记录未变 |
| R7 | 单测覆盖选集、参数、正文和帧边界，混入已修改、待删或敏感条目 | 最多手选 20 条。每次只取前 1 至 10 条，默认至多 10 条。单条最多 8 KiB，序列化消息最多 64 KiB。整批失败时不交出部分正文，超限结果后仍可列工具 |
| R8 | 关闭开关，移除测试客户端条目，退出桥和桌面，移除候选包 | 无残留进程、可连接端点或自动重连。分开记录安装文件、配置和合成历史的去留，核对重装后无旧选集或批准 |

## 5. 任务与状态

任务状态只在本节维护。同一项只由一个执行者领取。先核对前置条件，再将「待执行」更新为「进行中」。缺环境标「阻塞」并写恢复条件。需要新增授权标「待决策」。满足该行的验收条件并附证据后才标「已完成」。

### 5.1 既有功能与未结项

| 项目 | 状态 | 保留的验收条件与依据 |
| --- | --- | --- |
| 旧版 P4 内存与唤起 | 进行中 | [Windows 4 对短测](PERFORMANCE.md#p4-windows-webview2-短测)唤起中位数增加 5.15 ms。先复算已有数据。隐藏、峰值各降至少 5%，首屏与唤起不退化。Linux RSS、Windows 工作集和私有提交量分开报告。禁止续跑已停止的长测 |
| 旧版 P5 Windows 主题 | 待执行 | [三种材质](THEME_PLAN.md)分别验浅深色及 100%、150% 缩放。双色桌面对照轻透 82%、88%、100%。正文与菜单不透，取消不写，重启保留，输入法和预览焦点正常。留实窗截图和设置差异 |
| 桌面与 Android 筛选 | 已完成 | [v0.25.0](RELEASE_NOTES.md)已交付四种收藏与分组状态及别名。改查询时重跑 `cargo test --locked --manifest-path native/core-tests/Cargo.toml --test search_contract --test image_paging --test ocr_paging`，核对只读、跨页和定位恢复 |
| Windows · 保存与重编 Combo | 待执行 | 沿用[现有 Combo 编辑器](ui/src/components/PasteCombo.vue)，编辑完成后可将组合保存为历史中的一条独立复制条目。支持收藏、取消收藏和编辑备注（注释）。选中该条目按空格，直接进入 Combo 编辑器 |

**保存与重编 Combo 的验收**

1. 用三条记录组一个 Combo，设置默认 `Tab`，第一处改为自定义文字「、」。保存后列表只新增一条可复用的 Combo，能从该条目再次复制，原记录不变。保存和打开编辑器都不触发粘贴。保留[原有一次性组合](GUIDE.md#用-combo-连续填写表单)。
2. 收藏并加备注，重启后通过 `/fav` 和 `/note` 找回这一条。按空格还原成员、顺序、默认分隔与各位置的覆盖设置。改序后保存更新原条目，保留收藏与备注，重新使用时按新顺序执行。按 Esc 放弃修改后内容不变。
3. [列表键盘操作](ui/src/App.vue)只对选中的 Combo 改派空格。普通文字和图片仍按原规则预览，输入框可输入空格。实现前明确源记录变更或删除时的处理，以及含图片或按键的组合如何复制。覆盖重启、失效提示与备份恢复，避免静默丢项或意外发键。

更名、可靠性 C0 至 C8、性能 N3、旧版 P1 至 P3 和 P6 的结果见[历史规格](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/SPEC.md)。换版与故障回归沿用[可靠性清单](RELIABILITY.md)。

### 5.2 桌面适配与 MCP

| 编号 | 状态 | 前置条件和实现范围 | 验收与证据 |
| --- | --- | --- | --- |
| P0-1 | 已完成 | [桌面 API](ui/src/api.ts)、[Android 存储](android/app/src/main/java/com/clipkeep/android/ClipStore.java)与[界面](android/app/src/main/java/com/clipkeep/android/MainActivity.java)、Rust 注册表及工具 | §3.1 自检和 [CI](.github/workflows/ci.yml)报告未分类变化 |
| P0-2 | 已完成 | [解析](native/src/mcp.rs)、[桌面会话](native/src/mcp_session.rs)、[桥](native/src/bin/clipferry-mcp.rs)、[只读快照](native/src/mcp_history.rs)与[过期提示](ui/src/App.vue) | §3.2 与 §3.3 通过。[Linux 内部 deb 记录](MCP_SERVER.md#linux-隔离客户端回归)覆盖 R1 至 R6，边界由 Rust 补验 |
| P0-3 | 已完成 | 用 `08102f0` 构建 [Linux x64 deb、AppImage](scripts/package-linux.sh)。在可还原的 X11 测试机安装 deb，另用全新账号运行 AppImage | [Ubuntu 24.04.5 实包验收](MCP_SERVER.md#linux-安装移除与重装)通过 R1 至 R6、R8。各用随包桥，重装后资料不变、开关关闭，未继承选集和批准 |
| P0-4 | 阻塞 | [Windows 命名管道](native/src/mcp/windows.rs)和[桥](native/src/bin/clipferry-mcp.rs)复用 P0-2 的[桌面会话](native/src/mcp_session.rs)与授权。同步[开关](native/src/settings.rs)和清单 | 双端检查身份，错误用户、跨会话或跨资料连接不得取得数据，关闭时撤权。[Windows R1 至 R7 与 Linux 回归](MCP_SERVER.md#windows-本机管道与-unix-回归)通过。macOS 未分到托管机，待 Apple Silicon [CI](.github/workflows/ci.yml) 通过阻塞读取、旧版及协商握手回归后结项 |
| P0-5 | 待执行 | P0-4 通过后检查 [NSIS 与便携包](scripts/package-windows.ps1)中桥的路径、版本和发现方式。分别使用独立资料 | 两种包各跑 R1 至 R8。并存时不能串库、串开关或沿用选集。验证替换、卸载和删除便携目录互不影响 |
| P0-6 | 待执行 | 在隔离 Apple Silicon 账号挂载 [DMG](scripts/package-macos.sh)，从安装位置启动应用和包内桥 | 检查套接字权限，运行 R1 至 R8。把真实 SDK 结果与[托管机生命周期测试](native/tests/macos-smoke.sh)分开。未签名公证的内部验证不能作为分发验收 |
| P0-7 | 待执行 | 汇总实包结果，补锁屏、切换用户、客户端退出与撤权测试。按[接入说明](MCP_SERVER.md#安装与调用路径)核对配置预览、绑定诊断和移除 | 每个声明可用的入口都有实包成功、拒绝、撤权证据。未验第三方宿主或离线策略时列明限制。锁屏与切换用户后不得沿用旧批准 |

**P0-3 执行顺序**

1. 在准备好依赖的隔离 Linux x64 构建机运行 `bash scripts/package-linux.sh`。记录提交和两个包的摘要。先跑 §3.3，核对应用与桥均来自候选包。
2. 在一次性测试机安装 deb，从安装目录运行 §3.3 的冒烟脚本。换全新环境，从 AppImage 启动应用。核对其挂载目录内的桥，不能借用 deb 的桥。脚本依赖相邻的两个可执行文件，若只测了解包目录，须另验启动器。
3. 每个包在系统移除前关闭 MCP，退出客户端和应用。deb 走包管理器卸载，AppImage 移除测试副本。按 R8 核对后重装。只清理本次创建的测试环境。

平台边界沿用[桌面适配记录](DESKTOP_PLATFORMS.md)。Linux 未知来源默认不采集，Wayland 和 XWayland 仅支持前台复制。macOS 首批仅 arm64，采集与辅助功能分开授权，默认仅复制。登录、双编辑器切焦、撤权及跨版本保留仍需[实机验收](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md#用户-mac-离线待验)。Android 无 Agent 服务。

### 5.3 需要另行授权的能力

以下各行只列决策与验收条件。先明确范围、字段、有效期、留存和撤销方式，再修改[工具契约](MCP_SERVER.md#工具契约)和清单。不同入口共用 Rust 权限检查、版本、错误和测试样本。

| 编号 | 状态 | 需要决定什么 | 获准后的首个验收场景 |
| --- | --- | --- | --- |
| P1 读取 | 待决策 | 允许查询哪些记录、分组、字段及附件，是否允许分页、计数、引用重读 | 复用[搜索解析](native/src/search.rs)和[查询](native/src/db.rs)。先限定记录与字段，再匹配、计数、排序、分页。屏蔽字段不能改变命中或总数。游标和引用绑定客户端、授权、范围、查询与数据版本，变化或撤权即失效 |
| P2 写入 | 待决策 | P1 后分别授权提案、实际写入和回执留存。约定清除方式 | 查未分组收藏，提议归组并加备注。本机显示前后差异和附加归属变化，用户逐项勾选。显式目标值、版本前置条件和操作 ID 在同一事务核对。拒绝零写入，重复只生效一次，冲突拒绝，失败整批回滚。刷新后凭回执重读，断连先查结果，未知时不重做 |
| P3 平台与高风险操作 | 待决策 | 分项决定图片、OCR、模板、批量整理、剪贴板、回贴、备份、设置、LAN 与 Android 主动交接 | 区分原文、草稿、已存文字及展开结果。图片引用有期限和大小限制。写剪贴板不触发采集或自动转发。区分发键与实际接收。发送前核对目标和内容，永久删除单独审核。移组、软删、撤销、清空、恢复和换库后核对增量或重新同步 |

P1 用 0、1、10、11、20 条选集对照相同权限的 UI。第 11 至 20 条须能翻到，完整遍历不重不漏。覆盖 `/fav`、`/unfav` 与 `/grouped`、`/ungrouped` 的四种组合、别名、`//`、关键词、组内查询、同时间排序和多组去重。仅在获准扩大范围后测第 80、1,000 条跨页及翻页时插入、删除。比对记录身份、顺序和总数，不向客户端暴露库内 ID。

## 6. 完成一个任务

1. 按任务编号记录提交、命令、环境、样本量、结果、未覆盖项与证据链接。把协议、性能、可靠性明细分别放到 [MCP_SERVER.md](MCP_SERVER.md)、[PERFORMANCE.md](PERFORMANCE.md)、[RELIABILITY.md](RELIABILITY.md)。
2. 核对每次推送对应的 CI 和作业步骤。未获分配的作业记为未执行。测试失败时保留最小复现，修复后复验。发生越权或数据差异时停止扩大范围。
3. 更新 §5 对应行，替换 [HANDOFF.md](HANDOFF.md) 的当前进度。旧版记录用固定提交链接追溯。不要追加整轮日志。
4. 本轮 AI Ready 不发布、不打标签。以后按当次安排和项目约定选平台，更新版本与说明，再用 [Release 工作流](.github/workflows/release.yml)构建发布。核对远端提交、公开下载与同次产物，在下载目录执行 `sha256sum --strict --check SHA256SUMS`。不移动已有标签，不覆盖已发布文件。
