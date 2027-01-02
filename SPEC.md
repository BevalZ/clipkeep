# 拾贴 ClipFerry（原 clipkeep 二开）大 Spec（v0.3，负责人 2026-12-28 晚定新阶段）

状态：v0.3 · 2026-12-28 晚 · Codex 审阅 16 项已吸收（v0.2），负责人同晚改定新阶段顺序：**先新增功能与 UI 优化，再性能机制优化**（更少内存、更快启动、无卡点）；软件已更名为拾贴 ClipFerry，本阶段要把二开作品与原作者软件明确区分（仓名、包名、文件、标识全面核对）。可靠性硬化块保留在新阶段之后。

## 1. 总目标

顺序固定（负责人 2026-12-28 晚）：① 闭合 v0.18.1 发布缺口 → ② 更名核对与二开区分 → ③ 新增功能与 UI 优化 → ④ 性能机制优化（占用更少内存、更快启动、无卡点，均可量化）→ ⑤ 可靠性硬化（防重放、故障注入、发布演练）。

性能承诺范围（clip-3 决策）：数据库路径指标 + Windows 实机端到端抽测（启动时长、常驻/峰值内存、IPC/渲染卡顿记录在案），不承诺未测平台的端到端阈值。

## 2. 非目标与边界

- 新增功能与 UI 优化为本阶段第一主线（负责人改定）；Android 功能追平仍不做，协议升级保持旧 Android 互通（clip-7 决策：渐进协议，不提高最低版本）。更名不得破坏既有用户数据：数据目录、备份格式、协议标识的迁移必须兼容或自动迁移并可回滚。
- 不移动已发布标签、不重复发布；发布遵循仓内 AGENTS.md 偏好（提交、推送、Actions Release、核验 SHA256SUMS）；每块发版范围见 §5 表内 release 列（clip-15），publish 需单独授权，watchdog 默认不发布。
- 数据库 schema 变更必须附旧版兼容验证与迁移契约（clip-8）：旧程序打开新库的行为、中断恢复、回滚手段写明后才落地。
- 明文备份可能包含已移除内容等既有风险提示不弱化；索引明文复制与删除残留纳入数据/隐私验收（clip-14）：FTS 若复制正文/备注/OCR，删除保证与隐私提示同步更新，必要时禁用某类字段索引。

## 3. 当前状态（证据，统一格式：commit/命令/环境/报告，clip-16）

