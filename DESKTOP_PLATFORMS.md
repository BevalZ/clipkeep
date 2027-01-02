# macOS 与 Linux 桌面适配审计

基线为 2026-12-31 的 [`58f5404`](https://github.com/BevalZ/clipkeep/tree/58f54041b33b3cfd2cdccf12aa589514915f527e)，桌面版本 0.22.0。下文区分现有代码、已测路径和拟议验收。实现顺序与授权范围以 [SPEC 分块表](SPEC.md#52-桌面适配与-mcp)为准。原始审计时没有构建安装包或启动桌面测试。后续实现及短验以 [HANDOFF](HANDOFF.md) 为准。

## 两端共用的代码和缺口

| 检查面 | 当前行为 | 适配时要解决的问题 |
|---|---|---|
| 运行与数据 | [Tauri 主配置](native/tauri.conf.json)声明透明主窗口和按需创建的 `tray_menu`。[启动代码](native/src/lib.rs#L3192-L3254)默认使用 `app_data_dir()`，可执行文件旁的 `portable.flag` 会切换路径 | 保留 `com.clipkeep.clipboard`、内部名 `clipkeep`、schema 6、备份及 LAN 0.4。安装包内不放便携标记。换版及回退核对同一数据目录、图片、已存 OCR、置顶与分组 |
| 采集与隐私 | [采集器](native/src/clipboard.rs#L219-L310)用 `clipboard-master` 监听，`arboard` 读写，支持暂停、跳过一次及回写抑制。非 Windows 来源为 `None`，[排除标记和大小预检](native/src/clipboard.rs#L824-L837)均返回 `false` | 应用忽略规则缺来源时无法匹配。文本 2 MiB 和图片 4000 万像素的[读取后限制](native/src/clipboard.rs#L658-L719)挡不住读入或解码时的分配。需先检查可用格式、保护信号和大小，超限或无法安全解码就拒绝。来源未知时明确显示能力缺口，不能声称已按应用过滤 |
| 回贴与删除 | [非 Windows 传输](native/src/lib.rs#L1079-L1111)隐藏面板、写入、更新使用记录，再由 [Enigo](native/src/platform_unix.rs#L67-L89)等待约 150 ms 后模拟按键。发送成功时可能进入粘贴后删除 | 固定等待不能证明接收者身份或粘贴成功。目标切换、剪贴板已变化或权限不足时停止按键，不删原记录。明确区分已复制、已发键和已确认接收。不能确认接收的平台先禁用粘贴后删除 |
| OCR 与文件 | [已存 OCR](native/src/lib.rs#L1355-L1441)有跨平台读写命令。新识别及 OCR 传输在非 Windows 返回不支持。[图片入口](ui/src/App.vue#L3142-L3155)按 Windows 用户代理显示。TXT 文件粘贴、顺序粘贴也有限制 | 先保留已存文字的搜索和回读，分开验收查看、编辑、识别、传输。按实际能力显示入口。系统识别、文件粘贴和顺序粘贴不列入首批承诺 |
| 升级与分发 | [更新器](native/src/update.rs#L147-L171)把非 Windows 当作手动更新，[解析器](native/src/update.rs#L224-L260)只找 Windows 安装包。新版比较可在缺少同平台资产时触发。[Release](.github/workflows/release.yml)、[收集](scripts/release.py)与[公开包核验](scripts/release_assets.py)只覆盖 Windows 和可选 Android | 先按系统、架构、包型匹配下载项与 SHA256SUMS，无匹配时说明未提供。区分手动下载和包管理器更新，禁止把 Windows 包大小或安装动作带到其他系统。保留现有 Windows 与 Android 检查 |

[历史构建矩阵](https://github.com/BevalZ/clipkeep/blob/8ad44faf2301782754cf436d63dcf241a4065e49/.github/workflows/release.yml#L32-L40)列过 Linux x64 和两种 Mac 架构。该次 [Release 已取消](https://github.com/BevalZ/clipkeep/actions/runs/39387786633)，[后续提交](https://github.com/BevalZ/clipkeep/commit/1a85dde1061eccf66988ba038c2de03674a3e966)收窄了发布范围。审计时按下列只读查询核对了 27 个公开发布，未见 DMG、deb 或 AppImage。现有 [CI](.github/workflows/ci.yml) 的 Ubuntu 作业未构建 Linux 桌面包，也没有 Mac 作业。

```sh
gh api --paginate 'repos/BevalZ/clipkeep/releases?per_page=100' --jq '.[] | select(.draft == false) | [.tag_name, (.assets | map(.name) | join(","))] | @tsv'
```

### 两端共用的隐私选择

| 负责人待定 | A | B | 建议 |
|---|---|---|---|
| 无法识别来源应用 | 暂停自动采集，用户可在本机逐次选取允许保存的内容 | 用户知情开启仅本机的自动采集，界面明确显示应用忽略规则不可用 | 先 A。B 可能收录本应忽略的应用内容。若用户已配置忽略列表，来源未知时仍须拒绝自动采集 |
| 模拟粘贴 | 只提供明确的复制操作，用户切回目标自行粘贴 | 在已验证的平台，由用户单独启用发键并逐次检查原目标 | 先 A。B 遇到权限拒绝或目标变化就取消，不能替用户改成覆盖剪贴板。发键成功也不能据此删除原记录 |

两项选择均不改变已发布版本。已标为受保护、无法检查保护信号或无法安全读取的内容一律拒绝。来源未知的数据不自动同步，也不提供给 MCP。测试记录须区分允许、拒绝和未能验证。

## MAC 适配 macOS

目标是在选定架构的 Mac 上安装、打开、采集、查找并复制文本和图片。建议先做 Apple Silicon 直装版。Intel、通用包、Mac App Store 和新 OCR 引擎单列决策。最低系统版本以可运行的实测组合为准。

### Mac 审计基线

- [平台配置](native/tauri.macos.conf.json)已指定 `dmg` 和最低系统 12.0，仓内有 [ICNS 图标](native/icons/icon.icns)。主配置开启 `macOSPrivateApi`，[Cargo](native/Cargo.toml)也启用了对应特性。[锁定版本](native/Cargo.lock#L4249-L4250)为 Tauri 2.12.3。[2.12.1 变更说明](https://v2.tauri.app/release/tauri/v2.12.1/)已取消透明窗口对此开关的依赖。需检查实际打包产物、WKWebView 兼容性和商店要求，配置本身不能证明支持范围。
- [监听依赖](https://docs.rs/crate/clipboard-master/4.0.0/source/src/master/mac.rs)轮询 `NSPasteboard.changeCount`，[读写依赖](https://docs.rs/crate/arboard/3.6.1/source/src/platform/osx.rs)使用系统粘贴板。要用外部应用核对连续复制、中文、截图、混合格式、保密标记和系统拒绝读取。仅监听变化与实际读取内容分开记录。
- [非 Windows 快捷键](native/src/platform_unix.rs)有 Ctrl+Shift+V、Alt+V 和 Ctrl+Alt+V 三个候选，回贴使用 Command+V。注册失败会回退或关闭。[Enigo 0.6.1](https://docs.rs/crate/enigo/0.6.1/source/src/macos/macos_impl.rs)初始化会检查辅助功能权限。当前写剪贴板发生在模拟输入前，拒绝输入授权时内容可能已改变。
- [显示与隐藏](native/src/lib.rs#L2709-L2764)调用 `app.show()` 和 `app.hide()`。[菜单栏图标](native/src/update.rs#L555-L597)有白色蒙版与新版红点。[托盘事件](native/src/lib.rs#L3168-L3191)依赖左右键。自启走 [Tauri 自启插件](native/src/lib.rs#L3257-L3299)并传入 `--minimized`。需核对 Dock、重开、菜单栏浅深色、全屏空间、多显示器及登录后能否再次唤起。

### Mac 建议拆分与验收

| 小步 | 交付范围 | 通过条件 |
|---|---|---|
| MAC-1 | 在隔离的 macOS 构建环境核对锁文件、最低系统、架构和前端资源，先产出内部 `.app` | 记录工具链和实测系统。原生构建与相关单测通过，空资料首次启动、重启和第二实例唤起都能打开同一面板。未测 12.0 或 Intel 时单列 |
| MAC-2 | 补粘贴板保护检查和采集开关 | 文本、截图各做一次外部复制和回读，回写不重复入库。暂停、受保护内容和读取被拒时无正文入库或外发，界面不循环索权 |
| MAC-3 | 处理菜单栏、快捷键冲突、焦点和登录项 | 深浅色下菜单可读，冲突时仍可打开、暂停和退出。启停自启后状态与系统一致，隐藏登录不抢前台，重开可搜索 |
| MAC-4 | 分离复制与可选模拟粘贴 | 先查权限与原目标，再决定是否写入。拒绝时保留原剪贴板，用户仍可手动复制。写入后切焦不发键，不覆盖用户随后复制的内容。用两个编辑器核对切焦、撤权和取消，误贴及误删均为 0 |
| MAC-5 | 补平台资产识别和内部 DMG 安装验证 | 安装到 Applications 后可离线启动。升级、回退和卸载保留约定数据。缺少同架构包时不报可安装。记录每个包的架构、大小和摘要 |
| MAC-6 | 经单独许可再做 [Developer ID 签名](https://v2.tauri.app/distribute/sign/macos/)和 [Apple 公证](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)演练 | 核对最小 entitlement、Hardened Runtime、时间戳及嵌套程序签名。用 `notarytool` 核对受理结果，装订票据并验证。对下载带隔离属性的副本查 `codesign`、`spctl`、`stapler validate` 和首次启动。签名或公证失败即停，不绕过 Gatekeeper |

### MAC-6 仅做离线准备

2026-12-31 负责人确认 MAC。首批选择 Apple Silicon。默认关闭未知来源采集及模拟粘贴。开启后只在本机保留记录，用户主动操作才打开[辅助功能设置](https://support.apple.com/guide/mac-help/mh43185/mac)。不申请输入监控、录屏或完全磁盘访问。[本轮实现与待验项](https://github.com/BevalZ/clipkeep/blob/476392c4918db89de2a5739f559184879214395a/HANDOFF.md#macos-接续点--2026-12-31-utc)独立于上表的完整验收标准。

- **当前可做**　在仓根用 `python3 -B scripts/check_macos_bundle.py` 检查配置，带内部 .app 路径时另核对 Info.plist 和嵌套程序。内部构建固定使用 `--no-sign`，不配置签名身份或额外 entitlement，不上传包。配置中的 Hardened Runtime 仅表示将来的签名选项。
- **另行授权后**　先复核最小 entitlement 与嵌套可执行文件清单，逐层核对 Developer ID、Hardened Runtime、可信时间戳和签名有效性。使用经批准的受保护环境独立完成公证，核对 Apple 受理记录、装订与票据验证。再以带隔离属性的全新下载验证 Gatekeeper 和首次启动。任一步失败均停止分发，不清除隔离属性或绕过系统策略。

## LIN 适配 Linux

目标是先交付可安装的 x86_64 X11 版本，让没有托盘或快捷键的用户也能打开面板。Wayland 按合成器、协议和实际权限列出可用功能。建议先验收 Debian 系发行版上的 deb，再单独验证 AppImage。

### Linux 已有证据

- [P4 正反序](PERFORMANCE.md#p4-正反序对照)实测了 Manjaro、WebKitGTK 2.54.5、Xvfb、xfwm4。隐藏 RSS p50 降低 27.58% 和 27.49%，峰值降低 26.41% 和 26.33%。[测试环境](ui/tests/startup/desktop.sh)显式选择 X11 软件渲染，清除 Wayland 显示变量。[跳过 EGL 探测](native/src/linux_rendering.rs)已限于系统 WebKitGTK 2.54 的这类会话，排除 AppImage 和用户指定 EGL 驱动的情况。保留正常 GPU 和用户设置，不把测试环境变量做成包的默认值。
- [实窗脚本](ui/tests/startup/desktop.py#L248-L277)通过 X11 合成快捷键重新唤起，核对首屏、隐藏和焦点。托盘场景用 [插桩入口](ui/tests/startup/instrument.py#L60-L74)直接调用 `show_tray_menu`。[完整托盘对照](PERFORMANCE.md#p4-五场景已有结果)的 22 个检查点均为 4 个进程、2 个窗口、17 个监听，证明了[弹窗复用](native/src/lib.rs#L2487-L2557)路径。第二组中止，不再补跑。真实托盘点击、跨应用粘贴、正常 GPU 和原生 Wayland 仍需分别验收。
- [Linux 配置](native/tauri.linux.conf.json)声明 `deb` 和 `appimage` 两种目标。[v0.25.0 正式版](https://github.com/BevalZ/clipkeep/releases/tag/v0.25.0)已校验公开下载。[内部候选包](MCP_SERVER.md#linux-安装移除与重装)已验证 Ubuntu 24.04.5 上的 deb 安装、AppImage 实际挂载、移除和同版本重装。跨版本覆盖和回退仍待验。按 [Tauri deb 说明](https://v2.tauri.app/distribute/debian/)核对 WebKitGTK 4.1、GTK 3、AppIndicator 运行依赖。按 [AppImage 说明](https://v2.tauri.app/distribute/appimage/)选择与最低目标系统兼容的构建环境，核对 glibc、FUSE 和图标资源。

### Linux 依赖与桌面差异

| 能力 | 已核实的路径 | 风险和拟议处理 |
|---|---|---|
| 剪贴板 | [clipboard-master 4.0.0](https://docs.rs/crate/clipboard-master/4.0.0/source/src/master/x11.rs)用 XFixes 监听 `CLIPBOARD`。[arboard 3.6.1](https://docs.rs/crate/arboard/3.6.1/source/src/platform/linux/mod.rs)未启用 `wayland-data-control`。[常驻写入连接](native/src/clipboard.rs#L789-L822)保持 X11 选择所有权 | 不采集鼠标选中的 `PRIMARY`。核对文本和图片格式、保密提示、所有者退出及管理器重放。当前[监听异常会退避重试](native/src/clipboard.rs#L286-L311)，需向用户报告持续失效。只换读写库仍缺监听 |
| 全局快捷键与回贴 | [global-hotkey 0.8.0](https://docs.rs/crate/global-hotkey/0.8.0/source/src/platform_impl/x11/mod.rs)在 Linux 用 X11。Enigo 0.6.1 当前启用 `x11rb`，模拟 Ctrl+V | 实测能否唤起，不能只看注册返回值。Wayland 可探测 [GlobalShortcuts portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.GlobalShortcuts.html)。不可用或拒绝时保留应用启动器。目标不明或无输入权限时取消回贴，保留手动复制入口 |
| 托盘和窗口 | [build_tray](native/src/lib.rs#L3168-L3191)只处理 `TrayIconEvent::Click`，没有原生菜单。[Tauri 2.12.3](https://docs.rs/tauri/2.12.3/tauri/tray/enum.TrayIconEvent.html)注明 Linux 不发此事件。[初始化](native/src/lib.rs#L3289-L3309)在快捷键失败时提示改用托盘，建托盘错误还会向上传播 | 补原生菜单动作和无托盘回退。启动器可重开已有实例，面板内可暂停、设置和退出。托盘和快捷键都不可用时禁止静默藏起唯一入口。验证 GNOME 无扩展、KDE Plasma、Xfce 下的焦点、缩放、自启与菜单 |
| 原生 Wayland | [标准选择事件](https://wayland.freedesktop.org/docs/html/apa.html)受键盘焦点约束。[Clipboard portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.Clipboard.html)依附受支持的会话，不能据此承诺全局后台监听 | 分别探测合成器的数据控制协议、桌面门户和实际授权。前台读写、后台采集、快捷键、模拟粘贴独立报告。不得为剪贴板功能顺带开启远程桌面、输入捕获或特权设备访问 |

在有依赖缓存的仓根可只读复核 Linux 编译特性。这里不启动桌面。

```sh
for dep in clipboard-master arboard global-hotkey enigo
do
	cargo tree --offline --locked --manifest-path native/Cargo.toml --target x86_64-unknown-linux-gnu -e features -i "$dep"
done
```

### Linux 建议拆分与验收

| 小步 | 交付范围 | 通过条件 |
|---|---|---|
| LIN-1 | 在 Xfce X11 下建立短冒烟基线，记录会话、实际窗口后端、GPU、监听和快捷键状态 | 未插桩版本可打开、搜索、隐藏、重开。分别记录正常 GPU 与显式软件渲染。每种环境只用合成文本、截图和两个外部编辑器 |
| LIN-2 | 补真实托盘入口及缺失回退 | KDE 或有托盘宿主的桌面能从系统菜单操作。GNOME 无扩展且热键冲突时仍能从桌面启动器重开和退出，登录自启不失联 |
| LIN-3 | 核对 X11 所有权、保护标记、回写和焦点 | 文本和图片各完成一次跨应用往返。选中文本不入库，暂停与受保护数据不入库或外发，回写不产生重复项。切焦不误贴、不误删 |
| LIN-4 | 在 GNOME 与 KDE 的 Wayland 会话中分开记录原生应用和 XWayland 应用，至少覆盖一次无 X11 显示的环境 | 按上表逐能力记为实测可用、降级或未测。外部应用双向核对，不能把 XWayland 命中视为原生通过。拒绝授权后不重试索权 |
| LIN-5 | 经选择后只接入获准的原生接口，保留不支持时的前台方式 | 支持的组合逐项演示授权、正常操作、撤销与退出。缺少协议时无后台采集，前台也不可用时保留本地历史和手动选择文本 |
| LIN-6 | 用隔离用户验证 deb，再对选定发行版验证 AppImage | 核对依赖、桌面文件、图标、只读安装目录、登录启动路径和卸载残留。安装、覆盖和回退后历史一致，自启不指向旧文件。逐包核对架构、摘要和更新入口 |

**待拍板**　A 先承诺 X11，Wayland 仅列通过的前台操作。B 在指定合成器上增加用户显式启用的后台监听，先列协议、隐私提示和撤销方式。建议先 A。是否支持模拟粘贴单独决定。未批准 B 时不启用后台接口，不默认采集 PRIMARY，不通过强制 XWayland 或提升权限绕过桌面限制。
