# 拾贴 ClipFerry 项目交接

## 下一阶段开发目标 · AI Ready

### 2027-01-02 · P0 进度

本节更新下方以 `06266f9` 为基线的评估。已发布的 [v0.25.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.25.0) 和现有标签保持原样。本轮仅推送 main，未发布。六项授权全部维持 A。

[功能与字段清单](ai-coverage.json) · [口径和本地检查](MCP_SERVER.md#功能和字段清单) · [真实客户端验收](MCP_SERVER.md#linux-隔离客户端回归)

| 统计对象 | 总数 | 直接可用 | 逐次确认 | 仅应用内 | 明确禁止 | 未实现 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 操作族 | 61 | 1 | 1 | 50 | 8 | 1 |
| 数据字段路径 | 186 | 4 | 2 | 174 | 6 | 0 |

直接可用仅指显式开启并核验同用户后的协议发现。唯一业务工具为 `history_read_selected`，批准后只交出随机引用和手选正文。清单按源码入口统计，字段含界面、备份和协议模型。Windows 与 Android 缺少服务合为一个未实现项。七个未授权候选工具和凭据交换列为禁止。未注册提案的拟议字段不计入当前模型。

- [清单 1ecb895](https://github.com/BevalZ/clipkeep/commit/1ecb895) 随负责人原始评估一同提交。[CI 53334602163](https://github.com/BevalZ/clipkeep/actions/runs/53334602163) 五项成功。新增入口、签名或字段未分类时报出差异。
- [协议 94af473](https://github.com/BevalZ/clipkeep/commit/94af473) 修复标准初始化协商、无回复通知、工具发现和结果。简化客户端仍可用。[CI 53335539187](https://github.com/BevalZ/clipkeep/actions/runs/53335539187)。
- [实窗回归 6f1f735](https://github.com/BevalZ/clipkeep/commit/6f1f735) 关闭过期确认框，加入 [SDK 冒烟](native/tests/mcp-client-smoke.sh)。[CI 53336203734](https://github.com/BevalZ/clipkeep/actions/runs/53336203734)。Rust MCP 定向 18/18、stdio 9/9、fmt、Clippy、前端构建、Chromium 确认框回归通过。Linux 独立 X11、临时用户目录、空库、隔离网络，官方 Python SDK 1.30.0 验证内部 deb 逐次批准、拒绝、超时、撤权和重启。旧公开 deb 在初始化时断连。

**P0 后续**　Windows 命名管道与安装版、便携版隔离仍未实现。macOS 客户端、系统安装与卸载、锁屏撤权及第三方宿主仍待验。无状态 `server/discover` 未实现。搜索、翻页、按引用重读和写入仍未授权。以下保留负责人在本轮开发前的评估和路线，历史开场白不代表当前任务。

### 负责人原始评估 · v0.25.0 基线

**2027-01-02，负责人已指定下一阶段优先推进。** 目标是让 AI Agent 能发现拾贴的能力，在用户授权的范围内使用功能、双向交换业务数据，并核对每次操作的结果。本轮只做现状评估和路线规划。下面的目标优先于旧交接中的待办，已经完成的四种状态筛选无需重做。

**结论：目前不能通过 Agent 使用全部功能或双向交换全部数据。** 以 [v0.25.0 搜索提交](https://github.com/BevalZ/clipkeep/tree/06266f9f2797c2f8b2fd42128e21681e88dea0a2) 为基线，[桌面注册表](native/src/lib.rs#L3994)有 78 个内部 Tauri 命令，含 Windows 专用项、窗口和托盘等辅助操作。[MCP 工具表](native/src/mcp.rs#L594)只有 `history_read_selected`。两者粒度不同，不能相除当作功能覆盖率。已公开的[候选工具设计](MCP_SERVER.md#工具契约)里，其余 7 项尚未注册。

### 能力与数据缺口

| 范围 | 当前能做什么 | 下一阶段要补什么 |
| --- | --- | --- |
| 接入与发现 | Linux、macOS 源码有默认关闭的本机 Unix 套接字和 [stdio 桥](native/src/bin/clipferry-mcp.rs)。Windows 桥不可用，Android 无 Agent 服务。 | 校准协议、安装与诊断，补 Windows 本机传输，区分各平台的可用、需确认、不可用及原因。 |
| 已选文本 | [桌面授权](native/src/mcp.rs#L230)最多选 20 条，每次确认只取前 1–10 条，单条最多 8 KiB。[结果](native/src/mcp_history.rs)只有随机 `itemRef` 和 `text`。 | 解决后 10 条无法翻到、引用无法再次取值的问题。分别限定选集、字段、记录版本和有效期。 |
| 查找与浏览 | 没有 Agent 搜索、计数、排序、定位、分页或增量读取。桌面和 Android 新增的状态筛选只供应用查询。 | 授权范围内支持四种状态、关键词、组内查询、精简列表和按需详情。屏蔽字段也不能通过匹配或计数间接推断。 |
| 数据类型 | 备注、标签、模板、收藏、置顶、主分组及附加归属、来源、时间、使用次数、图片、文件和已保存 OCR 均未提供。 | 按字段声明读写、缺失和拒绝语义。图片用有时效的内容引用和大小上限。区分已保存 OCR、临时草稿、模板原文及展开结果。 |
| 编辑和整理 | 没有新建、编辑、移动、收藏、置顶、分组管理、多选、删除、撤销、去重或清理工具。 | 先支持预演与逐项审核，再按批准范围执行。移组说明是否替换附加归属，取消保护说明清理风险，永久删除必须单独审核。 |
| 剪贴板与设备 | 当前剪贴板、复制、粘贴、拆分、合并、Combo、图片识别、系统分享、LAN 收发均无 Agent 接口。 | 对系统剪贴板和跨设备发送单独授权。区分生成内容、写入剪贴板、向前台发送按键和实际粘贴。移动端先做用户主动分享、预览与接收确认。 |
| 设置和维护 | 暂停采集、容量、隐私策略、备份恢复、更新等只能在应用中操作。 | 可暴露安全的状态与诊断。敏感配置、安装、整库导入导出等按风险转交本机界面，明确结果。密钥、配对码、令牌等凭据不作为可交换业务数据。 |

**实测依据。** 在独立 X11、临时用户目录和空库中，用 Linux deb 随包桥连接同包应用。空参数初始化和列举工具成功，空选集被拒。携带 `protocolVersion`、`capabilities`、`clientInfo` 的初始化、后续 `notifications/initialized` 通知，以及 `history_search` 调用分别触发 `invalid message` 并退出，退出码 2。现有[冒烟](native/tests/mcp_stdio_smoke.py)走合成端点和简化报文。优先修复[协议解析](native/src/mcp.rs#L547)、[会话循环](native/src/lib.rs#L609)和工具返回结构，再做真实客户端回归。本次没有读取个人历史、绑定实际客户端或启用用户资料里的开关。

### 参考 Eisenhower Matrix 的实现

核对了 [v3.16.0 对应提交 353ba00](https://github.com/BevalZ/Eisenhower-matrix/tree/353ba003934e11bf84d97becd1bc51906eaba4cb)。隔离调用其 [MCP 请求处理器](https://github.com/BevalZ/Eisenhower-matrix/blob/353ba003934e11bf84d97becd1bc51906eaba4cb/agent/mcp-server.mjs#L1024)，取得 35 个工具声明，初始化通知无回复。没有执行其业务写入或修改客户端配置。

- 借鉴[安装与接入说明](https://github.com/BevalZ/Eisenhower-matrix/blob/353ba003934e11bf84d97becd1bc51906eaba4cb/docs/agent-integration.md)和[桥接客户端](https://github.com/BevalZ/Eisenhower-matrix/blob/353ba003934e11bf84d97becd1bc51906eaba4cb/agent/bridge-client.mjs)，让 MCP、CLI 和 Agent Skill 共用权限、能力发现、版本和错误契约。提供配置预览、绑定检查、撤销和卸载指南。
- 借鉴[一致分页、增量和审核回执](https://github.com/BevalZ/Eisenhower-matrix/blob/353ba003934e11bf84d97becd1bc51906eaba4cb/docs/agent-roadmap.md)及[端到端测试](https://github.com/BevalZ/Eisenhower-matrix/blob/353ba003934e11bf84d97becd1bc51906eaba4cb/agent/agent.test.mjs)，用同一组样本核对各入口。拾贴继续由应用进程执行权限检查，桌面离线时返回不可用，避免外部进程绕过授权直开用户数据库。
- 继续遵守[现行六项授权](MCP_SERVER.md#六项授权)。默认关闭、只读手选文本、逐次本机确认、无写入或整理、限本机离线客户端、最近 100 项脱敏审计只存内存。同用户身份不能证明客户端离线。扩大读取、授权时长、写入、联网或持久化前分别明确新边界。当前路线图没有授予这些权限。

### 实施顺序与验收

1. **P0，先让真实客户端能用现有只读工具。** 对照 [Tauri 命令](ui/src/api.ts)、[Android 存储](android/app/src/main/java/com/clipkeep/android/ClipStore.java)、[客户端界面](android/app/src/main/java/com/clipkeep/android/MainActivity.java) 和 MCP 建机器可读的功能与字段清单。每项记录平台、操作、字段、权限、限制、失败码和测试，新能力未分类时由 CI 报告。支持目标客户端的初始化协商、通知、工具发现和标准结果，保留现有简化客户端兼容测试。用发布包和至少一个真实离线客户端跑通启用、发现、选取、批准、拒绝、超时、撤权、重启与卸载。先验证 Linux，补 Windows 命名管道及安装版、便携版隔离，再验 macOS。没有实际安装验证的平台单列。
2. **P1，授权读取与可核对的分页。** 在审批后的范围内提供权限查询、历史检索、分组、详情和附件读取。复用 [Rust 解析器](native/src/search.rs) 和[查询逻辑](native/src/db.rs)，先限定允许的记录和字段，再过滤、计数、分页。引用和游标绑定客户端、授权、范围、查询及数据版本。条件变化或撤权使旧游标失效。覆盖 0、1、10、11、20 条选集，四种交叉状态、别名、`//`、关键词、同时间排序、跨第 80 和 1,000 条、多组去重、翻页时插入和删除。对照同权限下的 UI 结果核对 ID、顺序与总数。
3. **P2，用户审阅后双向写入。** 基于单一 Rust 服务提供只读、仅提案和另行授权的写入模式。首条闭环为查找未归组的收藏 → 提议归组并加备注 → 本机显示前后差异与影响 → 勾选确认 → 应用刷新 → Agent 收到回执并重读。使用明确目标值、版本前置条件、操作 ID 和事务内去重。复验拒绝零写入、同请求重复提交只生效一次、并发修改拒绝、部分失败回滚、断连后查回执，区分未提交与结果未知。持久回执先确定留存和清除策略。
4. **P3，补齐平台差异和高风险流程。** 按清单逐类补图片与 OCR、剪贴板、粘贴、批量整理、备份、设置、设备互传和 Android 主动交接。授权后提供增量与恢复，覆盖移组、软删除、撤销、清空、恢复备份和换库。验证剪贴板写回不会意外采集或自动转发，敏感文本和夹带指令不会扩大权限，跨设备发送需显示目标与待发内容。

**完成标准。** 分别报告功能和数据字段的总数、直接可用、需人工确认、仅界面可用、明确禁止和未实现数量。所有条目都有明确归类和依据，所有声明可用的操作均有真实包的正向、拒绝与撤权证据。仍需人工处理或平台缺失的部分逐项公开，不能把清单登记完毕等同于全量互通。

**下次开场白**

请先读 HANDOFF.md 页首的 AI Ready 目标和 MCP_SERVER.md 的六项授权，从 P0 开始。先做功能与字段覆盖清单，复现并修复真实 MCP 客户端初始化、工具发现和手选只读调用。用隔离数据验证拒绝、撤权和重启，保留已发布版本及用户当前权限不变。

---

更新于 2027-01-02（UTC）。Windows x64 [v0.24.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.24.0) 已正式发布。安装版和便携版均通过[分组目录拖放验收](#v0240-分组目录拖放验收)。Android 保持 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。[P4 Windows 短测](#p4-windows-短测)已完成，唤起仍有退化风险。[P6 列表查询与正文匹配](#p6-列表查询与正文匹配)已完成。[P3 设置页更新、运行中覆盖与回退](#p3-windows-设置页更新与运行中覆盖)均通过。[更新内容](RELEASE_NOTES.md) · [一键清除重复](#n2-补充--桌面版一键清除重复)

## v0.24.0 分组目录拖放验收

2027-01-02 14:09 UTC，[Windows 实窗验收 53308142095](https://github.com/BevalZ/clipkeep/actions/runs/53308142095) 首轮通过 2/2。此前交接中待验的四项均已完成。[安装版](https://github.com/BevalZ/clipkeep/actions/runs/53308142095/job/165088971775)和[便携版](https://github.com/BevalZ/clipkeep/actions/runs/53308142095/job/165088971434)各用一台隔离的 GitHub 托管 Windows Server 2025 桌面，运行公开 v0.24.0 与 WebView2。[验收脚本 301b74f](https://github.com/BevalZ/clipkeep/blob/301b74f487e04f6cf406cd3d923499dce4d210a2/native/tests/groups_qa.py)仅在 QA 分支。应用未重新构建，发布和标签仍指向 [c18d87b](https://github.com/BevalZ/clipkeep/commit/c18d87b01de59d24e1687012a368cd3067748d20)。

两台桌面分别从[公开发布页](https://github.com/BevalZ/clipkeep/releases/tag/v0.24.0)下载安装包、便携包及 `SHA256SUMS`，启动前核对[文件大小、摘要和安装后的程序](https://github.com/BevalZ/clipkeep/blob/301b74f487e04f6cf406cd3d923499dce4d210a2/native/tests/notes_inputs.json)。本机另行匿名下载，3 份文件与发布时留存的副本逐字节一致，严格校验通过 2/2。

| 验收项 | 安装版与便携版的实测结果 |
| --- | --- |
| 卡片移入 | 从剪贴板拖入 3 张卡片，再将 `orbit atlas` 从 `inbox` 拖到 `project`。悬停时目标高亮，松手后仅该卡片换组。原组剩 1 张，目标组有 2 张，另 1 张仍未分组。重启后归属不变。 |
| 取消不移动 | 拖到 `project` 后按 Esc，鼠标松开前目标栏已消失。另一次移出目标栏，在面板空白处松手。两种操作均保留原归属，列表区域与拖动前逐像素一致。 |
| 展开与缩进 | 400×600 窗口内每组一行，收起后没有卡片。展开一组时另一组保持收起。目录名称按钮左缘在 x=13，卡片左缘在 x=34，右移 21 像素，首卡上缘距按钮底部 4 像素。 |
| 组内搜索 | 目录输入 `proj` 只剩 `project`，展开后清空目录筛选。搜 `orbit` 只见 `orbit atlas`，保留查询切至 `inbox` 只见 `orbit cobalt`，全部记录另含未分组的 `orbit dune`。搜 `cedar` 在 `inbox` 为 0 条，切到全部记录只见 `cedar beacon`。 |

**证据**　[安装版 ZIP](https://github.com/BevalZ/clipkeep/actions/runs/53308142095/artifacts/18470290566) 和[便携版 ZIP](https://github.com/BevalZ/clipkeep/actions/runs/53308142095/artifacts/18468954006) 的大小和 SHA-256 均匹配 Actions。52 张窗口截图均能解码，两份 `observations.json` 的 25 个步骤逐项一致。通过 Windows UI Automation 读取控件和坐标，只读核对 SQLite 中的卡片 ID、归属及额外分组。未触发粘贴，原生输入框内容和剪贴板序号均未变化。本机材料在 `artifacts/v0.24.0-qa/groups/53308142095/`。本次使用自动键鼠输入和 4 条合成文本，未覆盖物理键鼠、图片卡片或其他显示缩放比例。

## 后续会话的开发与验证方式

按负责人 2026-12-31 的指令，后续会话以编写代码为主，本机验证只做相关单元测试、定向小样本和分钟级冒烟。禁止在本机进行长时间检测、长测或大样本串行采样。确需性能数字时，优先复算已有数据。需要新数据时只做快速小样本，报告中注明样本量、环境和未覆盖项。

小步快走。先列出步骤和顺序，每步只做一项明确改动，写完立即做一次短验证，通过后再继续。每完成一步就在终端输出一行，列出步名、改动、验证结果数字和剩余步数。遇到阻塞立即在终端说明原因。中断后先核对后台进程、工作区和已落盘结果，保留已完成的工作。

仓内已记录的长测命令仅供追溯。P4 阶段 1 的五场景百轮长测已按负责人指令提前终止，保留已采集数据，不续跑或补齐。文本、图片、已保存图片文字、设置各有两组完整对照，托盘仅有一组。托盘第二组基线只记录到第 10 轮，候选未测。

## v0.23.0 正式发布核验

2027-01-02 13:22:53 UTC，[Release 53302808898](https://github.com/BevalZ/clipkeep/actions/runs/53302808898) 从主分支 [`12fa96f`](https://github.com/BevalZ/clipkeep/commit/12fa96f9e030a8fd734e11a84c2808e0ee810eec) 发布 [Windows x64 v0.23.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.23.0)。本版加入[粘贴 Combo](#windows-粘贴-combo)，修复[多选删除](#windows-列表多选删除)和[右键菜单按 Del 后撤销](#右键菜单按-del-后撤销)。Android 保持 v0.15.0，Linux 和 macOS 未发布。

- **发布范围**　[候选构建](https://github.com/BevalZ/clipkeep/actions/runs/53301963224)通过后，以同一提交派发一次正式工作流。参数为 `publish=true`、`include_android=false` 和 `include_linux=false`。版本检查、Windows 构建、发布和[公开下载验证](https://github.com/BevalZ/clipkeep/actions/runs/53302808898/job/165073806709)首轮通过。候选包和正式包分开构建，摘要不同。
- **标签与说明**　公开最新版页面指向 `v0.23.0`。按标签和最新版查到的发布 ID 均为 `507641864`，标题及正文与 [RELEASE_NOTES.md 首段](https://github.com/BevalZ/clipkeep/blob/v0.23.0/RELEASE_NOTES.md)一致。对比发布前后的 `git ls-remote --tags --refs origin`，只新增指向 `12fa96f` 的 `v0.23.0`，原有 27 个标签未变。
- **独立复核**　在 Manjaro Linux x86_64 匿名下载到 `artifacts/v0.23.0/`。三份文件大小和摘要均匹配 GitHub，`sha256sum --strict --check SHA256SUMS` 通过 2/2。[正式构建 ZIP](https://github.com/BevalZ/clipkeep/actions/runs/53302808898/artifacts/18466484663) 共 6,880,367 字节，SHA-256 为 `ab254bbf5151dc4d9cffe246dfb3d245e484a157eccc1c96152d46f9a82f65fc`。ZIP 校验通过。用 `cmp` 比对两份 EXE 并重算清单，3/3 与公开文件逐字节一致。

| 文件 | 字节 | SHA-256 |
| --- | ---: | --- |
| [clipkeep-0.23.0-windows-x64-setup.exe](https://github.com/BevalZ/clipkeep/releases/download/v0.23.0/clipkeep-0.23.0-windows-x64-setup.exe) | 3,063,152 | `71a4a995ca3a665bf7e329fbb8f19a78a3948b7cfea6eb8b6ca67dfc4bfdbc66` |
| [clipkeep-0.23.0-windows-x64-portable.exe](https://github.com/BevalZ/clipkeep/releases/download/v0.23.0/clipkeep-0.23.0-windows-x64-portable.exe) | 8,674,304 | `c446eba18a98c4709afcc0cfd228dd0a9c9bfedb526b9c0149d6e34e2f31a2d1` |
| [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.23.0/SHA256SUMS) | 211 | `1274ce806dc9edf1b4fcc0af033a7742358663191d32df96fa9de3451f168096` |

**程序与更新**　安装包通过 `7z t`。解出的 `clipkeep.exe` 的 SHA-256 为 `7e4ed8b4adb3ad8070df228621e5c96436c28b989fa1dc3b965c5c1a72bee900`，与便携版仅 Tauri 包类型标记不同。二者均为 x64 GUI，产品名拾贴 ClipFerry，版本 0.23.0，公司 BevalZ，未做 Authenticode 签名。安装包内的 [clipferry-mcp.exe](native/src/bin/clipferry-mcp.rs) 在 Windows 上只提示平台不支持并退出，未开放 MCP 入口。用 [v0.22.0 的解析与比较函数](https://github.com/BevalZ/clipkeep/blob/v0.22.0/native/src/update.rs)读取公开最新版元数据，识别的安装版 URL、大小与摘要均正确，同版不重复提示。Chromium 模拟 IPC 的生产构建升级提示通过 12/12 组，覆盖两种窗口尺寸、浅深色和三种材质。

**CI 与实窗**　[发布提交的 CI](https://github.com/BevalZ/clipkeep/actions/runs/53301908152) 中 Windows、浏览器、存储、Android 通过，Windows Rust 193 项通过、0 失败、1 忽略。macOS ARM64 因托管容量不足排队 15 分钟后取消，执行 0 步，整次 CI 标为失败。该平台不在本次发布范围内。

[首轮 Windows QA](https://github.com/BevalZ/clipkeep/actions/runs/53303435131) 在新版搜索框的焦点断言超时。四份 UI Automation 日志均显示「搜索内容或备注」已获焦点，新版控件类型是组合框。按版本区分控件后，[隔离分支 `11a6ca0`](https://github.com/BevalZ/clipkeep/tree/11a6ca0a71556315f08bf86d2b0c6ea510bd4636/native/tests) 的[公开包实窗验证](https://github.com/BevalZ/clipkeep/actions/runs/53303711625)通过 4/4。四份证据 ZIP 的字节数和摘要匹配 Actions，21 张 400×600 PNG 均能解码。

- 全新便携配置不弹更新说明。便携版替换、安装版覆盖和 v0.22.0 设置页升级均保留合成历史，只在升级后首次显示说明。设置页下载与独立校验的公开安装包一致，旧进程正常退出，新版从原目录启动。
- 安装版和便携版均验证 Shift 首尾连选、Del 删除、Ctrl+Z 整组恢复，Combo 调序后向三个原生输入框连填，末尾不多按 Tab，下一次普通粘贴正常。安装版验证取消后保留选区，便携版关闭确认后验证 Alt 间隔选取只删两端、右键菜单 Del 后可撤销。
- 以上测试使用 GitHub 托管 Windows 桌面、WebView2、合成文字与自动输入。未覆盖物理键盘、第三方表单及图片组合。

## 右键菜单按 Del 后撤销

2027-01-02 UTC。[修复和回归 `7b8ea00`](https://github.com/BevalZ/clipkeep/commit/7b8ea00c25973de7c93dbd31d6316a5c6e3ae541) 已推送到 `main`。开发时保持 0.22.0，未改 Rust、schema 或协议。已随 [v0.23.0](#v0230-正式发布核验) 发布。

- **复现**　在 `1f18b6c` 关闭 Delete 确认，搜索框留空。列表有 4 条合成记录，右键点击第 2 条后按 Del，剩下 1、3、4。5 秒内按 Ctrl+Z，`undo_delete` 请求为 0 次。开启确认后重复操作并确认删除，撤销请求为 1 次，恢复 4 条。
- **修复**　原先跳过确认时，删除逻辑提前返回。菜单随记录消失，但仍处于打开状态，拦截了 Ctrl+Z。`requestDelete` 现在先调用 `closeMenus()`，再判断是否直接删除。
- **短验**　Manjaro Linux x86_64，Chromium 161、Windows UA、340×380、模拟 Tauri IPC。[定向回归](ui/tests/batch_delete.py)新增的撤销次数断言在修复前失败。修复后右键点击第 3 条再按 Del，只留下 1、2、4。此场景及 Shift 连选、Alt 间隔选择、普通单删共 4/4 通过，按 Ctrl+Z 均只发出 1 次撤销请求并恢复原顺序。另用第 2 条验证确认开关，2/2 通过。`npm --prefix ui run build` 和 `python -B ui/tests/clipboard_actions_smoke.py` 均通过。
- **[push CI 53299362677](https://github.com/BevalZ/clipkeep/actions/runs/53299362677)**　Windows、browser、storage、Android 4/4 通过。[浏览器日志](https://github.com/BevalZ/clipkeep/actions/runs/53299362677/job/165061459276)已核对新增撤销用例的 PASS 输出。[Windows 作业](https://github.com/BevalZ/clipkeep/actions/runs/53299362677/job/165061459178)的 Rust 测试 193 项通过、0 项失败、1 项忽略。12:52 UTC 核对时 macOS 排队、执行 0 步，按已知运行器容量问题记录，未等待或重跑。
- **开发时未覆盖**　未在 Windows WebView2 实窗、物理键盘或真实剪贴板库验证。未跑长测或大样本基准。

## Windows 列表多选删除

2027-01-02 UTC。[修复与组件回归 `8f11895`](https://github.com/BevalZ/clipkeep/commit/8f1189524307697f22389010daea8a9aaf7fd550) 已推送到 `main`。只改列表前端和测试，未改 Rust、schema 或协议。已随 [v0.23.0](#v0230-正式发布核验) 发布。

- **复现**　在 `bbbbf61` 上用 Shift 点第 1、3 条，界面选中 3 条，多选键盘分支提前返回，Del 触发 0 次确认、0 次删除。从空选区开始用 Alt 间隔点选两条，误发 2 次粘贴请求。
- **修复**　Windows 下 Alt 可直接开始多选。选好后松开修饰键按 Del，默认展示批量确认并聚焦「取消」。Esc 返回原选区，Tab 后按 Enter 可确认。关闭 Delete 提示后按键直接删除，菜单「批量删除」仍需确认。按选中 ID 一次提交 `batch_update`，成功后清空多选及起点，5 秒内可整组撤销。失败保留选区。
- **短验**　Manjaro Linux x86_64，`npm --prefix ui run build` 类型检查和构建通过。Vite 启动后运行 `python3 -B ui/tests/clipboard_actions_smoke.py`，Chromium 161、Windows UA、340×380、模拟 Tauri IPC。[定向组件测试](ui/tests/batch_delete.py)用 4 条合成记录核对 ID，Shift 删 3 留 1、Alt 删 2 留 2、单选删 1 留 3，Ctrl+Z 恢复 3/3。取消、关闭提示、失败重试、修饰键、按键重复、分隔符输入、顺序粘贴及既有剪贴板回归通过。另补查倒序连选 4→2、悬停未选行 1、搜索框内删除字符，3/3 通过。
- **[push CI 53295854215](https://github.com/BevalZ/clipkeep/actions/runs/53295854215)**　Windows、browser、storage、Android 4/4 通过。[浏览器作业](https://github.com/BevalZ/clipkeep/actions/runs/53295854215/job/165050391974)已核对新增用例的 PASS 输出。[Windows 作业](https://github.com/BevalZ/clipkeep/actions/runs/53295854215/job/165050391988)的 Rust 测试通过 193 项、失败 0 项、忽略 1 项，含批量删除原子性与连续撤销回归。2027-01-02 12:18 UTC 核对时 macOS 仍排队，执行 0 步，按已知运行器容量问题记录，未计为通过。
- **开发时未覆盖**　未在 Windows 实窗用 WebView2、物理键鼠或真实剪贴板库联测本次操作。未跑长测或大样本基准。

## Windows 粘贴 Combo

2027-01-02 UTC。负责人确认按住 Ctrl 连按两次 V 后自动粘贴整组。开发时保持 0.22.0，已随 [v0.23.0](#v0230-正式发布核验) 发布。[使用说明](README.md)见 README 的「粘贴 Combo」条目。Windows 主面板清空搜索后点 Combo，选 2–32 条，支持跨搜索保留点选顺序、拖拽、上下移动和移除。Tab、Space 或不插入只用于两条记录之间。原有逐条顺序粘贴保留。

- 组合只在内存待用，确认后关面板，重开取消。Windows 现有按键钩子区分单击、长按重复和 350 ms 内的两次独立 V，忽略自身回送。独立线程检查条目版本、前台窗口、修饰键和剪贴板变化。仅 Tab 允许在同一窗口重新取得焦点控件。组合触发一次即失效，最后一条留在剪贴板。
- Rust 双击识别 3/3，前端类型检查与构建通过。Chromium 340×380 模拟 IPC 通过搜索、顺序、拖拽、移动、移除、过期、确认、清空和 Esc 9 项及原剪贴板操作回归。Windows 构建、定向单测及 Clippy 通过。
- [隔离 QA 分支 `a9784d1`](https://github.com/BevalZ/clipkeep/tree/a9784d13ac11be05cc1008ae0d4c12c1d2c038ec/native/tests)的 [Windows 实窗作业](https://github.com/BevalZ/clipkeep/actions/runs/53292432628)通过。合成文本乱序点选后通过箭头改序，真实 WebView2 和原生 EDIT 控件验证单按、长按重复、连按、三种切换、末尾无附加键、一次性消费及重开取消。拖拽由浏览器回归覆盖。测试脚本和工作流仅在隔离分支。
- 第一次 QA 的调试端口连接失败，改用应用内探针。第二次向两个框送三条，Tab 绕回第一格后覆盖内容，另有探针被 Cargo 当成独立测试的问题。最终用三个框核对三个值，并把探针移出 Cargo 独立测试范围。目标软件的焦点顺序和异步读取速度无法保证，未覆盖所有表单、物理键盘、图片或模板组合实窗。
- 2027-01-02 UTC 接手多选修复时复核，Combo [`bbbbf61`](https://github.com/BevalZ/clipkeep/commit/bbbbf61e405744a689b87c95c84f621196a56eb7) 的 [CI 53292921937](https://github.com/BevalZ/clipkeep/actions/runs/53292921937) 和 P4 证据 [`c619ec1`](https://github.com/BevalZ/clipkeep/commit/c619ec16f0f526019aee89f2ead00016d0827451) 的 [CI 53289396368](https://github.com/BevalZ/clipkeep/actions/runs/53289396368) 均为 Windows、browser、storage、Android 4 项通过，macOS 排队、执行 0 步。P4 的 macOS 前两次也未分配到运行器。本轮仅记录，未等待或重跑。

## P6 列表查询与正文匹配

2027-01-02 UTC，[代码与存储测试 `d83ef13`](https://github.com/BevalZ/clipkeep/commit/d83ef13188b9b419abf16e4f9d2c21e59447830f) 已推送到 `main`。[push CI 5/5](https://github.com/BevalZ/clipkeep/actions/runs/53275532668) 通过。storage、browser、Windows、Android 首轮通过。GitHub 托管 ARM64 运行器容量不足，macOS 前六次排队各约 15 分钟后取消，均未执行构建步骤。只重试 macOS，[第七次作业](https://github.com/BevalZ/clipkeep/actions/runs/53275532668/job/165017620963)在 3 分 20 秒内通过。

**基线核对**　在 [`183a870` 的两条查询](https://github.com/BevalZ/clipkeep/blob/183a870c4be7596c9941834499e85f692abbe254/native/src/db.rs#L1235-L1273)中，前 18 列的表达式、顺序和读取位置全部一致。从 0 起算，ID 在 0，预览或图片文件名在 2，截断标记在 4，主分组在 11，备注、模板、OCR 标记和附加分组依次在 14–17。仅正文匹配路径在 18 追加 `content`。

**改动**　[同一份定义](https://github.com/BevalZ/clipkeep/blob/d83ef13188b9b419abf16e4f9d2c21e59447830f/native/src/db.rs#L667-L746)在编译时生成 SQL 投影和 Rust 列号。逐项复核 18 个表达式和 18 个读取位置均与基线一致。[正文匹配](https://github.com/BevalZ/clipkeep/blob/d83ef13188b9b419abf16e4f9d2c21e59447830f/native/src/db.rs#L1267-L1314)按语句定位一次 `match_content`，逐行借用原文，匹配后才计入偏移。文本仍返回预览，图片列表只标记有无 OCR，不返回识别正文。筛选、排序和清理逻辑未改。

- 先在原实现上验证[搜索契约](https://github.com/BevalZ/clipkeep/blob/d83ef13188b9b419abf16e4f9d2c21e59447830f/native/core-tests/tests/search_contract.rs#L11-L92) 3/3 和[分页断言](https://github.com/BevalZ/clipkeep/blob/d83ef13188b9b419abf16e4f9d2c21e59447830f/native/src/db.rs#L3224-L3265) 1/1。覆盖 400 字预览外的链接、两路字段一致、主分组和附加分组、图片来源与备注及 OCR 跨字段命中、序列化排除原文尾部与 OCR 正文、SQL 预筛通过但匹配失败时的翻页。
- 重构后按 [SPEC §5.1 验证命令](SPEC.md#验证命令)定向通过 **63/63**，其中 `search_contract` 3/3、`ocr_paging` 4/4、`image_paging` 5/5、`db::tests` 51/51。两个 Cargo 项目的格式检查及 `cargo clippy --locked --manifest-path native/core-tests/Cargo.toml --test search_contract -- -D warnings` 通过。

**证据边界**　Manjaro Linux x86_64、Rust 1.101.0，临时使用经包索引摘要校验的 GCC 和 pkgconf。本机仅跑定向测试，使用合成数据和临时库。正文匹配限文本，含 OCR 的图片走普通列表路径，`/ocr /link` 和 `/ocr /note` 仍无结果。未做性能长测或实机 UI 验收。保留 schema 6、协议、UI、备份和版本 `0.22.0`，未打标签、未发布。

## MCP 只读试点 · 2026-12-31 UTC

**全 A 只读试点已收口，等待负责人下一步。** [SPEC §5.2](SPEC.md#52-桌面适配与-mcp) · [六项授权](MCP_SERVER.md#六项授权) · [协议及验收](MCP_SERVER.md#试点验收)。后文各阶段的「MCP 未启动」和待决策描述均为当时状态。本轮只推 main，保留 0.22.0，未发版、未改标签或客户端配置。仅使用合成内容、临时数据库和本机 Unix 套接字。

**权限边界**　初装关闭，零权限。仅 Linux 与 macOS 显示开关。用户显式启用后在历史列表多选文本，点击「提供给本机 MCP」。只有 `history_read_selected` 可以申请正文。每次都要在可见面板确认，60 秒超时，内存审计仅留最近 100 条，退出清空。关闭开关清除会话、选集和待确认请求。无当前剪贴板读取、剪贴板写入、置顶分组、联网或桌面命令转发。遇到扩大权限、写入或联网需求先停下汇报。

**接续证据**　上一阶段从 `023b429` 的决策和 `d4bd9c3` 的设置开始，已推送 broker、手选入口、确认与桥接，`a8854cb` 标明 Unix 试点范围。接手时远端已到 `47abfdf`，含 `d4d069a` 的界面条件和 libc 锁定。保留并完成上轮未提交的两处 Rust 修正。

| 本轮提交与 push CI | 结果和验证范围 |
|---|---|
| [`da591fa`](https://github.com/BevalZ/clipkeep/actions/runs/52966976944) | 修复编译与旧测试的选集路径，Rust 6/6。Windows 通过，浏览器仍因启动监听数变化超时 |
| [`ff35753`](https://github.com/BevalZ/clipkeep/actions/runs/52967222270) | 限制开关和手选入口，显式启用后才监听确认。前端构建、Chromium 焦点 14/14、MCP 界面定向场景通过，浏览器 CI 恢复 |
| [`8fadafe`](https://github.com/BevalZ/clipkeep/actions/runs/52967555053) | 使用独立只读快照核对内容版本。敏感标记位于 400 字预览之后时整批拒绝，包含正常文本的前半段也不返回。覆盖换选、编辑、待删除和超限 |
| [`954b397`](https://github.com/BevalZ/clipkeep/actions/runs/52967963827) | 限制消息帧和嵌套参数，拒绝数组、重复字段、越界值及非白名单工具。独立 stdio 桥接冒烟 7/7 |
| [`28d825a`](https://github.com/BevalZ/clipkeep/actions/runs/52968298222) | 桌面端临时套接字联验目录 0700、套接字 0600、同用户、逐次确认及撤权。另用单测推进待确认时间，验证过期拒绝 |
| [`944edfc`](https://github.com/BevalZ/clipkeep/actions/runs/52968587855) | 显式开启后重启同步监听和 broker，独立只读连接或绑定不可用时保持关闭。Rust 14/14，fmt、Clippy 通过，重建桥后 stdio 7/7 |

**复核方法**　仓根运行以下定向命令。Linux 本机缺少 `cc`，本次使用临时链接脚本调用 Rust 随附的 LLD 和已有依赖，未更改仓库工具链。前端短验用模拟 IPC，未接入真实客户端。

```sh
cargo test --locked --offline --manifest-path native/Cargo.toml --lib mcp
cargo build --locked --offline --manifest-path native/Cargo.toml --bin clipferry-mcp
python3 -B native/tests/mcp_stdio_smoke.py native/target/debug/clipferry-mcp
```

**短验汇总**　Linux Rust 定向测试 14/14，真实 stdio 桥与临时合成服务 7/7，Chromium 焦点回归 14/14，配置格式 2/2。前端构建、模拟 IPC 的开关与确认场景、Rust 格式和 Clippy 均通过。只读试点未触发 Release。

**CI 截止记录**　2026-12-31 13:08 UTC 核对 [`0fd27cb` 的 main push CI](https://github.com/BevalZ/clipkeep/actions/runs/52968990320)，Windows、浏览器、存储、Android 共 4/5 通过。[macOS 作业](https://github.com/BevalZ/clipkeep/actions/runs/52968990320/job/164000076524) 因托管容量仍排队，执行 0 步，未返回结果。13:09 UTC 按负责人指令停止本地 watch，未取消或重派远端作业。4/5 仅对应上述提交，本次收口文档推送后不继续跟看。

| 未覆盖项 | 证据边界 |
|---|---|
| macOS | CI 排队未返回，未做 macOS 实机验证 |
| Windows | named pipe 未注册，Windows CI 通过仅证明现有检查通过，MCP 入口保持隐藏 |
| VS Code 与 Claude Desktop | 两份示例仅检查配置格式。未安装、调用或卸载真实客户端，未验证完整版本协商 |
| 桌面确认弹层 | 浏览器模拟 IPC 验证了默认聚焦拒绝、Esc 拒绝和单次允许。实机确认弹层及锁屏撤权待验 |
| 离线边界 | 本机同用户核验无法证明客户端身份或后续网络行为，未验证客户端断网。未经核实不要交出真实正文 |

**停止点**　保留当前六项授权及版本、标签。等待负责人指令，不自行继续开发、重试 CI 或发版。

## UI 小步接续点 · 2026-12-31 UTC

截至 `033637e`，本会话工具调用估算约 75–80 轮，按约定先写交接。只用合成内容，每步只改一个 UI 点，短验后立即单独提交、推送 main，逐项核对远端 SHA 和该提交的 push CI。已触发或排队均不计为通过。遇重大决策停下汇报。保留 0.22.0，不发版、不改标签、不启动 MCP。

| 已推送的 UI 小步 | 浏览器短验 | 对应 CI |
|---|---|---|
| `675ec33` 设置开关沿用按钮焦点环 | 340×380，三种材质 × 明暗模式，Tab 聚焦 6/6，误写设置 0 次 | [52952382666](https://github.com/BevalZ/clipkeep/actions/runs/52952382666) |
| `9759e50` 区分读取历史和搜索时的加载文案 | 明暗模式下初始加载、空历史、搜索及无匹配 8/8 | [52952761349](https://github.com/BevalZ/clipkeep/actions/runs/52952761349) |
| `033637e` 历史读取失败图标使用错误色 | 明暗模式下失败、重试及恢复 6/6，图标保持 42×42 | [52953116992](https://github.com/BevalZ/clipkeep/actions/runs/52953116992) |

本次交接后仅处理 macOS 辅助功能设置操作按钮的间距，浏览器验证后单独推送并停止。接手时以 GitHub 的 main、最新提交和对应 CI 为准，不重复执行已落地的小步。macOS 实机及签名授权边界见下文。

## macOS 接续点 · 2026-12-31 UTC

负责人已确认进入 MAC。基线 `62744ec`，顺序 LIN → MAC → MCP。本轮只做 Apple Silicon 内部适配，版本保持 0.22.0，仅推 main。没有运行 Release、移动标签、分发、使用签名身份或提交公证。MCP 未启动。后续仍按单 Agent、短样本、每步终端状态和约 75 轮提前交接执行。

| 小步 | 本轮实现与证据 | 边界 |
|---|---|---|
| MAC-1 · `b1ada62` | [macOS CI](.github/workflows/ci.yml) 用锁文件、内嵌前端、Tauri debug 自定义协议及 `--no-sign --no-binary-patching` 构建内部 .app。移除私有 API 特性。[8f69195 的作业](https://github.com/BevalZ/clipkeep/actions/runs/52946325268/job/163924696020) 在 macOS 15.8.3 (24H241)、Xcode 16.4、Rust 1.101.0 arm64 上，原生短测 6/6，应用 5/5 | Info.plist 与 Mach-O 最低版本为 12.0，未在 12.0 实测。未覆盖 Intel、通用包及 App Store |
| MAC-2 · `5c0378a`、`caf9668`、`63ec0fd` | [NSPasteboard](native/src/clipboard/macos.rs) 仅监视新序号。默认关闭。来源未知由用户显式选仅存本机，有忽略项即停，不自动发送。单项文本优先于 PNG/TIFF，跳过保密、临时、自动生成、文件及回写标记。私有粘贴板中文、PNG 和回写测试通过。系统要求询问时只由设置按钮触发读取请求 | 文本 2 MiB、压缩图 32 MiB、像素 4000 万。AppKit 会先提供 NSData，大小限制适用于其后的副本与解码。200 ms 轮询可能漏掉连续变化。剪贴板模板变量不可用 |
| MAC-3 · `8f69195` | 系统菜单和模板图标提供打开、暂停、登录启动、更新和退出。热键三候选解析及设置失败回滚 2/2。CI 以窗口所属 PID 和尺寸核对首次打开、`--minimized` 隐藏、第二进程退出并唤起原窗口、重启 | 未用辅助功能自动点击真实菜单。LaunchAgent 的读回仅表明启动项文件状态，未证明系统允许后台启动 |
| MAC-4 · `997bba3`、`415e81d`、`c24c68e` | 默认仅复制。用户可主动打开辅助功能设置、复查授权并单独开启模拟粘贴。打开面板前记录 AX 目标，隐藏后核对原进程、窗口、文本控件、会话和剪贴板序号。写入后复核再定向发 ⌘V。拒绝时不改写，不自动恢复或删除。保护逻辑 4/4，含撤权、切焦、新复制、写失败。已存 OCR 查看、编辑、加入搜索、复制与受控回贴复用原路径，模拟 IPC 5/5 | 发键没有接收回执，最后一次检查与系统处理按键之间仍存在竞态。无法确认输入控件、模板移动光标时请仅复制。按审计未引入新 OCR 识别引擎，不支持 TXT 文件粘贴和顺序粘贴 |
| MAC-5 · `09ca1be`、`b3d28b8` | [更新器](native/src/update.rs) 仅在同架构 DMG 的地址、正数大小、GitHub SHA256 和同版 SHA256SUMS 相符时提示手动更新，忽略裸标签。更新器短测 7/7。[内部封装](scripts/package-macos.sh) 用 hdiutil 生成只读镜像，CI 仅挂载并复制到临时 Applications，检查同版替换、回退、移除后置顶文字、分组、原图和 OCR 保留 | 镜像与摘要只保留在临时 runner，不上传。内部调试包不用于分发。未验系统级 Applications、跨版本升级回退、隔离下载和正式安装 |
| MAC-6 · `926ea87` | [静态预检](scripts/check_macos_bundle.py) 核对标识、最低版本、Hardened Runtime 配置、无额外 entitlement、无便携标记及未审计嵌套程序。配置 7/7，离线测试 2/2 | 只做准备。未检查真实证书、签名身份或钥匙串。未实际签名、公证、装订、验证票据或进行 Gatekeeper 首启 |

### macOS 验证记录

**2026-12-31 10:57 UTC 收口，最终 CI 待返回。** [上一轮 `caf9668`](https://github.com/BevalZ/clipkeep/actions/runs/52947802232) 5/5 通过。[本轮 `f2ce62b`](https://github.com/BevalZ/clipkeep/actions/runs/52949229730) 的 Windows、浏览器、Android、存储 4/4 通过。macOS 首次因 GitHub 托管 ARM 容量不足被取消，执行 0 步。[单项重试](https://github.com/BevalZ/clipkeep/actions/runs/52949229730/job/163941603704) 从 10:51:59 UTC 起排队，超过约 5 分钟仍未分配 runner，执行 0 步。按负责人要求停止跟看，保留远端作业。新增跨进程私有粘贴板断言尚待 runner 返回，不计为实测通过。

**UI 收口**　`9e12626` 仅调整 macOS 空历史提示，分别说明未开启、权限不足、忽略应用和正常记录。合成 IPC 浏览器短验 4/4，已存 OCR 回归 5/5，前端构建 1/1。含这项改动和本记录的最终 main CI 另待返回。下次先按远端 SHA 核对现有作业，不重复派单。停在 macOS，等待负责人明确确认进入 MCP。

[8f69195 CI](https://github.com/BevalZ/clipkeep/actions/runs/52946325268) 5/5。首个旧提交的 macOS 作业因托管 ARM 容量不足未分配。后续浏览器设置回归已由 `415e81d` 修复并单独复验。[caf9668 CI](https://github.com/BevalZ/clipkeep/actions/runs/52947802232) 5/5。该次 [macOS 作业](https://github.com/BevalZ/clipkeep/actions/runs/52947802232/job/163929641793) 原生测试 21/21，应用生命周期 5/5，公共剪贴板默认关闭及保护样本未入库 2/2，内部 DMG 6/6，配置 7/7，包结构 2/2。系统存在逐应用读取策略，CI 未代用户授权，公共剪贴板的正向采集仍待实机。后续 `63ec0fd` 新增独立 Swift 进程写入私有粘贴板的待验用例，检查暂停、保护、中文、去重、PNG 和回写。脚本拒绝在普通用户桌面启动。

**内部包样本**　`caf9668` 的 `clipkeep-0.22.0-macos-arm64.dmg` 为 15,510,142 字节。SHA256 为 `b445b926584e439e43b4e6fe8806d057aecf133fc50f4634ad16185bc97f4f63`，同次构建 `shasum -a 256 -c SHA256SUMS` 通过 1/1。每次 CI 独立重建，摘要仅对应该次样本。按 [main 的 Actions 记录](https://github.com/BevalZ/clipkeep/actions/workflows/ci.yml?query=branch%3Amain+event%3Apush) 核对当前提交。

### 用户 Mac 离线待验

用隔离账号和合成样本复核，不使用真实历史、口令或证书。

1. 校验浅深菜单、Dock、快捷键被占用、切换空间与显示器、登录项启停和系统登录隐藏启动，确认搜索可输入、菜单可暂停和退出。
2. 验证读取询问与拒绝不循环弹窗，授权后中文、截图、混合格式、忽略项、暂停、跳过一次和回写均符合设置。复核 WKWebView 展示、历史搜索与已存 OCR。
3. 在两个测试编辑器和同一进程两个输入框之间切换。先拒权，再授权，再撤权。核对写前取消保留原剪贴板、写后切焦不发键、新复制不被覆盖、误贴和误删均为零。测试快捷键及菜单两种唤起。
4. 单独验最低系统、跨版本保留数据、真实登录及安装位置。签名、公证与隔离下载测试另需明确授权，见[准备清单](DESKTOP_PLATFORMS.md#mac-6-仅做离线准备)。

## Linux 接续点 · 2026-12-31 UTC

**Linux 阶段记录。** 负责人确定顺序为 Linux → macOS → MCP。LIN-1 至 LIN-6 已完成本轮实现与定向短验。版本保持 0.22.0，仅推 main 并核对 CI。未触发 Release，未发布、改版本或移动标签。负责人随后已确认进入 macOS，进度见上。MCP 未启动。继续遵守单 Agent、分钟级短验和每步终端一行状态，约 75 轮提前写交接，不补跑 P4 长测。

| 步骤 | 本次已实现与短验 | 仍需区分的边界 |
|---|---|---|
| LIN-1 · `3197909` | Manjaro x86_64，未插桩的自定义协议构建，私有 HOME、D-Bus、Xvfb、xfwm4。首次显示之前允许聚焦，搜索、隐藏、快捷键重开通过。默认与显式软件渲染各一次 | 两次 GL 都是 llvmpipe，未验证硬件 GPU。初版监听曾漏记，LIN-3 改为数据库强断言 |
| LIN-2 · `3197909` | Linux AppIndicator 导出 5 项原生菜单，测试宿主经 StatusNotifier 与 D-Bus Menu 实际打开、暂停、恢复及退出。无宿主时第二实例能重开。设置内有退出，快捷键关闭或不可用时登录启动显示面板 | 测试宿主并非完整桌面。GNOME 无扩展、KDE、真实快捷键冲突、面板内退出点击和登录会话仍需单验 |
| LIN-3 · `0b863a9` | XFixes 只监听 CLIPBOARD。先验 TARGETS、保护标记、所有权与大小，文本限制 2 MiB，PNG 输入限制 32 MiB，解码复用像素与分配上限。来源未知默认不采集，设置中可选择仅存本机。有忽略项时拒绝，禁止自动发送。只提供手动复制，拒绝模拟粘贴与粘贴后删除，剪贴板模板变量不可用 | 文本 Enter、图片 Ctrl+1 回读及使用次数、两个 GTK 编辑器无误贴、PRIMARY、带保护提示的正文零请求、暂停通过。托盘重开后仅按 Enter 复制图片未通过，需查可见选中行。INCR 超限、快速换主和管理器重放尚缺独立实窗证据 |
| LIN-4 / LIN-5 · `db944d2` | 按 GDK 实际连接与会话辨别 X11、XWayland、原生 Wayland 及未知，分类测试 5 例。只在 X11 启动 XFixes 和全局热键。Wayland / XWayland 仅前台 GTK 提供文本和 PNG，禁后台、发键及粘贴删除。设置显示后端和监听状态 | Weston 15.0.1 嵌套在私有 Xvfb。应用移除 DISPLAY 和 XAUTHORITY，wl_data_device_manager v3，无 data-control。最小化参数启动、Ctrl+1 后 wl-paste 文本回读、外部 GTK 复制未入库通过。日志有 GTK scale-factor 断言警告。原生 PNG、XWayland 实窗、GNOME/KDE 未测。未申请门户或后台权限，不承诺后台监听 |
| LIN-6 · `79a246f`、`c8808a2` | Linux x64 更新提示按 Tauri 包型匹配 deb 或 AppImage，检查 GitHub 资产地址、正数大小和 SHA256 格式。忽略纯标签及仅 Windows 的发布，更新只打开发布页。更新器 6/6，发布资产离线单测 15/15，格式、Clippy 和品牌检查通过 | [打包入口](scripts/package-linux.sh)产出内部包。[Release](.github/workflows/release.yml) 仅手动显式选择 `include_linux` 时加入两份 Linux 资产，标签触发和手动默认都关闭。未运行远端 Release，未检验公开下载 |

### LIN-6 内部包短验

2026-12-31 UTC，Manjaro x86_64。两包使用相同的未插桩构建。登录和剪贴板验证均使用临时 HOME、独立 XDG 目录、D-Bus、Xvfb、xfwm4、llvmpipe 和合成数据，未在宿主安装应用。结果只覆盖本轮内部样本。

- **打包**　Tauri 原始 deb 的中文 `Package` 被 dpkg 拒绝。仅在 deb 封装时设为 `clipkeep`，[桌面入口](native/clipkeep.desktop)仍显示“拾贴 ClipFerry”。AppImage 首次打包失败源于隔离 umask 留下的私有暂存文件。移走旧 `bundle/appimage_deb` 和 `bundle/appimage` 后以 `umask 022` 完成自动打包，保留权限检查，未放宽应用配置。
- **启动**　隔离根下用非特权 dpkg 解包，核对包名、版本、架构、依赖声明、启动器、图标和本机动态链接。工作流的元数据检查已用两份实际文件离线执行。deb 解包程序与 AppImage 本体各通过 5/5，覆盖首次聚焦与搜索、隐藏与热键、文本和 PNG 回读、外部编辑器、PRIMARY、保护提示、暂停及原生菜单退出。
- **自启和数据**　从只读的解包目录启动。经原生菜单分别开关两种包的登录自启，核对 XDG 文件并实际执行其中的 `--minimized` 命令。AppImage 指向原文件。deb 同版覆盖后可启动。切包前先关闭自启，deb → AppImage → deb 往返后，合成记录的 ID、正文和使用次数一致。隔离 dpkg 清除后应用、图标、启动器和已关闭的自启项均无残留，历史保留。
- **未覆盖**　在目标 Debian 或 Ubuntu 系统上安装依赖并完整配置、真实图形登录、跨版本升级回退及移动 AppImage 后自动修正自启路径。当前 Manjaro 样本链接本机库，不能据此承诺发行版兼容性。主分支 [CI](https://github.com/BevalZ/clipkeep/actions/workflows/ci.yml?query=branch%3Amain+event%3Apush) 与可选的 Linux 封装作业分开核对。

本机忽略目录 `artifacts/lin/lin6-close/assets/` 保留两个文件及 `SHA256SUMS`，`sha256sum -c` 通过 2/2。以下值只对应本次内部构建。

| 内部文件 | SHA256 |
|---|---|
| `clipkeep-0.22.0-linux-x64.deb` | `5e96a9e439d0eb317668f1faa74d5e3036d031ac9e76c89f25d68294781e8f17` |
| `clipkeep-0.22.0-linux-x64.AppImage` | `58c26a194dcdf7d7b05ded1253f17d2eec17f4afac6e62222c3fc4ce0169765b` |

**打包复现**　在安装好 UI 与 Linux 构建依赖的干净工作区运行 `sh scripts/package-linux.sh --target x86_64-unknown-linux-gnu`。使用 `python3 scripts/release.py collect --target x86_64-unknown-linux-gnu --platform linux-x64 --windows-only --include-linux` 收集。此处 `--windows-only` 沿用原脚本跳过 Android 版本核对的语义。Tauri CLI 可能自动改写 Cargo.toml 的其他平台特性，核对差异，不提交无关改动。用下述 `software` 入口分别传入隔离解包后的 `usr/bin/clipkeep` 与可执行的 AppImage 文件。

**复现入口**　当前机器的 `artifacts/lin/env.sh`、`step.sh`、`progress.log`、`clipkeep-lin1` 均为本地辅助产物，不提交。先审阅脚本和工具路径。在仓根用 `npm --prefix ui run build` 和 `cargo build --locked --manifest-path native/Cargo.toml --features tauri/custom-protocol`。只用 `native/tests/linux-smoke.sh native/target/debug/clipkeep software`（含原生菜单、保护和图片）、`default`（无宿主）或 `wayland`（X11 写入合成历史后切换 Weston）运行需要的单项。脚本要求 Xvfb、xfwm4、xdotool、xclip、glxinfo、D-Bus、Python GI GTK 3。Wayland 另需 Weston、wayland-info、wl-paste。避免直接向真实桌面发送按键或读写剪贴板。

## 阶段 4 桌面适配与 MCP 审计

2026-12-31 UTC，以 `58f5404` 为基线。[SPEC §5.2](SPEC.md#52-桌面适配与-mcp)登记 MAC、LIN、MCP，以下保留当时的决策背景，当前 Linux 进度以上方交接为准。审计时只改文档，未安装组件、修改工作流、申请系统权限或启动平台测试。P4 仍在进行中，P5 和 P6 未启动。

审计时建议先 **Linux → macOS → MCP**。Linux 已有实窗证据，可先用小样本查清哪些操作可用。两端共用的粘贴与过滤逻辑有相同的限制，Mac 可复用验收用例。MCP 会把原本只在桌面显示的内容交给外部程序，应先确定允许交出的数据和动作。若优先让 AI 客户端接入，可独立选择 Windows 上的手选文本试点，仍需单独确认下列边界。

| 分块 | 接手时先看 | 负责人待定 |
|---|---|---|
| LIN | [依赖与桌面差异](DESKTOP_PLATFORMS.md#linux-依赖与桌面差异)。P4 直接调用弹窗入口，实际托盘点击未覆盖。现有监听、读写、全局快捷键和模拟输入依赖 X11 | 首批发行版与包型，Wayland 是否只提供已验证的前台操作。后台采集和模拟输入分别决定 |
| MAC | [Mac 现状](DESKTOP_PLATFORMS.md#mac-现状)。已有最低 12.0 和 DMG 配置、粘贴板轮询和菜单栏代码。未取得本版在 Mac 上构建、签名、公证及实窗结果 | Apple Silicon 或同时支持 Intel，先只复制或按需授权回贴。直装分发和签名凭据另行审批 |
| MCP | [工具与接口](MCP_SERVER.md#工具契约)及[配置示例](MCP_SERVER.md#客户端配置示例)。当前未提供可执行程序。桌面列表遮罩不能替代全文过滤，置顶翻转、移动多组和写回自动发送都有副作用 | 审计时六项待定。现已确认[六项授权](MCP_SERVER.md#六项授权)，进展见本页上方试点记录 |

**审计依据**　对照 [Tauri 配置及发布链路](DESKTOP_PLATFORMS.md#两端共用的代码和缺口)、锁定依赖源码和离线 Cargo 特性树，核对当时 27 个公开发布的资产名。另查 [MCP 与 Core 的边界](MCP_SERVER.md#与桌面数据层的关系)及平台权限资料。后续先记录获批的小步和环境，再用合成内容验证。未实测的系统、桌面、客户端及权限路径继续单列。

## P4 内存与生命周期

2027-01-02 UTC，[P4 仍在进行中](SPEC.md#51-发布后改进清单2026-12-31)。Linux X11 显式软件渲染下，两项 RSS 降幅都超过 5%。设置页卸载和 OCR 编辑器留存修复通过定向回归。版本保持 0.22.0，本块未发布。

- **阶段 1 正式对照**　[`59eb49a` → `6ff0bcb`](https://github.com/BevalZ/clipkeep/compare/59eb49a...6ff0bcb) 在指定软件渲染的 X11 下跳过不必要的 EGL 驱动探测，保留用户指定的供应商配置。隐藏时释放记录菜单和分组引用。正反序各 21 对热样本，隐藏 RSS p50 分别降 27.58%、27.49%，峰值降 26.41%、26.33%。[完整对照和反例](PERFORMANCE.md#p4-正反序对照)分列 RSS、USS、首屏与唤起。两组热首屏和唤起 p50 均缩短，但反序唤起 p95 增加 1.35 ms，两组首次唤起也都较慢。未确认唤起无退化。
- **长测边界**　[18 次完整百轮循环](PERFORMANCE.md#p4-五场景已有结果)中，托盘两版均为 4 个进程、2 窗、17 个监听，第二组残缺数据排除。设置场景候选相对自身预热的隐藏 RSS 增加 39.62–45.82 MiB。阶段 2 未重测 Linux RSS 或 USS，无法断定这部分增长已消除。上述结论限 X11 显式软件渲染。Windows 另见[实窗短测](#p4-windows-短测)。
- **设置页**　[设置组件](ui/src/components/SettingsView.vue)卸载前停止订阅，迟到的注册确认立即解绑，忽略过期的成功、失败和事件回调。[外观读取](ui/src/api.ts)和[更新订阅](ui/src/update.ts)也检查页面是否已退出。定向测试覆盖 2 项迟到注册、4 个迟到事件和 3 个未完成操作。连续开关设置 2 次，监听数每次从 12 到 16 再回到 12。
- **面板隐藏**　[OCR 复制](ui/src/App.vue)只等待 IPC 回复，剪切回写前核对预览代次并重新取得编辑器。用同一探针只延迟复制回复，`6ff0bcb` 隐藏后仍能访问记录、预览、草稿和编辑器各 1 个。修复后在回复前后，以上四类及列表行、图片共六类跟踪对象均为 0。列表取消和迟到的图片路径检查通过，保留原释放路径。

### P4 短回归与证据

在仓根用已安装的 UI 依赖、Playwright 和 Chromium 运行。阶段 2 的 [7 个场景](ui/tests/lifecycle_smoke.py)共 8 个检查点通过，使用临时生产构建、模拟 Tauri IPC 和 WeakRef，只覆盖被跟踪的对象。类型检查、生命周期、OCR 与上游交互四项合计 33.547 秒。后两项按[浏览器回归说明](#第二轮验证)先启动本地开发服务器。

```bash
(cd ui && node node_modules/vue-tsc/bin/vue-tsc.js --noEmit)
python3 -B ui/tests/lifecycle_smoke.py
python3 -B ui/tests/ocr_smoke.py
python3 -B ui/tests/upstream_smoke.py
```

[88 行计时](ui/tests/startup/results/p4/timings.csv)和[198 个检查点](ui/tests/startup/results/p4/hidden-complete.csv)可按[复算说明](PERFORMANCE.md#p4-证据与复算)离线复核。原始数据留在本机 `artifacts/p4/20261231-6ff0bcb/`，包括 106 份完整 JSON、摘要和中止日志。阶段 2 同探针对照、回归输出和耗时分别见本机 `artifacts/p4/stage2/` 的 `6ff0bcb-transfer.log`、`s8-lifecycle.log` 和 `times.txt`。

### P4 Windows 短测

2027-01-02 UTC，隔离分支 `qa/p4-windows-0zyugr0s` 的[夹具与工作流 `b54b8f8`](https://github.com/BevalZ/clipkeep/commit/b54b8f8dc1bb875e69ad269a4273e89c28ec7aab)在 [Windows QA](https://github.com/BevalZ/clipkeep/actions/runs/53287549554) 首轮通过。用 `59eb49a` 对照含两阶段改动的 `f9aed53`，排除后续 UI、平台适配和 P6 改动。主分支只收录证据和[逐轮 CSV](ui/tests/startup/results/p4/windows.csv)，产品、工作流和版本 `0.22.0` 不变，未打标签、未发布。

- **实窗**　两版各预热一次，随后交替 4 对。10 个独立便携资料目录均使用同一份 240 条合成文本库。设置页 30/30 次打开，20/20 次隐藏后原输入框获焦，10/10 次快捷键唤起后搜索框获焦、首张卡片可见。退出后输入内容、库内文本及 schema 6 核验通过。
- **内存**　正式样本的隐藏第 9–10 秒工作集中位数为 265.96 → 265.40 MiB，峰值为 336.35 → 335.89 MiB，降幅 0.21% 和 0.14%。相同时窗私有提交量为 122.87 → 122.22 MiB，峰值为 128.28 → 125.89 MiB。各版相对自身设置页均少占约 70 MiB 工作集。
- **交互**　首屏中位数缩短 37.63 ms，唤起中位数增加 5.15 ms，4 对中 3 对唤起较慢。首次预热 A 的首屏达 18.45 秒，两次预热均单列。样本量不足以确认稳定回退或无退化。P4 保留进行中，后续优先定位唤起耗时，不补跑此前中止的长测。
- **复核**　[原始包与复算方法](PERFORMANCE.md#windows-短测口径与复算)含环境、时窗、SHA-256 和离线命令。原包摘要与 GitHub 一致，11 份 JSON、5,166 次采样和 50 个事件已核对，80/80 个原报表指标复算一致。另在 `bcc94ff` 上只读复算 Linux 88 次计时与 198 个检查点，指定本机 Chromium 161 后，生命周期 7 个场景、8/8 个检查点通过。未做本机长测。

## P3 Windows 设置页更新与运行中覆盖

2026-12-31 UTC，公开安装版 **v0.21.0 → v0.22.0 → v0.21.0 → v0.22.0** 走通了设置页更新和运行中直接覆盖两条路径。每次换版均在原目录自动启动，保留同一卸载项、图片和已保存的 OCR 文字。取消下载及安装前摘要不匹配时，原进程仍能采集和搜索。未发现阻塞性产品缺陷。本块只改独立 QA 分支的测试与工作流，主分支仅更新文档，不发版。

- **commit**　[发布核验收尾 `293a5cd` 的主分支 CI](https://github.com/BevalZ/clipkeep/actions/runs/52897472134) 四项成功。测试分支 `qa/p3-windows-022-7cy9qzpi` 复用 [`9e87600`](https://github.com/BevalZ/clipkeep/commit/9e87600632b7f1b156bb84d337900b5e6491238f) 的安装测试和 [`f7ba1a3`](https://github.com/BevalZ/clipkeep/commit/f7ba1a3c4cf65eb2aa3aaba32e4ea03525f28560) 的公开包、实窗夹具，[`b825810`](https://github.com/BevalZ/clipkeep/commit/b8258102bb4cb3ec043ed581ee8d13b9c3f263e1) 增加五组用例，[`5ccb940`](https://github.com/BevalZ/clipkeep/commit/5ccb940403c0ab29a58eb123b3f1e6719312ff1e) 修正预览操作。[安装脚本](https://github.com/BevalZ/clipkeep/blob/5ccb940403c0ab29a58eb123b3f1e6719312ff1e/native/tests/upgrade_qa.py) · [数据与搜索断言](https://github.com/BevalZ/clipkeep/blob/5ccb940403c0ab29a58eb123b3f1e6719312ff1e/native/tests/upgrade_history.py) · [QA 工作流](https://github.com/BevalZ/clipkeep/blob/5ccb940403c0ab29a58eb123b3f1e6719312ff1e/.github/workflows/ci.yml)
- **命令**　在仓根运行 `cargo test --locked --manifest-path native/Cargo.toml --lib update::tests`，6 项通过。用 [verify_public](scripts/release_assets.py) 匿名下载两版共六份文件，分别执行 `sha256sum --strict --check SHA256SUMS`，用 `7z x -so <setup.exe> clipkeep.exe` 取出程序核对摘要。五个 Windows 作业各自先执行 [`python -Bu native/tests/public_assets.py`](https://github.com/BevalZ/clipkeep/blob/5ccb940403c0ab29a58eb123b3f1e6719312ff1e/native/tests/public_assets.py)，再执行 `python -Bu native/tests/upgrade_qa.py installer`。工作流以 `P3_SCENARIO` 分配下表五种场景。
- **环境**　Manjaro Linux x86_64、Rust 1.101.0 本地复核。GitHub 托管 Windows Server 2025 x64（10.0.26100）、Python 3.13.17、WebView2、UI Automation 和原生输入夹具。每组独立桌面、空白历史和合成剪贴板，禁用启动检查，移除首次安装的自启标记。仅编译 `focus_probe.exe`，被测程序全部来自公开发行包。
- **报告**　[QA 52898846116](https://github.com/BevalZ/clipkeep/actions/runs/52898846116) 五项成功。下载 5 个 ZIP，大小与 SHA-256 均匹配 Actions 记录，ZIP 完整性及 43 张 PNG 解码通过。各包 `checks.jsonl` 的 153 条记录与 `gh run view 52898846116 --log` 逐条一致。截图及日志预计于 2027-03-31 UTC 到期。另存本地 `artifacts/p3/`，可在该目录运行 `sha256sum --strict --check SHA256SUMS`。

**公开安装包**　先比对 GitHub 发布记录和固定摘要，再核对两版清单与实际文件。安装后按右列核对运行路径中的 `clipkeep.exe`，安装包和安装后的程序分别计算。

| 公开版 | 安装包字节 | 安装包 SHA-256 | 安装后 EXE SHA-256 |
| --- | ---: | --- | --- |
| [v0.21.0](#v0210-正式发布核验) | 3,026,843 | `dc0689af57641b5cc80c0318811a3fb585dedcac67b16647bc09b25a35729319` | `ca004962f7d02d146ec6c4ef5f0bd6d8c895f43346ace55b27e053c78fdcdef9` |
| [v0.22.0](#v0220-正式发布核验) | 3,027,286 | `4314e59399bc713a837c154ca1aec4631a32572871c3eab0b04256f74b3d3de9` | `50ce7217d3986bb4b4f421a2f5f2160718a1dd1e75ceee167eca6e0bbaa1fa0f` |

**进程与实窗**　前两行 PID 依次为初装旧版、升级、同版手动重启、回退、再升级。只有初装后的首启和专门检查重复提示的同版重启由脚本启动。六次换版都观察到前一进程退出（退出码 0），NSIS 自动启动另一 PID，未由脚本补启动。

| 作业 | 实测操作与结果 | 产物 |
| --- | --- | --- |
| [updater](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/job/163768404275) | 在 v0.21.0 设置页依次点「检查更新」「下载安装包」「立即安装」。下载文件名、大小与 SHA-256 匹配，并与独立公开下载逐字节相同。PID 3064 → 5732 → 6012 → 7068 → 1580。 | [16 张截图及日志](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/artifacts/18302800919) |
| [overwrite](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/job/163768404418) | 旧版仍在前台时直接启动公开 v0.22.0 安装包，参数 `/P /R`，安装器 PID 8532。未预先结束旧进程。应用 PID 3416 → 8108 → 7516 → 7884 → 3612。 | [14 张截图及日志](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/artifacts/18301962961) |
| [cancel](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/job/163768403710) | 在真实下载中调用「取消」，恢复「下载安装包」，没有「立即安装」或残留更新目录。原 PID 8344 继续采集新文字并打开已保存的图片文字。 | [4 张截图及日志](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/artifacts/18302677573) |
| [checksum](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/job/163768404097) | 正常下载并比对后，仅将应用的临时副本换成等长全零数据。点「立即安装」触发[安装前复核](https://github.com/BevalZ/clipkeep/blob/v0.21.0/native/src/update.rs#L502-L545)，显示「安装失败：v0.22.0 安装包校验失败，请重新下载」。原 PID 8904 继续采集及搜索，公开包未改。 | [5 张截图及日志](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/artifacts/18301992874) |
| [clean](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/job/163768404242) | 全新 NSIS 安装 v0.22.0。首次打开和重启均不自动弹出，设置中可手动回看。PID 1268 → 8228。 | [4 张截图及日志](https://github.com/BevalZ/clipkeep/actions/runs/52898846116/artifacts/18302800822) |

两条升级路径首次打开均自动显示 v0.22.0 说明。Esc 关闭后重新唤起、同版重启、回退再升级均未重复显示。回退和再升级也都在程序运行时直接执行 `/P /R`。每次核对只有一个 `clipkeep.exe`，路径始终为 `D:\a\_temp\notes-check\app\clipkeep.exe`。检查 HKCU 卸载项和 HKLM 的 32、64 位视图，仅有 `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\clipkeep`，显示名「拾贴 ClipFerry」。显示版本随程序切换，安装目录与 `uninstall.exe` 路径不变。

**数据与功能**　两条路径均由旧版实际采集文字和两张 800×300 位图。测试脚本向临时库写入 [P1](#p1-图片与已保存文字的升级回退) 的两段已保存文字，第一张设为收藏。每次比对历史 ID、正文、哈希、收藏、时间戳、使用次数、OCR 关联、原图和 640×240 缩略图的像素及文件摘要。按文字的 UTF-8 字节数、PNG 大小与 OCR 的 UTF-8 字节数复算普通和受保护容量。全组共 46 次检查，schema 均为 6，`foreign_key_check` 为空，`integrity_check` 为 `ok`。

- 升级前、升级后、回退和再升级各查 `/ocr 1708` 与 `/ocr 补录`，每次仅命中对应图片，点「查看大图 → 查看文字」逐字核对，包括首尾空格和换行。取消和校验失败后也各查一次 `/ocr 1708`，共 18 次。两条升级路径最终各保留 4 条文字、2 张图和 2 段图片文字，普通容量 5,722 字节，受保护容量 5,586 字节。
- 本地另在临时副本将 [P1 脚本](scripts/verify_image_upgrade.sh) 的两个提交改为 `ac3b786` 和 `907d998`，四步均通过。原图及缩略图四份摘要与 Windows 一致。用 P3 数据断言检查独立副本，检出缺原图、缩略图错配、文字缺失、首尾空格丢失、容量错误、时间戳改变、收藏变化和 schema 改变共 8 组故障。

**首轮与范围**　[首次 QA 52898510302](https://github.com/BevalZ/clipkeep/actions/runs/52898510302) 的全新安装通过，另外四组在 `/ocr 1708` 已命中后按空格等待「查看文字」超时。按[旧版搜索框规则](https://github.com/BevalZ/clipkeep/blob/v0.21.0/ui/src/App.vue#L1989-L1996)，此时空格用于输入。[改点预览按钮](https://github.com/BevalZ/clipkeep/commit/5ccb940403c0ab29a58eb123b3f1e6719312ff1e)后五组重测通过。测试覆盖已保存文字的升级保留和实窗回读，未调用 Windows 系统 OCR。摘要失败发生在下载完成后、安装前，未模拟网络传输损坏。直接覆盖使用被动安装参数，未走交互安装向导。设置页实测时 GitHub 最新正式版为 v0.22.0，后续复测需核对当时的最新版本和固定摘要。

## v0.22.0 正式发布核验

2026-12-31 03:41:34 UTC，[Release 52895090349](https://github.com/BevalZ/clipkeep/actions/runs/52895090349) 从主分支 [`907d998`](https://github.com/BevalZ/clipkeep/commit/907d9982b02a72a469ee2764c5567be24f378b31) 发布 Windows x64 [v0.22.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.22.0)，包含 [P2 图片翻页调整](#p2-搜索与图片翻页尾延迟)和升级说明。工作流使用 `publish=true`、`include_android=false`，`version`、`desktop`、`publish` 和 [verify](https://github.com/BevalZ/clipkeep/actions/runs/52895090349/job/163758225141) 成功，Android 跳过。[主分支 CI 52893964786](https://github.com/BevalZ/clipkeep/actions/runs/52893964786) 四项通过，[Windows 测试](https://github.com/BevalZ/clipkeep/actions/runs/52893964786/job/163752536542) 172 项通过、默认忽略 1 项。

**版本与标签**　GitHub `releases/latest` 与 `releases/tags/v0.22.0` 均为正式版 `504869847`，公开最新版链接跳转到该标签。标题和正文与发布提交的 [RELEASE_NOTES.md 首段](https://github.com/BevalZ/clipkeep/blob/v0.22.0/RELEASE_NOTES.md) 一致。`git ls-remote --tags --refs origin` 与发布前快照相比只增加了指向 `907d998` 的 `v0.22.0`，原有 26 个标签指向未变。

**公开下载**　在 Manjaro Linux x86_64 用 [verify_public](scripts/release_assets.py) 匿名下载。逐一核对 GitHub 的 `size`、`digest` 和本地 `artifacts/v0.22.0/` 三份文件，均一致。在该目录运行 `sha256sum --strict --check SHA256SUMS`，两项均为 `OK`。

| 文件 | 字节 | SHA-256 |
| --- | ---: | --- |
| [clipkeep-0.22.0-windows-x64-setup.exe](https://github.com/BevalZ/clipkeep/releases/download/v0.22.0/clipkeep-0.22.0-windows-x64-setup.exe) | 3,027,286 | `4314e59399bc713a837c154ca1aec4631a32572871c3eab0b04256f74b3d3de9` |
| [clipkeep-0.22.0-windows-x64-portable.exe](https://github.com/BevalZ/clipkeep/releases/download/v0.22.0/clipkeep-0.22.0-windows-x64-portable.exe) | 8,634,880 | `8d532cc777658d64b18f5183244c62fc219a2b9b9f2d43894aed33add7b5e27c` |
| [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.22.0/SHA256SUMS) | 211 | `7139ee8fb10d3003a7ec69c981f1bf0143d35c7df29e820377709ac1215052f1` |

**同次构建**　[release-windows-x64.zip](https://github.com/BevalZ/clipkeep/actions/runs/52895090349/artifacts/18301750399) 共 6,823,726 字节，SHA-256 为 `9a0cd8aec7082a8c4a5e9a2e45aca8cac8d37f3541dfe70e9f7b9fb7e089cfe3`，两项均匹配 Actions 记录。ZIP 完整性检查通过，包内仅有两份 EXE。用 `cmp` 核对两个程序并重算清单，三份都与公开下载逐字节一致。

**程序与更新**　用 `7z t` 测试安装包并提取 `clipkeep.exe`，其 SHA-256 为 `50ce7217d3986bb4b4f421a2f5f2160718a1dd1e75ceee167eca6e0bbaa1fa0f`。安装后的程序和便携版仅 Tauri 打包类型标记不同，均为 x64 GUI，版本 0.22.0、产品名拾贴 ClipFerry、公司 BevalZ，未做 Authenticode 签名。将匿名获取的最新版元数据交给 [v0.21.0 的版本比较和解析函数](https://github.com/BevalZ/clipkeep/blob/v0.21.0/native/src/update.rs)，识别出 0.22.0，安装版 URL、字节数与 SHA-256 全部匹配。同版本不重复提示更新。`git diff --exit-code ac3b786 907d998 -- native/src android LAN_PROTOCOL.md` 退出码为 0。

**Windows 实窗**　两次 QA 都使用 GitHub 托管的独立 Windows Server 2025 x64 桌面（10.0.26100）、WebView2、UI Automation 和合成剪贴板内容，只编译输入夹具。用 `gh run view <run> --log` 核对 7 个作业。用 `gh api repos/BevalZ/clipkeep/actions/artifacts/<id>/zip` 下载全部 7 个截图包，大小、SHA-256 与 Actions 一致，ZIP 完整性和 28 张 400×600 PNG 解码均通过。自动弹出与手动回看的说明正文区域一致。截图包预计于 2027-03-31 UTC 到期。

- **发布前**　[QA 52894812906](https://github.com/BevalZ/clipkeep/actions/runs/52894812906)（[`bde6884`](https://github.com/BevalZ/clipkeep/commit/bde6884e7120f0ba4036f2e216f871fa3326cb4d)）用公开 v0.21.0 和[预构建候选包](https://github.com/BevalZ/clipkeep/actions/runs/52894006284/artifacts/18301630402) 测试。[新配置](https://github.com/BevalZ/clipkeep/actions/runs/52894812906/artifacts/18300503457)、[便携版](https://github.com/BevalZ/clipkeep/actions/runs/52894812906/artifacts/18300876483)、[安装版](https://github.com/BevalZ/clipkeep/actions/runs/52894812906/artifacts/18301860626)三组通过，共 11 张截图。候选包与正式包的摘要不同。
- **发布后**　[QA 52895854966](https://github.com/BevalZ/clipkeep/actions/runs/52895854966)（[`f7ba1a3`](https://github.com/BevalZ/clipkeep/commit/f7ba1a3c4cf65eb2aa3aaba32e4ea03525f28560)）四组均成功。每组先用 [public_assets.py](https://github.com/BevalZ/clipkeep/blob/f7ba1a3c4cf65eb2aa3aaba32e4ea03525f28560/native/tests/public_assets.py) 匿名下载两版各两份 EXE 和清单，校验固定大小、SHA-256 和重算清单，再执行 [notes_qa.py](https://github.com/BevalZ/clipkeep/blob/f7ba1a3c4cf65eb2aa3aaba32e4ea03525f28560/native/tests/notes_qa.py)。下表为正式包结果，共 17 张截图。

| 作业 | 公开包操作与结果 | 截图 |
| --- | --- | --- |
| [clean](https://github.com/BevalZ/clipkeep/actions/runs/52895854966/job/163758729796) | v0.22.0 便携版使用全新配置，首次打开和重启均不自动弹出，设置中可回看。 | [3 张](https://github.com/BevalZ/clipkeep/actions/runs/52895854966/artifacts/18300727702) |
| [portable](https://github.com/BevalZ/clipkeep/actions/runs/52895854966/job/163758729681) | 结束 v0.21.0 后只替换 EXE，沿用 `portable.flag` 和 `data`。首次唤起显示一次，重开和重启均不重复。 | [4 张](https://github.com/BevalZ/clipkeep/actions/runs/52895854966/artifacts/18300757801) |
| [installer](https://github.com/BevalZ/clipkeep/actions/runs/52895854966/job/163758729724) | 结束旧进程再用 NSIS `/P /R` 原目录覆盖，自动启动 0.22.0，显示一次，重开和重启均不重复。 | [4 张](https://github.com/BevalZ/clipkeep/actions/runs/52895854966/artifacts/18300574118) |
| [updater](https://github.com/BevalZ/clipkeep/actions/runs/52895854966/job/163758729405) | 在公开 v0.21.0 设置页依次点「检查更新」「下载安装包」「立即安装」。下载文件名、内容与独立校验的公开安装包逐字节一致。PID 4864 正常退出，原目录自动启动 5664，版本和程序摘要匹配。首次显示一次，重启为 6164，未再弹出。 | [6 张，含可下载与待安装状态](https://github.com/BevalZ/clipkeep/actions/runs/52895854966/artifacts/18301837270) |

三条升级路径均验证了标题、按钮和默认焦点。小窗打开时 `Ctrl+1` 未向目标输入框粘贴，`Esc` 关闭后焦点回到搜索框。手动回看并点「知道了」后焦点回到设置中的「更新说明」。每组一条合成文本的 ID、正文、创建与更新时间均保留，schema 为 6，`PRAGMA integrity_check` 返回 `ok`。

**Linux 实窗与浏览器**　在独立 D-Bus、Xvfb、xfwm4 和临时便携目录中，用同一个 Linux 调试宿主的 WebKitGTK 依次加载两版前端。核对首次显示、Ctrl+1、Delete 与 F4 隔离、Esc 关闭、输入及清空搜索、`clipferry.lastRelease` 写入和重启不再显示。按 CRLF 换行重建前端，12 个 JS/CSS 文件与公开包内嵌资源逐字节一致。用解出的资源在 Chromium 161 模拟 IPC，`ui/tests/*_smoke.py` 六组通过，覆盖剪贴板、焦点、翻页、OCR、搜索和升级交互。另在生产构建上检查 400×600（1 倍）与 340×380（1.5 倍）、浅深色和三种材质，共 12 种布局。Linux 本地核心测试 124 项、桌面测试 160 项及单跑的 v0.15.0 Android 双向回环通过。

**范围**　`clean` 用全新便携配置，未单测 NSIS 全新安装。Linux 调试宿主与模拟 IPC 均不执行 Windows 安装器。上述实窗只覆盖正常升级与文本历史，未验收运行中直接覆盖、卸载项唯一性、携带图片及已保存文字回退、取消和校验失败，均已在后续 [P3 实窗](#p3-windows-设置页更新与运行中覆盖) 补测，另含全新 NSIS 安装。

## P2 搜索与图片翻页尾延迟

**图片翻页达标，搜索保留原实现。** 十万条固定种子，正反序各 21 对热样本。图片偏移 640 的端到端 p95 分别为 144 → 90 ms、144 → 81 ms，42 对均更快。普通搜索分别为 410 → 436 ms、414 → 416 ms。图片首页和已保存文字搜索也未稳定缩短 10%。[P2 实测对照](PERFORMANCE.md#p2-实测对照)列出八页明细与分段。

- **commit**　以 `b1f72f2` 为基线。[仅调整普通卡片阴影的 `fcebb1f`](https://github.com/BevalZ/clipkeep/commit/fcebb1f4443a27bbb4fcb8842636fd7cf584dd71) 将模糊半径从 2 px 调为 0。[探针和回归 `390737c`](https://github.com/BevalZ/clipkeep/commit/390737cc99ddd40005dc20115b19740849ae5bc9) 保存逐轮 CSV、原生计时和同库对照。已核对两份实测程序的内嵌 CSS 和 ID 检查代码。
- **环境**　2026-12-31 UTC，Manjaro Linux x86_64，双路 Xeon Platinum 8173M，Rust 1.101.0、GCC 16.2.1、Node 22.23.5、Python 3.14.10。桌面使用独立 D-Bus、Xvfb、xfwm4 和 WebKitGTK 2.54.5 软件渲染。浏览器回归使用 Playwright 1.66.1 与 Chromium 161。
- **报告**　[独立库](ui/tests/startup/results/p2/timings.csv)的深页收益集中在 IPC 扣除原生读取后的等待和返回至可见帧。[同库复测](ui/tests/startup/results/p2/shared/timings.csv)另做正反序各 21 对，深页 p95 下降 45.39% / 37.41%，普通搜索变化 −0.74% / +2.05%。[两版共用同一文件和切换 CPU 的对照](PERFORMANCE.md#同库交叉核对)显示读库耗时受内存位置影响，未复现稳定的普通搜索变化。
- **范围**　产品只改 [App.vue](ui/src/App.vue#L3627)。[按表扫描的试验](ui/tests/startup/results/p2/scan.csv)让常见词首页显著变慢，保留 G-C1 路径、分页、取消和防抖。P2 开发时未改 schema 6、协议或版本，未单独发布。阴影调整已随 [v0.22.0](#v0220-正式发布核验) 发布。性能数字限于本次 Linux 桌面，未测 Windows WebView2。

**命令**　按 [P2 采样与复算](PERFORMANCE.md#p2-采样与复算)从导出副本采集，再运行 `python3 -B ui/tests/startup/report.py "$d/results"`。已有 CSV 可直接在仓根复算。浏览器回归前另开终端运行 `npm --prefix ui run dev -- --host 127.0.0.1`。

```bash
python3 -B ui/tests/startup/report.py ui/tests/startup/results/p2
python3 -B ui/tests/startup/report.py ui/tests/startup/results/p2/shared
cargo test --locked --manifest-path native/core-tests/Cargo.toml --test image_paging --test search_contract
cargo test --locked --manifest-path native/core-tests/Cargo.toml --lib history::tests
npm --prefix ui run build
python3 -B ui/tests/history_location_smoke.py
```

**验证**　四组 176 次启动均通过，2,816 次历史读取、1,408 次翻页。逐页核对全部 ID、预读行、追加顺序、首条可见、焦点及单次请求。打乱返回或已追加的顺序、重复预读行和截断列表均会触发探针失败。旧版启动与隐藏循环报告复算输出不变。

图片分页 5 项、搜索契约 1 项、取消与快照 2 项均通过。两版分别验证[第八次翻页取消](ui/tests/history_location_smoke.py#L143)时，只发出一次对应旧请求的取消调用。新查询已选中 ID 5101 后才放回旧响应，结果仍为 5200、5101，计数、选中和焦点不变。候选的生产构建与全部 6 组浏览器回归通过。另用模拟 IPC 比较浅深色、三种材质、三种密度和 1 / 1.5 倍缩放共 36 对列表，卡片和页脚位置、边框、背景及选中阴影均一致。

## P1 图片与已保存文字的升级回退

v0.20.0 和 v0.21.0 的存储模块能相互读回图片和已保存的 OCR 文字。此前 [Windows 换版演练](#v0210-公开版-windows-实窗与回退)只写入文本。[启动清理](native/src/lib.rs#L3306-L3316)会删除数据库未引用的图片，因此本轮先核对磁盘文件和实际搜索结果。其余五项按收益排序，见 [SPEC §5.1](SPEC.md#51-发布后改进清单2026-12-31)。

- **commit**　[`be02bde`](https://github.com/BevalZ/clipkeep/commit/be02bde1b304e64e44df5a33af9a5c687725af59) 登记审计清单。[`b5e5637`](https://github.com/BevalZ/clipkeep/commit/b5e563779805a7e66cbf0c2dd77f9d0bd9e2ef4a) 增加[共享用例](native/core-tests/src/image_upgrade.rs)和[跨版本脚本](scripts/verify_image_upgrade.sh)。未改产品代码、版本、协议或 schema，未发布。
- **命令**　在含两个发布提交的仓库运行 `bash scripts/verify_image_upgrade.sh`。脚本对 `f982309` 和 `ac3b786` 分别执行 `git archive` 和 `cargo build --locked`，四个进程依次使用同一临时目录。当前代码可单跑 `cargo test --locked --manifest-path native/core-tests/Cargo.toml --lib image_upgrade -- --nocapture`，无需历史提交。
- **环境**　Manjaro Linux x86_64，Rust 1.101.0，GCC 16.2.1，使用合成 RGBA 图和预先给定的文字。两版 `native/src`、核心测试库源码、清单及锁文件相同，均为 schema 6。
- **报告**　[`b5e5637` 的主分支 CI 52875500922](https://github.com/BevalZ/clipkeep/actions/runs/52875500922) 四项通过。[storage](https://github.com/BevalZ/clipkeep/actions/runs/52875500922/job/163691157918) 运行当前代码的完整核心测试。[Windows](https://github.com/BevalZ/clipkeep/actions/runs/52875500922/job/163691157868) 通过 172 项，默认忽略 1 项。

本地跨版本验证每次开库先运行启动清理，写入前核对上一版留下的数据。四次开库均无恢复归档，`integrity_check` 为 `ok`，`foreign_key_check` 无结果。

| 进程 | 操作及检查结果 | 入库图片 | 已存文字 | 清理文件 |
|---|---|---:|---:|---:|
| v0.20.0 初次写入 | 收藏第一张图，保存带首尾空格和换行的中文原稿。另写一张未入库的图 | 1 | 1 | 0 |
| v0.21.0 升级 | 只删除未入库的原图及缩略图。校正原稿，新增第二张普通图片 | 2 | 1 | 2 |
| v0.20.0 回退 | 读回校正稿，给第二张图补录文字 | 2 | 2 | 0 |
| v0.21.0 再升级 | 校正稿和补录文字仍各自关联原图 | 2 | 2 | 0 |

每张图均核对 ID、文件名、哈希、收藏状态、800×300 原图和 640×240 缩略图的像素。普通和受保护容量按各自的 PNG 字节数加 OCR 的 UTF-8 字节数核对。普通搜索、`/img` 和 `/ocr` 分别查询「原稿」「校正」「补录」，逐项核对命中 ID，校正后旧词不再命中。

**故障对照**　在回退后的临时副本分别移除原图、移除缩略图、用另一张图替换原图或缩略图、把「校正」改成等字节的「误改」、删除第二份 OCR、将普通容量加 1 字节。七次 SQLite 完整性及外键检查均正常，七次再升级均被对应断言拦下。每次恢复干净副本，最后复跑通过。这组人为故障只在本地执行。

**本地回归**　核心测试 124 项通过。桌面库默认运行的 160 项通过，另用 JDK 21 和 Android SDK 的 `android.jar` 单独运行 `cargo test --locked --manifest-path native/Cargo.toml --lib android_015_loopback -- --ignored`，与 v0.15.0 的双向回环通过。两套 Rust 格式检查、严格 Clippy 和品牌检查均通过。将 `b5e5637` 的源码导出至无 Git 历史的目录后，日常用例的四步输出与跨版本脚本一致。

**范围**　本轮验证现有 schema 下的存储兼容性，未调用 Windows 系统 OCR。[P3](#p3-windows-设置页更新与运行中覆盖) 已用公开安装版补测携带图片与已保存文字的换版、设置页更新和运行中覆盖安装。

## v0.21.0 正式发布核验

2026-12-30 17:25:06 UTC，[Release 52801249688](https://github.com/BevalZ/clipkeep/actions/runs/52801249688) 从主分支 [`ac3b786`](https://github.com/BevalZ/clipkeep/commit/ac3b786a2f8e2ed32dd4a39d107698323b2e05bc) 发布 Windows x64 [v0.21.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.21.0)。`publish=true`、`include_android=false`，`version`、`desktop`、`publish`、`verify` 均成功，Android 按范围跳过。[主分支 CI 52800664473](https://github.com/BevalZ/clipkeep/actions/runs/52800664473) 的 Windows、storage、browser、Android 四项均通过。[Windows 测试](https://github.com/BevalZ/clipkeep/actions/runs/52800664473/job/163437016252) 172 项通过，默认忽略 1 项。

**版本与标签**　GitHub `releases/latest` 和 `releases/tags/v0.21.0` 对应同一正式版（ID `504270151`），公开最新版链接跳转到 v0.21.0。发布说明与 `git show ac3b786:RELEASE_NOTES.md` 一致。将 `git ls-remote --tags --refs origin` 与发布前快照比对，原有 25 个标签的指向均未变，唯一新增的 `v0.21.0` 直接指向 `ac3b786`。

**公开下载**　在 Manjaro Linux x86_64 上用 [`release_assets.py`](scripts/release_assets.py) 的 `verify_public` 调用 `curl -q -fsSL` 匿名下载。三份文件的字节数和 SHA-256 均与 GitHub 各自的 `size` 和 `digest` 一致。在下载目录执行 `sha256sum --strict --check SHA256SUMS`，安装版和便携版均为 `OK`。

| 文件 | 字节 | 较公开版 v0.20.0 | SHA-256 |
| --- | ---: | ---: | --- |
| [clipkeep-0.21.0-windows-x64-setup.exe](https://github.com/BevalZ/clipkeep/releases/download/v0.21.0/clipkeep-0.21.0-windows-x64-setup.exe) | 3,026,843 | +4,104 | `dc0689af57641b5cc80c0318811a3fb585dedcac67b16647bc09b25a35729319` |
| [clipkeep-0.21.0-windows-x64-portable.exe](https://github.com/BevalZ/clipkeep/releases/download/v0.21.0/clipkeep-0.21.0-windows-x64-portable.exe) | 8,633,856 | +3,584 | `2e7fb30dea21c55c4543d7afbbc15b188aa35a88a39cf0c693399f43554c3656` |
| [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.21.0/SHA256SUMS) | 211 | 0 | `df0b273783a8417a8afbce98b79c1ae2bb31c32d4043400bf12a3f36b2e03f08` |

**同次构建**　从 [Actions 产物 18261023222](https://github.com/BevalZ/clipkeep/actions/runs/52801249688/artifacts/18261023222) 下载 `release-windows-x64.zip`。实测 6,822,363 字节，SHA-256 为 `e26f5a774d95d94755158c1073099e5f7a67621cce32c76ac06a60d05cd5a097`，与 Actions 记录一致。`unzip -t` 通过，包内只有两份 EXE。两份程序及重算的清单分别通过 `cmp`，逐字节一致。

在空目录复核时，公开文件用匿名链接，Actions 产物用已登录的 `gh` 下载。

```bash
set -euo pipefail
mkdir public
for file in clipkeep-0.21.0-windows-x64-{setup,portable}.exe SHA256SUMS; do
  curl -q -fsSL --proto '=https' --proto-redir '=https' -o "public/$file" \
    "https://github.com/BevalZ/clipkeep/releases/download/v0.21.0/$file"
done
(cd public && sha256sum --strict --check SHA256SUMS)
gh api repos/BevalZ/clipkeep/actions/artifacts/18261023222/zip > release-windows-x64.zip
wc -c public/* release-windows-x64.zip
sha256sum public/* release-windows-x64.zip
unzip -t release-windows-x64.zip
unzip release-windows-x64.zip -d build
cmp build/clipkeep-0.21.0-windows-x64-setup.exe public/clipkeep-0.21.0-windows-x64-setup.exe
cmp build/clipkeep-0.21.0-windows-x64-portable.exe public/clipkeep-0.21.0-windows-x64-portable.exe
(cd build && sha256sum *.exe) | cmp - public/SHA256SUMS
```

**程序与更新**　用 `7z t` 和 `7z x` 检查并解开 NSIS 安装包。包内的 `clipkeep.exe` 和便携版均为 x64，产品名「拾贴 ClipFerry」，版本 0.21.0，公司 BevalZ，未做 Authenticode 签名。两者仅 Tauri 打包类型标记不同。用 v0.20.0 的 [更新解析和版本比较函数](https://github.com/BevalZ/clipkeep/blob/v0.20.0/native/src/update.rs) 读取 GitHub 最新版元数据，安装地址、字节数和 SHA-256 均匹配，已是 v0.21.0 时不会重复提示。

**升级兼容**　`git diff --exit-code v0.20.0 ac3b786 -- native/src android LAN_PROTOCOL.md` 退出码 0。schema 仍为 6，备份格式和 LAN 0.4 不变。在 Linux 临时目录分别编译 `f982309` 和 `ac3b786` 的存储与备份代码。用 v0.20.0 合并两组中的重复文本，以 v0.21.0 打开并计一次使用，再回退和重新升级。信息量不同和同分两种样本均通过。两个分组仍指向同一条，原文、两条备注、收藏、模板和使用次数均符合预期，`PRAGMA integrity_check` 每次均为 `ok`。两版可互读备份，备份仍只保存主分组。安装版可在应用内更新，便携版请从托盘退出后只替换 EXE，保留已启用的 `portable.flag` 和整个 `data` 目录。[数据、备份与升级](README.md#数据备份与升级)

**交互与互通验证**

- **公开包内嵌资源**　在 Linux 上以 CRLF 换行检出发布提交的前端，用 Node 22.23.5 执行 `npm --prefix ui ci` 和 `npm --prefix ui run build`。12 份 JS 和 CSS 与便携版内嵌资源逐字节一致。用解出的资源、Playwright 1.66.1 和 Chromium 161 模拟 Tauri IPC，运行 `ui/tests/*_smoke.py` 六组均通过，含 [Alt 组合键与拆分](ui/tests/preview_parts.py)和[去重确认防误触](ui/tests/search_tools_smoke.py)。
- **Linux 实窗**　在独立 DBus、Xvfb、WebKitGTK 2.54.5 和临时便携目录中，用 Linux 调试程序加载解出的 JS 和 CSS。单按 Alt 拆分，按 ↓ 和 `Ctrl+C` 复制手机号，按数字键将地址粘贴至原 GTK 输入框光标处，历史原文不变。去重确认按钮聚焦时，单按 Alt、F4、Delete 或用 Ctrl、Shift 分别配合回车、空格，8 条合成记录逐字段不变。用 `/img /size>1MB`、`/size>1MiB /img` 和 `/img /size<1MB` 配合 `Ctrl+S` 核对数据库收藏 ID，大图、小图选择正确，大文本被排除。`/img /size>1KB` 返回两张图，↑、↓ 切换选中通过。
- **本地专项**　Rust 1.101.0，`cargo test --locked --offline --manifest-path native/core-tests/Cargo.toml --test image_paging` 5 项通过，覆盖 1 MiB 边界。用 JDK 21 和 Android SDK 的 `android.jar` 单跑 `cargo test --locked --offline --manifest-path native/Cargo.toml --lib android_015_loopback -- --ignored --nocapture`，与 v0.15.0 Java 代码双向回环通过。
- **Windows 候选版**　发布前的 [独立 QA 52800334262](https://github.com/BevalZ/clipkeep/actions/runs/52800334262) 在 Windows Server 2025 与 WebView2 上从 `ecaeacb` 构建。单按 Alt、组合键隔离、两个原生输入框的手机和地址粘贴落点、编辑焦点和去重确认防误删均通过。该次运行早于正式发布。

### v0.21.0 公开版 Windows 实窗与回退

2026-12-30 UTC，发布时列出的 Windows 未测项均已通过。首次失败来自测试脚本对 Windows 系统菜单退出条件的误判。本次未发现公开 EXE 的产品缺陷。

- **commit**　测试分支 `qa/preview-021-cj6u9t6s` 从 [`363bef5`](https://github.com/BevalZ/clipkeep/commit/363bef519725e815374e7806046773bd2dfc1553) 更新到 [`9e87600`](https://github.com/BevalZ/clipkeep/commit/9e87600632b7f1b156bb84d337900b5e6491238f)，只改 `native/tests/preview_qa.py` 和该分支的 [CI 配置](https://github.com/BevalZ/clipkeep/blob/9e87600632b7f1b156bb84d337900b5e6491238f/.github/workflows/ci.yml)。被测程序取自公开 v0.21.0（`ac3b786`）和 v0.20.0（`f982309`）。
- **命令**　先在本地匿名下载两版的四份 EXE 和两份清单，逐份核对两版发布记录中的字节数及 SHA-256，分别运行 `sha256sum --strict --check SHA256SUMS`。两个 Windows 作业各自先运行 `python -Bu native/tests/public_assets.py` 复核六份文件。实窗作业只编译测试用的 `focus_probe.exe`，执行 `python -Bu native/tests/preview_qa.py native/tests/window-fixture/target/debug/focus_probe.exe`。升级作业依次执行 `python -Bu native/tests/upgrade_qa.py installer` 和 `python -Bu native/tests/upgrade_qa.py portable`。
- **环境**　Manjaro Linux x86_64 核对下载。GitHub 托管的两个独立 Windows Server 2025 x64 桌面（10.0.26100，Python 3.13.17），实窗使用 WebView2、UI Automation、SendInput 和两个原生 EDIT 输入框。用 `Ctrl+Alt+V` 唤起，数据均为临时合成样本。
- **报告**　[QA 52846545295](https://github.com/BevalZ/clipkeep/actions/runs/52846545295) 的 `preview` 和 `upgrades` 均成功。[9 张 PNG 截图](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/artifacts/18280222291)已下载，ZIP 的 SHA-256 与 Actions 记录一致，解压校验通过。截图包预计于 2027-03-30 UTC 到期。可用 `gh run view 52846545295 --log` 查看下表对应的日志。

[首次 QA 52844828058](https://github.com/BevalZ/clipkeep/actions/runs/52844828058/job/163587332657#step:8:32) 在 [`alt_space()` 第 118 行](https://github.com/BevalZ/clipkeep/blob/363bef519725e815374e7806046773bd2dfc1553/native/tests/preview_qa.py#L112-L118) 要求一次 Esc 后约 140 ms 就退出菜单模式，升级作业随之跳过。复测保留了 Alt+Space。在列表、预览、去重确认三处，第一次 Esc 后 [`GetGUIThreadInfo` 的菜单标志](https://learn.microsoft.com/zh-cn/windows/win32/api/winuser/ns-winuser-guithreadinfo)仍为 `0xc`。脚本等候并确认同一前台窗口仍在系统菜单模式后才补发第二次 Esc。三处均恢复 `0x0`，焦点句柄不变，随后继续校验应用行为。单按 Alt 没有补发 Esc。

| 验收项 | 结果与判据 | 证据 |
| --- | --- | --- |
| Alt 拆分与粘贴落点 | 通过。单按 Alt 在拆分和原文间切换。↓、Ctrl+C 只复制手机号，按 2 将手机号插入第一个输入框的「左」「右」之间。F4、↓、↓、Enter 将地址插入第二个输入框的原光标处。另一框及历史原文不变。 | [实窗日志](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/job/163593215262#step:8:47) · `split.png`、`phone-caret.png`、`address-caret.png` |
| 组合键防误触 | 通过。列表和预览中的 Alt+Enter、Ctrl+Alt+D、Alt+Space 以及预览中的 Alt+← 未误触粘贴、删除、预览或拆分。片段列表中 Delete、Ctrl+D、Ctrl+Enter、Ctrl+1 未改变剪贴板、目标或记录。搜索与编辑时单按 Alt 后仍可输入。 | [列表和预览](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/job/163593215262#step:8:32) · [片段和焦点](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/job/163593215262#step:8:49) |
| 去重确认防误删 | 通过。「确认清理全部」已聚焦且可用，测试 Alt、F4、Delete、Ctrl+D 以及 Shift、Ctrl、Alt 分别搭配 Enter 或 Space。共 10 组，每组按键后两条记录逐字段不变。Esc 退出后再次核对通过。 | [逐键日志](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/job/163593215262#step:8:64) · `dedup.png` |
| 图片组合筛选和键盘选中 | 通过。`/img /size>1MB` 与 `/size>1MiB /img` 只命中大图（ID 11），`/img /size<1MB` 只命中小图（ID 12）。`/img /size>1KB` 命中两图，↓ 选大图，↑ 选小图，以 Ctrl+S 后的数据库收藏 ID 核实。四次均排除文本。 | [查询与收藏 ID](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/job/163593215262#step:8:92) · `filter-*.png` |
| 安装版覆盖升级、回退、再升级 | 通过。初装 0.20.0 后依次用 NSIS `/P /R` 覆盖至 0.21.0 → 0.20.0 → 0.21.0，三次均自动启动。安装路径和唯一卸载键不变，版本及安装后的 EXE 摘要匹配。 | [安装版日志](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/job/163594187454#step:6:12) |
| 便携版升级、回退、再升级 | 通过。相同版本顺序，进程结束后只替换 EXE，保留 `portable.flag` 和同一 `data` 目录，每次启动前核对版本和摘要。 | [便携版日志](https://github.com/BevalZ/clipkeep/actions/runs/52846545295/job/163594187454#step:7:12) |

两条升级路径每次启动各采集一条新文本，分别累计 4 条。历次 ID、正文、创建和更新时间均保留，schema 为 6，`foreign_key_check` 无结果，`integrity_check` 为 `ok`。脚本在每次换版前结束进程，未覆盖应用内点击更新、运行中覆盖安装或图片与 OCR 数据迁移。

## v0.20.0 正式发布核验

2026-12-30 16:23:39 UTC，[Release 52790025339](https://github.com/BevalZ/clipkeep/actions/runs/52790025339) 从主分支 [`f982309`](https://github.com/BevalZ/clipkeep/commit/f9823098cd8b554442f51fc1c26c7defaf19554c) 发布 Windows x64 [v0.20.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.20.0)。使用 `publish=true`、`include_android=false`。`version`、`desktop`、`publish`、`verify` 成功，Android 按范围跳过。GitHub 最新稳定版的说明与标签内的 `RELEASE_NOTES.md` 一致。原有 24 个标签指向未变。

**验证**　[主分支 CI 52788764093](https://github.com/BevalZ/clipkeep/actions/runs/52788764093) 四项通过，Windows 测试 172 项通过、1 项默认忽略。Linux x64 本地通过版本核对、品牌检查、11 项发布脚本测试、桌面库 160 项、核心 123 项、两套 Rust 格式及严格 Clippy、Windows GNU 交叉检查、前端生产构建和 6 组浏览器回归。另在本机单跑默认忽略的 `android_015_loopback`，与 v0.15.0 的 Java 代码双向互通通过。

**下载**　通过公开链接匿名下载三份文件，逐一核对 GitHub 提供的大小与 SHA-256。`sha256sum --strict --check SHA256SUMS` 两项均为 `OK`。另下载同次 [Actions 构建产物](https://github.com/BevalZ/clipkeep/actions/runs/52790025339/artifacts/18257541734)，核对 ZIP 大小和摘要。解包后两份 EXE 与公开文件分别通过 `cmp`，重算清单与公开的 `SHA256SUMS` 逐字节相同。

| 文件 | 字节 | 较公开版 v0.19.2 | SHA-256 |
| --- | ---: | ---: | --- |
| [安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.20.0/clipkeep-0.20.0-windows-x64-setup.exe) | 3,022,739 | +13,990 | `7773dd8bbc786ba66fee4fabc4013eca8c64f7f8fc41b2a0e852a446c9e8f351` |
| [便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.20.0/clipkeep-0.20.0-windows-x64-portable.exe) | 8,630,272 | +50,176 | `49cd58828fc71cdc812f2630e906af2fcb07df4de3500342096f4c860d084e46` |
| [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.20.0/SHA256SUMS) | 211 | 0 | `106811c31cb348ea6e28b5332c3961e2a4699c58a5ecf1734c991138e0a41cb1` |

**程序和更新**　用 7-Zip 测试并解开 NSIS 安装包。安装包中的 `clipkeep.exe` 和便携版均为 x64，产品名「拾贴 ClipFerry」，版本 0.20.0，公司 BevalZ，未做 Authenticode 签名。两者仅 Tauri 打包类型标记不同。以 CRLF 换行重建发布提交的前端，12 个 JS 和 CSS 文件与 EXE 内嵌资源逐字节一致。用解出的资源和模拟 IPC 运行六组浏览器回归，全部通过。用 v0.19.2 的更新解析及版本比较函数读取匿名 GitHub 最新版元数据，安装地址、字节数和 SHA-256 均匹配，已是 v0.20.0 时不会重复提示更新。

**体积**　上表是含去重、主题和性能改动的完整发布包。与[主题单独构建的对照](#windows-x64-体积)范围不同，完整发布包相对 v0.19.2 增加约 0.47% 和 0.58%。

**升级和回退**　在 Linux x64 临时目录分别编译 `40c1f5c` 和 `f982309` 的存储及备份代码。用 v0.19.2 写入分属两组、仅空白和换行不同的文本，依次以 v0.20.0 预览并确认、v0.19.2 打开并计一次使用、v0.20.0 再开。两种情况均符合预期。信息更全的记录优先，同分时保留较新的记录。旧版只显示主分组，重新升级仍能从两组找到同一条，原文、两条备注、收藏、模板、使用次数和 SQLite 完整性检查均符合预期。旧版能读按新版导出格式生成的记录，备份仍只保存主分组。

在另一份合成库中预置同名表使 `idx_extra_group` 索引创建失败，确认本次迁移事务回滚，未留下新表和触发器，两条原始记录逐字段不变。排除冲突后可正常升级、回退和再升级。数据库版本保持 6。建议清理前另存备份。回退前从托盘退出并保留完整数据目录，避免在旧版移动或删除跨组记录。这次没有在 Windows 上实测覆盖安装或真实 WebView2 交互。

## N2 补充 · 桌面版一键清除重复

2026-12-30 UTC，监督代行决定按整条记录判重，在桌面版开发、推送 main 并核对 CI。开发阶段只推送 main，未发布、建标签或改版本号。随后负责人授权发布，范围为 Windows x64。Android、备份格式和 LAN 协议保持不变。[使用说明](README.md#windows-v0200--一键清除重复)

- **入口**　[现有指令](ui/src/commands.ts)用小写短词或缩写，如 `/img`、`/ocr`、`/freq`。选择 `/dedup` 和动作 `/clean` 呼应，表达去重。`/dup` 也可能指复制一份，`/repeat` 容易被理解成重复上次操作。单独输入 `/dedup` 后按 Enter，或在「设置 → 存储」点「一键清除重复」，均打开[同一预览](ui/src/components/DuplicateReview.vue)。范围为全部可见历史，跳过待撤销的删除，不受当前分组、收藏或列表页数限制。`//dedup` 仍作字面搜索。
- **分组**　[实现及测试](native/src/db/duplicates.rs)按整条文本去首尾空白，去每行行尾空白并统一 CRLF/LF。保留大小写、内部空行、缩进和重复行。先按规范化摘要找候选，再逐条比较完整规范化正文，至少两条才成组。图片沿用像素内容哈希，库中 `clips.hash` 唯一，同哈希保存时已合并。文件名、OCR 文字或未知类型无法证明重复，均不据此删除。`/freq` 和使用次数不参与判重、保留排序和预览有效性判断。
- **保留与合并**　收藏、非空备注、有分组各计一分，降序比较分数、更新时间、ID。保留胜出条目的 ID 和原文。收藏、置顶和模板取并集，创建时间取最早，更新时间取最新，使用次数相加。不同备注按优先级用「 · 」连接，重复的整条备注只收一次。合并超过 120 字的备注完整保留，允许在原长度内编辑。
- **跨分组**　优先保留胜出者的主分组，缺失时按上述顺序补入。schema 6 增加只含两个整数 ID 的 `clip_extra_groups`，其他原分组仍能查到同一条。删除主分组时先提升剩余分组，主动移动则替换为目标分组。已有精确合并路径也保留附加分组和不同备注。现有备份只存主分组，跨组预览会显式提醒。
- **确认**　只读预览列出各组保留和待删条目、预览片段、总组数、待删数及规则，沿用敏感内容遮罩。按「确认清理全部」才进入写事务。重算签名不一致时不写入，重新预览并等待再次确认。合并元数据后才删，失败整批回滚，成功按实际删除数报告。永久删除不可撤销，空结果不提供确认按钮。

### 去重验证

**主分支 CI 已通过。** 实现提交 [`87d4a64`](https://github.com/BevalZ/clipkeep/commit/87d4a64c39f49420179056939890d7ec7835b3c9) 于 2026-12-30 推送 main。[CI 52782866423](https://github.com/BevalZ/clipkeep/actions/runs/52782866423) 于 15:44:23 UTC 完成，结论 `success`，`gh run watch 52782866423 --interval 15 --exit-status --compact` 退出码 0。Windows、storage、browser、Android 四项全部通过，[Windows 测试](https://github.com/BevalZ/clipkeep/actions/runs/52782866423/job/163375992888) 172 项通过、1 项默认忽略。Android 为现有工作流自动检查。后续仅回填本节和 SPEC 完成状态，[main 最新 CI](https://github.com/BevalZ/clipkeep/actions/workflows/ci.yml?query=branch%3Amain) 可按提交核对。

在仓根执行。环境为 Manjaro Linux x86_64、Rust 1.101.0、Node 22.23.5、Python 3.14、Playwright 及 Chromium。初次缺少 `cc`，改用本机已有的 GCC、pkg-config 和 Playwright 环境。核心测试早期失败源于表名清单，已将新表和仅存整数 ID 的断言加入 [search_contract](native/core-tests/tests/search_contract.rs)，并在只读连接验证预览。以下是最终退出码。

| 命令 | 退出码 | 核验 |
|---|---:|---|
| `cargo fmt --manifest-path native/Cargo.toml --all -- --check` | 0 | 桌面格式 |
| `cargo test --locked --manifest-path native/Cargo.toml --lib` | 0 | 160 通过，默认忽略 Android 旧版回环 1 项 |
| `cargo clippy --locked --manifest-path native/Cargo.toml --all-targets -- -D warnings` | 0 | 桌面严格检查 |
| `cargo fmt --manifest-path native/core-tests/Cargo.toml --all -- --check` | 0 | 核心格式 |
| `cargo test --locked --manifest-path native/core-tests/Cargo.toml` | 0 | 123 通过，包含与桌面共用的 9 个去重用例 |
| `cargo clippy --locked --manifest-path native/core-tests/Cargo.toml --all-targets -- -D warnings` | 0 | 核心严格检查 |
| `cargo check --locked --manifest-path native/Cargo.toml --target x86_64-pc-windows-gnu --all-targets --jobs 6` | 0 | Windows GNU 交叉编译检查，未做 Windows 实窗测试 |
| `npm --prefix ui run build` | 0 | 类型检查与生产构建 |
| `for test in ui/tests/*_smoke.py; do python3 -B "$test" \|\| exit 1; done` | 0 | 先启动 `npm --prefix ui run dev -- --host 127.0.0.1`。六组通过，含 [340×380 的双入口、取消、过期、写入失败、遮罩、空结果和隐藏回归](ui/tests/search_tools_smoke.py) |
| `python3 -B scripts/check_brand.py` | 0 | 品牌核对 |
| `cargo build --locked --manifest-path native/Cargo.toml` | 0 | 本地调试应用 |

额外实测使用临时便携目录、独立 DBus、Xvfb、xfwm4 和 WebKitGTK，键盘驱动真实 Tauri 应用，脚本退出码 0。8 条合成历史取消后仍为 8 条，确认后 3 组共删 4 条。直接查 SQLite 核对两个原分组、三条备注、合并后使用 12 次和唯一记录的 800 次使用均保留，完整性快检通过。单元测试另覆盖 1,001 个重复组、长文同前缀、已删除待撤销、使用次数单独变化、重开数据库及写入中断回滚。

## 性能第二轮

**启动、唤起和隐藏内存的对照已完成。** 2026-12-30 UTC，基线 `61edbb0`，最终应用代码 `5463fb8`。本块只推送 main，版本仍为 0.19.2，未建标签、未触发 Release、未发布，未开始后续块。

- **启动路径**　`c14da74` 并行注册 11 个面板监听器，完成后再查询可见性。订阅 p50 两次分别从 25 和 26 ms 降至 20 ms。单独改订阅没有稳定的整机提速。`167c159` 将数据库恢复与隐藏窗口初始化重叠，`226dc00` 一次性交接路径和线程句柄。单实例检查在前，恢复完成后才读取图片引用、清理孤儿文件，再初始化历史读取、处理过期记录和启动采集。
- **首屏与唤起**　[三材质和独立经典对照](PERFORMANCE.md#两次经典对照)均用 10 万条合成记录和 1 万张图，首次单列，各取 21 对热样本。经典首屏 p50 从 1217.4 降至 1066.5 ms、1194.4 降至 1056.6 ms，缩短 12.4% 和 11.5%。[主线程等待数据库](PERFORMANCE.md#桌面首屏分段)缩短约 156 和 158 ms。[反序复测](PERFORMANCE.md#反序复测)将候选调整为奇数轮先跑，首屏从 1237.0 降至 1075.0 ms，缩短 13.1%。三次 63 对热启动全部更快，首次启动和热键唤起方向不一致。
- **隐藏内存**　[五组长测](PERFORMANCE.md#五组隐藏长测)各版各做两次 100 轮，每 10 轮采样。`167c159` 让 Linux 复用托盘菜单，重开前刷新状态。第 100 次隐藏后进程数从基线的 104 降至 4，进程树 RSS 从约 19,300–19,500 降至 820–832 MiB。其他平台保留销毁行为。其余四组候选相对预热仍增加 22–40 MiB。三次常规隐藏 9–10 秒和峰值 RSS p50 变化均在 0.2% 内，未达到下降 5%–10% 的目标。
- **对象回收**　`5463fb8` 移除拖拽结束回调对首行的捕获，释放惰性计算缓存中的预览正文、JSON 和 URL。两版各 80 个[对象采样点](PERFORMANCE.md#隐藏后的对象回收)，基线每次保留首行、文本组另留已解析的 JSON，候选全部跟踪计数为零。此结论只覆盖跟踪对象。
- **未达目标**　搜索和翻页 p95 未达到缩短 10% 的目标。经典偏移 640 的 p95 三次为 139 → 150、146 → 149、155 → 159 ms。[深页核对](PERFORMANCE.md#深页核对)保留反序样本、八次翻页明细和原生读取时长。返回至可见的 p95 各组内持平，原生读取 p95 方向不同，深页端到端变慢的原因未确定。
- **取舍与边界**　保留原有搜索、分页、撤销计时和写入前的图片清理。未改数据库结构、协议或备份格式。未做强制内存回收，未把并行运行时的 USS 跳变计入优化收益。Windows GNU 交叉检查只验证编译。本轮未测 Windows WebView2 实窗、Win+V、工作集、私有提交量或安装版与便携版 EXE 体积及差值。

### 第二轮验证

Manjaro Linux x86_64、Rust 1.101.0、Node 22.23.5、Python 3.14.10。桌面探针使用 Xvfb、xfwm4、WebKitGTK 2.54.5，浏览器回归使用 Playwright 1.66.1。仓根执行以下命令。浏览器回归前在独立终端启动 `npm --prefix ui run dev -- --host 127.0.0.1`。采集和复算步骤见[第二轮复现](PERFORMANCE.md#第二轮复现)。

```bash
cargo fmt --manifest-path native/Cargo.toml --all -- --check
cargo test --locked --manifest-path native/Cargo.toml --lib
cargo clippy --locked --manifest-path native/Cargo.toml --all-targets -- -D warnings
cargo fmt --manifest-path native/core-tests/Cargo.toml --all -- --check
cargo test --locked --manifest-path native/core-tests/Cargo.toml
cargo clippy --locked --manifest-path native/core-tests/Cargo.toml --all-targets -- -D warnings
cargo check --locked --manifest-path native/Cargo.toml --target x86_64-pc-windows-gnu --all-targets --jobs 6
npm --prefix ui run build
for test in ui/tests/*_smoke.py
do
  python3 -B "$test" || exit 1
done
python3 -B scripts/check_brand.py
python3 scripts/release.py version --windows-only
python3 -B ui/tests/startup/report.py ui/tests/startup/results
```

- **本地**　Rust 桌面库 151 通过、1 忽略，core-tests 114 通过。两套格式检查、严格 Clippy、Windows GNU 交叉检查、前端生产构建、六组浏览器回归、品牌检查及 Windows 版本查询通过。接续时系统 Python 缺 Playwright，切回原测试环境后六组全部通过。
- **行为**　浏览器检查注册期间的首字、光标及输入法组合、监听失败与卸载、可见性迟到、同次显示不重复读取、隐藏后撤销、拖拽排序、查询与翻页。独立桌面每次隐藏检查原编辑框焦点。基线与候选各两次 guard 验证最小化启动、第二实例唤起、后台采集、待删图片保留和孤儿清理。
- **样本**　保留三材质中断前第 0–5 轮，续测第 6–21 轮。中途版本 `226dc00` 的样本未混入最终对照。早期托盘采样不足的循环整次作废，改为并行读取 USS 后复测。接续时从原始 JSON 重建[计时](ui/tests/startup/results/timings.csv)和[长测](ui/tests/startup/results/hidden.csv)，逐字节核验。264 行计时和 220 个长测检查点均通过复算，另用 7 份错误样本验证检查会拒绝混版、错误轮次和异常耗时等情况。中断与取舍见[样本检查](PERFORMANCE.md#第二轮样本检查)。
- **main 验证记录**　[实现和探针 `43cc1cc`](https://github.com/BevalZ/clipkeep/actions/runs/52716816812)、[长测 `d38b266`](https://github.com/BevalZ/clipkeep/actions/runs/52719348594)、[订阅及三材质 `4e8b575`](https://github.com/BevalZ/clipkeep/actions/runs/52720661539)、[独立经典 `d205b46`](https://github.com/BevalZ/clipkeep/actions/runs/52763101758)、[分段报告 `f432185`](https://github.com/BevalZ/clipkeep/actions/runs/52764826018)和[反序及逐页复算 `1bcefaa`](https://github.com/BevalZ/clipkeep/actions/runs/52766867206)均通过。最后一项的 browser、storage、windows 和 android 四项作业全部成功。

## 性能第一轮

**性能第一轮已完成。** 2026-12-30 UTC，版本仍为 0.19.2。本轮仅推送 main，未建标签、未触发 Release、未发布。

- **基线与改动**　[主题基线 `db337a4`](https://github.com/BevalZ/clipkeep/commit/db337a4bfefb34650db77aa7e928fca351d739e0) → [`cffcbed`](https://github.com/BevalZ/clipkeep/commit/cffcbed6a572bb38e8fdb0b36974a5022693be68) 在邻近页等待前后检查请求有效性 → [`bbc218e`](https://github.com/BevalZ/clipkeep/commit/bbc218e8c4b73d5e3ee1d0684d5eb596e245a035) 跳过同一布局已测卡片，只复用提示的本地时间。[`850cacb`](https://github.com/BevalZ/clipkeep/commit/850cacb3675945439a17e6a1b286a22dcb5debe8) 包含[采集脚本](ui/tests/scroll_benchmark.py)、[逐轮数据](ui/tests/scroll_db337a4_bbc218e.csv)和扩展回归。
- **滚动与绘制**　[测量环境和复现](PERFORMANCE.md#滚动复现)覆盖经典、轻透、苹果风各 1 轮首次与 21 轮热对照。每轮 10 秒，`measure` 调用中位数仍为 596，实际读高 5,327 → 502，累计耗时降 18.9%–19.7%。`resizeCards` 仍约 187 次，`itemHint` 仍约 7,800 次，实际日期格式化降至 297 次，提示累计耗时降 48.0%–51.1%。详见[次数与耗时](PERFORMANCE.md#读高与提示耗时)。[帧间隔 p95](PERFORMANCE.md#帧间隔与绘制)约 16.7–16.8 ms，超过 50 ms 为零，Paint 无一致改善。
- **回归**　只改材质、明暗、不透明度，滚回已测区域无重复读高。宽度、密度、内容或高亮变化仍校正卡片间距，紧凑模式固定高度。相同 ID 更换时间、备注和位置后保留本地日期格式及当前快捷键。按[旧请求 ID 计数](PERFORMANCE.md#取消与定位)，首次邻近页挂起后隐藏、重开或换词均从 4 次降到 2 次，第二次挂起后换词从 4 次降到 3 次。正常恢复仍取偏移 920 找回 ID 7000。旧响应未改写新结果、焦点或 Enter 目标。
- **放弃与未测**　共享日期格式化器及列表 CSS containment 在初筛中增加耗时，均未采用。[Windows 探针](https://github.com/BevalZ/clipkeep/actions/runs/52674379076)找不到 WebView2 页面。结果限于 Linux Chromium 模拟 IPC，未覆盖 Windows 实窗、真实数据库及图片解码、桌面合成、原生焦点、输入法和 Android 性能。见[失败记录与边界](PERFORMANCE.md#弃用方案与测量边界)。

### 第一轮验证

Manjaro Linux x86_64，Rust 1.101.0、GCC 16.2.1、Node 22.23.5、Python 3.14.10、Playwright 1.66.1、Chromium 161.0.8219.4。首次复核缺少 `cc`，切回本机已有 GCC 和 pkg-config 后，库测试 151 通过、1 忽略，格式、严格 Clippy、生产构建、六组浏览器回归、品牌与 Windows 版本核对均通过。[取消修复 CI 52697760677](https://github.com/BevalZ/clipkeep/actions/runs/52697760677) · [列表优化 CI 52703277656](https://github.com/BevalZ/clipkeep/actions/runs/52703277656) · [回归与证据 CI 52704265271](https://github.com/BevalZ/clipkeep/actions/runs/52704265271)。这三次主分支 CI 的 browser、storage、windows、android 作业均通过。

仓根执行。浏览器回归前在另一终端运行 `npm --prefix ui run dev -- --host 127.0.0.1`。第一个 Python 命令离线复算 132 份样本，完整采集与基线负对照命令见[性能报告](PERFORMANCE.md#性能第一轮)。

```sh
cargo fmt --manifest-path native/Cargo.toml --all -- --check
cargo test --locked --manifest-path native/Cargo.toml --lib
cargo clippy --locked --manifest-path native/Cargo.toml --all-targets -- -D warnings
npm --prefix ui run build
python3 -B ui/tests/scroll_benchmark.py --summary-only ui/tests/scroll_db337a4_bbc218e.csv
for test in ui/tests/*_smoke.py; do python3 -B "$test" || exit 1; done
python3 -B scripts/check_brand.py
python3 scripts/release.py version --windows-only
```

## 轻透与预览编辑

**主题第 1 步已随 [v0.20.0](#v0200-正式发布核验) 发布**　以 `af33f0d` 为基线，[`a27820d`](https://github.com/BevalZ/clipkeep/commit/a27820d) 实现轻透和预览交互，`6fdace1` 精简设置读取，[`8731384`](https://github.com/BevalZ/clipkeep/commit/8731384) 增加苹果风和背景滑块。[两份 EXE](#windows-x64-体积) 均小于同环境重建基线和公开版 v0.19.2。主题开发阶段没有改动 Android、数据库 schema、搜索解析与匹配、备份格式或 LAN 协议。范围见[主题计划](THEME_PLAN.md)。

**决定与备选（2026-12-30，负责人授权 Morrow 代定）**　增加轻透背景不透明度滑块，默认 88%，优先保证文字对比度。三款候选中选择**苹果风**，用瓷白或深空灰的实底分组、胶囊搜索框和蓝色焦点环，接近原生界面。**水晶**（轻微高光）和**极光**（蓝色分层标题栏）保留为后续备选。本轮未实现这两款，设置和 IPC 不接受 `crystal` 或 `aero`。

- **设置 → 常规 → 界面材质**　经典为默认值，经典与苹果风均使用实底。轻透只调窗口底色，范围 82%–100%，步长 1%。正文、选中项、搜索框、预览和菜单保持实底。浅色、深色、跟随系统独立生效。强制颜色下临时回到实底。Tab 移动焦点，空格或 Enter 选择材质。
- **滑块**　只在轻透下显示。拖动本地预览，松手后仅在数值变化时写入一次，方向键可微调。拖动中按 Esc、取消指针、切换材质或隐藏窗口会撤销草稿。切回轻透恢复上次选择。保存和重读均失败时回到最近确认的值。
- **兼容**　旧设置缺少 `material` 时使用 `classic`，缺少 `panelOpacity` 时使用 88。非法值沿用 `settings.json.bad` 备份和逐字段修复，非法 IPC 值拒绝整份补丁。保留 `clipkeep.theme` 和 `clipkeep.ui`。主窗只把已确认的材质和不透明度写入 `clipferry.appearance`，托盘只读缓存并用原生设置校正。
- **双击预览**　双击正文进入编辑，保留双击选词和滚动位置。Ctrl+Enter 保存，Esc 放弃修改。Windows 双击原图依次复用当前草稿、已保存的图片文字，均没有才调用识别。Esc 返回图片，再双击可继续修改。只有明确点击「加入搜索」或「更新文字」才持久化文字。
- **图片筛选**　仅有 `/img` 或别名 `/image`、插入点在末尾且有可见选中图片时，Space 打开或关闭预览。有关键词时默认输入空格，上下键、翻页键或鼠标指向图片后 Space 预览该条。重新点搜索框或编辑搜索词后恢复输入。Shift+Space 可插入空格，Ctrl+Space 仍可直接预览。保留输入法组词、选区替换、标签建议及清理确认原有行为。

### 苹果风与滑块验证

**提交与报告**　[主分支 CI 52633244200](https://github.com/BevalZ/clipkeep/actions/runs/52633244200) 和 [Release 52633249312](https://github.com/BevalZ/clipkeep/actions/runs/52633249312) 均对应 `87313844d83db7b486e4a1d696e3aab68d0558d7`，结论均为 `success`。CI 的 [browser](https://github.com/BevalZ/clipkeep/actions/runs/52633244200/job/162876598624)、[windows](https://github.com/BevalZ/clipkeep/actions/runs/52633244200/job/162876598687)、`storage` 和 `android` 四项作业通过。Windows 桌面库 163 项通过、1 项忽略。Release 只构建 Windows x64，产物与命令见[体积核验](#windows-x64-体积)。

- **本地**　Manjaro Linux x64、Rust 1.101.0、Node 22.23.5、Playwright 1.66.1、Chromium 161.0.8219.4。桌面库 151 项通过（含设置 11 项），1 项旧 Android 互通用例按默认忽略。Rust 格式、严格 Clippy、前端类型检查和生产构建通过。以下为该提交的验证记录，前序候选的其他测试单列在后。
- **模拟 IPC**　六组浏览器回归通过。[外观用例](ui/tests/upstream_smoke.py) 覆盖实际指针拖动、50 次 `input` 后仅写一次、同值和取消零写入、键盘边界、隐藏、切换、迟到回包、缓存异常、连续写入后失败回退、托盘只读及强制颜色。[长列表用例](ui/tests/search_tools_smoke.py) 验证只切材质或不透明度不新增 `list_clips`，搜索词、焦点、选中项、位置与尺寸不变。
- **可读性**　浅色窗口叠纯黑、深色窗口叠纯白，按相对亮度计算。下限 82% 时设置分组标题对比度分别约 4.57∶1 和 5.26∶1。若降到 81%，浅色仅约 4.46∶1，低于本轮取的 4.5∶1。400×600 合成内容透明截图里，明暗模式的轻透窗口底在 82%、88%、100% 时 alpha 分别为 209、224、255（满值 255），正文卡片、选中项、搜索框、设置行内部均为 255。
- **布局抽测**　Chromium 模拟 340×380 和 400×600，像素比 1、1.25、1.5，三档密度、浅深两色、三款材质共 108 组。轻透取 82%。同一组合切换材质后搜索框和选中项的边界框一致，材质按钮和滑块未横向溢出。截图与布局用本机临时 Playwright 脚本 `appearance_check.py`、`scale_check.py` 抽测，`scale.log` 记录 `Total 108`。这两项独立于仓内六组回归，未在 Windows 实窗运行。

**仓根复核命令**　浏览器回归需在另一终端先运行 `npm --prefix ui run dev -- --host 127.0.0.1`。收尾时另核对品牌及 Windows 版本，结果为品牌检查通过、`version=0.19.2`。

```sh
cargo fmt --manifest-path native/Cargo.toml --all -- --check
cargo test --locked --manifest-path native/Cargo.toml --lib
cargo clippy --locked --manifest-path native/Cargo.toml --all-targets -- -D warnings
npm --prefix ui run build
for test in ui/tests/*_smoke.py; do python3 "$test" || exit 1; done
python3 -B scripts/check_brand.py
python3 scripts/release.py version --windows-only
```

### 前序实现与验证

**此前的本地验证**　Manjaro Linux x64、Rust 1.100.1、Node 22.23.5、Playwright 1.66.1、Chrome for Testing 161.0.8219.4。桌面库通过 149 项，默认忽略的 Android v0.15.0 双向互通用例另跑通过。核心单元 95 项、集成 19 项通过，部分与桌面库重叠。两套格式和严格 Clippy、Windows GNU 目标 Clippy、品牌、版本、11 项发布脚本测试及生产构建均通过。在仓根执行，旧版互通需 JDK 21 和子进程可读的 Android 35 `ANDROID_JAR`。

```sh
for manifest in native/Cargo.toml native/core-tests/Cargo.toml; do
  cargo fmt --manifest-path "$manifest" --all -- --check
  cargo clippy --locked --manifest-path "$manifest" --all-targets -- -D warnings
done
cargo test --locked --manifest-path native/Cargo.toml --lib
cargo test --locked --manifest-path native/Cargo.toml --lib -- --ignored
cargo test --locked --manifest-path native/core-tests/Cargo.toml
cargo clippy --locked --manifest-path native/Cargo.toml --target x86_64-pc-windows-gnu --all-targets -- -D warnings
python3 scripts/check_brand.py
python3 scripts/release.py version --windows-only
python3 -B scripts/test_release_assets.py
npm --prefix ui run build
```

**此前的浏览器回归**　在一个终端运行 `npm --prefix ui run dev -- --host 127.0.0.1`，在另一个已安装 Playwright 和 Chromium 的终端执行 `for test in ui/tests/*_smoke.py; do python3 "$test" || break; done`。六组全部通过。覆盖快速点选、过期回包、写入及重读失败、退出设置页后回退、损坏或不可用的缓存、长列表焦点和滚动位置、双击编辑、保存重试、OCR 草稿与延迟结果、空格连按和输入法事件。长列表只切材质时没有新增 `list_clips`。400×600 合成内容透明截图中，浅色和深色窗口底 alpha 均为 217/255，经典背景、正文卡片、选中项和菜单内部采样均为 255/255。

**设置读取对照**　首包体积增长后，[`6fdace1`](https://github.com/BevalZ/clipkeep/commit/6fdace1) 仅改动 [settings.rs](native/src/settings.rs)，去掉每次加载都把默认设置转回 JSON、逐字段复制整份配置再反复解析的逻辑。正常对象一次反序列化，失败才拆开检查各项。与首包 `a27820d` 相比，安装版降至 **3,002,057 字节**（−8,453），便携版降至 **8,565,760 字节**（−16,896），已抵消首包增量。

除仓内单测外，此前还在临时 Rust 工程中以同一锁文件的 Serde 版本加载三次提交的 `settings.rs`。用默认配置或空对象作底，选两个字段注入 25 类值，覆盖未知键、枚举拼写、数值边界、数组和非对象根节点。10,025 组输入对比 `a27820d`，设置结果和是否修复完全一致。去除新增字段后，原字段也与 `af33f0d` 一致。

### Windows x64 体积

按 [§6.1](THEME_PLAN.md#61-安装包按字节比较) 记录解压后两个 EXE 的实际字节数。表中差值均为该行字节数减去相应基准。重建基线与各候选使用 Release 工作流的 `desktop` 作业，`publish=false`、`include_android=false`。`af33f0d` 与正式版提交 `40c1f5c` 仅相差三份文档。[基线](https://github.com/BevalZ/clipkeep/actions/runs/52551778231/job/162595864877)、[设置精简版](https://github.com/BevalZ/clipkeep/actions/runs/52557202318/job/162614940128)和[苹果风与滑块版](https://github.com/BevalZ/clipkeep/actions/runs/52633249312/job/162876739452)均使用 Windows Server 2025、`windows-2025-vs2026` 镜像 20261213.340.1、Rust 1.101.0 和 Node 24.24.0。

| 版本或构建 | 安装版字节 | 较重建基线 | 较公开版 | 便携版字节 | 较重建基线 | 较公开版 |
|---|---:|---:|---:|---:|---:|---:|
| [公开版 v0.19.2](#v0192-正式发布核验) | 3,008,749 | +1,086 | 0 | 8,580,096 | 0 | 0 |
| [重建基线 `af33f0d`](https://github.com/BevalZ/clipkeep/actions/runs/52551778231) | 3,007,663 | 0 | -1,086 | 8,580,096 | 0 | 0 |
| [首包 `a27820d`](https://github.com/BevalZ/clipkeep/actions/runs/52555725187) | 3,010,510 | +2,847 | +1,761 | 8,582,656 | +2,560 | +2,560 |
| [设置精简 `6fdace1`](https://github.com/BevalZ/clipkeep/actions/runs/52557202318) | 3,002,057 | -5,606 | -6,692 | 8,565,760 | -14,336 | -14,336 |
| [苹果风与滑块 `8731384`](https://github.com/BevalZ/clipkeep/actions/runs/52633249312) | 3,003,347 | -4,316 | -5,402 | 8,567,808 | -12,288 | -12,288 |

**2026-12-30 核验通过**　相对上一候选 `6fdace1`，安装版增加 1,290 字节，便携版增加 2,048 字节。与两条验收基准相比，两份 EXE 均缩小。复核了重建基线的解压文件和[公开版资产](#v0192-正式发布核验)的字节数。基线至 `8731384` 的工作流、打包脚本、换行规则和依赖锁文件未变。

**本次产物**　[Release 52633249312](https://github.com/BevalZ/clipkeep/actions/runs/52633249312) 的 `version`、`desktop` 成功，`android`、`publish`、`verify` 跳过。在 Manjaro Linux x64 上下载 [release-windows-x64（18192592975）](https://github.com/BevalZ/clipkeep/actions/runs/52633249312/artifacts/18192592975)。ZIP 的 SHA-256 与 GitHub 记录一致。下列两份 EXE 的 SHA-256 在解压后计算，只适用于该候选包。公开版文件同名，须分目录核验。

```sh
(
  set -e
  dir=$(mktemp -d)
  cd "$dir"
  gh api repos/BevalZ/clipkeep/actions/artifacts/18192592975/zip > release-windows-x64.zip
  sha256sum --strict --check <<'ZIP'
8972885df0cc79183b5ede38a1be6523f62e5382a2e6f79f86cb6860b9c7a0e4  release-windows-x64.zip
ZIP
  unzip release-windows-x64.zip
  wc -c *-setup.exe *-portable.exe
  sha256sum *-setup.exe *-portable.exe
  sha256sum --strict --check <<'EXE'
b640c7a924274552185a499c0ffbb09cb0299567222919d98fe84fbf3489928a  clipkeep-0.19.2-windows-x64-setup.exe
96ce1705670b787edc2fdff0bb1c56590928db6ec3783cd64fa2bd81e7f8dd5e  clipkeep-0.19.2-windows-x64-portable.exe
EXE
)
```

**上一候选产物**　`6fdace1` 的 [CI 52557196068](https://github.com/BevalZ/clipkeep/actions/runs/52557196068) 没有 Windows 产物。[Release 52557202318](https://github.com/BevalZ/clipkeep/actions/runs/52557202318) 与该 CI 的提交均为 `6fdace1e6d7fc30a4264715383095954326ef3cf`。Release 的 `version` 和 `desktop` 成功，`android`、`publish` 和 `verify` 跳过。下载的 [release-windows-x64](https://github.com/BevalZ/clipkeep/actions/runs/52557202318/artifacts/18160945535) 压缩包 SHA-256 与 GitHub 记录一致。解压后用 `wc -c` 计量，并记录候选文件的 SHA-256 以便复核。

- `clipkeep-0.19.2-windows-x64-setup.exe`　`ae0fff209bf7ead73ad708c130d2a0a576ef72e6c173029f562f3ea9cf2bf2a7`
- `clipkeep-0.19.2-windows-x64-portable.exe`　`371b6d3e142f790a2e3b11148a1a0044a1a2df2264f45f691cb6f08cde183081`

首包包含双击编辑和空格预览，不能把全部增量计入轻透 CSS。Linux 上同依赖、同换行构建，生产 CSS 总计 43,059 → 43,432 字节（+373），JS 总计 231,564 → 233,435 字节（+1,871）。

**接续**　主题开发阶段只构建候选包，后续测量见[性能第一轮](#性能第一轮)。正式发布进度见[页首](#拾贴-clipferry-项目交接)。

**未测**　浏览器使用模拟 IPC。Windows WebView2 实窗的桌面透出、不同缩放、焦点与真实输入法、系统 OCR 仍待实机验证。

## C6 发布流水线与回滚演练

基线 `edf7995`。保留 schema 6、备份格式和 LAN 0.4。Windows 桌面演练在独立分支 `qa/c6-windows-edf7995` 上运行，使用 GitHub 托管的 Windows Server 2025 x64 临时用户和合成记录。安装版、便携版分开运行。不要在日常桌面上运行会改写剪贴板或安装程序的演练。

| 路径 | 结果与证据 |
|---|---|
| 公开版安装升级与回退 | [安装版](https://github.com/BevalZ/clipkeep/actions/runs/52482720002/job/162361074760)按 v0.19.0 → v0.19.1 → v0.19.0 → v0.19.1 切换，安装路径、卸载键与原有四次采集的正文、ID、时间戳均符合预期。[便携版](https://github.com/BevalZ/clipkeep/actions/runs/52482720002/job/162361074293)在同一目录增加两条记录，再分别恢复至 261 和 260 条。检查 SQLite 完整性、外键、分组、容量统计和 PNG 内容。 |
| 跨版备份 | [测试数据](https://github.com/BevalZ/clipkeep/blob/bdddc3bc9969209193a1fce8224c40c07d408919/native/tests/c6/fixtures.py)含 130 条文本、130 张图片、65 份图片文字。两版往返、重复合并和本机纠错优先均通过。经 v0.17.0 重新导出时，图片保留，`meta.ocrText` 全部丢失。再次合并新版原始备份可补回 65 份文字，没有新增重复记录。[恢复与回退步骤](RELIABILITY.md#c6-升级回滚与备份) |
| v0.19.2 发布前候选版 | [安装版](https://github.com/BevalZ/clipkeep/actions/runs/52522821630/job/162500671673)与[便携版](https://github.com/BevalZ/clipkeep/actions/runs/52522821630/job/162500671660)按 v0.19.1 → v0.19.2 → v0.19.1 → v0.19.2 再次通过上述演练。WebView2 中检查了导出前的保留提醒。选择经 v0.17.0 重新导出的文件时显示缺失提示，再选新版原件，预览显示 260 条重复记录和 65 张带文字图片，合并后 65 份文字完整恢复。 |
| 公开下载 | [Ubuntu 对照](https://github.com/BevalZ/clipkeep/actions/runs/52522821630/job/162496289696)使用 v0.19.1 原始构建及匿名下载。原始构建通过，向便携版副本追加测试内容后因清单不符失败。未改动远端文件。在 Linux x64 上逐字节对照 v0.15.0、v0.17.0、v0.19.0、v0.19.1 的公开下载和原始 Actions 产物，四份清单和 11 个文件全部通过，含 APK、AAB 和签名说明。 |

**候选包复核**　[独立 CI](https://github.com/BevalZ/clipkeep/actions/runs/52522821630)基于 `4dbc18f`，产品源码、版本文件和发布脚本与主分支本次改动一致。下载[候选构建](https://github.com/BevalZ/clipkeep/actions/runs/52522821630/artifacts/18145208882)后核对归档大小和 SHA-256。安装包内的程序和便携版均为 x64、版本 0.19.2，仅有 Tauri 打包类型标记不同，未做 Authenticode 签名。用 CRLF 换行重建前端，10 个 JS 和 CSS 文件与 EXE 内嵌资源逐字节一致。提取资源后配合模拟 IPC 跑过六组浏览器回归。

**发布作业**　[Release 52533136687](https://github.com/BevalZ/clipkeep/actions/runs/52533136687)使用 `publish=true`、`include_android=false` 发布 Windows x64 v0.19.2。`version`、`desktop`、`publish` 和 `verify` 均成功，Android 作业按范围跳过。`verify` 从同次构建重新计算清单并以匿名下载核对公开文件。校验失败时版本可能已经公开，网络故障解决后只重跑失败的校验作业，不重新发布或移动标签。[复现命令和失败处理](RELIABILITY.md#c6-公开下载校验)

**本地验证**　Manjaro Linux x86_64，Rust 1.100.1、JDK 21、Android SDK 35、Python 3.14、Node 22、Playwright 1.66.1。沿用 [C5 全量命令](#c5-故障注入回归)，核心单元 95 项、集成 19 项、桌面 147 项通过，含 Android v0.15.0 双向互通。两套格式和严格 Clippy、Windows GNU Clippy、版本、品牌、前端构建、六组浏览器回归、11 项发布脚本测试和 actionlint 均通过。部分 Rust 用例重叠。

**证据与限制**　本机 `artifacts/c6/` 保留候选包、历史下载、日志和清单，可在该目录运行 `sha256sum --check --strict SHA256SUMS`。正式发布由 Release 52533136687 从同次构建生成清单，公开安装版、便携版和 `SHA256SUMS` 已用匿名 `curl` 下载并严格校验，两个 EXE 与同次 Actions 构建 artifact 逐字节一致。

### 主分支 CI 收尾复核

2026-12-29 12:57:33 UTC，主分支提交 [`9f86a86e9fb56f00474abdf85ec55d8c9574fe52`](https://github.com/BevalZ/clipkeep/commit/9f86a86e9fb56f00474abdf85ec55d8c9574fe52) 的 [CI run 52524636800](https://github.com/BevalZ/clipkeep/actions/runs/52524636800) 已完成，工作流最终结论为 **success**。四项作业均为 `completed/success`：[`windows`](https://github.com/BevalZ/clipkeep/actions/runs/52524636800/job/162502481996)、[`android`](https://github.com/BevalZ/clipkeep/actions/runs/52524636800/job/162502482401)、[`storage`](https://github.com/BevalZ/clipkeep/actions/runs/52524636800/job/162502482476)、[`browser`](https://github.com/BevalZ/clipkeep/actions/runs/52524636800/job/162502482514)。复核命令为 `gh run view 52524636800 --json databaseId,headBranch,headSha,status,conclusion,jobs,url`、`gh run view 52524636800 --json jobs --jq '.jobs[] | [.name,.status,.conclusion,.databaseId] | @tsv'` 和 `git ls-remote origin refs/heads/main`，复核时远端 `main` 与该提交一致。

在该 CI 收尾复核时只推送并运行主分支 CI，v0.19.2 尚未发布。随后负责人授权 Windows x64 发布，Release 及公开下载校验已完成。§5 分块表复核显示当前没有 `待执行` 块，N1、N2、N3、C1、C2、C3、C4、C5、C6、C7、C8 均已完成，因此不重复执行其他块。

### v0.19.2 正式发布核验

2026-12-29 13:46:54 UTC，[Release 52533136687](https://github.com/BevalZ/clipkeep/actions/runs/52533136687) 从主分支 [`40c1f5c`](https://github.com/BevalZ/clipkeep/commit/40c1f5cb5bf95f0e6b56360f32203e41fcc66eca) 发布 Windows x64 [v0.19.2](https://github.com/BevalZ/clipkeep/releases/tag/v0.19.2)。`version`、`desktop`、`publish`、`verify` 均为 `completed/success`，Android 为 `skipped`。标签 [`v0.19.2`](https://github.com/BevalZ/clipkeep/tree/v0.19.2) 不可变地指向 `40c1f5c`，Release 不是草稿或预发布版。

- **公开下载**　用匿名 `curl --fail --location` 下载[安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.19.2/clipkeep-0.19.2-windows-x64-setup.exe)、[便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.19.2/clipkeep-0.19.2-windows-x64-portable.exe)和 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.19.2/SHA256SUMS)，在下载目录执行 `sha256sum --strict --check SHA256SUMS`，两份 EXE 均为 `OK`。`SHA256SUMS` 的 SHA-256 为 `e68ebaaee96299cab964d8c5a43fee04920d91a16a1a0242a3f89d8dd5efba73`，大小 211 字节。
- **安装版**　`clipkeep-0.19.2-windows-x64-setup.exe` 大小 3,008,749 字节，SHA-256 为 `0f2c87a1cede386e100253ec25b562b34acadb127b95e5773e6116b417c01ea7`。
- **便携版**　`clipkeep-0.19.2-windows-x64-portable.exe` 大小 8,580,096 字节，SHA-256 为 `a217931f038e3fda61123a39665e46ba99cd8d62a9f58a5ae628a11f5f6e9477`。
- **构建对照**　`gh run download 52533136687 --name release-windows-x64` 下载同次构建 artifact 后，安装版和便携版均通过 `cmp` 逐字节对照。GitHub Release 资产元数据的三个 `sha256` 摘要与上述结果一致。Android 仍为 v0.15.0，本次未构建或发布 Android 资产。

## v0.19.1 发布核验

2026-12-29 07:28:44 UTC，[Release 52472545047](https://github.com/BevalZ/clipkeep/actions/runs/52472545047) 从主分支 [`3993567`](https://github.com/BevalZ/clipkeep/commit/3993567fc8325782f39a318ab3d08997bef97ce1) 发布 Windows x64 正式版。版本检查、桌面构建和发布成功，跳过 Android。公开最新稳定版、标签和发布说明与该提交一致，原有 22 个标签均未变动。

- **下载**　通过公开链接、匿名 GitHub Releases API 和 GitHub CLI 分别下载[安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.19.1/clipkeep-0.19.1-windows-x64-setup.exe)、[便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.19.1/clipkeep-0.19.1-windows-x64-portable.exe)和 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.19.1/SHA256SUMS)。三组下载均通过严格校验。三个文件的大小和 SHA256 与发布元数据一致，两个 EXE 逐字节匹配 [Actions 构建产物](https://github.com/BevalZ/clipkeep/actions/runs/52472545047/artifacts/18123759024)。
- **程序和界面**　解包后的 `clipkeep.exe` 与便携版均为 x64，属性为「拾贴 ClipFerry」0.19.1，两者只差 Tauri 的打包类型标记。发布包未做 Authenticode 签名。按 Windows 换行符重建标签源码，10 个 JS 和 CSS 文件与 EXE 内嵌资源逐字节一致。用包内资源和模拟 IPC 跑过六组浏览器回归，覆盖不同卡片高度下的翻页、定位和键盘选择。
- **更新检查**　用 v0.19.0 的解析和版本比较函数读取公开发布元数据，确认能识别 v0.19.1 安装地址、大小和摘要，同版不会重复提示。此次未在 Windows 上执行覆盖安装。
- **证据**　见文末[复核命令](#续接)。本机 `artifacts/v0.19.1/` 保存下载文件，`artifacts/v0.19.1-qa/` 保存构建压缩包和核验记录。分别进入两处执行 `sha256sum --check --strict SHA256SUMS`。详见本机 `artifacts/v0.19.1-verification.md`。

## C5 故障注入回归

**已完成。** 基线 `8a47aa6`，实现 `3993567` 已包含在 v0.19.1。此次收尾仅复核已有发布并记录验收。保留 schema 6、备份格式及 LAN 0.4。[设置提交](native/src/lib.rs)在写锁内合并补丁、持久化并更新图片采集开关。容量清理先取数据库锁，再读取当前上限，避免按已撤销的限制误删历史。

| 故障 | 注入方式与通过条件 | 自动化用例 |
|---|---|---|
| 数据库损坏 | 写入无效库头后打开，原库和图片进入同一归档，新库清理后归档图片仍可读，新库通过 `quick_check`。另破坏分组表根页，打开时报 `DatabaseCorrupt`。 | [reliability_contract.rs](native/core-tests/tests/reliability_contract.rs) |
| 恢复中断 | 模拟库已移走且图片目录冲突。保留进度和原图，不建空库。解除冲突后在同一归档中继续，成功才移除进度。 | [reliability_contract.rs](native/core-tests/tests/reliability_contract.rs)、[recovery.rs](native/src/recovery.rs) |
| 容量不足 | 用 `max_page_count` 令 SQLite 返回 `DiskFull`，旧记录和容量统计保持一致，放宽限制后可重试并重开。另验证应用配额拒写时回滚清理。 | [db.rs](native/src/db.rs) |
| 并发删除与保存 | 分别在同图重新入库前和提交后执行旧删除任务，确认图片可读且缩略图存在。最后一条引用删除后两者均回收。 | [consistency_tests.rs](native/src/consistency_tests.rs) |
| 设置并发 | 两个补丁与窗口位置一起保存，重读与内存一致。制造配置替换失败，检查热键回滚调用、采集开关不变及重试。取消容量上限后延迟清理不得误删。 | [consistency_tests.rs](native/src/consistency_tests.rs) |

**验收结果**　Manjaro Linux x86_64、Rust 1.100.1、JDK 21、Android SDK 35。下列三组定向测试分别通过 3、6、4 项。另用四个测试线程重复运行桌面一致性组 100 轮，全部通过。设置用例使用模拟回调，未注册系统热键。[Android 预览超时记录与模拟器复核](RELIABILITY.md#android-预览生命周期)单独登记。

```sh
cargo test --locked --manifest-path native/core-tests/Cargo.toml --test reliability_contract
cargo test --locked --manifest-path native/core-tests/Cargo.toml --lib -- recovery::tests:: sqlite_full_preserves rejected_incoming_item
cargo test --locked --manifest-path native/Cargo.toml --lib consistency_tests::
```

**全量回归**　核心单元 95 项、集成 19 项、桌面 147 项通过，核心与桌面部分重叠。两套格式、严格 Clippy、Windows GNU 目标 Clippy、品牌及版本检查通过。[主分支 CI 52471739846](https://github.com/BevalZ/clipkeep/actions/runs/52471739846) 四项作业成功。Windows CI 和 Release 各通过 158 项 Rust 测试，两次构建都跳过了 Android v0.15.0 双向 TCP 互通用例，该用例已在 Linux 显式运行并通过。

从仓库根目录执行，需安装 Windows GNU 目标以及[旧 Android 互通用例所需的 JDK 和 SDK](RELIABILITY.md#c3-局域网接收与旧版互通)。

```sh
export ANDROID_JAR="${ANDROID_JAR:-$ANDROID_HOME/platforms/android-35/android.jar}"
for manifest in native/core-tests/Cargo.toml native/Cargo.toml; do
  cargo fmt --manifest-path "$manifest" --all -- --check
  cargo clippy --locked --manifest-path "$manifest" --all-targets -- -D warnings
  cargo test --locked --manifest-path "$manifest" -- --include-ignored
done
cargo clippy --locked --manifest-path native/Cargo.toml --target x86_64-pc-windows-gnu --all-targets -- -D warnings
python3 scripts/check_brand.py
python3 scripts/release.py version --windows-only
```

## v0.19.0 发布核验

负责人单独授权先发布 Windows x64。2026-12-29 05:39:12 UTC，[Release 52457348903](https://github.com/BevalZ/clipkeep/actions/runs/52457348903) 从主分支 [`22a1967`](https://github.com/BevalZ/clipkeep/commit/22a19673eb42d240edb1c28267836f4f83888f18) 发布正式版，跳过 Android。仅新增 [v0.19.0](https://github.com/BevalZ/clipkeep/tree/v0.19.0) 标签，原有 21 个标签未变。GitHub 最新稳定版、标签、发布说明与该提交一致。

- **下载**　[安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.19.0/clipkeep-0.19.0-windows-x64-setup.exe)和[便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.19.0/clipkeep-0.19.0-windows-x64-portable.exe)经公开链接和 GitHub CLI 两路下载，均通过 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.19.0/SHA256SUMS) 严格校验，逐字节匹配 Actions 构建产物。解包后的 `clipkeep.exe` 与便携版仅相差 Tauri 打包类型标记。两者均为 x64，文件属性显示「拾贴 ClipFerry」0.19.0，未做 Authenticode 签名。
- **回归**　[主分支 CI 52457290032](https://github.com/BevalZ/clipkeep/actions/runs/52457290032) 四项作业成功。Windows CI 和 Release 各通过 153 项 Rust 测试。Linux x64 本地回归通过 94 项核心测试、15 项分页、基准和启动测试，以及 142 项桌面测试，包含两次 Windows 构建均跳过的 Android v0.15.0 双向 TCP 互通测试。按 Windows 换行符重建的 10 个 JS 和 CSS 文件与公开 EXE 内嵌资源逐字节一致。用包内资源和模拟 IPC 运行的六组浏览器回归均通过。
- **升级验证**　v0.18.2 的更新检查可识别 v0.19.0 的安装包地址、大小和摘要。同版不会重复提示升级。[公开包升级实测](https://github.com/BevalZ/clipkeep/actions/runs/52462688863)已确认自动重启、旧记录 ID、内容和更新时间不变，新记录可保存，SQLite 完整性检查通过。
- **证据**　[复核命令](#续接)见文末。本机 `artifacts/v0.19.0/` 保存公开下载，`artifacts/v0.19.0-qa/` 保存构建压缩包和核验记录，两处均通过各自的 `sha256sum --check --strict SHA256SUMS`。详见本机 `artifacts/v0.19.0-verification.md`。

## C4 Windows 实机路径补测

**已完成。** 2026-12-29 UTC，从 C3 收尾提交 `94fdd22` 接续。仅补中文输入法、资源管理器焦点和 Ctrl+V 发送前检查。

**已有覆盖**　保留 [Windows 手工验收登记](RELIABILITY.md#windows-桌面验收)和 [v0.18.2 复测](https://github.com/BevalZ/clipkeep/actions/runs/52321715905)。复核 [N3 的原生桌面日志](https://github.com/BevalZ/clipkeep/actions/runs/52431626636/job/162192299363)，独立 QA 提交 `56bc765` 完成 14 项 Tauri 交互、10 次取消和 7 次正常发送或重试。该次测试用原生窗口模拟资源管理器。中文组词见[浏览器模拟记录](#n2-第-3-项--快速筛选)。这些结果不计作真实中文输入法或实际资源管理器验收。

**脚本**　[`2d032cb`](https://github.com/BevalZ/clipkeep/commit/2d032cbd6e958cf8b44c24794f51e6fa6043c8f6) 新增[引导式检查](native/tests/windows_interaction_regression.py)。由操作者组词和唤起资源管理器重命名保护，脚本检查搜索结果、原生焦点、光标及剪贴板序号。复用[粘贴探针](native/tests/paste_guard_regression.py)，在恢复焦点后保留原状态、改写剪贴板、再次复制相同文字或仅切换同窗输入框。测试窗口预期分别收到 1、0、0、0 次 Ctrl+V。保证范围止于[发送前的检查](RELIABILITY.md#windows-桌面验收)。

**实际验证**　Manjaro Linux x86_64，Python 3.14.10、Playwright 1.66.1、Chrome for Testing 158.0.8127.88。领取提交 `84aa151` 的 [CI 52444483933](https://github.com/BevalZ/clipkeep/actions/runs/52444483933) 四项通过。脚本提交的 [CI 52445872504](https://github.com/BevalZ/clipkeep/actions/runs/52445872504) 也已通过 windows、android、storage、browser 四项。主分支 CI 不运行交互式桌面脚本。

- Python 编译检查通过。非 Windows 调用会在操作桌面或生成验收报告前退出。Vite 下的 `focus_ipc_smoke.py` 13 组断言及 `search_tools_smoke.py` 通过。另以 Chromium CDP 和模拟 IPC 核对新观察逻辑，`piao` 组词时禁用快速筛选，选「票」后只按成词筛选，两次 Esc 未触发粘贴。
- 用模拟探针核对四种文字操作、九种错误输入、模拟外壳和控件替换，以及报告失败阶段与清理。默认完整脚本的 17 项顺序和模拟结果与 N3 记录一致。这些检查未调用 Windows 系统剪贴板，未生成实机通过报告。
- 本机记录在 `docs/focus-qa/c4-local/`，`simulation/` 保留模拟脚本、输出和环境说明，`claim/`、`script/` 分别保留领取与脚本提交的 CI 和远端核对记录。各目录内可用 `sha256sum --check --strict SHA256SUMS` 校验。

从仓库根目录复核，浏览器检查需要安装 Playwright 和 Chromium，另开终端执行 `npm --prefix ui run dev -- --host 127.0.0.1`。对比命令需本地已有独立 QA 提交 `56bc765`。

```sh
PYTHONPYCACHEPREFIX="$(mktemp -d)" python3 -m py_compile native/tests/windows_interaction_regression.py native/tests/paste_guard_regression.py
python3 ui/tests/focus_ipc_smoke.py
python3 ui/tests/search_tools_smoke.py
git diff --exit-code 56bc765 2d032cb -- ui/src native/src/focus.rs native/src/lib.rs native/src/win.rs native/src/clipboard/paste.rs native/tauri.conf.json
for run in 52431626636 52444483933 52445872504; do
  gh run view "$run" --json headSha,conclusion,url,jobs --jq '[.headSha,.conclusion,.url, (.jobs[] | [.name,.conclusion])]'
done
```

**隔离桌面实测**　[Windows 实测 52465512154](https://github.com/BevalZ/clipkeep/actions/runs/52465512154)使用 Windows Server 2025、WebView2 158、微软拼音 10.0.26100.33648 及[独立脚本](https://github.com/BevalZ/clipkeep/blob/e2ad4f4/native/tests/c4_desktop.py)。`git diff --exit-code v0.19.0 e2ad4f4 -- native/src ui/src native/tauri.conf.json` 通过。运行的是单独配置的调试版，使用系统按键输入、真实外壳和临时数据。

- 微软拼音下键入 `piao`，按 1 选「票」。记录到 6 次受信任的组合输入更新，组合期间不能切换筛选，选词后只剩命中项。WebView2 报告结束事件 `isTrusted=false`，按原脚本单独记录。两次 Esc 后原光标、两框文字和剪贴板序号不变，没有发出粘贴。
- 同一 Windows 外壳进程的资源管理器按 F2，文件名 Edit 选区为 `[0, 21]`。面板显示、收起均保留同一输入框和选区。再次显示后 Home 到达文件名开头，搜索框禁用，剪贴板不变。Esc 取消后文件完整。
- 四组 Ctrl 持续时间分别为 42.98、43.55、41.89、55.74 ms。原剪贴板、改写、同文重复制、切换输入框分别收到 1、0、0、0 次 Ctrl+V。此前一次对照超过 500 ms，没有计入通过结果。
- 早期脚本未能激活测试目录，且自动化浏览器模拟焦点影响观察。测试先确认临时文件与外壳进程，再验证原生控件和实际按键去向。主分支引导脚本同步关闭了浏览器焦点模拟，保留文档焦点断言。主分支日常 CI 仍不操作桌面。

## C7 搜索与 C8 互通复核

Windows v0.19.1 候选版 `858bc22`。Linux x64、Rust 1.100.1、JDK 21。搜索与 N3 完成时的实现一致，LAN 与 C3 实现一致。先运行[搜索回归](native/core-tests/tests/search_contract.rs)，再执行 19 项桌面 LAN 测试，含 Android v0.15.0 原版 Java 双向 TCP 互通。全部通过。未改变搜索方案、数据库、备份或协议。

```sh
git diff --exit-code 94eabc9 858bc22 -- native/src/db.rs native/src/search.rs native/src/history.rs native/src/ocr.rs
git diff --exit-code 5783d6b 858bc22 -- native/src/lan.rs native/src/lan native/src/lan_wire.rs native/tests/lan
git diff --exit-code v0.15.0 858bc22 -- android
cargo test --locked --manifest-path native/core-tests/Cargo.toml --test search_contract --test ocr_paging
export ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar"
cargo test --locked --manifest-path native/Cargo.toml --lib 'lan::' -- --include-ignored
```

## C3 局域网防重放

**C3 已完成。** 2026-12-29 UTC，负责人委托 Morrow 代行决策门授权，本次明确授权 C3 设计与实现。发布仍须负责人单独授权。N3 收尾基线 [`94eabc9`](https://github.com/BevalZ/clipkeep/actions/runs/52434668054) → [`5783d6b`](https://github.com/BevalZ/clipkeep/commit/5783d6b0138c75985256a3f791f9147467a41a1b)。C3 收尾时 Windows 候选版为 v0.19.0。本块未修改 Android、数据库、配对文件格式、工作流或版本，未运行 Release。

**接收行为**　按 G-C2 实现[有界会话缓存](native/src/lan/receive.rs)。同一进程和本机接收密钥下，最近 4,096 次文本和图片与最近 256 次配对分别保留。单帧使用认证通过的 nonce，分块使用整次传输的 ID。重复请求在写文件、更新数据库、写剪贴板及通知前拒绝，不会因来源 IP 改变而绕过。主动重发相同内容可正常保存。旧单帧 `OK` 仍未绑定请求。重启、淘汰、旧版接收端和首次延迟送达均在保证范围外。详见 [LAN 0.4 互通矩阵与回退](LAN_PROTOCOL.md#互通矩阵)。

**实际验证**　Manjaro Linux x86_64，Rust 1.100.1，Temurin 21.0.13.1，Java 17 目标。使用合成内容、临时目录和内存 SQLite。两套格式、严格 Clippy、Windows GNU Clippy、品牌与版本检查通过。核心 94 项、图片分页 5 项、OCR 分页 4 项、面板基准 2 项、搜索基准 1 项、启动 3 项、桌面 142 项通过，包含单独启用的 Java 互通用例。核心和桌面部分重叠。

- [接收回归](native/src/lan/replay_tests.rs)检查重复请求不会增加使用次数、取消待删除、重建已删图片或恢复已移除的配对。8 个并发调用只有一次保存回调和一份回执。数据库拒写后允许重试，成功保存后写回执失败仍拦截重复请求。换码写入失败时保留旧密钥和记录，成功后同一分块 ID 可用于新密钥。
- [旧 Android 双向 TCP 检查](RELIABILITY.md#c3-局域网接收与旧版互通)编译 [v0.15.0](https://github.com/BevalZ/clipkeep/commit/2eacb15be819c2812688a47f8658843aa6d1cd26) 的原始 Java 代码。Java → Rust 10 条回环连接，核对 6 条入库、6 次复制请求和 1 次配对更新。Rust → Java 9 条连接，核对文本、PNG、分块和能力探测未获响应时的旧单帧回退。两个方向均覆盖 256 KiB 边界、2 MiB 文本和两种回执。另跑该标签的 `LanProtocolTest`、`TransferTest` 共 10 项通过。JVM 测试不运行手机后台服务，复制请求由测试记录器接收，未写真实系统剪贴板。
- 另用原版 v0.2.0 和 v0.18.2 的 Rust 编解码器双向核对文本和 `OK`。本地补测用认证帧填满两个队列，确认独立淘汰、失败不占位、重复不刷新，以及淘汰后旧请求会重新生效。
- 合成配对配置按 v0.18.2 → `5783d6b` → v0.18.2 往返，三步均通过。核对本机密钥、配对设备、复制选项和发送目标。候选版修改复制选项后仍拒绝重复请求，回退并还原选项后配置与原件逐字节一致，数据目录只有一个配置文件。
- 主分支 [CI 52441098967](https://github.com/BevalZ/clipkeep/actions/runs/52441098967) 对应 `5783d6b`，windows、android、storage、browser 全部成功。Windows Rust 153 项通过，跳过的 1 项是上述本机已显式执行的 JVM 互通测试。收尾时复核 [Release 52320154918](https://github.com/BevalZ/clipkeep/actions/runs/52320154918)、最新公开版 v0.18.2 和 21 个远端标签，均未变动。

从仓库根目录复现，需安装 Windows GNU 目标。JDK 和 Android SDK 路径设置见[可靠性检查](RELIABILITY.md#c3-局域网接收与旧版互通)。

```sh
git diff --exit-code v0.15.0 5783d6b -- android
git diff --exit-code v0.18.2 94eabc9 -- native/src/lan.rs native/src/lan_wire.rs
export ANDROID_JAR="$ANDROID_HOME/platforms/android-35/android.jar"
for manifest in native/core-tests/Cargo.toml native/Cargo.toml; do
  cargo fmt --manifest-path "$manifest" --all -- --check
  cargo clippy --locked --manifest-path "$manifest" --all-targets -- -D warnings
  cargo test --locked --manifest-path "$manifest" -- --include-ignored
done
cargo clippy --locked --manifest-path native/Cargo.toml --target x86_64-pc-windows-gnu --all-targets -- -D warnings
python3 scripts/check_brand.py
python3 scripts/release.py version --windows-only
gh run view 52441098967 --json headSha,conclusion,url,jobs --jq '[.headSha,.conclusion,.url, (.jobs[] | [.name,.conclusion])]'
gh run list --workflow ci.yml --branch main --limit 2
gh run list --workflow release.yml --limit 1
gh release list --limit 1
```

**证据归档**　从 `/tmp/clipferry-c3.mUMWCpW2/` 选取两次本地回归、`java.log`、`jvm-tcp.log`、`audit.log`、`config-roundtrip.log`、补测脚本、`ci-impl.json` 和 CI 日志等，连同收尾时的 GitHub 复核记录，逐份比对后保存在本机 `artifacts/c3/`。重新查询的提交、状态、结论、URL 及四项作业与原记录一致。22 份文件均通过校验。该目录由 Git 忽略，临时目录可清理。正式回归用例和以上复现命令随仓库保留。

```sh
(
  cd artifacts/c3 || exit 1
  sha256sum --check --strict - <<'SUMS' || exit 1
d8cad6eaae2462a27f0d3cde38bb2f92f8572a8fe1d7f978eb01d5db5e53740b  SHA256SUMS
1897704b259ec22f4749d91f80a419b0c678ed6dadb75359af221650e785f8de  closure/SHA256SUMS
SUMS
  sha256sum --check --strict SHA256SUMS && (cd closure && sha256sum --check --strict SHA256SUMS)
)
```

**收尾**　[`94fdd22`](https://github.com/BevalZ/clipkeep/commit/94fdd22b5ba0f86f9a5d7b24ed7991a83b904729) 仅更新本文件与 SPEC。[CI 52443531641](https://github.com/BevalZ/clipkeep/actions/runs/52443531641) 四项均通过。另存 6 份收尾记录于 `artifacts/c3/closure/`，已用上方命令一并核对。已接续 [C4](#c4-windows-实机路径补测)。C8 的桌面实现已在 C3 提前完成，待 C4、C7 后以届时的候选版复核，复用以上互通用例，不重复开发。

## N3 性能机制优化

候选版 v0.19.0。N2 已在 `a2a4d92` 完成。N3 从 `650c4cc` 开始，C2 与 C1 均已完成。**负责人 2026-12-29 决定维持现有全文扫描，不引入 unicode61 或 trigram 索引。** 详见 [C1 报告](PERFORMANCE.md#n3-c1--全文搜索评估)和[通过的 CI](https://github.com/BevalZ/clipkeep/actions/runs/52343537162)。

**N3 已完成。** `659b52a` 记录 G-C1，`8485f97` 完成数据库优化、基准和回归，`17be45c` 修复隐藏主窗口提前抢前台。[Windows 整机抽测](#n3-windows-整机抽测)与[修复后全套复跑](https://github.com/BevalZ/clipkeep/actions/runs/52431626636)已核验。主库保持 schema 6，未触碰用户数据库，版本保持 0.19.0。主分支未改工作流。N3 收尾时未运行 Release，未创建或移动标签，当时的最新公开版为 v0.18.2。

### 实际验证 · N3 数据库

2026-12-29 UTC，`659b52a` → `8485f97`。Manjaro Linux x86_64 7.3.9，Xeon Platinum 8173M，`/tmp` 为 tmpfs，Rust 1.101.0 release、SQLite 3.53.2。见[完整前后对照](PERFORMANCE.md#n3-启动与图片分页)和[用相同测量程序复现两版的命令](PERFORMANCE.md#n3-复现与通过条件)。下列延迟是 p50 / p95，单位 ms。

- **启动和内存**　10 万条历史、1 万张图，21 个独立进程。打开数据库 355.639 / 391.767 → 330.355 / 347.242，收集引用 27.466 / 32.129 → 3.773 / 4.124，读出首屏 81 条 384.445 / 425.353 → 335.414 / 352.443。基准进程首屏释放后常驻和峰值均从 8,676 / 8,764 降到 6,864 / 6,980 KiB，长搜索后从 10,064 / 10,152 降到 8,252 / 8,368 KiB。
- **图片列表**　每个场景冷热各 21 次。无图首页热 161.723 / 165.979 → 0.090 / 0.099。1 万张图末页热 146.034 / 147.573 → 10.409 / 11.056，首页热 p50 增加 0.155 ms。乱序库隐藏 344 张待删图片，末页热 176.885 / 192.601 → 10.231 / 10.462。使用原查询和新查询只读对照前次保留的 10 万条混合库，全部、收藏、分组 3 个范围 × 21 个图片查询 × 16 种分页组合，共 1,008 组、21,522 行，序列化卡片和单独比较的文件名一致。
- **搜索**　[普通搜索与并发复核](PERFORMANCE.md#普通搜索与并发复核)保留完整运行中观察到的尾延迟及 41 轮交替对照。`00000017` 热 209.175 / 211.899。201 轮写入复测中，扫描组四项操作均未超过 1 ms。新旧版各 21/21 次中断旧搜索并读到并发写入的数据。
- **可靠性**　重开临时库前后 `user_version=6` 且 `schema_version` 未变。保留完整 `quick_check`，破坏分组表页而历史表仍可读时，打开返回 `DatabaseCorrupt`。损坏库与图片归档、中断后继续归档、拒绝打开更高版本的库、到期与撤销、无效文件名回滚和缓存恢复均通过。

在仓库根目录运行。格式、Clippy 和测试使用 Rust 1.100.1，已安装 Windows GNU 目标。

```sh
for stride in 10 0 100000 1000 100 1; do
  cargo run --locked --release --manifest-path native/core-tests/Cargo.toml --bin storage_perf -- /tmp 100000 --panel "$stride"
done
for mode in --panel-mixed --overlap --search-writes --search; do
  cargo run --locked --release --manifest-path native/core-tests/Cargo.toml --bin storage_perf -- /tmp 100000 "$mode"
done
cargo test --locked --manifest-path native/core-tests/Cargo.toml --test search_benchmark
cargo test --locked --manifest-path native/core-tests/Cargo.toml --test startup --test panel_benchmark --test image_paging
for manifest in native/core-tests/Cargo.toml native/Cargo.toml; do
  cargo fmt --manifest-path "$manifest" --all -- --check
  cargo clippy --manifest-path "$manifest" --locked --all-targets -- -D warnings
  cargo test --manifest-path "$manifest" --locked
done
cargo clippy --locked --manifest-path native/Cargo.toml --target x86_64-pc-windows-gnu --all-targets -- -D warnings
python3 scripts/release.py version --windows-only
```

两套格式和严格 Clippy、Windows GNU Clippy 均通过。核心 94 项、图片分页 5 项、OCR 分页 4 项、面板基准 2 项、搜索基准 1 项、启动 3 项、Linux 桌面 132 项通过，核心与桌面有重叠。版本及锁文件检查输出 `version=0.19.0`。

本机原始记录在 `/tmp/clipferry-n3-scan.dImzowXD`。沿用 `before.log`、`before-{0,1,1000}.log`，补测和最终运行见 `final/before-{100000,100,mixed}.log`、`final/after-*.log`、`final/search-{full,writes}.log`、`final/overlap-*.log`、`final/check-final.log`。另见 `final/paired.log` 的逐页对照计数，以及 `final/same-conn.log`、`final/scan-tail.log` 和 `final/vm.log` 的补充核对。面板日志名末尾的数字是图片间隔。`pages.log` 的约 181 ms 为单独 SQL 探测，`v1*.log` 是中间候选，表格只比较基线和最终实现。临时记录可能随系统清理，复现无需这些文件。

### N3 Windows 整机抽测

负责人于 2026-12-29 授权在独立分支 `qa/n3-windows-04bf679` 对照 N2 `a2a4d92` 与 N3。主测和新目录复测的 N3 为 `8485f97`，桌面产品只差 `native/src/db.rs`，包含 C2。修复复测用 `17be45c`，另差主窗口初始焦点一行配置。每个完整测量任务内使用同一台 GitHub 托管 Windows Server 2025 x64 桌面和同一份合成库，10 万条历史、1 万张 PNG 及缩略图和已保存的 OCR 文字。每版预热一次后测 21 对，交替先后，各任务独立统计。[完整数据与方法](PERFORMANCE.md#n3-windows-整机抽测)逐项列出 p50 / p95、查询及计时边界。

- **主测**　[`5572225` · 52421875825](https://github.com/BevalZ/clipkeep/actions/runs/52421875825)，复用 WebView2 目录。启动至首屏可交互从 1,678.216 / 1,697.385 降到 1,535.828 / 1,551.030 ms，21/21 对更快。含 WebView2 的合计工作集峰值从 374.125 / 378.215 降至 371.418 / 372.574 MiB，隐藏后第 2～3 秒从 274.266 / 277.543 变为 274.750 / 275.125 MiB。主进程常驻工作集中位数少 1.59 MiB，合计多 0.48 MiB。
- **交互**　[搜索与八次连续翻页](PERFORMANCE.md#搜索与八次连续翻页)覆盖 `00000017`、`/img MissingNeedle`、`/img`、`/ocr 票据` 及图片偏移 80、160、240、320、400、480、560、640。主测全文搜索总耗时中位数 636.8 → 623.5 ms，图片无匹配 406.3 → 187.8 ms。偏移 240 的 IPC 中位数增加 5.5 ms。偏移 640 的 IPC 从 39.6 降至 23.9 ms，返回至可见从 38.5 变为 38.6 ms。偏移 9,997 只测 IPC，图片 256.8 → 18.7 ms，图片文字 48.1 → 17.0 ms。两版各 252 次界面操作，帧回调最大间隔 29.0 → 25.3 ms。
- **反向复测**　[`57ee5c6` · 52425827581](https://github.com/BevalZ/clipkeep/actions/runs/52425827581)，每次新建 WebView2 目录。首屏 1,383.118 / 1,409.092 → 1,265.997 / 1,322.761 ms，21/21 对更快。合计工作集中位数在隐藏后第 2～3 秒增加 2.80 MiB，第 9～10 秒减少 1.74 MiB。不能保证长期常驻下降。[首次冷启动](PERFORMANCE.md#首次冷启动与新目录复测)只在每台桌面第一次启动时明显变慢，前三台桌面先运行 N3 为 9.14 秒，换成 N2 为 9.20 和 18.89 秒。大部分等待在观测到 6 个 WebView2 进程前已发生。首次值保留在第 0 轮，不混入重启统计。
- **焦点缺陷**　[预检 52424664312](https://github.com/BevalZ/clipkeep/actions/runs/52424664312)在退出后检查原 EDIT 时失败，未计入统计。`52425827581` 确认面板已隐藏，隐藏后、约 10 秒、退出后三个时点，两版均为原窗口在前台 21/21、原 EDIT 获焦 0/21，文字不变。两版均报“没有可恢复的原输入窗口”。焦点在隐藏时已经丢失。
- **定位和修复**　[无性能探针的三组对照 52428641935](https://github.com/BevalZ/clipkeep/actions/runs/52428641935)确认两版隐藏主窗口在记录外部目标前就占了前台，最小化启动也会抢焦点。仅把初始 `focus` 设为 `false` 后，直接启动再 Esc 回到原 EDIT 从 0/2 变成 2/2，最小化保留焦点从 0/1 变成 1/1，三组后续快捷键恢复均为 6/6。[`17be45c`](https://github.com/BevalZ/clipkeep/commit/17be45c3d6932bd0e5c6eb69a3a75a0de97cc107) 只改 [Tauri 配置](native/tauri.conf.json)一行，正常显示仍显式聚焦。见[前台时间线与原因](PERFORMANCE.md#隐藏原窗口与输入框焦点)。
- **修复复测**　[`71a502e` · 52430511948 的桌面任务](https://github.com/BevalZ/clipkeep/actions/runs/52430511948/job/162188501675)通过。三个时点原 EDIT 均为 N2 0/21、修复版 21/21。首屏 1,991.939 / 2,084.780 → 1,852.355 / 1,941.952 ms，19/21 对更快。合计工作集峰值中位数 373.973 → 367.492 MiB，隐藏后第 2～3 秒 274.035 → 272.902 MiB，第 9～10 秒 269.363 → 267.211 MiB。偏移 640 的 IPC 中位数 44.9 → 27.9 ms，返回至可见 34.9 → 34.4 ms。偏移 160 总耗时 p95 升至 109.5 ms。
- **快速输入**　[52430511948](https://github.com/BevalZ/clipkeep/actions/runs/52430511948) 两个 early-input 任务在准备图片时因测试探针不认识 `png-file` 失败，均未发送搜索按键。QA 分支 `56bc765` 只补回该测试命令。[全套复跑 52431626636](https://github.com/BevalZ/clipkeep/actions/runs/52431626636) 中 Chromium、Edge 各 76/76 次 Win+V 搜索完整，原光标、文字和剪贴板均保留，另 4 次先翻页再搜索，Enter 均仅粘贴首条新结果一次。两轮的[原生剪贴板、OCR 和焦点回归](PERFORMANCE.md#快速输入与原生回归)均通过。
- **全套复跑**　[52431626636 的桌面任务](https://github.com/BevalZ/clipkeep/actions/runs/52431626636/job/162192299558)另测 21 对。修复版三个时点均再次恢复原 EDIT 21/21。首屏 1,984.376 / 2,141.232 → 1,876.186 / 2,017.514 ms，17/21 对更快。合计工作集峰值 374.422 / 379.594 → 367.219 / 370.855 MiB，隐藏后第 2～3 秒中位数少 2.90 MiB，第 9～10 秒少 3.77 MiB。全文总耗时中位数 616.1 → 608.8 ms，偏移 640 的 IPC 44.6 → 28.0 ms，返回至可见 34.1 → 34.6 ms。偏移 240 的 IPC 中位数增加 2.4 ms。[两次修复后对照](PERFORMANCE.md#修复后对照-n2)列出全部八个位置和各自的第 0 轮。两台桌面先运行的 N2 首次分别耗时 11.51、7.68 秒。

[主分支数据库验收 CI](https://github.com/BevalZ/clipkeep/actions/runs/52418847645)、[授权提交 CI](https://github.com/BevalZ/clipkeep/actions/runs/52421089843) 和 [`17be45c` 主分支 CI](https://github.com/BevalZ/clipkeep/actions/runs/52433534676) 的 Windows、storage、browser、Android 均通过。修复版 Windows Rust 144 项通过，常规 CI 不测桌面性能。收尾复核了[两套 Rust 格式、Clippy、测试、Windows GNU Clippy 及版本](#实际验证--n3-数据库)，结果与上文一致。核对 [Release 最近一次运行](https://github.com/BevalZ/clipkeep/actions/runs/52320154918)、[最新公开版](https://github.com/BevalZ/clipkeep/releases/tag/v0.18.2)及 21 个远端标签，均与本次操作前一致。

本地品牌检查、前端构建、[六组浏览器回归](#n2-完成)与 `ui/checks/reliability.js` 通过。另按 [RELIABILITY.md](RELIABILITY.md#复现命令) 检查时，旧 `ui/checks/virtual-list.js` 使用已更名的搜索框并忽略分页参数，原脚本超时。只在临时副本中按当前控件、`offset/limit` 和分段滚动调整，验证 1,000 条的末项、设置返回、隐藏再显示、回顶和请求上限均通过。仓内 [history_location_smoke.py](ui/tests/history_location_smoke.py) 的 2,500 条双向分页原样通过。

从仓库根目录核对运行、版本和发布状态。桌面原包下载及逐轮复算见 [Windows 复现与核对](PERFORMANCE.md#windows-复现与核对)。

```sh
for rev in 8485f97 17be45c; do
  git diff --name-only a2a4d92 "$rev" -- native/src native/Cargo.toml native/Cargo.lock native/build.rs 'native/tauri*.json' ui
done
git diff 17be45c^ 17be45c -- native/tauri.conf.json
for run in 52418847645 52421089843 52421875825 52424664312 52425827581 52428641935 52430511948 52431626636 52433534676; do
  gh run view "$run" --json headBranch,headSha,conclusion,url,jobs --jq '[.headBranch,.headSha,.conclusion,.url, (.jobs[] | [.name,.conclusion])]'
done
gh run list --workflow ci.yml --branch main --limit 2
python3 scripts/release.py version --windows-only
gh run list --workflow release.yml --limit 1
gh release list --limit 1
```

本机原始记录在 `/tmp/clipferry-n3-win.n2yLiwSp/<run ID>/`，各次运行保留 `run.json`、`build.log`、`artifact-info.json`、原始 ZIP 与 `json/`。完整测量另有 `observations.csv`、`paired.json` 和独立复算的 `audit.txt`。预检 `52424664312/preflight-windows.zip` 仅有环境与预热，`52428641935/n3-windows-activation.zip` 是三组焦点诊断。上级目录保留 `rows-{before,after}.txt` 及 `closure/` 下的 `verify-local.log`、`virtual-result.log`、`browser-acceptance.log`。原包、逐轮数据及核对结果另汇总在同一临时根目录的 `N3-Windows-evidence.zip`。临时目录可能被清理。QA 脚本、探针补丁和工作流仅在独立分支。

### 实际验证 · C1

2026-12-28 UTC，产品基线 `396925f`。[搜索基准](native/core-tests/src/bin/storage_perf/search.rs) 在 `abd3f99` 加入，`c5c612d` 增加 201 轮写入复核和[小库回归检查](native/core-tests/tests/search_benchmark.rs)。Manjaro Linux x86_64、Xeon Platinum 8173M、tmpfs、Rust 1.101.0 release、SQLite 3.53.2。使用临时历史副本及独立临时索引，核对主库 schema 版本不变。C1 未改产品代码或用户数据库。

- [完整结果](PERFORMANCE.md#n3-c1--全文搜索评估)覆盖固定 10 万条、18 个场景，冷热各 21 次。搜 `00000017` 的产品完整页热 p50 / p95 为 **209.697 / 216.763 ms**。只取 ID 时扫描为 210.490 / 226.713 ms，unicode61 为 0.065 / 0.074 ms，trigram 为 2.005 / 2.063 ms。
- 每种索引各全量构建 21 次，中位数分别为 2.898 s 和 8.359 s。trigram 索引占历史库 48.5%，提交时索引和 WAL 共 380,762,336 字节。保存、备注、OCR 更新和删除各测 21 轮。trigram 新增文本 p95 为 5.951 ms，完整复跑为 5.937 ms。另运行五批 `--search-writes`，每批 201 轮，trigram 保存 p95 为 0.469～0.830 ms，有 21 / 1,005 次超过 1 ms，最慢 9.102 ms。
- [语义差异和明文风险](PERFORMANCE.md#c1-语义差异清单)包括 unicode61 漏掉 10 条数字子串、两种直接 MATCH 均漏两字中文。完整复跑的命中数、语义差异计数、回退项和文件大小一致。正词预选后仍须按原条件复核。常见词 `prefix` 首页 ID 查询热 p50 从 0.082 ms 增至 220.132 / 476.831 ms（unicode61 / trigram）。[G-C1 提案](PERFORMANCE.md#g-c1-门槛提案)中的扫描建议已采纳，数值门槛仍为提案。

从仓库根目录复现。格式、Clippy 和测试使用 Rust 1.100.1，Windows GNU 仅做静态检查。

```sh
cargo run --locked --release --manifest-path native/core-tests/Cargo.toml --bin storage_perf -- /tmp 100000 --search
cargo run --locked --release --manifest-path native/core-tests/Cargo.toml --bin storage_perf -- /tmp 100000 --search-writes
cargo test --locked --manifest-path native/core-tests/Cargo.toml --test search_benchmark
for manifest in native/core-tests/Cargo.toml native/Cargo.toml; do
  cargo fmt --manifest-path "$manifest" --all -- --check
  cargo clippy --manifest-path "$manifest" --locked --all-targets -- -D warnings
  cargo test --manifest-path "$manifest" --locked
done
cargo clippy --locked --manifest-path native/Cargo.toml --target x86_64-pc-windows-gnu --all-targets -- -D warnings
python3 scripts/release.py version --windows-only
```

两套格式检查和严格 Clippy、Windows GNU Clippy 均通过。核心 94 项、OCR 分页 4 项、基准回归 1 项、Linux 桌面 132 项通过，两套 Rust 测试有重叠。小库回归区分漏命中、多命中与回退，检查 201 轮模式及临时目录清理。版本及锁文件检查输出 `version=0.19.0`。

### 实际验证 · C2

2026-12-28 UTC，Linux x64，代码和回归 `ad1b3ee`。原查询与新实现使用相同的扩充版 [storage_perf](native/core-tests/src/bin/storage_perf.rs)。10 万条历史、1 万张保存文字的图片，`/ocr 票据` 偏移 9,997，热 p50 / p95 从 27.363 / 27.704 ms 降至 **9.149 / 9.432 ms**，新连接 10.653 / 11.121 ms。冷热各 21 次，达到 p50 ≤15 ms。空库、稀疏和低命中场景冷 p50 额外开销至多 0.099 ms。见 [前后对照、复现及 clip-5 提案](PERFORMANCE.md#n3-c2--图片文字分页)。

```sh
cargo run --locked --release --manifest-path native/core-tests/Cargo.toml --bin storage_perf -- /tmp 100000 --ocr
for manifest in native/core-tests/Cargo.toml native/Cargo.toml; do
  cargo fmt --manifest-path "$manifest" --all -- --check
  cargo clippy --manifest-path "$manifest" --locked --all-targets -- -D warnings
  cargo test --manifest-path "$manifest" --locked
done
cargo clippy --locked --manifest-path native/Cargo.toml --target x86_64-pc-windows-gnu --all-targets -- -D warnings
```

release 基准用 Rust 1.101.0，格式、严格 Clippy、测试用已配齐 Clippy 和 Windows GNU 目标的 Rust 1.100.1。核心 94 项、[OCR 分页](native/core-tests/tests/ocr_paging.rs) 4 项、Linux 桌面 132 项均通过。两套测试有重叠。Windows GNU 只做静态检查，未据此推断实机体验。

## N2 功能与界面验收清单

范围是 Windows 历史面板。依据 v0.17.0 的跨页筛选、v0.18.0 的图片文字入口、v0.18.2 的快速输入，以及当前搜索和空列表行为。每项在主分支独立提交，候选版保持 v0.19.0。未获发布授权。

| 顺序 | 使用缺口与价值 | 成本和风险 | 验收 |
| --- | --- | --- | --- |
| 1 | 深层筛选中按 Ctrl+数字可能取到全部历史的记录。修复后用户可以放心跨页操作，并用 Ctrl+F 快速改词。 | 小。异步旧请求、连按与焦点切换可能误粘贴。 | 跨过第 1,000 条仍按当前范围取第 1～9 条。切换视图或输入后丢弃迟到结果。 |
| 2 | 搜索无结果、读取失败和首次使用缺少区别。在收藏和分组可保留关键词扩大查找，读取失败可重试。 | 小。防止加载时误报为空或清理时扩大范围。 | 首次、空收藏、空分组、零匹配、失败和恢复分开验收，清理预览保持原有边界。 |
| 3 | 已输入关键词后难以再加图片、OCR 等前缀。增加键鼠共用的快速筛选入口。 | 中。须保留转义、排除词和已有筛选，避免误开启永久清理。 | [已通过](#n2-第-3-项--快速筛选)。340×380 浅深主题、键盘开关与焦点、组合及冲突条件、输入法模拟、清理边界均通过。 |

### N2 第 1 项 · 深层快捷键

使用 [浏览器用例](ui/tests/search_tools_smoke.py) 注入 1,210 条筛选匹配，旧版滚到底部按 Ctrl+3 时收到全部历史的 ID 3，正确值应为筛选内的 ID 1003。现在查询、收藏、分组三种范围各取回预期的第 3 条。Ctrl+9 等待读取时再次按键只查询一次，Ctrl+F 改词后迟到的记录不再触发粘贴。生产构建和焦点回归通过。

### N2 第 2 项 · 空结果与重试

[空状态](ui/src/components/EmptyHistory.vue)区分首次使用、暂停采集、空收藏、空分组、零匹配、查找中和读取失败。可保留搜索条件扩大到全部记录，或只清空搜索保留当前范围。读取失败保留重试入口，不显示误导性的零条计数。清理预览中没有扩大范围按钮。最小窗口 340×380 的[模拟回归](ui/tests/search_tools_smoke.py)、历史定位和剪贴板操作用例通过。

### N2 第 3 项 · 快速筛选

在 `8c66809` 上新增[快速筛选面板](ui/src/components/QuickFilters.vue)。点「筛选」或按 `Ctrl+Shift+F`，可切换图片、图片文字、文本、备注、链接、文本模板、收藏和置顶。方向键和 Tab 移动，Enter 或空格选择，Esc 返回原光标和选区。冲突时提示先移除哪个条件。开关菜单不换分组，应用后只查一次。

- **组合与焦点**　[浏览器回归](ui/tests/search_tools_smoke.py)在 340×380 浅深主题下检查八个选项均在窗口内。分组查询追加 `/ocr` 后，分组 ID 仍为 9，保留 `/STAR`、应用、大小、日期、排序、引号、排除词和精确匹配。验证重复别名、`//` 转义、标签和指令补全、点列表先关闭菜单、多选、隐藏及重命名保护。复现并修复长按 Enter 误粘贴、长按 Esc 清词和组词时点击按钮中断输入。
- **清理边界**　`clean`、`发票 /clean`、`/freq clean` 等原本的普通搜索不会被快速筛选转为清理。`//clean`、`"clean"`、`clean.png` 可正常筛选。上述用例没有请求清理预览或执行清理。原有零条和一条待删记录的预览均禁用入口，Esc 仍仅取消清理。
- **输入法**　Chromium 通过 `isComposing`、键值 229 和 CDP 输入法组合模拟。组词过程中按快捷键或直接点击入口都保留输入焦点，`piao` 可完成为「票」。尚未在 Windows 实机中文输入法下复核。

### N2 完成

三项均已在主分支独立实现。第 1、2 项为 `1bc514f`、`8c66809`，已通过[主分支 CI](https://github.com/BevalZ/clipkeep/actions/runs/52329219519)。第 3 项在 Linux x64、Node 22.23.5、Playwright 1.66.1、Chromium 161.0.8219.4 上通过以下检查，浏览器使用模拟 Tauri IPC。候选版仍为 v0.19.0，未改数据库、备份、局域网协议或 Android，未发布。下一步先测 N3 的 C2，之后再评估全文索引。

```sh
python3 scripts/check_brand.py
python3 scripts/release.py version --windows-only
npm --prefix ui run build
# 另开终端运行 npm --prefix ui run dev -- --host 127.0.0.1
for test in search_tools history_location clipboard_actions ocr upstream focus_ipc; do
  python3 "ui/tests/${test}_smoke.py" || exit 1
done
```

## N1 名称与二开来源

N1 验收时使用 v0.19.0 开发版。对外名称为「拾贴 ClipFerry」。[README](README.md) 和设置页说明桌面主体与 UI 源自 Fomovet/clipkeep，区分上游后续移植与本分支新增的 Android、互传、图片文字和历史功能。逐项保留原因见 [BRANDING.md](BRANDING.md)。

- **升级**　程序属性中的产品名和说明使用新名称，NSIS 继续沿用旧安装身份。Windows 自启动插件明确使用旧 Run 值，安装程序保留原目录和卸载键。发布包文件名继续匹配旧更新器。
- **兼容性**　数据目录、数据库 schema、备份标识和格式、Android 包名、图片 URI、局域网协议未改。导入导出共用备份标识与版本常量。
- **验收**　Linux x64 上运行 `python3 scripts/check_brand.py`、`python3 scripts/release.py version --windows-only`、Rust 格式和严格 Clippy（含 Windows GNU 目标）、94 项核心与 132 项桌面测试。覆盖旧库升级、便携历史和配对隔离、旧备份与 OCR 元数据往返、Android 兼容向量。前端类型检查、构建和五组浏览器回归通过，验证新旧项目链接、致谢和最小窗口宽度。
- **Windows 实测**　[独立 QA 分支](https://github.com/BevalZ/clipkeep/actions/runs/52325389187/job/161830432811)使用公开 v0.18.2 安装包，再原位安装 N1 候选包。核对了旧卸载键、唯一的已安装应用条目、安装后与便携程序的文件属性、自动重启、旧记录和新采集。此后把原有备份头标识提取为常量并补充断言。公开包的覆盖安装仍待实机复测。

## C0 发布复核

2026-12-28 在 Linux x64 复核时，[v0.18.1](https://github.com/BevalZ/clipkeep/releases/tag/v0.18.1) 已于 11:58:54 UTC 发布，[v0.18.2](https://github.com/BevalZ/clipkeep/releases/tag/v0.18.2) 于 14:59:42 UTC 发布。两版均为正式版，发布正文与各自标签内的发行说明一致。远端标签与主分支历史一致。v0.18.1 安装版和便携版的 SHA-256 分别为 `2dfc8e948536298cd9501d8743197298067c857bd413987093994b56bcbf1a22` 和 `ad3eaafe8e877dbbe285a177ce620d1932e5a4f86b54de7e353e09fde94a0f2d`。两版均从公开 URL 和 GitHub CLI 各下载三份文件，逐字节比对、严格校验和 Actions 构建比对都通过。未创建标签或触发发布。

```sh
git ls-remote origin refs/heads/main refs/tags/v0.18.1 refs/tags/v0.18.2
git merge-base --is-ancestor 'v0.18.1^{commit}' origin/main
gh release view v0.18.1 --json tagName,publishedAt,isDraft,isPrerelease,assets
gh run list --branch main --commit "$(git rev-parse 'v0.18.1^{commit}')"
verify_dir=$(mktemp -d) && (
  set -e
  gh release download v0.18.1 --dir "$verify_dir"
  cd "$verify_dir"
  sha256sum --strict -c SHA256SUMS
)
```

## v0.18.2 · Windows 快速搜索

- **问题复现**　v0.18.1 的早期键盘验收等到搜索框报告聚焦才输入，遗漏了前台切换期间的丢字。[旧版公开 EXE 补测](https://github.com/BevalZ/clipkeep/actions/runs/52317591462)改为按下 `Win+V` 后，只等面板可见且在前台就开始计时。152 次里有 66 次丢字或错序，包括 `/img` 变为 `img`。该轮用于测量基线，工作流成功只表示完成采样。
- **修复**　[Windows 激活](native/src/lib.rs)提前到显示面板之前，[前台切换](native/src/win.rs)优先使用正常激活，资源管理器重命名仍走不激活窗口的路径。[搜索框](ui/src/App.vue)在收起时换成空白输入框，显示时沿用同一控件，保留已输入的文字、光标和输入法组词。新词从第一条匹配记录开始，过期的启动状态不再覆盖后来的窗口事件。没有修改数据库、备份或局域网协议。
- **交付**　[标签 v0.18.2](https://github.com/BevalZ/clipkeep/tree/v0.18.2) 指向 `8f601db`。[主分支 CI](https://github.com/BevalZ/clipkeep/actions/runs/52318919495) 和 [Release](https://github.com/BevalZ/clipkeep/actions/runs/52320154918) 均通过，Windows 各通过 144 项 Rust 测试。公开链接与 GitHub CLI 下载的安装版、便携版及 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.18.2/SHA256SUMS) 逐字节一致。两个 EXE 均通过严格校验，并与 Actions 构建产物相同。
- **前端与原生回归**　[候选版 Windows 验收](https://github.com/BevalZ/clipkeep/actions/runs/52318301993)通过快速搜索、原生输入框、重命名模拟窗口、OCR 和剪贴板改写检查。本地通过 94 项核心测试、132 项 Linux 桌面测试和五组浏览器回归。以 Windows 换行符从标签重建前端，10 个 JS 和 CSS 文件都与公开 EXE 内的资源逐字节一致。使用内嵌资源模拟启动状态延迟返回，已输入的 `/img`、收起的面板和重命名保护均保持原状，未发起额外列表读取。

### v0.18.2 公开下载验收

- **快速输入**　[第一轮](https://github.com/BevalZ/clipkeep/actions/runs/52321060990)和[复测](https://github.com/BevalZ/clipkeep/actions/runs/52321715905)在 [Chromium](https://github.com/BevalZ/clipkeep/actions/runs/52321715905/job/161817894999) 和 [Edge](https://github.com/BevalZ/clipkeep/actions/runs/52321715905/job/161817894578) 每轮各通过 76 次，共 304 次。按 `Win+V` 后，面板可见且在前台就可开始输入，无需等搜索框聚焦。每轮含 28 次首次唤起、64 次不额外等待，两组有重叠。关闭后原输入框、光标与剪贴板均未变。另有 8 次先翻页再搜索，按回车都只粘贴第一条新结果一次。[测试脚本](https://github.com/BevalZ/clipkeep/blob/2a2db9272dd0b56461af60d71370e9812d497d63/native/tests/release_check.py)
- **安装升级**　[公开安装包从 v0.18.1 升级至 v0.18.2](https://github.com/BevalZ/clipkeep/actions/runs/52321715905/job/161817894962)后自动重启，旧记录的 ID、内容和更新时间都未变，能采集新文字，SQLite 完整性检查通过。
- **粘贴与焦点**　[浏览器](https://github.com/BevalZ/clipkeep/actions/runs/52321715905/job/161817894349)另通过 32 次纯键盘搜索。网页 12 次和[原生文字、OCR](https://github.com/BevalZ/clipkeep/actions/runs/52321715905/job/161817894790) 8 次剪贴板改写都取消粘贴，20 次对照和重试都成功。两个模拟重命名输入框保持焦点。首次验收中升级和网页任务分别在旧版采集与前台检查时中断，补齐就绪检查后五项作业全部通过。两轮使用同一公开 EXE。
- **边界**　输入法组词通过浏览器模拟，资源管理器重命名使用原生模拟控件。未覆盖真实中文输入法、实际资源管理器或面板进入前台前已经发送的按键。复测见 [Windows 焦点说明](native/tests/README.md)。

## v0.18.1 发布核验

- **正式版**　[标签 v0.18.1](https://github.com/BevalZ/clipkeep/tree/v0.18.1) 指向 `4d7ed8e`。[主分支 CI](https://github.com/BevalZ/clipkeep/actions/runs/52283691520) 和 [Release](https://github.com/BevalZ/clipkeep/actions/runs/52284653945) 均通过，Windows 各通过 144 项 Rust 测试。只发布了 Windows x64 安装版、便携版和 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.18.1/SHA256SUMS)。
- **下载**　已从公开链接和 GitHub CLI 分别重新下载全部文件。两份下载逐字节相同，大小和 SHA256 与发布页一致。两份 EXE 均通过严格校验，并与 Release 的 `release-windows-x64` 构建产物逐字节一致。
- **安装升级**　[Windows 实测](https://github.com/BevalZ/clipkeep/actions/runs/52291073872/job/161714521467) 使用两个公开安装包从 v0.18.0 升级到 v0.18.1。应用自动重启，保留旧记录、能采集新文字，SQLite 完整性检查通过。
- **文字和 OCR**　[公开便携版实测](https://github.com/BevalZ/clipkeep/actions/runs/52291073872/job/161714521854) 用键盘和鼠标操作预览，覆盖普通文字、重复复制相同文字和 OCR 修改稿。8 次改写均未发送 Ctrl+V，保留新剪贴板内容和原光标，重开面板显示取消提示。8 次对照均粘贴到原光标，另一个输入框保持原样。[验收脚本](https://github.com/BevalZ/clipkeep/blob/41b52a21373272f3708bff12bafae76dc8e836fc/native/tests/release_check.py)
- **图片、文件和删除**　[公开便携版补测](https://github.com/BevalZ/clipkeep/actions/runs/52292344092/job/161718714831) 中 4 次改写均取消、4 次对照各发出一次 Ctrl+V。分别开关图片文件选项，PNG 与 DIBV5 的 29,041 个像素和透明度都与原图一致。图片文件保留中文及表情文件名，TXT 与原文的 UTF-8 字节相同。「粘贴并删除」取消后保留原记录，重试成功后才删除。[验收脚本](https://github.com/BevalZ/clipkeep/blob/f60db5ee0199f17122d68a341ebbed5cf726a8b6/native/tests/release_check.py)
- **Chromium 和 Edge**　[双浏览器复测](https://github.com/BevalZ/clipkeep/actions/runs/52298519163/job/161739274145)覆盖普通文字、重复复制相同文字、两种图片选项、TXT 和「粘贴并删除」。每款浏览器各有 6 次改写和 6 次重试。改写后均保留外部复制，网页未收到 Ctrl+V 或粘贴事件，重开面板均有取消提示。每次重试各收到一次 Ctrl+V 和一次粘贴事件。多行输入框只替换选区，离线网页读到的 PNG、TXT 与原文件字节一致。[双浏览器脚本](https://github.com/BevalZ/clipkeep/blob/5edb9ca51e8239fae81226fa4f0a1e07021023d0/native/tests/release_check.py) · [此前的 Chromium 单独验收](https://github.com/BevalZ/clipkeep/actions/runs/52296844118/job/161733673464)及[对应脚本](https://github.com/BevalZ/clipkeep/blob/dcc3498cbd4174e6580c92af7c4bb3a11b8a5d2c/native/tests/release_check.py)
- **纯键盘搜索**　早期验收曾有一次唤起后未能输入 `/img`。[独立补测](https://github.com/BevalZ/clipkeep/actions/runs/52301521436/job/161749337793)从 Chromium 和 Edge 各唤起面板 16 次。搜索框报告聚焦后直接输入图片指令或文字，32 次都找到预期记录。按两次 Esc 返回，原输入框、光标和剪贴板均未变化。随后再次通过 12 次改写取消和 12 次粘贴重试。未复现此前的输入失败，未测试焦点就绪前的输入。[验收脚本](https://github.com/BevalZ/clipkeep/blob/24ca4db282e14d2c351357c6f1b4108decfc52ab/native/tests/release_check.py)

## v0.18.1 · Windows 粘贴前核对剪贴板

- **旧版问题**　用 [v0.18.0 公开便携版](https://github.com/BevalZ/clipkeep/actions/runs/52281285495)确认等待松开 Ctrl 期间发生另一次复制时，原输入框收到的是后来复制的内容。普通文字和 OCR 修改稿均可复现。
- **实现**　[Windows 写入](native/src/clipboard/paste.rs)在一次打开剪贴板期间提供所有格式，图片使用同一份数据生成 PNG、DIBV5 和可选的文件。实测[关闭剪贴板时系统可能增加序号](https://github.com/BevalZ/clipkeep/actions/runs/52281429662)。关闭后核对所属窗口与序号，[返回原输入框](native/src/lib.rs)后在发送 Ctrl+V 前再次核对。发生变化时取消按键和后续删除，保留外部复制。这个检查不控制其他应用收到按键后的读取时机。
- **复测**　[Windows 实测](https://github.com/BevalZ/clipkeep/actions/runs/52282978601)验证 10 次剪贴板改写均取消、7 次对照及重试均发送。另通过 44 次原生输入框和 60 次浏览器粘贴。[原生回归说明](native/tests/README.md)和[测试脚本](native/tests/paste_guard_regression.py)覆盖输入框、实际按键、模板光标、OCR、文件内容和重试。面板隐藏后收到的错误在下次打开时提示。未保存的 OCR 修改仍按原规则随面板隐藏而丢弃。
- **范围**　只改 Windows 桌面端。无新增依赖、数据库迁移、备份或局域网协议变更。Android 沿用 v0.15.0。

## 已完成的三个推荐项

- **v0.16.0 · 图片 OCR 预览与纠错**　Windows 本机识别，支持对照原图、纠错、选区复制与剪切、全文复制和粘贴。关闭预览或隐藏面板会丢弃未保存的修改。
- **v0.17.0 · 深层筛选分页**　搜索、收藏和分组能翻过第 1,000 条。列表最多保留 1,000 条，插入后按 ID 恢复，目标移出匹配范围时提示重新选择。[CI](https://github.com/BevalZ/clipkeep/actions/runs/52264510394) 和 [Release](https://github.com/BevalZ/clipkeep/actions/runs/52264527293) 通过，标签指向 `333b36d`，公开下载的安装版和便携版均通过严格校验并与 Actions 构建产物一致。
- **v0.18.0 · 主动保存图片文字**　「加入搜索」保存当前修改稿，普通搜索和 `/ocr` 可找回原图。「查看文字」可打开已保存内容，再点「更新文字」或「移出搜索」。识别、复制、粘贴不会触发保存。列表只返回标记，图片传送不附带保存的文字。原来基于 v0.15.0 的本地草稿 `ee1e71a` 已整合，无需再应用。

## 数据与验证

- [OCR](native/src/ocr.rs) 复核原图片、保存版本、输入边界和容量。[数据库](native/src/db.rs) 保持 schema 6，按图片 ID 关联 `image_ocr`。文字计入图片容量，撤销删除可恢复，永久清理随图删除。清理确认也复核保存的文字。
- [备份](native/src/backup.rs) 使用可选的 `meta.ocrText`，旧备份仍可导入。导入前显示包含图片文字的记录数。同图合并优先保留本机已有文字。明文备份仍可能包含已从本机移除的内容。
- v0.18.1 本地 94 项可移植核心测试、132 项 Linux 桌面测试、Rust 格式和严格 Clippy（含 Windows GNU 目标）、前端构建、五组浏览器回归均通过。用标签源码和 Windows 换行符重建前端，10 个 JS 和 CSS 文件都与公开 EXE 内的资源逐字节一致。
- 用 v0.17.0 与 v0.18.0 的实际存储代码交替打开临时数据库，旧版删除图片后新版重新打开，容量与引用一致，SQLite 完整性检查通过。
- [基准](PERFORMANCE.md) 覆盖 10 万条历史中的空筛选、100 张和 1 万张含文字图片。浏览器用例在 [ocr_smoke.py](ui/tests/ocr_smoke.py)，真实 Windows OCR 与输入框回归步骤见 [原生测试说明](native/tests/README.md)。

## v0.18.0 发布核验

- **正式版已发布**　[标签 v0.18.0](https://github.com/BevalZ/clipkeep/tree/v0.18.0) 指向 `f616c16`。[主分支 CI](https://github.com/BevalZ/clipkeep/actions/runs/52269144454) 和 [Release](https://github.com/BevalZ/clipkeep/actions/runs/52270236153) 均通过。公开下载的安装版和便携版通过了 `SHA256SUMS` 严格校验，均与 Actions 构建产物逐字节一致。
- **安装升级**　[Windows 实测](https://github.com/BevalZ/clipkeep/actions/runs/52273712733/job/161656704129) 用 v0.17.0 安装版采集文字，再升级至 v0.18.0。应用自动重启，旧记录保留，新图片文字表为空，SQLite 完整性检查通过。
- **便携版**　[首次验收](https://github.com/BevalZ/clipkeep/actions/runs/52273712733/job/161656704619) 和 [键盘与鼠标复测](https://github.com/BevalZ/clipkeep/actions/runs/52274363378/job/161658852424) 使用公开 EXE、合成图片和 Windows 英语 OCR。重启后用中文关键词和 `/ocr` 找回原图。更新、移除并再次重启后，旧词搜不到，原 PNG 的 SHA256 不变。两轮合计 15 次粘贴均到达原光标，未改写另一输入框。
- **焦点回归**　早期测试通过 UI Automation 调用按钮时曾遇到 Windows 拒绝激活原窗口，两个输入框均未改写。[验收脚本](https://github.com/BevalZ/clipkeep/blob/c4b7af247feb37b626f4c6291b6f79ad571ad423/native/tests/release_check.py) 改用按键和鼠标操作，辅助功能接口只用于观察控件。两次 `Esc` 后要分别确认已经返回原图和搜索框，OCR 编辑器也会报告文本框焦点。
- **备份兼容性**　用两版的存储与备份源码反复导入、导出 260 条测试记录（含 130 张图片）。v0.18.0 能读取旧备份，并在新版往返中完整保留 65 份已保存的图片文字。v0.17.0 会忽略 `meta.ocrText`，用它重新导出的备份缺少图片文字。请保留新版原始备份。

## 续接

当前版本及发布进度见[页首](#拾贴-clipferry-项目交接)。不要重复发布或移动已有标签。下列命令用于复核 Windows v0.20.0。

```sh
version=0.20.0
run=52790025339
git status --short --branch
git ls-remote origin refs/heads/main "refs/tags/v$version"
gh run list --branch main --limit 5
gh run view "$run" --json headSha,conclusion,jobs,url
gh run list --branch main --commit "$(git rev-parse "v$version^{commit}")"
gh release view "v$version" --json url,tagName,isDraft,isPrerelease,assets
verify_dir=$(mktemp -d) && (
  set -e
  gh release download "v$version" --dir "$verify_dir"
  (cd "$verify_dir" && sha256sum --strict -c SHA256SUMS)
  gh run download "$run" --name release-windows-x64 --dir "$verify_dir/build"
  for kind in setup portable; do
    file="clipkeep-$version-windows-x64-$kind.exe"
    cmp "$verify_dir/$file" "$verify_dir/build/$file"
  done
)
```

复核 v0.19.1 时使用 `version=0.19.1` 和 `run=52472545047`。复核 v0.19.0 时改用 `version=0.19.0` 和 `run=52457348903`。下载中断可在新的临时目录重试。Actions 构建产物有保留期限，过期后仍可用公开下载和 `SHA256SUMS` 复核。下次发布应先更新版本和发布说明。仅发布 Windows 时，用 `python3 scripts/release.py version --windows-only` 核对版本及锁文件。
