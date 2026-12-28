# 拾贴 ClipFerry 名称与兼容说明

拾贴由 BevalZ 基于 [Fomovet/clipkeep](https://github.com/Fomovet/clipkeep) 二次开发，沿用原作的桌面主体与 UI。对外使用「拾贴 ClipFerry」或简称「拾贴」。原作署名、项目链接和历史版本按原名展示。[功能差异](README.md#拾贴在原作基础上增加了什么) · [移植记录](UPSTREAM_INTEGRATION.md) · [MIT 许可证](LICENSE)

## 用户会看到的名称

| 位置 | 用名与处理 | 核对入口 |
| --- | --- | --- |
| 桌面窗口、图标、托盘 | 拾贴 ClipFerry。设置页分别提供原作和本分支链接，说明来源及二开增量。 | [窗口](native/tauri.conf.json)、[网页标题](ui/index.html)、[托盘](native/src/update.rs)、[关于](ui/src/components/SettingsView.vue) |
| 程序文件属性 | v0.18.2 的产品名、文件说明和公司名均为旧名。新版 Windows 打包脚本让前两项显示「拾贴 ClipFerry」，公司名为维护者 BevalZ。这些字段不代表数字签名。 | [打包脚本](scripts/package-windows.ps1) |
| 安装与卸载 | 快捷方式及已安装应用列表使用「拾贴 ClipFerry」。安装向导部分位置、默认目录、卸载键仍沿用安装器的旧产品名，避免创建第二套安装。旧快捷方式仅在实际指向本程序时迁移。 | [NSIS 配置](native/tauri.windows.conf.json)、[安装钩子](native/installer-hooks.nsh) |
| 用户导出的文件 | 默认使用 `clipferry-` 或 `clipferry_`，保留原图文件名和备份扩展名。导入错误使用拾贴名称。 | [导出与粘贴](native/src/lib.rs)、[备份](native/src/backup.rs) |
| Android 桌面、分享与通知 | 应用名为「拾贴 ClipFerry」。致谢保留原作署名。Android 沿用 v0.15.0。 | [文字资源](android/app/src/main/res/values/strings.xml)、[清单](android/app/src/main/AndroidManifest.xml) |
| 仓库和下载 | 本项目为 [BevalZ/clipkeep](https://github.com/BevalZ/clipkeep)，上游为 Fomovet/clipkeep。旧版更新器按仓库地址、文件名及版本精确匹配。保留仓名和 `clipkeep-<版本>-windows-x64-{setup,portable}.exe`、`clipkeep-<版本>-android.{apk,aab}`。 | [更新器](native/src/update.rs)、[产物收集](scripts/release.py)、[工作流](.github/workflows/release.yml) |

## 内部保留项

| 标识或位置 | 保留原因 |
| --- | --- |
| Cargo 包 `clipkeep`、库 `clipkeep_lib`、`clipkeep.exe`、发布配置与锁文件 | 保持编译目标、进程名、安装路径和旧版本更新脚本一致。前端包已为 `clipferry`。贡献者字段及 LICENSE 保留上游署名。 |
| `com.clipkeep.clipboard`、`%APPDATA%\com.clipkeep.clipboard\` | 现有单实例识别、用户历史、设置、WebView 和局域网配对的定位依据。上游版可能共用目录，切换前先退出并备份。 |
| `clipkeep.db`、`-wal`、`-shm`、`recovery-*` | 正常打开、容量统计、只读历史以及损坏恢复必须找到同一组文件。保留原地升级，未迁库。便携版仍按 `portable.flag` 选用旁边的 `data`，配对保存在本机 `portable-lan`。 |
| `clipkeep.theme`、`clipkeep.ui` | WebView 原有主题与列表位置偏好，避免用户重新设置。 |
| `\clipkeep-clipboard`、`clipkeep-autostart-v2`、旧 Run 值 `clipkeep`、`clipkeep.lnk` | 继续识别和迁移旧启动项。程序显示名与旧注册表值显式分开，沿用现有任务开关及卸载清理逻辑。 |
| `.ckbak`、`app=clipkeep`、`version=1` | 备份导入器校验文件头。可选 `meta.ocrText` 继续保留，旧版重导出会丢失图片文字。明文备份可能包含后来移除的内容，请妥善保存。 |
| `clipkeep-lan-*-v1`、`CK*` 帧标记 | Rust 与 Java 的协议常量和已有测试向量，改名会使旧设备无法识别帧或验证消息。详见 [协议说明](LAN_PROTOCOL.md)。 |
| `com.clipkeep.android`、Java 包路径、`ClipkeepApp`、`com.clipkeep.android.images` | 原安装升级、应用私有数据、Manifest 组件和已分享图片 URI 需要一致。旧剪贴板来源标签仍用于排除自身复制。 |
| `clipkeep-bevalz-paste`、`clipkeep-bevalz-update-*`、`clipkeep-autostart-*.xml` | 保留粘贴临时目录容量和清理边界，便于识别更新与自启临时文件。更新请求的 User-Agent 已改为 ClipFerry。 |
| SQLite 保存点 `clipkeep_write`、Android 工作线程名 | 事务内成对使用的调试标识，保留跨版本日志定位。 |
| 测试和构建中的旧名 | `clipkeep-core-tests`、临时目录、合成样例、测试窗口、`.focus-qa` 目录、`CLIPKEEP_QA_*`、`CLIPKEEP_TEST_DEVICE`、CI 日志与产物名供脚本识别和隔离测试环境。保留这些名称，不改发布包中的用户文案。 |
| 历史文档与归档 | 旧版本标题、旧链接、比较报告、基准命令与源码归档记录当时的名称，保留以便复现。 |

## 复核

在仓库根目录运行以下命令。首两条检查受 Git 跟踪的路径与文本，含大小写变体。第三条检查产品名、安装身份、Android 图片授权域及两端共用的协议标识。Rust 用例验证存储升级、备份往返、删除恢复和旧协议样例。

```sh
git ls-files | grep -i clipkeep
git grep -inI -e 'clip[ _-]*keep'
python3 scripts/check_brand.py
python3 scripts/release.py version --windows-only
cargo test --manifest-path native/core-tests/Cargo.toml --locked
cargo test --manifest-path native/Cargo.toml --locked
```

Windows 打包请在仓库根目录用 PowerShell 7 运行 `./scripts/package-windows.ps1 -Target x86_64-pc-windows-msvc`。先按显示名称编译并核对 EXE 属性，再让 NSIS 使用旧身份封装同一程序。直接运行默认的 Tauri 构建会沿用旧版 Windows 名称。升级验收需在隔离桌面从公开旧版安装，记录卸载键、版本和测试记录，覆盖安装后核对新版本、原记录、继续采集和数据库完整性。
