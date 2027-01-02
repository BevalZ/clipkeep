# 拾贴 ClipFerry 项目交接

## 下一阶段开发目标 · AI Ready

**P0-4 阻塞在 macOS 托管机分配。Windows 和 Linux 已通过。** 先看 [SPEC §5.2](SPEC.md#52-桌面适配与-mcp) 和 [MCP 六项授权](MCP_SERVER.md#六项授权)。只用隔离账号、空库、合成文本和本机离线客户端。保持默认关闭、手选文本、逐次确认，禁止写入和整理。审计只留内存最近 100 项。本轮不发布、不打标签。

1. 先用 `gh run list --workflow ci.yml --branch main --limit 3` 核对最新提交。用 `gh run view <运行ID>` 查作业。托管机恢复后用 `gh run rerun <运行ID> --job <macOS作业ID>` 复验未执行的 macOS 作业。确认 [Unix 监听](native/src/mcp/unix.rs)接入后恢复阻塞，旧版与协商握手均通过，再更新 P0-4。
2. P0-4 验收通过后再进入 P0-5。先检查 [Windows 打包脚本](scripts/package-windows.ps1)及两种包内 `clipferry-mcp.exe` 的位置、版本和发现方式。每种包独立跑 [R1 至 R8](SPEC.md#4-只读验收用例)，再验并存、替换与移除时资料、开关和授权互不影响。
3. P0-6 验 macOS 内部 DMG。P0-7 补锁屏、切换用户、客户端退出与撤权。P1 至 P3 等待单独授权。
4. [Windows Combo 保存与重编](SPEC.md#51-既有功能与未结项)已列入计划。组合可存成单独的复制条目，支持收藏、备注和空格重编。现有版本仍为一次性组合。

## 最近一次核验 · 2027-01-02 UTC

- **公开版**　[v0.25.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.25.0) 指向 `06266f9`。[三端发布](https://github.com/BevalZ/clipkeep/actions/runs/53330669663)含 Windows x64、Linux x64 和 Android，7 个文件的 SHA-256 均通过。收藏与分组筛选已交付。macOS 只有[旧版内部构建](https://github.com/BevalZ/clipkeep/actions/runs/53325257060)，未公开分发。
- **主分支**　已加[能力清单](ai-coverage.json)与 CI，修复 MCP 协商、通知、标准结果和过期弹窗。只开放 `history_read_selected`，批准后仅返回 `itemRef` 和 `text`。公开 deb 的标准握手仍会断连。
- **Windows**　[`55ace19` 管道补测](MCP_SERVER.md#windows-本机管道与-unix-回归)通过。首次开启和重开后，临时账号均在打开管道时被拒绝，同一登录下的非桥程序均在握手前断开。两个资料目录同时监听，关闭其中一个不影响另一个。尚未验证同账号切换交互会话和安装包。
- **Linux**　`b693dd0` 的 [Ubuntu 两包复验](https://github.com/BevalZ/clipkeep/actions/runs/53350695954)通过。deb 和实际挂载的 AppImage 均完成离线授权、重启、移除、重装和资料比对。
- **macOS**　[`a5f393d`](https://github.com/BevalZ/clipkeep/actions/runs/53352145390) 和 [`55ace19` 首轮](https://github.com/BevalZ/clipkeep/actions/runs/53353612156/attempts/1) 的 Windows、浏览器、存储和 Android 均通过，macOS 因 arm64 容量不足取消，均执行 0 步。在 Linux 模拟非阻塞接入，复现两处 `BrokenPipe`，恢复阻塞后 3 项通过，仍待 Apple Silicon 实测。

### P0-4 复验命令与结果

在仓根运行。Linux 先按 [SPEC §3.2](SPEC.md#32-协议与界面) 构建桌面与桥，按 [§3.3](SPEC.md#33-linux-deb-隔离回归) 准备隔离环境。Windows 实窗只在一次性托管机执行。

| 命令 | `55ace19` 的结果 |
| --- | --- |
| `cargo test --locked --offline --manifest-path native/Cargo.toml --features tauri/custom-protocol --lib -- mcp consistency_tests` | Linux 27 项通过，含握手时序、关闭时撤销待批请求与未用授权。审计写入 107 条，内存仅留后 100 条 |
| `python3 -B native/tests/mcp_stdio_smoke.py "${CARGO_TARGET_DIR:-native/target}/debug/clipferry-mcp"` | 旧版 7 项、协商版 2 项通过 |
| `bash native/tests/mcp-client-smoke.sh "${CARGO_TARGET_DIR:-native/target}/debug/clipkeep"` | 隔离 X11，SDK 1.30.0 超时 60.15 秒，关闭、重开后旧会话均报 `-32000`，重启后两条合成记录逐列不变 |
| `cd native && cargo test --locked`（Windows CI） | [210 项通过，0 失败，1 忽略](https://github.com/BevalZ/clipkeep/actions/runs/53353612156/job/165233638845)。用户 SID、登录 SID、会话号在双端共 6 次不匹配均报 `PermissionDenied` |
| `gh workflow run windows-mcp.yml --ref main` | [隔离 WebView2 实窗](https://github.com/BevalZ/clipkeep/actions/runs/53353614473/job/165233652999)，SDK 超时 60.06 秒。重启后选集清空、两行不变。两次退出码均为 0、无端点，均见窗口类注销错误 1412 |

`node scripts/check_ai_coverage.mjs --self-test` 通过。下表为 `55ace19` 的源码分类。

| 对象 | 总数 | 直接可用 | 逐次确认 | 仅应用内 | 禁止 | 未实现 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 操作族 | 61 | 1 | 1 | 50 | 8 | 1 |
| 字段路径 | 186 | 4 | 2 | 174 | 6 | 0 |

## 后续会话的开发与验证方式

每步改一项，立即短验。终端简报写步名、改动、结果和剩余步数。中断后先查进程、工作区与已落盘证据，避免覆盖并行改动。本机只跑定向单测、小样本和分钟级冒烟。性能数字优先复算现有数据，不续跑已中止的 P4 长测。Windows 唤起风险和主题实窗留在 [§5.1](SPEC.md#51-既有功能与未结项)。

交接时替换当前进度和下一步。旧版详见[原始评估与验收记录](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md)及[旧规格](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/SPEC.md)。离线可运行 `git show 476392c:HANDOFF.md` 或 `git show 476392c:SPEC.md`。历史交接中的待办与授权只供追溯。
