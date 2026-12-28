# 拾贴 ClipFerry 项目交接

更新于 2026-12-28（UTC）。当前工作区在 v0.16.0 Windows OCR 预览基础上完成了 v0.17.0 的深层搜索和筛选分页，尚未提交或发布。Android 继续使用 v0.15.0。

## 本轮已完成

- Windows 搜索、收藏和分组列表可以继续滚动到第 1,000 条以后。数据库按页返回，前端最多保留 1,000 条已加载记录，向上滚动可以取回较新的记录。
- 新记录进入当前筛选时，正在查看的卡片按记录 ID 恢复。原记录删除或移出筛选范围会清除选中项并提示重新选择，多选和清理确认继续保持原边界。
- `ui/tests/history_location_smoke.py` 覆盖第 999、1,000、1,001 和 2,500 条、收藏和分组分页、插入后的 ID 恢复及删除后的重新选择。
- `ui/tests/ocr_smoke.py` 覆盖 OCR 识别、编辑、比较原图、仅复制、确认粘贴、输入边界、失败重试、失效记录、定位、焦点和过期响应。

## 验证结果

- `npm --prefix ui run build` 通过。
- 五个浏览器回归脚本均通过，包括焦点、上游更新、剪贴板操作、历史导航和 OCR。
- `cargo fmt --manifest-path native/core-tests/Cargo.toml --all -- --check` 和 `cargo fmt --manifest-path native/Cargo.toml --all -- --check` 通过。
- 本地 Rust 核心测试尚未能启动，因为开发环境没有 C 编译器 `cc`。GitHub Actions 的 Windows 和 storage 作业仍是 Rust 测试门禁。

## 下一步

1. 提交并推送本次改动。
2. 手动运行 `.github/workflows/release.yml`，选择 `publish=true` 和 `include_android=false`，只发布 Windows x64。
3. 跟进工作流直到完成，核对 v0.17.0 标签、Windows 安装版、便携版和 `SHA256SUMS`。下载后执行 `sha256sum --strict -c SHA256SUMS`。

## 已交付背景

Windows 已支持文本和图片历史、搜索、收藏、分组、模板、批量与顺序粘贴、隐私控制、撤销删除、`.ckbak` 备份恢复，以及图片 OCR 预览和编辑。Android 已支持文本和图片历史、搜索、收藏、置顶、分享和后台接收。双端支持局域网及可达私网内的加密单条传送，尚无整库同步。
