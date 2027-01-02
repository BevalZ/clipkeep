# 拾贴 ClipFerry 项目交接

## 下一阶段开发目标 · AI Ready

**P0-3 已通过，接续 P0-4 Windows 本机命名管道。** 先看 [SPEC §5.2](SPEC.md#52-桌面适配与-mcp) 和 [MCP 六项授权](MCP_SERVER.md#六项授权)。只用隔离账号、空库、合成文本和本机离线客户端。保持默认关闭、手选文本、逐次确认，禁止写入和整理。审计只留内存最近 100 项。本轮不发布、不打标签。

1. [桌面会话](native/src/mcp_session.rs)已与 [Unix 传输](native/src/mcp/unix.rs)分离。已接入 [Windows 管道](native/src/mcp/windows.rs)，需核对双端身份、登录会话、资料隔离和关闭撤权的实测结果。
2. 验收 Windows 安装版与便携版隔离、macOS 内部 DMG 和跨平台撤权。P1 至 P3 等待单独授权。
3. [Windows Combo 保存与重编](SPEC.md#51-既有功能与未结项)已列入计划。组合可存成单独的复制条目，支持收藏、备注和空格重编。现有版本仍为一次性组合。

## 最近一次核验 · 2027-01-02 UTC

- **公开版**　[v0.25.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.25.0) 指向 `06266f9`。[三端发布](https://github.com/BevalZ/clipkeep/actions/runs/53330669663)含 Windows x64、Linux x64 和 Android，7 个文件的 SHA-256 均通过。收藏与分组筛选已交付。macOS 只有[旧版内部构建](https://github.com/BevalZ/clipkeep/actions/runs/53325257060)，未公开分发。
- **主分支**　已加[能力清单](ai-coverage.json)与 CI，修复 MCP 协商、通知、标准结果和过期弹窗。只开放 `history_read_selected`，批准后仅返回 `itemRef` 和 `text`。公开 deb 的标准握手仍会断连。
- **Linux**　`08102f0` 修复 WebKitGTK 2.52.6 兼容性后，[Ubuntu 两包实测](MCP_SERVER.md#linux-安装移除与重装)通过。两包都完成离线授权、重启、移除、重装和资料比对。锁屏、切换用户和第三方宿主未验。
- **CI**　[基线](https://github.com/BevalZ/clipkeep/actions/runs/53338854444) 5/5。后续 [Combo 计划](https://github.com/BevalZ/clipkeep/actions/runs/53343381400)、[测试脚本](https://github.com/BevalZ/clipkeep/actions/runs/53344082947)、[工作流](https://github.com/BevalZ/clipkeep/actions/runs/53344200701)、[EGL 修复](https://github.com/BevalZ/clipkeep/actions/runs/53345307434)的 Windows、Android、浏览器和存储作业全部通过。四次 macOS 作业因托管机容量不足取消，执行 0 步。

运行 `node scripts/check_ai_coverage.mjs --self-test` 复核当前清单。下表统计 `08102f0` 的源码分类。

| 对象 | 总数 | 直接可用 | 逐次确认 | 仅应用内 | 禁止 | 未实现 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 操作族 | 61 | 1 | 1 | 50 | 8 | 1 |
| 字段路径 | 186 | 4 | 2 | 174 | 6 | 0 |

## 后续会话的开发与验证方式

每步改一项，立即短验。终端简报写步名、改动、结果和剩余步数。中断后先查进程、工作区与已落盘证据，避免覆盖并行改动。本机只跑定向单测、小样本和分钟级冒烟。性能数字优先复算现有数据，不续跑已中止的 P4 长测。Windows 唤起风险和主题实窗留在 [§5.1](SPEC.md#51-既有功能与未结项)。

交接时替换当前进度和下一步。旧版详见[原始评估与验收记录](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md)及[旧规格](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/SPEC.md)。离线可运行 `git show 476392c:HANDOFF.md` 或 `git show 476392c:SPEC.md`。历史交接中的待办与授权只供追溯。
