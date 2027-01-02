# ClipFerry 本机 MCP 服务设计

**内部只读试点，本轮协议修复未发布。** [六项授权](#六项授权)均选 A。Windows、Linux 和 macOS 桌面的开关默认关闭。Android 无 MCP 服务。初装不创建端点，不授权任何客户端。只有 `history_read_selected` 已注册。MCP 不读当前剪贴板，不写入、不整理、不联网，也不转发桌面命令。[审计基线](https://github.com/BevalZ/clipkeep/tree/58f54041b33b3cfd2cdccf12aa589514915f527e)与[本轮验收](#windows-本机管道与-unix-回归)分别记录设计起点和实测范围。

## 安装与调用路径

1. 仅在隔离资料中试用。先核验接收程序、模型和插件都只在本机处理。无法确认时保持关闭。公开 v0.25.0 Linux deb 含旧桥。真实客户端回归使用本轮内部构建的桌面与配套桥。
2. 在「设置 → 隐私」显式开启「本机 AI 接入（MCP）」。在历史列表逐条选中文本，点击「提供给本机 MCP」。桌面只记录所选条目的内部编号和内容版本。重选会撤销旧确认，重启后须重新手选。
3. 客户端在本机直接启动独立的 [stdio 桥](native/src/bin/clipferry-mcp.rs)。使用桥程序的绝对路径。Linux、macOS 另指定套接字的绝对路径，Windows 只传 `--stdio`。桥不启动第二个桌面实例，不直接打开数据库或系统剪贴板。
4. 保持桌面面板可见，每次申请读取都要在面板选择「仅允许这一次」。确认框显示条数，默认聚焦「拒绝」。按 Esc、隐藏面板、拒绝、确认超时或关闭 MCP 均不能批准读取。关闭开关使已有会话、选集和待确认请求失效。
5. [桌面读取](native/src/mcp_history.rs)只用独立的只读连接，在一次快照内核对所选正文和内容版本。敏感、待删除、缺失、超限或已修改的条目会让整次返回失败。读取前后都要核验授权。已经交出的文字无法收回。

### 传输与身份

- [Unix 本地传输](native/src/mcp/unix.rs)使用数据目录下的 `mcp/clipferry.sock`。目录权限 `0700`，套接字权限 `0600`。Linux 通过 `SO_PEERCRED`、macOS 通过 `getpeereid` 核对两端的有效用户，随后由[桌面会话](native/src/mcp_session.rs)发起连接挑战，每条请求检查会话。没有 TCP 监听，不复用 LAN。
- [Windows 本地传输](native/src/mcp/windows.rs)只允许本机命名管道。按[登录 SID 限制访问](https://learn.microsoft.com/en-us/windows/win32/ipc/named-pipe-security-and-access-rights)，两端从系统取得对方的进程与会话，核对用户、登录 SID、会话号及程序目录。桌面仅接受同目录的 `clipferry-mcp.exe`。客户端不接受管道名或资料路径参数。
- Windows 桥沿用桌面的 `portable.flag` 规则。管道名由程序和资料目录、用户与登录会话及每次开启的新随机值决定。启用时在本机资料目录独占新建 `.clipferry-mcp-*`，仅存 16 字节的临时寻址信息。关闭时随句柄释放。已有同名文件时桌面拒绝启用。找不到对应标记或无法确认身份时桥拒绝连接。没有跨资料回退。
- 桌面在同一次设置更新中启停监听。关闭时清空选集、待批请求和已批准但尚未取用的授权。每条连接还需检查接入时的监听是否仍有效。旧连接即使延迟到重开后才开始握手，也不会得到新的会话。
- 同用户核验无法证明具体客户端的来源或离线策略。确认框提示客户端可能继续处理数据。尚未验证程序签名、登录会话切换、锁屏自动撤权或第三方客户端断网。只用合成文本做内部验证。
- [协议解析器](native/src/mcp.rs)接受每行一条 UTF-8 JSON-RPC 2.0 消息。按[握手流程](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle)发送含 `protocolVersion`、`capabilities`、`clientInfo` 的 `initialize`。支持 `2025-11-25` 和 `2025-06-18`，其他请求版本回复 `2025-11-25`，由客户端决定是否继续。随后发送无 ID 的 `notifications/initialized`，不要等回复。支持 `ping`、`tools/list` 和只读 `tools/call`。客户端声明不参与授权。
- 空参数或省略参数的旧 `initialize` 保留原标识 `2026-07-28`、免初始化通知、原始 `result.items` 和原错误行为。此标识仅用于兼容。尚未实现[无状态协议](https://modelcontextprotocol.io/specification/2026-07-28/changelog)，`server/discover` 探测返回 `-32601`，可在同一连接改用握手。
- 协商后按[工具结果规范](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)返回 `isError: false`、`structuredContent.items` 和包含同一 JSON 的单个文本块。清单声明输入、输出 schema 和只读标记。无选集、拒绝、超时、版本失效、敏感及序列化后超限均整批返回 `isError: true` 与固定文本 `mcp_unavailable`，不含结构化正文。未完成握手及会话撤权分别返回 `-32000 not_initialized`、`-32000 mcp_unavailable`。解析、请求、方法、参数错误分别用 `-32700`、`-32600`、`-32601`、`-32602`。未知工具或非法参数不转发，协商后可继续调用。无端点时桥退出 3，输入帧超限或不完整退出 2。
- 试点上限为手选 20 条、每次按手选顺序取前 1 至 10 条，省略 `limit` 时取至多 10 条。单条正文最多 8 KiB，单行协议内容最多 64 KiB，确认窗口为 60 秒。只返回随机 `itemRef` 与纯文本 `text`。无搜索、分页、二次按引用取值或自动续权。

### 客户端配置示例

以下两段仅用于审查配置格式。示例的程序位置是占位路径，套接字路径应按设置页显示的数据目录拼接。配置本身不授予权限。

[VS Code 用户级 `mcp.json`](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)

```json
{
	"servers": {
		"clipferry": {
			"type": "stdio",
			"command": "/Applications/ClipFerry/clipferry-mcp",
			"args": ["--stdio", "--socket", "/Users/you/Library/Application Support/com.clipkeep.clipboard/mcp/clipferry.sock"]
		}
	}
}
```

[Claude Desktop 的 `claude_desktop_config.json`](https://modelcontextprotocol.io/docs/2026-07-28/develop/connect-local-servers)

```json
{
	"mcpServers": {
		"clipferry": {
			"command": "/Applications/ClipFerry/clipferry-mcp",
			"args": ["--stdio", "--socket", "/Users/you/Library/Application Support/com.clipkeep.clipboard/mcp/clipferry.sock"]
		}
	}
}
```

移除时先关闭 ClipFerry 的 MCP 开关，再从客户端删除条目并退出子进程。内部 Windows 构建使用同目录的桥，启动参数只有 `--stdio`。安装版和便携版的分发验收见 [P0-5](SPEC.md#52-桌面适配与-mcp)。

## 功能和字段清单

[ai-coverage.json](ai-coverage.json) 按操作族记录入口、字段、平台、授权、限制、公开失败码和相关测试。执行 `npm --prefix ui ci` 后可运行以下检查。

```sh
node scripts/check_ai_coverage.mjs --self-test
node scripts/check_ai_coverage.mjs --json > /tmp/clipferry-coverage.json
```

- `operations` 通过 `entries` 关联调用签名。桌面 API 自动关联同名 IPC 的 Rust 注册项，辅助函数和重载归入所属操作。通过 `fields` 引用整个记录或具体字段。展开报告中的每个字段可按 `operations` 回查所有操作约束。平台表示源码适用范围，安装验证另计。
- 功能数按操作族去重。字段数按记录和字段路径去重，含嵌套属性、备份、界面状态和协议元数据。相同拼写跨模型分别计入。命令参数、未注册提案的拟议字段另列，不计入现有数据字段。仅 `SelectedText.itemRef`、`SelectedText.text` 可经逐次批准交给客户端。凭据与内部摘要单列禁止。
- CI 对照 TypeScript 语法树、Rust 注册表和工具声明、Android 两个类的方法及记录声明。增加入口、参数、字段或修改签名后用 `--observed` 查看差异，逐项审核归类。检查器不运行应用，无法推断现有函数内部新加的业务分支。相关测试文件不代表该版本已在真机通过。

## 工具契约

**只有首行已实现。** 其余行保留为设计备选，均未授权、未注册。下面的扩展设计与验收目标不代表已交付能力。

| 拟议工具与输入 | 单独权限 | 允许的结果与限制 |
|---|---|---|
| `history_read_selected(limit?)` | `history.text` | 读取用户在桌面手选的合格文本，每次调用都弹出本机确认。返回不透明 `itemRef` 与正文。拒绝图片、敏感内容、备注、OCR、来源、时间和全库计数 |
| `history_search(query, limit, cursor?)` | `history.search` | 仅在用户明确允许搜索正文的选集内做字面子串匹配。只回命中引用。搜索本身可推知内容，不能从列表权限继承。拒绝空查询和跨字段指令 |
| `history_get_text(itemRef)` | `history.text` | 单条正文另行确认，重新检查原记录仍可见且版本一致。只返回纯文本，不展开模板 |
| `clipboard_read_text()` | `clipboard.read` | 读取一次当前纯文本，独立于历史权限。先获读取许可，再由用户在本机确认实际待分享文本。期间剪贴板变化则取消 |
| `clipboard_write_text(text, operationId)` | `clipboard.write` | 用户逐次核对待写内容后覆盖系统剪贴板。只回状态，不读回旧正文、不模拟粘贴、不新增历史或触发局域网发送。确认期间剪贴板变化则取消。无法核对变更或隔离写回事件时禁用 |
| `groups_list(limit, cursor?)` | `groups.list` | 只返回用户选定且已过滤的分组名和 `groupRef`。不返回成员、数量和其他组名 |
| `history_set_pinned(itemRef, pinned, operationId)` | `history.pin` | 用户确认目标和布尔值，设置指定状态。重复请求不反转、不刷新置顶时间。取消置顶可能影响清理保护，须在确认框提示 |
| `history_set_group(itemRef, groupRef, operationId)` | `history.group` | 仅移动单条到已选现有组，确认原组和目标组。记录有额外分组、原组不在授权范围或目标失效就拒绝。禁止清空分组和批量操作 |

首批排除图片、文件路径、备注、OCR、模板展开、自动监听和订阅、删除与清空、导入导出、修改设置、建删改组、局域网收发、模拟输入、任意 SQL、命令执行及通用 IPC 转发。不暴露全库资源或后台推送。工具的只读标注仅供客户端展示。

### 引用、限额和失败语义

- 选集是用户在桌面逐条圈定的快照。批准某组不自动批准组内正文或未来新增记录。`itemRef`、`groupRef` 和游标由桌面生成并限定到调用方、选集、记录版本和查询条件。引用只用于定位，后续每次操作都要重新检查对应权限。修改、待删除、过期、移出范围或切换资料目录后旧引用失效。
- 试点实际限额见[传输与身份](#传输与身份)。每连接串行处理。查询长度、每分钟调用次数和拒绝后的冷却策略仍属扩展设计。
- 固定输入和输出 schema，拒绝额外字段、重复键、错误类型、越界数值和非法编码。结果使用固定字段承载不可信文本。格式错误按协议返回，业务拒绝返回脱敏的工具错误。拒绝、无权限、敏感或不存在的对象对客户端统一为不可用。禁止回显输入、堆栈、路径和匹配条数。
- 写入和整理必须绑定一次性确认。桌面按授权、工具、规范化参数和 `operationId` 核对重复调用，相同请求只回应原状态，复用标识但改参数则拒绝。取消或超时后阻止尚未提交的操作。已写入但应答丢失时报告结果待核对，不自动重试。进程重启后旧授权无效，重新确认前不得再次执行。

## 与桌面数据层的关系

保留现有 WebView → [Tauri 命令](ui/src/api.ts#L216-L217)路径。MCP 只调用新增的、带授权检查的 Rust 服务方法，在桌面进程复用 [Core](native/src/lib.rs#L110-L126)。不扩大 [WebView 权限](native/capabilities/default.json)，不让桥接程序传入命令名、数据库位置或可执行代码。首批不改 schema，也不复制全文索引。

| 现有代码 | 适配要求 |
|---|---|
| [历史快照与取消](native/src/history.rs#L8-L76)、[列表命令](native/src/lib.rs#L478-L505)、[文本读取](native/src/db.rs#L1510-L1517) | 在只读快照内先限定选集，再对完整文本过滤、匹配、排序和分页。沿用 [历史排序](native/src/db.rs#L18-L56)，不返回桌面 `Clip` 结构，不让现有搜索语法查到备注或 OCR。读请求使用内部独立编号，取消不能影响 UI。[缺少只读连接时拒绝启动监听](native/src/mcp_session.rs#L21-L28)，避免占用共享写连接 |
| [敏感识别](native/src/search.rs#L547-L605)、[列表遮罩](native/src/lib.rs#L525-L546)、[采集设置](native/src/settings.rs#L153-L173) | 桌面列表会检查预览和备注，不能据此判定正文安全。MCP 在桌面端独立检查完整内容，不能继承桌面开关的宽松默认值。禁止客户端关闭过滤 |
| [剪贴板保护](native/src/clipboard.rs#L393-L424)、[忽略一次与暂停](native/src/clipboard.rs#L55-L91) | 对系统剪贴板重新核对当前所有者、保护标记和变更序号。直接检查暂停状态和 `SKIP_NEXT`，不消费跳过标记。不能把模板读取或上一次历史记录当作当前值。平台不能可靠验证时关闭实时读取 |
| [写回抑制](native/src/clipboard.rs#L95-L144)、[本机采集与自动发送](native/src/lib.rs#L363-L403)、[复制与回贴](native/src/lib.rs#L1887-L1889) | 当前按内容摘要抑制回声约 2 秒，迟到回声仍可能落库并进入发送队列。写工具需要可验证的本次写入标识和采集侧隔离。不调用 `copy_clip`、`transfer_clip` 或 `on_local_copy`。不得影响窗口、使用次数、其他正常复制或 LAN。无法证明隔离时不提供写工具 |
| [置顶与分组](native/src/db.rs#L1649-L1663)、[批处理](native/src/db.rs#L1691-L1738)、[变更通知](native/src/lib.rs#L925-L945) | 现有 `toggle_pinned` 会翻转，`set_group` 会删除额外分组。独立授权后在写事务内重检对象、版本、目标组和清理保护，按目标状态执行单条条件更新。无变化不写，成功提交后只发一次 `clips-changed`。等待人确认时不持有数据库锁 |

## 隐私、授权与审计

**敏感内容。** 对正文、拟写文本、组名和查询词检查完整值。拒绝系统标记的保密内容、忽略应用的记录、配对码、疑似验证码、密钥、令牌和其他命中敏感规则的文本。来源或保护状态无法按策略确认时拒绝。被过滤记录不得出现在匹配、分页、游标和错误里。对暂停采集或忽略下一次复制的状态，建议暂时拒绝所有数据操作。规则存在误报与漏报，保留本机逐条预览和取消，不提供强制放行参数。

**不可信内容。** 剪贴板和历史可能含诱导模型越权的指令。按[提示注入防护建议](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)把结果作为数据返回，禁止自动执行、跟随链接或用返回内容扩大权限。将读出的文字写回仍是新的写请求，必须重新确认。确认界面用纯文本显示内容、控制字符及实际影响，不执行富文本。

**审计。** 参考 [MCP 本地服务安全建议](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices)与 [OWASP 日志建议](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)。只记录时间、临时连接代号、工具枚举、权限类别、批准或拒绝、结果码和撤销事件。禁止正文、原始参数、查询、组名、路径、稳定记录 ID、摘要、凭据或客户端自报字符串进入审计、标准错误和崩溃报告。审计仅本机可见，不进入备份或 LAN。审计不可用时拒绝新操作，已发生的写入不得因日志失败重做。

### 六项授权

以下六项已全部选择 A，并作为当前实现约束。除设置页显式启用外，MCP 仍关闭且不给任何客户端权限。

| 决策 | A | B | 建议及代价 |
|---|---|---|---|
| 读取范围 | **已选 A：仅手选历史文本** | 未启用当前剪贴板读取 | 仅返回已批准选集的引用和纯文本，搜索与按引用读取未开放 |
| 授权时长 | **已选 A：每次操作单独确认** | 不提供限时批量授权 | 每次调用绑定一次桌面确认 |
| 写入 | **已选 A：不提供写工具** | `clipboard_write_text` 不注册 | 不实现剪贴板写入、自动粘贴或转发 |
| 整理 | **已选 A：不提供置顶与分组工具** | 整理工具不注册 | 不实现置顶、分组、移动和批量操作 |
| 接收客户端 | **已选 A：仅核验本机且不出机的客户端** | 不允许联网客户端 | 不开放 TCP 或远程 MCP 端口 |
| 审计留存 | **已选 A：内存最近 100 条，退出清空** | 不写审计文件 | 审计只保存时间、工具、授权结果和脱敏结果码，不保存正文、参数或客户端自报字符串 |

## 试点验收

| 小步 | 交付范围 | 定向验证 |
|---|---|---|
| MCP-1 | 六项授权与 [broker](native/src/mcp.rs) | 默认拒绝，未核验的连接不能读取，内存审计只保留最近 100 条 |
| MCP-2 | 平台与设置 | 不支持的平台忽略旧开关。未启用时无确认监听，启动失败时保持关闭 |
| MCP-3 | [手选历史](native/src/mcp_history.rs) | 正文末尾的敏感标记、确认后编辑、换选、待删除和超限均整批拒绝，成功结果无备注及未选正文 |
| MCP-4 | 本机传输与确认 | Unix 套接字核对权限和同用户身份。Windows 管道核对双端身份和资料隔离。同一连接逐次批准或拒绝，过期及撤权后拒绝 |
| MCP-5 | 配置示例 | 两段 JSON 按示例解析，未更改实际客户端配置 |
| MCP-6 | [stdio 冒烟](native/tests/mcp_stdio_smoke.py) | 独立桥接程序对接合成服务，覆盖未启动、握手、三类请求、非法工具和超限消息。桌面端另用合成客户端验证 |

### Linux 隔离客户端回归

2027-01-02 UTC，用 [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk) 1.30.0 的 `ClientSession` 和 `stdio_client` 启动随包桥。[脚本](native/tests/mcp-client-smoke.sh)创建临时 HOME、XDG、D-Bus、独立 Xvfb 和只含回环接口的网络命名空间。[X11 适配器](native/tests/mcp_desktop_x11.py)用 AT-SPI 操作真实 WebKit 控件，使用 xdotool 选择记录。只在隔离显示中用 xclip 放入两条合成文本，先断言空库，再以只读连接比较调用前后和重启后的两行全部列。未连接个人资料、实际模型或第三方宿主。

| 操作 | 结果 |
| --- | --- |
| 基线 v0.25.0 Linux x64 deb，校验 `SHA256SUMS` 后解包 | 空参数旧流程通过。相同 SDK 的标准初始化复现桥报 `invalid message`，SDK 报 `Connection closed` |
| 内部调试 deb，默认关闭 → 设置页启用 | 关闭时无套接字，桥退出 3，stdout 为空。启用后目录 0700、套接字 0600 |
| 初始化、通知、发现 | 协商到 `2025-11-25`，无需读取通知回复。仅发现 `history_read_selected`，输入上限 10，有只读标记和输出 schema |
| 空选集、未开放的 `history_search`、伪批准参数 | 空选集返回 `isError=true` 和 `mcp_unavailable`。后两者均为 `-32602 invalid_params`，同一会话仍可使用 |
| 两条中手选一条 → 批准 | SDK 校验输出。单个文本块的 JSON 与结构化结果一致，记录仅含 `itemRef` 与 `text`。未选文本不出现 |
| 同会话拒绝、真实等待 60.14 秒超时、再批准 | 拒绝和超时均返回 `isError=true`、`mcp_unavailable`，无结构化正文。过期弹窗消失，再次申请重新确认，引用不同 |
| 关闭开关再打开 | 套接字移除期间新桥退出 3。重开前旧会话列工具及重开后旧会话读工具均返回 `-32000 mcp_unavailable`。新会话无选集，重新手选并批准可读 |
| 退出重启、关闭、清理 | 保留已开启的偏好，选集和批准清空。两条记录未变。最后关闭，桥退出 3，临时资料随脚本退出清除 |

内部包使用 `tauri/custom-protocol` 和调试构建，保持原应用版本。解包后用 `cmp` 核对桌面与桥均和构建输出相同。包 SHA-256 为 `1a97bff3651d3cf4272bf8fae0491327bcc7c48d26744b79adc2017b404cd466`，与公开 deb 的 `a509e2f7bdd4da9e55df9d47db243b59ff8ec6a3c764261c2d60cd47a5ffa057` 区分。这次解包检查未改系统安装及客户端配置。后续实包结果见下节。

复跑需 Linux 的用户和网络命名空间、Xvfb、xauth、xfwm4、D-Bus、AT-SPI、xdotool、xclip，以及能导入 PyGObject 和 `mcp==1.30.0` 的独立 Python 环境。传入同一目录下含 `clipferry-mcp` 的应用路径，测试约一分多钟。

```sh
cargo test --manifest-path native/Cargo.toml --locked --features tauri/custom-protocol --lib mcp
python3 native/tests/mcp_stdio_smoke.py /path/to/usr/bin/clipferry-mcp
bash native/tests/mcp-client-smoke.sh /path/to/usr/bin/clipkeep
```

### Linux 安装、移除与重装

2027-01-02 UTC，[实包作业](https://github.com/BevalZ/clipkeep/actions/runs/53345310259/job/165207101702)用 [`08102f0`](https://github.com/BevalZ/clipkeep/commit/08102f0a7f17ed2be984ba885aae7fb23811e6e6) 在 Ubuntu 24.04.5 x64 构建两个内部包。两份 stdio 桥各通过 9 项检查。[首轮](https://github.com/BevalZ/clipkeep/actions/runs/53344202837)的 deb 在 WebKitGTK 2.52.6 上因 EGL 初始化失败退出。[修复](native/src/linux_rendering.rs)将跳过驱动发现限制在显式软件渲染的系统 WebKitGTK 2.54 X11 会话，并排除 AppImage 和自定义驱动配置。

| 包型 | 本次内部包 SHA-256 | 实际运行路径 |
| --- | --- | --- |
| deb | `401888a2af5ae487e6752382836912f4fca9b996664cf415996c6a61a1c56ce2` | dpkg 安装，核对桌面快捷方式和 `/usr/bin/{clipkeep,clipferry-mcp}` 与包内文件一致 |
| AppImage | `afa80149814c78b6c8479f0ac72b1ec07737c988e99807a5c8530611cc49cd89` | 直接运行副本，核对 FUSE 挂载、`APPDIR` 和挂载内 `usr/bin` 的桌面程序与桥。退出后确认卸载挂载点 |

[验收脚本](native/tests/linux-mcp-packages.sh)按包型分配新账号，各用隔离 X11、仅回环的网络和 Python MCP SDK 1.30.0。两包均通过 [R1 至 R6、R8](SPEC.md#4-只读验收用例)。

- 初始关闭，启用后目录与套接字权限分别为 0700、0600。两种协议版本和旧握手通过。批准只返回两条合成记录中的手选项。拒绝、超时（各 60.08 秒）、撤权和重启均未复用批准，两条记录逐列不变。
- 每包分别移除两次。deb 经 dpkg 移除并逐文件核对，AppImage 删除副本。未留应用或桥进程、套接字及自启项。每次移除后设置文件与数据库摘要不变。沿用资料重装后开关仍关闭，重新启用时无选集，手选后可拒绝。

只验证了上述内部候选包和同版本重装。未验跨版本回退、锁屏、换用户或第三方宿主。扩大读取范围、引入写入、整理或联网之前须另行决策。

### Windows 本机管道与 Unix 回归

2027-01-02 UTC，P0-4 沿用[六项授权](#六项授权)和 [R1 至 R7](SPEC.md#4-只读验收用例)。[桌面会话](native/src/mcp_session.rs)统一处理挑战、协商、逐次批准与撤权。[Windows 管道](native/src/mcp/windows.rs)和 [Unix 套接字](native/src/mcp/unix.rs)各自核验对端。

**Windows 实窗 R1 至 R6**　[`a5f393d` 首次完整通过](https://github.com/BevalZ/clipkeep/actions/runs/53352148055/job/165228942226)，[`55ace19` 补验同登录非桥进程](https://github.com/BevalZ/clipkeep/actions/runs/53353614473/job/165233652999)。后者在一次性 Windows Server 2025 x64 上使用 WebView2、空的便携资料目录和 Python MCP SDK 1.30.0。桌面、桥和本地客户端已阻止出站。两项 SHA-256 只标识该次调试构建。

| 程序 | SHA-256 |
| --- | --- |
| `clipkeep.exe` | `6bf88149c843b80dd9640de51e6d16709951fbf205f0d1f1dbf21a02b3530806` |
| `clipferry-mcp.exe` | `d75ffbdf3a98e41b30baa8df9ce4d8b723e78f7718b0a1ca6c04b9e94fce7515` |

- 默认无端点，桥退出 3，标准输出为空。首次开启与重开时分别建临时普通账号并独立登录。使用当前管道名，两次均在打开时收到 `ERROR_ACCESS_DENIED`。同一登录下的 Python 进程两次均能打开，桌面在发出挑战前断开。配套桥随后正常连接。
- 两种协议版本均要求初始化通知，且只发现只读工具。空选集不返回正文。未开放工具和伪批准参数均报 `-32602`。两条合成文本只手选一条，三次标准批准均只得到选中项的 `itemRef` 和 `text`。拒绝与等待 60.06 秒均收到 `mcp_unavailable`，过期后重新批准的引用不同。旧握手另行批准一次。
- 关闭后新桥退出 3，旧会话在关闭和重开后均报 `-32000`。新连接和重启后都没有选集。重启保留开关，最后显式关闭。只读连接核对两行全部列，调用前后及重启后均一致。两次托盘退出均记有 WebView2 窗口类注销错误 1412，进程退出码均为 0，寻址标记均消失。
- 真实跨账号登录同时改变用户与登录身份。下列双端单测逐项区分用户 SID、登录 SID 和会话号。尚未做同一账号在两个交互会话间切换、锁屏或安装包验证。

**Windows 单测**　[`55ace19` 的 Windows 作业](https://github.com/BevalZ/clipkeep/actions/runs/53353612156/job/165233638845)中 `cargo test --locked` 通过 210 项，失败 0 项，忽略 1 项旧版 Android 互通测试。格式和 Clippy 均通过。

- 在同一真实管道的两端分别改变预期用户 SID、登录 SID、会话号，六次均在挑战前返回 `PermissionDenied`。两端恢复正确身份后均通过。
- 复制寻址内容不能跨资料连接。同一登录下两个临时资料目录同时监听，反序连接，各自只收到对应的测试字节。关闭 A 后不能新连 A，B 的寻址标记未变，原连接和新连接仍可用。关闭后标记消失，重开时换名。
- 选集 0、21 条拒绝，20 条按手选顺序取前 10 条。省略 `limit`、传 1 或 10 均通过，0 和 11 拒绝。8 KiB 多字节正文和 64 KiB 加换行的帧恰好通过。正文超限、含敏感尾部或待删项、批准后修改或换选均没有部分返回。序列化超限后同一连接仍可列工具。
- `b693dd0` 将监听启停和设置写入串行化。绑定失败时设置和运行状态回到关闭。关闭再启用后，旧监听接入但尚未握手的连接收不到挑战，旧请求不可批准，已取出的授权不可读，新会话没有选集。

**Linux 回归**　[`2d0d3cf` 首次复验](https://github.com/BevalZ/clipkeep/actions/runs/53349162168)和 [`b693dd0` 启停修复后复验](https://github.com/BevalZ/clipkeep/actions/runs/53350695954/job/165224286593)均通过。在 Ubuntu 24.04.5 x64 上，deb 和挂载的 AppImage 各通过 9 项 stdio、离线 SDK、重启、移除与重装。后一轮两包均在 60.08 秒超时，清理后两条记录不变。在 `55ace19` 上按 [SPEC §3](SPEC.md#3-可运行的检查) 复跑，Linux 本机 27 项定向测试、9 项 stdio 通过，隔离 X11 超时 60.15 秒。旧会话在关闭、重开后均收到 `-32000`，重启后选集清空，两条合成记录逐列不变。

**macOS 握手回归**　[`47ad782` 的 Apple Silicon 作业](https://github.com/BevalZ/clipkeep/actions/runs/53347891180/job/165215328798)在旧握手和协商握手发送挑战响应时均报 `BrokenPipe`。[`2d0d3cf`](https://github.com/BevalZ/clipkeep/commit/2d0d3cfaf265a90821af22d08f79dda381e429bf) 保留监听轮询，将接入后的会话恢复为阻塞读取。

- 在 `55ace19` 的隔离 Linux 副本中，接入后先设置非阻塞，客户端收到挑战后等待 20 毫秒再答复。去掉恢复阻塞的语句时，两处均复现 `BrokenPipe`，描述符检查也失败。恢复该语句后 3 项均通过。Unix 模块另通过 `aarch64-apple-darwin` 目标的 Clippy 静态检查。
- [`a5f393d` 的 macOS 作业](https://github.com/BevalZ/clipkeep/actions/runs/53352145390/job/165228928219)排队 16 分 39 秒后取消，GitHub 注明 arm64 托管机容量不足，未执行任何步骤。该次 CI 的 Windows、浏览器、存储和 Android 均通过。
- [`55ace19` 首轮](https://github.com/BevalZ/clipkeep/actions/runs/53353612156/job/165233639175)也因同一原因取消，排队 15 分 1 秒，执行 0 步。已[单独重试 macOS](https://github.com/BevalZ/clipkeep/actions/runs/53353612156/job/165239674709)。核对 `listener_polls_but_accepted_session_blocks`、`unix_socket_checks_permissions_and_confirms_each_read` 和 `negotiated_session_requires_notice_then_returns_atomic_tool_results` 三项在 Apple Silicon 上的结果后再确认修复。