- **Windows x64 [v0.23.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.23.0) 已正式发布**　2027-01-02 13:22:53 UTC，包含粘贴 Combo、多选删除和右键菜单删除撤销。Android 保持 v0.15.0。
  - **commit**　标签指向 [`12fa96f`](https://github.com/BevalZ/clipkeep/commit/12fa96f9e030a8fd734e11a84c2808e0ee810eec)。[Release](https://github.com/BevalZ/clipkeep/actions/runs/53302808898) 首轮通过。
  - **命令与环境**　Manjaro Linux x86_64 上运行 `sha256sum --strict --check SHA256SUMS`、`cmp` 和 `7z t`。隔离 Windows 桌面使用公开包、WebView2、合成历史和原生输入框。
  - **报告**　公开文件与同次构建 3/3 一致，[实窗 4/4](https://github.com/BevalZ/clipkeep/actions/runs/53303711625)通过。[升级、交互与 CI 范围](HANDOFF.md#v0230-正式发布核验)
- **P3 Windows 设置页更新及运行中覆盖通过**　2026-12-31 UTC，公开 v0.21.0 与 v0.22.0 安装版。未改产品，未发布。
  - **commit**　主分支 [`293a5cd`](https://github.com/BevalZ/clipkeep/commit/293a5cd1d87b8020e7cfe7caddcc2b3a2b87a4b3) 已完成发布记录收尾，[CI 52897472134](https://github.com/BevalZ/clipkeep/actions/runs/52897472134) 四项通过。独立 QA 分支由 `f7ba1a3` 扩展至 [`5ccb940`](https://github.com/BevalZ/clipkeep/blob/5ccb940403c0ab29a58eb123b3f1e6719312ff1e/native/tests/upgrade_qa.py)。
  - **命令**　按 [§5.1](#51-发布后改进清单2026-12-31) 执行更新器单测、匿名下载校验和 Windows 安装测试。另用 `gh run view 52898846116 --log` 比对各包的 `checks.jsonl`。
  - **环境**　Manjaro Linux x86_64 和五台隔离 Windows Server 2025 x64 桌面，公开 NSIS、WebView2、UI Automation 与合成历史。
  - **报告**　更新器 6 项单测与 [Windows QA 五项](https://github.com/BevalZ/clipkeep/actions/runs/52898846116) 均通过。两条升级路径完成回退及再升级，安装身份、图片、已保存文字及搜索正常。取消下载和安装前摘要错误均保留可用的旧进程。全新安装不自动弹出说明。[进程、数据、截图与限制](HANDOFF.md#p3-windows-设置页更新与运行中覆盖)
- **Windows x64 [v0.22.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.22.0) 已正式发布**　2026-12-31 03:41:34 UTC，包含 P2 图片翻页改动与升级说明。Android 保持 v0.15.0。
  - **commit**　标签指向主分支 [`907d998`](https://github.com/BevalZ/clipkeep/commit/907d9982b02a72a469ee2764c5567be24f378b31)，原有 26 个标签未变。候选和公开包分别在 QA 分支 [`bde6884`](https://github.com/BevalZ/clipkeep/commit/bde6884e7120f0ba4036f2e216f871fa3326cb4d)、[`f7ba1a3`](https://github.com/BevalZ/clipkeep/commit/f7ba1a3c4cf65eb2aa3aaba32e4ea03525f28560) 验证。
  - **命令**　`git ls-remote --tags --refs origin`、`sha256sum --strict --check SHA256SUMS`、`cmp`、`gh run view <run> --log`。两份公开 EXE 和重算清单与同次构建逐字节一致，v0.21.0 更新器识别安装版 URL、大小与摘要。
  - **环境**　Manjaro Linux x86_64、WebKitGTK 实窗与 Chromium 模拟 IPC。Windows Server 2025 x64 隔离桌面运行公开 EXE 和 WebView2。
  - **报告**　[主分支 CI 52893964786](https://github.com/BevalZ/clipkeep/actions/runs/52893964786)、[Release 52895090349](https://github.com/BevalZ/clipkeep/actions/runs/52895090349)、[候选三组](https://github.com/BevalZ/clipkeep/actions/runs/52894812906)和[公开包四组](https://github.com/BevalZ/clipkeep/actions/runs/52895854966)均通过。新便携配置不弹，升级后只弹一次，设置页下载、自动重启和文字历史核对通过。[文件、作业、截图与限制](HANDOFF.md#v0220-正式发布核验)
- **P1 图片与已保存的 OCR 升级回退通过**　2026-12-31 UTC，v0.20.0 与 v0.21.0 共用临时数据目录。仅新增测试和文档，未发布。
  - **commit**　[`be02bde`](https://github.com/BevalZ/clipkeep/commit/be02bde1b304e64e44df5a33af9a5c687725af59) 登记 §5.1 的六个改进块，[`b5e5637`](https://github.com/BevalZ/clipkeep/commit/b5e563779805a7e66cbf0c2dd77f9d0bd9e2ef4a) 实现 P1。
  - **命令**　`bash scripts/verify_image_upgrade.sh` 和 `cargo test --locked --manifest-path native/core-tests/Cargo.toml`。
  - **环境**　Manjaro Linux x86_64，Rust 1.101.0，分别编译 `f982309` 和 `ac3b786` 的存储模块。[主分支 storage](https://github.com/BevalZ/clipkeep/actions/runs/52875500922/job/163691157918) 对当前代码运行同一用例。
  - **报告**　再升级后两张图及各自文字完整。首次升级只删除无引用的原图与缩略图。七组本地故障对照均被检出。[主分支 CI 52875500922](https://github.com/BevalZ/clipkeep/actions/runs/52875500922) 四项通过。[四步结果与验证范围](HANDOFF.md#p1-图片与已保存文字的升级回退)
- **Windows x64 [v0.21.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.21.0) 已正式发布**　2026-12-30 17:25:06 UTC，公开下载与同次构建核验通过。Android 保持 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。发布时第 5 节原有的 16 块均已完成。
  - **commit**　标签 `v0.21.0` 指向主分支 [`ac3b786`](https://github.com/BevalZ/clipkeep/commit/ac3b786a2f8e2ed32dd4a39d107698323b2e05bc)，包含 Alt 拆分、快捷键防误触和列表滚动边界调整。原有 25 个标签指向未变。
  - **命令**　`git ls-remote --tags --refs origin`、`sha256sum --strict --check SHA256SUMS`、`unzip -t release-windows-x64.zip`、`cmp`。三份公开文件和 Actions ZIP 的大小与 SHA-256 均匹配 GitHub 记录，两项严格校验均为 `OK`，两份 EXE 和重算清单逐字节一致。
  - **环境**　Manjaro Linux x86_64 核对下载、升级回退和 Android 双向回环。用公开包内嵌资源完成 Chromium 161 模拟 IPC 回归和 WebKitGTK 2.54.5 实窗检查。[Windows Server 2025 发布前实窗](https://github.com/BevalZ/clipkeep/actions/runs/52800334262)使用候选版，公开版补测见下。
  - **报告**　[主分支 CI 52800664473](https://github.com/BevalZ/clipkeep/actions/runs/52800664473) 四项通过，[Release 52801249688](https://github.com/BevalZ/clipkeep/actions/runs/52801249688) 成功。[文件摘要、构建比对与升级兼容](HANDOFF.md#v0210-正式发布核验)
- **v0.21.0 公开版 Windows 实窗与回退已通过**　2026-12-30 UTC，发布时列出的 Windows 未测项已完成，未发现产品缺陷。
  - **commit**　仅在 `qa/preview-021-cj6u9t6s` 将测试和 CI 从 `363bef5` 更新到 [`9e87600`](https://github.com/BevalZ/clipkeep/commit/9e87600632b7f1b156bb84d337900b5e6491238f)。实测公开 v0.21.0（`ac3b786`）及 v0.20.0（`f982309`）。
  - **命令**　本地和两台 Windows runner 均先核对六份匿名下载的大小与 SHA-256。两个作业各运行 `python -Bu native/tests/public_assets.py`，再分别执行 [实窗脚本](https://github.com/BevalZ/clipkeep/blob/9e87600632b7f1b156bb84d337900b5e6491238f/native/tests/preview_qa.py) 和 [安装版、便携版升级脚本](https://github.com/BevalZ/clipkeep/blob/9e87600632b7f1b156bb84d337900b5e6491238f/native/tests/upgrade_qa.py)。[完整命令与逐项证据](HANDOFF.md#v0210-公开版-windows-实窗与回退)
  - **环境**　GitHub 托管 Windows Server 2025 x64，WebView2、UI Automation、SendInput、两个原生 EDIT 输入框和独立临时数据。只编译测试夹具。
  - **报告**　[首次 QA](https://github.com/BevalZ/clipkeep/actions/runs/52844828058/job/163587332657#step:8:32)误判一次 Esc 即退出 Windows 系统菜单。[QA 52846545295](https://github.com/BevalZ/clipkeep/actions/runs/52846545295) 按实际菜单状态退出后，公开便携版的 Alt 拆分与原光标粘贴、组合键隔离、去重确认防误删、`/img` 与 `/size` 筛选及键盘选中均通过。[9 张截图](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/artifacts/18280222291) · [安装版覆盖与便携版替换](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/job/163594187454)均通过 0.20.0 → 0.21.0 → 0.20.0 → 0.21.0，各保留 4 条合成文本，schema 6 和完整性检查正常。
- **Windows x64 [v0.20.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.20.0) 已正式发布**　2026-12-30，[`f982309`](https://github.com/BevalZ/clipkeep/commit/f9823098cd8b554442f51fc1c26c7defaf19554c) 包含桌面去重、界面材质、预览编辑和两轮性能改动。[主分支 CI](https://github.com/BevalZ/clipkeep/actions/runs/52788764093) 与 [Release](https://github.com/BevalZ/clipkeep/actions/runs/52790025339) 通过。公开安装版和便携版均通过 `SHA256SUMS` 严格校验，逐字节匹配构建产物。Android 保持 v0.15.0。[下载摘要、包体差值和跨版本验证](HANDOFF.md#v0200-正式发布核验)
- **性能第二轮已完成，部分指标未达目标**　`61edbb0` → `5463fb8`。并行订阅，数据库恢复与隐藏窗口初始化重叠，Linux 复用托盘菜单，隐藏后释放首行及文本预览缓存。Manjaro Linux x64、WebKitGTK 2.54.5，10 万条合成历史，三组各 21 对热样本。经典首屏 p50 缩短 12.4%、11.5%、13.1%，唤起方向不一致。Linux 托盘开关 100 次后进程数从 104 降至 4。常规隐藏及峰值 RSS p50 变化均在 0.2% 内，搜索及翻页 p95 未达目标，深页 p95 三次增加 11、3、4 ms。Windows WebView2 实窗未测。该轮开发时版本保持 0.19.2，未单独发布。
  - [命令与验证](HANDOFF.md#第二轮验证) · [分段、材质及五组长测](PERFORMANCE.md#性能第二轮) · [深页核对](PERFORMANCE.md#深页核对) · [探针 CI 52716816812](https://github.com/BevalZ/clipkeep/actions/runs/52716816812) · [逐页复算 CI 52766867206](https://github.com/BevalZ/clipkeep/actions/runs/52766867206)
- **性能第一轮已完成**　以 `db337a4` 为基线，`cffcbed` 停止取消后的邻近页补读，`bbc218e` 复用已测高度与本地时间，`850cacb` 保存复现脚本与逐轮数据。Manjaro Linux x64、Chromium 161 模拟 IPC，三种材质各 21 对热样本，每轮读高中位数 5,327 → 502，提示累计耗时降 48.0%–51.1%，帧间隔 p95 约 16.7–16.8 ms。隐藏或换词后旧请求 4 → 2，正常跨页恢复和键盘流通过。Windows WebView2 实窗未取得有效样本。该轮开发时版本保持 0.19.2，未单独发布。
  - [命令与验证](HANDOFF.md#第一轮验证) · [滚动、绘制和取消对照](PERFORMANCE.md#性能第一轮) · [主分支实现 CI 52703277656](https://github.com/BevalZ/clipkeep/actions/runs/52703277656) · [回归 CI 52704265271](https://github.com/BevalZ/clipkeep/actions/runs/52704265271)。
- **Windows 主题第 1 步随 v0.20.0 发布**　[`8731384`](https://github.com/BevalZ/clipkeep/commit/87313844d83db7b486e4a1d696e3aab68d0558d7) 增加实底苹果风和轻透背景滑块。滑块只改变窗口底，正文、选中项、搜索框、菜单和预览保持实底。
  - 在 Manjaro Linux x64 上，桌面库 151 项、格式、严格 Clippy、生产构建、六组浏览器回归和 108 组模拟布局通过。[命令、环境与报告](HANDOFF.md#苹果风与滑块验证) · [主分支 CI 52633244200](https://github.com/BevalZ/clipkeep/actions/runs/52633244200) 四项作业通过。
  - [Release 52633249312](https://github.com/BevalZ/clipkeep/actions/runs/52633249312) 仅构建 Windows x64，`publish=false`、`include_android=false`。解压后用 `wc -c` 和 `sha256sum` 核验，安装版 3,003,347 字节，便携版 8,567,808 字节，均小于同环境重建的 `af33f0d` 和公开版 v0.19.2。[体积差值和 SHA-256](HANDOFF.md#windows-x64-体积)
  - 本次未测 Windows WebView2 实窗的桌面透出、不同缩放、焦点、真实输入法和系统 OCR。
- **C6 已验收、完成主分支 CI 收尾并发布**　Windows v0.19.2 完成[独立 CI 演练](https://github.com/BevalZ/clipkeep/actions/runs/52522821630)。升级、回退、跨版本备份、图片文字缺失提示与恢复、公开下载正反对照均通过。主分支提交 [`9f86a86`](https://github.com/BevalZ/clipkeep/commit/9f86a86e9fb56f00474abdf85ec55d8c9574fe52) 的 [CI run 52524636800](https://github.com/BevalZ/clipkeep/actions/runs/52524636800) 及发布准备提交 [`40c1f5c`](https://github.com/BevalZ/clipkeep/commit/40c1f5cb5bf95f0e6b56360f32203e41fcc66eca) 的 [CI run 52532212596](https://github.com/BevalZ/clipkeep/actions/runs/52532212596) 均为 `success`，四项作业全部通过。[Release 52533136687](https://github.com/BevalZ/clipkeep/actions/runs/52533136687) 的 `version`、`desktop`、`publish`、`verify` 成功，Android 按 Windows-only 范围跳过。标签 [v0.19.2](https://github.com/BevalZ/clipkeep/releases/tag/v0.19.2) 已发布，公开安装版、便携版和 `SHA256SUMS` 严格校验通过并与同次构建逐字节一致。Android 保持 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。[发布核验记录](HANDOFF.md#v0192-正式发布核验)
- **v0.19.1 已发布**　2026-12-29，Windows x64 [正式版](https://github.com/BevalZ/clipkeep/releases/tag/v0.19.1) 对应 `3993567`，[主分支 CI](https://github.com/BevalZ/clipkeep/actions/runs/52471739846) 与 [Release](https://github.com/BevalZ/clipkeep/actions/runs/52472545047) 均通过。已在 Linux x64 上核对公开下载、SHA256SUMS、构建产物与旧版更新检查。Android 保持 v0.15.0。[本版核验](HANDOFF.md#v0191-发布核验) · [v0.19.0 核验](HANDOFF.md#v0190-发布核验)
- **C0 复核**　2026-12-28 在 Linux x64 核实 [v0.18.1](https://github.com/BevalZ/clipkeep/releases/tag/v0.18.1) 已于 11:58:54 UTC 发布，远端标签对应主分支提交 `4d7ed8e`。后续 [v0.18.2](https://github.com/BevalZ/clipkeep/releases/tag/v0.18.2) 对应 `8f601db`，是本阶段的实际 Windows 开发基线。两个版本的正式发布、下载、校验和 Actions 构建产物均已复核。[命令与证据](HANDOFF.md#c0-发布复核)
- N3 前性能基线（10 万条合成历史，Linux tmpfs，release 构建，数据库路径）：普通全文子串搜索中位数约 218 ms（仍扫描正文）；/ocr 在 1 万张已保存文字时约 26.9 ms；定位与空筛选毫秒级。不含 IPC/WebView2/实体磁盘。
- **N3 C2**　`ad1b3ee`，Linux x64 tmpfs，10 万条历史、1 万张保存文字的图片，`/ocr 票据` 偏移 9,997 热 p50 / p95 为 9.149 / 9.432 ms。[基准及 clip-5 提案](PERFORMANCE.md#n3-c2--图片文字分页) · [实际验证](HANDOFF.md#实际验证--c2)
- **N3 C1**　`abd3f99`、`c5c612d`，Linux x64 tmpfs，10 万条历史、18 个查询场景。两种 FTS5 方案均有漏项及常见词退化。负责人于 2026-12-29 确认维持扫描，不引入全文索引。[基准与语义差异](PERFORMANCE.md#n3-c1--全文搜索评估) · [门槛提案](PERFORMANCE.md#g-c1-门槛提案) · [实际验证](HANDOFF.md#实际验证--c1)
- Windows 桌面已有手工验收及独立 QA 分支自动化实测（[v0.18.2 五项复测](https://github.com/BevalZ/clipkeep/actions/runs/52321715905)）。主分支常规 CI 未运行这些可交互桌面用例，见 [可靠性](RELIABILITY.md)。
- **C5**　`3993567` 在 Linux x64 通过[五类故障注入回归](HANDOFF.md#c5-故障注入回归)，含 13 项定向测试。保留本机 Android 软件模拟器的超时记录，另已核实 v0.15.0 的 Android 15 模拟器 CI 通过该用例。[clip-10 环境限制与复核](RELIABILITY.md#android-预览生命周期)
- **C3**　2026-12-29，桌面候选版 `5783d6b` 已按 G-C2 实现有界接收缓存，保留 LAN 0.4。[实现 CI 52441098967](https://github.com/BevalZ/clipkeep/actions/runs/52441098967) 与 `94fdd22` [收尾 CI 52443531641](https://github.com/BevalZ/clipkeep/actions/runs/52443531641) 均四项通过，本地 `artifacts/c3/` 的 22 份实现证据与 `closure/` 下 6 份收尾记录均通过 SHA256SUMS 校验。[设计与回退](LAN_PROTOCOL.md#c3-桌面接收端防重放) · [Android v0.15.0 双向验证与归档](HANDOFF.md#c3-局域网防重放)
- **C4**　[Windows 实测 52465512154](https://github.com/BevalZ/clipkeep/actions/runs/52465512154)通过微软拼音、资源管理器 F2 和 Ctrl+V 发送前四组对照。[结果和环境](HANDOFF.md#c4-windows-实机路径补测)

## 4. 决策门

2026-12-29 负责人委托 Morrow 代行决策门授权，可判断的事项直接授权并汇报，无法决定的事项上报负责人。正式发布仍需负责人单独授权。

- **主题第 1 步已决（2026-12-30，负责人授权 Morrow 代定）**　增加轻透背景滑块，默认 88%，按文字对比度将范围定为 82%–100%，步长 1%。拖动时只在本地预览，松手且值变化时提交一次，同值或取消不写入。新增材质选择苹果风，采用接近系统原生的克制外观。水晶、极光保留为后续备选，本轮不实现。默认材质仍为经典，三个材质都支持浅色、深色和跟随系统。本轮不改版本、不建标签、不发布。正式发布等待负责人单独授权。[性能第一轮](THEME_PLAN.md#5-主题完成后的两轮性能优化)已由 watchdog 派发，发布授权独立处理。
- G-C0 已满足。v0.18.1 既有发布经复核有效，保留后续 v0.18.2 改动。所有新发布仍需负责人单独授权，禁止移动标签和重复发布。
- G-C1 已决（负责人 2026-12-29）。保留现有全文子串扫描，不引入 unicode61 或 trigram 索引。继续保留大小写、LIKE 转义、精确匹配、排除词及备注、图片来源和 image_ocr 组合语义（clip-4）。C1 的数值门槛保留为评估提案。
- G-C2：防重放保证等级。决策已定（clip-6）：有界会话缓存（不改协议兼容面），密钥泄露不在本阶段范围；重放不得重复保存/写剪贴板。
- G-C3：每块发版范围，见 §5 release 列；协议变更在未发 Android 时可合入（因保持互通）。

## 5. 分块表（顺序按 clip-12 重排：先选型与设计，后落地，最后故障注入与发布演练做完整回归）

| 块 | 目标 | 交付与验收 | release | 状态 |
|---|---|---|---|---|
| C0 | v0.18.1 发布闭合 | [主分支、既有发布、标签和公开下载校验](HANDOFF.md#c0-发布复核)，无需重发 | Windows | 已完成 |
| N1 | 更名核对与二开区分 | 全面核对仓名、包名、bundle 标识、数据目录、二进制名、文档与 UI 文案中 clipkeep 残留；区分对外品牌（拾贴 ClipFerry）与内部兼容标识，逐项改名或登记保留理由；数据/备份/协议兼容验证；README 写明二开来源与新增内容 | Windows | 已完成 |
| N2 | 新增功能与 UI 优化 | 前置为 N1。先从 HANDOFF/积压清单与使用缺口提出功能+UI 清单（价值/成本/风险），按小步交付逐项实现并验收；UI 优化含信息层级、空状态、键盘流与视觉一致性；每项完成更新 HANDOFF | Windows | 已完成 |
| N2 补充 | 桌面版一键清除重复 | 监督代行决定，按整条内容及首尾、行尾空白和换行差异分组，合并元数据。[`/dedup` 和设置共用预览](HANDOFF.md#n2-补充--桌面版一键清除重复)，确认后清理。开发阶段只推送 main 并核对 CI，随后负责人另行授权发布 | Windows x64 v0.20.0 | 已完成 |
| N3 | 性能机制优化 | 前置为 N2。在 N2 完成后做：启动时长、常驻/峰值内存、搜索与分页卡顿的机制级优化（含原 C1 索引评估与 C2 /ocr 优化）；基准可复现（种子/查询集/冷热/p50p95），优化前后对照，语义红线不变。负责人 2026-12-29 允许扩展至 `native/src/db.rs`、`native/core-tests` 基准与测试、`PERFORMANCE.md`，不改 schema。`8485f97` [数据库路径已验收](HANDOFF.md#实际验证--n3-数据库)，[性能对照](PERFORMANCE.md#n3-启动与图片分页)已记录，负责人 2026-12-29 授权的 [Windows 整机抽测](HANDOFF.md#n3-windows-整机抽测)已完成。`17be45c` 修复隐藏主窗口提前抢前台，[修复后两次各 21 对复测](PERFORMANCE.md#修复后对照-n2)及独立桌面回归通过 | 不发版 | 已完成 |
| C1 | 全文搜索性能评估（并入 N3） | 前置为 N2 后进入 N3。可复现基准（种子/查询集/冷热/p50p95/迁移成本/写入开销）对比 FTS5、trigram、现状；语义差异清单；选型建议与维持扫描阈值提案；不改 schema。G-C1 已选维持扫描 | 不发版 | 已完成 |
| C2 | /ocr 大规模优化（并入 N3） | 前置为 N2 后进入 N3。1 万张已保存文字场景：目标中位数 ≤15 ms 或证明现 26.9 ms 已达标并给出依据（clip-5 决策门槛提案）；storage_perf 前后对照；在 G-C1 前独立执行 | 不发版 | 已完成 |
| C3 | 防重放升级设计与桌面实现 | 前置为 N3。2026-12-29 负责人授权本块一并实施桌面防重放。交付[威胁模型、有界会话缓存、旧 Android 互通矩阵与升级回退](LAN_PROTOCOL.md#c3-桌面接收端防重放)，保留 LAN 0.4。[实现与验收](HANDOFF.md#c3-局域网防重放) | 不发版 | 已完成 |
| C4 | Windows 实机路径补测 | [Windows 实测 52465512154](https://github.com/BevalZ/clipkeep/actions/runs/52465512154)及[记录](HANDOFF.md#c4-windows-实机路径补测)。保留[粘贴保证范围](RELIABILITY.md#windows-桌面验收) | 不发版 | 已完成 |
| C7 | 搜索方案复核 | 按 G-C1 保持扫描，完成[查询语义、schema 6 与索引复核](RELIABILITY.md#搜索与互通复核) | 不发版 | 已完成 |
| C8 | 防重放实现 | 在 C3 实现，候选版 `858bc22` 已[复核有界缓存及 Android v0.15.0 双向互通](HANDOFF.md#c7-搜索与-c8-互通复核) | Windows | 已完成 |
| C5 | 故障注入回归扩展 | 前置为 C7+C8。数据库损坏、恢复中断、容量不足、并发删除与保存、设置并发的[自动化契约与用例](HANDOFF.md#c5-故障注入回归)均已通过。[PreviewLifecycleTest 环境限制](RELIABILITY.md#android-预览生命周期)已记录 | 不发版 | 已完成 |
| C6 | 发布流水线硬化演练 | 前置为 C5。已完成[安装版与便携版升级、回滚、备份跨版本往返](RELIABILITY.md#c6-升级回滚与备份)，明示旧版重新导出丢失 `meta.ocrText` 的风险并验证恢复。主分支 CI [52524636800](https://github.com/BevalZ/clipkeep/actions/runs/52524636800) 与发布准备 CI [52532212596](https://github.com/BevalZ/clipkeep/actions/runs/52532212596) 四项作业均通过。[Release 52533136687](https://github.com/BevalZ/clipkeep/actions/runs/52533136687) 的 Windows 构建、发布和公开下载校验均通过，v0.19.2 已发布，Android 保持 v0.15.0 | Windows | 已完成 |
| 主题第 1 步 | Windows 轻量主题与预览交互 | 经典、轻透、苹果风及滑块完成[兼容与交互验证](HANDOFF.md#苹果风与滑块验证)。两份 EXE 均通过[零增长验收](THEME_PLAN.md#61-安装包按字节比较)。实窗未测项见 §3 | 不发版，待负责人授权 | 已完成 |
| 性能第一轮 | 滚动、绘制和无效查询 | 完成[三种材质滚动、绘制、卡片测量和提示耗时对照](PERFORMANCE.md#性能第一轮)。取消后停止邻近页补读，[跨页定位、焦点与键盘流回归](HANDOFF.md#第一轮验证)通过 | 不发布 | 已完成 |
| 性能第二轮 | 启动、唤起和隐藏内存 | [首屏分段与五组隐藏循环](PERFORMANCE.md#性能第二轮)、[事件顺序和焦点回归](HANDOFF.md#第二轮验证)完成。首屏达标，常规内存与搜索翻页未达标，[深页尾延迟风险](PERFORMANCE.md#深页核对)保留 | 不发布 | 已完成 |

按当前阶段顺序，N1 完成后领取 N2，N2 验收后领取 N3。C1、C2 随 N3，先测 C2 再到 G-C1。其后按表依次处理可靠性块。阻塞项的前置条件见目标及验收列，同块独占领取。

### 5.1 发布后改进清单（2026-12-31）

本轮按 [pstack `af458a9`](https://github.com/cursor/plugins/tree/af458a9b16b38f5777f6961c27cd628910380dfa/pstack) 审计，已完成 P1、P2、P3、P6。各块独立，沿用 G-C1 的扫描方案，开发时不改 schema、协议或版本。P1 仅补测试，P2 的阴影调整已随 [Windows x64 v0.22.0](HANDOFF.md#v0220-正式发布核验) 发布。验证命令在仓根执行。

**排序依据**　[换版演练](HANDOFF.md#v0210-公开版-windows-实窗与回退)只写入文本，图片误清理可能导致原件丢失，先做本地可复现的 P1。P2 的[深页 p95](PERFORMANCE.md#深页核对)连续三次升高，P3 补测设置页更新、运行中覆盖及回退。P4 源于[第二轮](PERFORMANCE.md#性能第二轮)隐藏和峰值 RSS 变化均在 0.2% 内，未达到 5% 目标。P5 已有[模拟交互与布局检查](THEME_PLAN.md)，还需验证实窗。P6 处理[两条列表查询](https://github.com/BevalZ/clipkeep/blob/183a870c4be7596c9941834499e85f692abbe254/native/src/db.rs#L1235-L1273)重复列出 18 个字段、列序可能与读取位置不一致的问题。

| 块 | 目标 | 交付与验收 | release | 状态 |
|---|---|---|---|---|
| P1 | 图片与已保存的 OCR 文字随库升级、回退 | [两版交替读写](HANDOFF.md#p1-图片与已保存文字的升级回退)通过。原图、缩略图、文字、搜索、容量、完整性与启动清理均已核对。[当前代码回归](native/core-tests/src/image_upgrade.rs)纳入 storage CI | 不发布 | 已完成 |
| P2 | 定位搜索与图片翻页尾延迟，以端到端 p95 降低 10% 为目标 | [十万条正反序各 21 对与同库复核](PERFORMANCE.md#p2-实测对照)完成。偏移 640 的 p95 降低 37.50% / 43.75%，仅去掉卡片阴影模糊。搜索未达标，保留原实现。[八页 ID、顺序及取消回归](HANDOFF.md#p2-搜索与图片翻页尾延迟)通过 | 随 Windows x64 v0.22.0 发布 | 已完成 |
| P3 | 验证 Windows 设置页更新及运行中覆盖，复用公开安装包 | [两版摘要与五组实窗](HANDOFF.md#p3-windows-设置页更新与运行中覆盖)通过。旧进程退出、原路径自动启动、唯一卸载项、更新说明只弹一次、图片及 OCR 文字保留、回退再升级均已核对。取消和校验失败后旧版仍可用 | 不发布 | 已完成 |
| P4 | 常规隐藏与峰值 RSS p50 各降低至少 5%，首屏和唤起不退化。检查窗口、列表与预览的对象留存 | [Linux X11 显式软件渲染](PERFORMANCE.md#p4-正反序对照)正序 / 反序隐藏 RSS 降 27.58% / 27.49%，峰值降 26.41% / 26.33%，USS 单列。热首屏和唤起 p50 均缩短，反序唤起 p95 增加 1.35 ms，仍有退化风险。[设置页与 OCR 生命周期修复](HANDOFF.md#p4-内存与生命周期)通过定向回归，未重测 Linux 内存。五场景长测按指令提前终止，完整 18/20 次。[Windows WebView2 短测](PERFORMANCE.md#p4-windows-webview2-短测)4 对，隐藏和峰值工作集降 0.21% 和 0.14%，私有提交量降 0.53% 和 1.86%。唤起中位数增加 5.15 ms，3 对较慢 | 不发布 | 进行中 |
| P5 | 补齐 Windows 主题实窗。检查设置、底色和预览焦点 | 三种材质、浅深色、100% 和 150% 缩放。用双色桌面对照 82%、88%、100% 轻透背景，正文和菜单不透，取消不写入、重启后值正确，输入法与预览焦点正常 | 不发布 | 待执行 |
| P6 | 消除列表查询两份字段投影与位置映射漂移的风险。限 `db.rs` 与存储测试 | [逐列核对与回归](HANDOFF.md#p6-列表查询与正文匹配)通过。普通列表和正文匹配共用 18 列及对应列号，原文只供匹配器借用。备注、OCR 标记、分组、截断、偏移、排序和清理均通过定向验证 | 随 Windows x64 v0.23.0 发布 | 已完成 |
| Windows 列表 | 修复 Shift 连选或 Alt 间隔点选后按 Del 删除所选记录 | [`8f11895` 组件回归](HANDOFF.md#windows-列表多选删除)通过。保留未选项、单选与确认设置，成功后清空选区，失败可重试，整组可撤销。[实窗验证](HANDOFF.md#v0230-正式发布核验)通过 | 随 Windows x64 v0.23.0 发布 | 已完成 |
| Windows 列表撤销 | 关闭确认后，在右键菜单按 Del 仍可用 Ctrl+Z 撤销 | [`7b8ea00` 组件回归](HANDOFF.md#右键菜单按-del-后撤销)通过。搜索框为空时，5 秒内按 Ctrl+Z 恢复被删记录。确认开关对照 2/2，[实窗验证](HANDOFF.md#v0230-正式发布核验)通过 | 随 Windows x64 v0.23.0 发布 | 已完成 |

#### 验证命令

P3 和 P5 使用隔离的 Windows 桌面，以 [QA 分支的 `9e87600`](https://github.com/BevalZ/clipkeep/tree/9e87600632b7f1b156bb84d337900b5e6491238f/native/tests) 为起点。P3 已沿用该分支后续的实窗夹具，见 [QA 工作流](https://github.com/BevalZ/clipkeep/blob/5ccb940403c0ab29a58eb123b3f1e6719312ff1e/.github/workflows/ci.yml)。P5 仍需扩展相应用例。两者均须保留托管桌面限制和匿名下载校验。

- **P1**　`bash scripts/verify_image_upgrade.sh` 和 `cargo test --locked --manifest-path native/core-tests/Cargo.toml --lib image_upgrade`。
- **P2**　按 [P2 采样与复算](PERFORMANCE.md#p2-采样与复算)准备数据后运行 `python3 -B ui/tests/startup/report.py "$d/results"` 和 `cargo test --locked --manifest-path native/core-tests/Cargo.toml --test image_paging --test search_contract`。
- **P3**　先运行 `cargo test --locked --manifest-path native/Cargo.toml --lib update::tests`。在隔离 Windows QA 分支各作业先用 `python -Bu native/tests/public_assets.py` 核对两版，再执行 `python -Bu native/tests/upgrade_qa.py installer`，按进程、安装路径、卸载项与数据库日志验收。
- **P4**　按[复算说明](PERFORMANCE.md#p4-证据与复算)只读核对已有计时及[五场景进程数、RSS 和 USS](PERFORMANCE.md#p4-五场景已有结果)。托盘第二组基线中止、候选未测，不补跑。安装 UI 依赖和 Playwright Chromium 后在仓根运行 `python3 -B ui/tests/lifecycle_smoke.py`。按 [Windows 短测复算](PERFORMANCE.md#windows-短测口径与复算)核对工作集、私有提交量、首屏和唤起，预热单列。后续验证遵守[短测约定](HANDOFF.md#后续会话的开发与验证方式)。
- **P5**　先按[浏览器回归](HANDOFF.md#第二轮验证)运行 `python3 -B ui/tests/upstream_smoke.py`，再于 Windows QA 扩展并执行 `python -Bu native/tests/preview_qa.py native/tests/window-fixture/target/debug/focus_probe.exe`，留存截图和设置差异。
- **P6**　`cargo test --locked --manifest-path native/core-tests/Cargo.toml --test search_contract --test ocr_paging --test image_paging`、`cargo test --locked --manifest-path native/Cargo.toml --lib db::tests`、`cargo fmt --manifest-path native/core-tests/Cargo.toml --check` 和 `cargo fmt --manifest-path native/Cargo.toml --check`。
- **Windows 列表与撤销**　`npm --prefix ui run build`。安装 Playwright Chromium 后，用 `npm --prefix ui run dev -- --host 127.0.0.1` 启动 Vite，另在仓根执行 `python3 -B ui/tests/clipboard_actions_smoke.py`，包含[多选删除与右键菜单撤销回归](ui/tests/batch_delete.py)。

### 5.2 桌面适配与 MCP

2026-12-31，负责人新增三项需求。基线 [`58f5404`](https://github.com/BevalZ/clipkeep/tree/58f54041b33b3cfd2cdccf12aa589514915f527e)。负责人已确定顺序为 LIN → MAC → MCP。Linux 本轮开发和隔离短验已收尾，详见[交接记录](HANDOFF.md#linux-接续点--2026-12-31-utc)。[macOS 记录](HANDOFF.md#macos-接续点--2026-12-31-utc)区分内部验证与待实机项目。MCP 六项授权均选 A，[只读试点记录](HANDOFF.md#mcp-只读试点--2026-12-31-utc)列出代码、短验和 CI。§5.1 的状态保持不变。

| 块 | 目标与范围 | 关键验收及风险 | release | 状态 |
|---|---|---|---|---|
| MAC | [Apple Silicon 内部适配](DESKTOP_PLATFORMS.md#mac-适配-macos)。本机采集与辅助功能分开开启，默认仅复制，支持已保存图片文字，更新按 arm64 DMG 和摘要匹配 | [MAC-1 至 MAC-6](HANDOFF.md#macos-接续点--2026-12-31-utc)。CI 验证构建、应用重开及内部包。待实机验证授权撤销、双编辑器切焦、登录项和跨版保留。12.0 实机、Intel 和新识别引擎未覆盖 | 不发布，签名公证仅准备 | 本轮实现完成，最终 CI 待返回，实机待验 |
| LIN | [Linux 适配](DESKTOP_PLATFORMS.md#linux-建议拆分与验收)。X11 支持原生托盘、启动器重开、受限本地采集与手动复制。Wayland 和 XWayland 仅提供前台复制。Linux x64 内部包为 deb 与 AppImage | [LIN-1 至 LIN-6 实测与边界](HANDOFF.md#linux-接续点--2026-12-31-utc)。两包在隔离 X11 下实窗各 5/5，同版往返保留历史。Weston 原生前台文本已回读。未验 GNOME/KDE、硬件 GPU、目标发行版完整安装及跨版本回退 | 不发布，Linux 构建默认关闭 | 本轮完成 |
| MCP | [Linux 与 macOS 本机只读试点](MCP_SERVER.md)。初装关闭、零权限，仅允许逐次确认的手选历史文本 | [MCP-1 至 MCP-6](MCP_SERVER.md#试点验收)。只读快照、全文过滤、一次性确认、撤权和最近 100 条内存审计。无剪贴板写入、置顶分组、联网或桌面命令转发 | 不发布 | Linux 隔离 deb 与 Python SDK 实测通过，macOS 客户端待验 |

**AI Ready P0 · 2027-01-02**　[功能与字段清单](ai-coverage.json)按操作族和模型字段路径统计，[CI 检查](scripts/check_ai_coverage.mjs)报告未归类入口与字段。六项授权仍全 A。Linux 和 macOS 源码支持 2025-11-25 与 2025-06-18 初始化、无回复通知和工具发现，兼容旧空参数客户端。唯一工具 `history_read_selected` 按次确认，协商后用 `content`、`structuredContent` 和 `isError` 返回。60 秒超时由 Rust 拒绝，界面同步清除过期弹窗。

**验收与缺口**　[Linux 隔离回归和失败码](MCP_SERVER.md#linux-隔离客户端回归)覆盖官方 Python SDK 1.30.0、真实桌面与随包桥的开启、手选、批准、拒绝、超时、撤权及重启。Rust 定向测试 18 项、stdio 冒烟 9 项、浏览器确认框回归通过。公开 v0.25.0 deb 仍是旧实现。本轮仅解包验证内部 deb，未发布、未安装到系统。macOS 真实客户端、Windows 命名管道、Android 服务、第三方宿主、锁屏撤权和系统卸载未验。同用户核验不能证明接收程序离线。搜索、分页、引用重读、写入和整理继续关闭。

**MAC 收口**　[上一轮 CI](https://github.com/BevalZ/clipkeep/actions/runs/52947802232) 5/5。[本轮 CI](https://github.com/BevalZ/clipkeep/actions/runs/52949229730) 其余四项通过，macOS 因托管容量不足取消，执行 0 步。单项重试排队超过约 5 分钟仍未启动，依指令停止跟看。以上为 MAC 阶段记录。负责人随后已确认进入 MCP。

**当前边界**　macOS 首批仅 arm64，允许用户单独开启模拟粘贴，无法确认接收时禁止粘贴后删除。Linux 来源未知时默认不采集，可显式选择仅存本机。未启用 Wayland 后台读取、模拟粘贴或粘贴后删除。更新提示需要与当前包型匹配的 x64 资产、有效下载地址、大小和 SHA256 元数据。用户手动到发布页更新。

**后续单独决策**　如需扩大范围，由负责人选择[来源未知时的处理与模拟粘贴策略](DESKTOP_PLATFORMS.md#两端共用的隐私选择)、[Mac 的架构与辅助功能](DESKTOP_PLATFORMS.md#mac-建议拆分与验收)、[Linux 的桌面与后台采集范围](DESKTOP_PLATFORMS.md#linux-建议拆分与验收)。MCP 继续遵守[六项授权](MCP_SERVER.md#六项授权)，扩大权限前先停下汇报。同意排期不代表授予系统权限、允许传出正文或批准发布。实测按[交接约定](HANDOFF.md#后续会话的开发与验证方式)使用隔离资料和定向短样本。

## 6. 每块执行约定（clip-13）

- 本 Spec 审定版路径固定，§5 为唯一状态表。watchdog 领取协议：原子领取（状态 待执行→进行中 只成功一次）、状态值固定（待执行/进行中/待决策/已完成/阻塞）、环境预检（环境、仓路径、基线 commit）、超时与阻塞重试上限 2 次后汇报、通知走 Morrow 监督通道。
- 每块 prompt 含：块号、目标、依据文档、文件范围、基准/测试命令、通过条件、证据位置、release 范围（默认不发布）。完成后更新 HANDOFF.md、RELIABILITY/PERFORMANCE 对应章节与本表。
- 只剩决策门块时停发接续，汇报等待。示例（C1）：

> 执行 SPEC 块 C1：用 native/core-tests 的 storage_perf 在固定种子 10 万条合成历史上，按冷/热、p50/p95 复测子串搜索基线，对比 FTS5、trigram 与现状扫描的延迟、索引体积、写入开销与语义差异（大小写/LIKE 转义/排除词/备注/OCR 组合），结论、选型建议与维持扫描阈值提案写入 PERFORMANCE.md 并更新 HANDOFF 与 SPEC 分块表；本块不改 schema、不发版，停在 G-C1 等负责人选型。
