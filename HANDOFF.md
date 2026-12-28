# 拾贴 ClipFerry 项目交接

更新于 2026-12-28（UTC）。Windows x64 本轮版本为 [v0.18.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.18.0)，Android 保持 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。使用方法见 [README](README.md)，更新内容见 [RELEASE_NOTES](RELEASE_NOTES.md)。

## 已完成的三个推荐项

- **v0.16.0 · 图片 OCR 预览与纠错**　Windows 本机识别，支持对照原图、纠错、选区复制与剪切、全文复制和粘贴。关闭预览或隐藏面板会丢弃未保存的修改。
- **v0.17.0 · 深层筛选分页**　搜索、收藏和分组能翻过第 1,000 条。列表最多保留 1,000 条，插入后按 ID 恢复，目标移出匹配范围时提示重新选择。[CI](https://github.com/BevalZ/clipkeep/actions/runs/52264510394) 和 [Release](https://github.com/BevalZ/clipkeep/actions/runs/52264527293) 通过，标签指向 `333b36d`，公开下载的安装版和便携版均通过严格校验并与 Actions 构建产物一致。
- **v0.18.0 · 主动保存图片文字**　「加入搜索」保存当前修改稿，普通搜索和 `/ocr` 可找回原图。「查看文字」可打开已保存内容，再点「更新文字」或「移出搜索」。识别、复制、粘贴不会触发保存。列表只返回标记，图片传送不附带保存的文字。原来基于 v0.15.0 的本地草稿 `ee1e71a` 已整合，无需再应用。

## 数据与验证

- [OCR](native/src/ocr.rs) 复核原图片、保存版本、输入边界和容量。[数据库](native/src/db.rs) 保持 schema 6，按图片 ID 关联 `image_ocr`。文字计入图片容量，撤销删除可恢复，永久清理随图删除。清理确认也复核保存的文字。
- [备份](native/src/backup.rs) 使用可选的 `meta.ocrText`，旧备份仍可导入。导入前显示包含图片文字的记录数。同图合并优先保留本机已有文字。明文备份仍可能包含已从本机移除的内容。
- 本地 93 项可移植核心测试、131 项 Linux 桌面测试、Rust 格式和严格 Clippy（含 Windows GNU 目标）、前端构建、五组浏览器回归均通过。用 v0.17.0 与 v0.18.0 的实际存储代码交替打开临时数据库，旧版删除图片后新版重新打开，容量与引用一致，SQLite 完整性检查通过。
- [基准](PERFORMANCE.md) 覆盖 10 万条历史中的空筛选、100 张和 1 万张含文字图片。浏览器用例在 [ocr_smoke.py](ui/tests/ocr_smoke.py)，真实 Windows OCR 与输入框回归步骤见 [原生测试说明](native/tests/README.md)。

## v0.18.0 发布核验

- **正式版已发布**　[标签 v0.18.0](https://github.com/BevalZ/clipkeep/tree/v0.18.0) 指向 `f616c16`。[主分支 CI](https://github.com/BevalZ/clipkeep/actions/runs/52269144454) 和 [Release](https://github.com/BevalZ/clipkeep/actions/runs/52270236153) 均通过。公开下载的安装版和便携版通过了 `SHA256SUMS` 严格校验，均与 Actions 构建产物逐字节一致。
- **安装升级**　[Windows 实测](https://github.com/BevalZ/clipkeep/actions/runs/52273712733/job/161656704129) 用 v0.17.0 安装版采集文字，再升级至 v0.18.0。应用自动重启，旧记录保留，新图片文字表为空，SQLite 完整性检查通过。
- **便携版**　[首次验收](https://github.com/BevalZ/clipkeep/actions/runs/52273712733/job/161656704619) 和 [键盘与鼠标复测](https://github.com/BevalZ/clipkeep/actions/runs/52274363378/job/161658852424) 使用公开 EXE、合成图片和 Windows 英语 OCR。重启后用中文关键词和 `/ocr` 找回原图。更新、移除并再次重启后，旧词搜不到，原 PNG 的 SHA256 不变。两轮合计 15 次粘贴均到达原光标，未改写另一输入框。
- **焦点回归**　早期测试通过 UI Automation 调用按钮时曾遇到 Windows 拒绝激活原窗口，两个输入框均未改写。[验收脚本](https://github.com/BevalZ/clipkeep/blob/c4b7af247feb37b626f4c6291b6f79ad571ad423/native/tests/release_check.py) 改用按键和鼠标操作，辅助功能接口只用于观察控件。两次 `Esc` 后要分别确认已经返回原图和搜索框，OCR 编辑器也会报告文本框焦点。
- **备份兼容性**　用两版的存储与备份源码反复导入、导出 260 条测试记录（含 130 张图片）。v0.18.0 能读取旧备份，并在新版往返中完整保留 65 份已保存的图片文字。v0.17.0 会忽略 `meta.ocrText`，用它重新导出的备份缺少图片文字。请保留新版原始备份。

## 续接

三个推荐项均已交付。本次发布后仅更新了主分支的文档，验收脚本在独立 QA 分支。复核时按标签对应的提交查看工作流，不要重复发布或移动已有标签。

```sh
git status --short --branch
git ls-remote origin refs/heads/main refs/tags/v0.18.0
gh run list --branch main --commit "$(git rev-parse 'v0.18.0^{commit}')"
gh release view v0.18.0 --json url,tagName,isDraft,isPrerelease,assets
verify_dir=$(mktemp -d)
gh release download v0.18.0 --dir "$verify_dir" && (cd "$verify_dir" && sha256sum --strict -c SHA256SUMS)
```

本轮只有 Windows x64 安装版、便携版和 `SHA256SUMS`。若工作流中断，先检查失败日志与标签状态。版本检查用 `python3 scripts/release.py version --windows-only`，会同时核对 Rust 和前端锁文件。仅当对应提交尚未发版、无进行中的发布且检查已通过时，用 `publish=true`、`include_android=false` 跑 Release。Android 安装包仍从 v0.15.0 下载。
