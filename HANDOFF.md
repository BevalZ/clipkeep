# 拾贴 ClipFerry 项目交接

## 下一阶段开发目标 · AI Ready

**P0-3 进行中，验证 Linux 安装和移除。** 基线 `d29f9b3` 已含 P0-2，[CI 5/5 通过](https://github.com/BevalZ/clipkeep/actions/runs/53338854444)。先看 [SPEC §5.2](SPEC.md#52-桌面适配与-mcp) 和 [MCP 六项授权](MCP_SERVER.md#六项授权)。只用测试账号、空库、合成文本和本机离线客户端。保持默认关闭、手选文本、逐次确认。禁止写入和整理。审计只留内存最近 100 项。本轮不发布、不打标签。

**功能计划**　[Windows Combo 保存与重编](SPEC.md#51-既有功能与未结项)待开发。将组合保存为一条独立复制条目，可收藏、加备注，选中按空格回到 Combo 编辑器。

1. 本机已验两个内部包的桥各 9 项 stdio，Rust 18 项通过。解包 deb 在隔离 X11 完成两种协商版本、旧握手、60.14 秒超时、撤权及关停。复用资料验证了重装检查脚本，两条历史不变。此步未实际安装。
2. [首轮 Ubuntu 24.04](https://github.com/BevalZ/clipkeep/actions/runs/53344202837) 两包 stdio 通过。deb 安装后 WebKitGTK 2.52.6 在强制软件渲染时因 EGL 初始化失败退出。已限制跳过驱动发现的条件，本机 2.54.5 默认和软件渲染实窗均通过。用 [Linux MCP packages](.github/workflows/linux-mcp.yml) 重新验证实际安装和卸载。
3. 给每种包留下提交、摘要、系统和 SDK 版本、通过与未测项、移除后的结果。更新 [MCP 验收](MCP_SERVER.md#linux-隔离客户端回归)和 [§5 任务表](SPEC.md#5-任务与状态)。后续是 Windows 命名管道、安装版与便携版隔离，再验 macOS。P1 至 P3 等待单独授权。

## 最近一次核验 · 2027-01-02 UTC

- **公开版**　[v0.25.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.25.0) 指向 `06266f9`。[三端发布](https://github.com/BevalZ/clipkeep/actions/runs/53330669663)含 Windows x64、Linux x64 和 Android，7 个文件的 SHA-256 均通过。收藏与分组筛选已交付。macOS 只有[旧版内部构建](https://github.com/BevalZ/clipkeep/actions/runs/53325257060)，未公开分发。
- **主分支**　`1ecb895` 加入[清单](ai-coverage.json)和 CI 检查，`94af473` 修复协商、通知、工具发现及标准结果，`6f1f735` 清除过期确认框并补 SDK 回归，`476392c` 记录证据。仅 `history_read_selected` 可在批准后返回 `itemRef` 和 `text`。公开 deb 的标准初始化仍会断连。
- **本机短验**　Rust 18/18、stdio 9/9、浏览器确认框通过。内部 deb 在隔离 X11 与断网环境下用 Python MCP SDK 1.30.0 验证批准、拒绝、60.14 秒超时、撤权和重启。两条合成记录所有列未变。未验系统卸载、锁屏或第三方宿主。
- **远端 CI**　[清单](https://github.com/BevalZ/clipkeep/actions/runs/53334602163) 5/5。[协议](https://github.com/BevalZ/clipkeep/actions/runs/53335539187)、[实窗](https://github.com/BevalZ/clipkeep/actions/runs/53336203734)和[验收记录](https://github.com/BevalZ/clipkeep/actions/runs/53336467205)首轮各 4/5。三次 macOS 作业均因托管机容量不足取消，执行 0 步。Windows、Android、浏览器和存储作业均通过。

运行 `node scripts/check_ai_coverage.mjs --self-test` 复核当前清单。下表统计 `476392c` 的源码分类。

| 对象 | 总数 | 直接可用 | 逐次确认 | 仅应用内 | 禁止 | 未实现 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 操作族 | 61 | 1 | 1 | 50 | 8 | 1 |
| 字段路径 | 186 | 4 | 2 | 174 | 6 | 0 |

## 后续会话的开发与验证方式

每步改一项，立即短验。终端简报写步名、改动、结果和剩余步数。中断后先查进程、工作区与已落盘证据，避免覆盖并行改动。本机只跑定向单测、小样本和分钟级冒烟。性能数字优先复算现有数据，不续跑已中止的 P4 长测。Windows 唤起风险和主题实窗留在 [§5.1](SPEC.md#51-既有功能与未结项)。

交接时替换当前进度和下一步。旧版详见[原始评估与验收记录](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md)及[旧规格](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/SPEC.md)。离线可运行 `git show 476392c:HANDOFF.md` 或 `git show 476392c:SPEC.md`。历史交接中的待办与授权只供追溯。
