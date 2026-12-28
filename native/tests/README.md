# Windows 焦点回归

需要可交互的 Windows 桌面、Rust MSVC 工具链、Python 和 Playwright。测试会创建临时窗口并切换前台，期间不要操作其他窗口。剪贴板在测试结束时还原；不支持安全快照的格式会在改写前终止测试。

在仓库根目录安装测试依赖并启动 Vite：

```powershell
python -m pip install playwright
python -m playwright install chromium
npm --prefix ui run dev
```

另开终端编译原生测试窗口并运行：

```powershell
cargo build --manifest-path native/Cargo.toml --example focus_probe --locked
python native/tests/focus_regression.py --probe native/target/debug/examples/focus_probe.exe
python ui/tests/focus_ipc_smoke.py
```

`focus_regression.py` 直接引用生产 `focus.rs` 和 `win.rs`：两个 EDIT 各粘贴 20 次，浏览器 input、textarea、contenteditable 各 20 次，另验证固定面板在同一窗口切换输入框后的 4 次连续粘贴；覆盖原光标、控件隔离、500ms 修饰键超时、释放等待、外部切换、旧会话、控件销毁和窗口关闭。`focus_ipc_smoke.py` 使用官方 Tauri mock 验证前端并发与提示，不代表原生验收。

## 快捷键唤起后直接搜索

在隔离的 Windows 桌面上，准备一张图片和一条能用独有关键词找到的文字，在浏览器输入框中选好光标位置。按 `Win+V`，确认拾贴窗口在前台后立即输入 `/img` 或该关键词。首次唤起和重复唤起都应保留完整搜索词，且只选中对应记录。按两次 `Esc` 后，原输入框、光标和系统剪贴板应保持原样。资源管理器重命名时应继续由文件名输入框接收键盘输入。

检查快速输入时只等 Windows 前台窗口切换，不要先点击搜索框或等待历史加载。核对粘贴时的剪贴板所属窗口则需要等到页面获得焦点并显示列表。Windows 隐藏面板会保留一个空的搜索框，前台切换期间落在页面上的首个字符也会转入搜索框。

`focus_ipc_smoke.py` 模拟显示通知延迟，覆盖输入法组词、光标、筛选指令、取消显示和过期的启动状态。`history_location_smoke.py` 检查上次浏览深层记录后直接搜索，再按回车时选中的是新结果。

## 完整 Tauri 验收

完整 Tauri 验收需要独立标识和数据目录。以下配置只用于测试，不能用于交付。

```powershell
$qaConfig = Get-Content native/tauri.conf.json -Raw | ConvertFrom-Json
$qaConfig.identifier = 'com.clipkeep.clipboard.focus-qa'
$qaConfig.productName = 'clipkeep Focus QA'
$qaConfig.app.windows[0].title = 'clipkeep Focus QA'
$qaConfig.app.windows[0] | Add-Member additionalBrowserArgs '--remote-debugging-port=9224'
$env:TAURI_CONFIG = $qaConfig | ConvertTo-Json -Depth 12 -Compress
cargo build --manifest-path native/Cargo.toml --locked
Remove-Item Env:TAURI_CONFIG
```

首次启动前，在 `%APPDATA%/com.clipkeep.clipboard.focus-qa/settings.json` 写入 UTF-8 JSON `{"hotkey":"ctrl+alt+v","checkUpdateOnStart":false}`，然后启动此 debug EXE（建议复制到单独测试目录）。保持 Vite 运行，执行：

```powershell
python native/tests/focus_app_regression.py --probe native/target/debug/examples/focus_probe.exe
```

该脚本检查独立数据目录后才进行操作，使用真实 IPC、Ctrl+Alt+V 钩子、鼠标、Enter、Ctrl+1、Shift+Enter、Esc 和关闭按钮。还会验证外部隐藏、4096×4096 图片准备及取消后快速唤起。不要同时运行两组桌面测试。

## 剪贴板被改写时取消自动粘贴

在同一独立 QA 环境中，开启图片采集、取消固定面板，并安装 Windows 英语 OCR 组件。使用上面编译的新版 `focus_probe.exe`。

```powershell
python native/tests/paste_guard_regression.py --probe native/target/debug/examples/focus_probe.exe
```

脚本按住 Ctrl，等拾贴写完剪贴板、原输入框恢复焦点后，从另一个测试窗口复制文字，再松开 Ctrl。两个原生输入框都应保持原样，测试窗口收到的 Ctrl+V 次数不增加，剪贴板保留外部复制的内容。另有未改写剪贴板的对照组。测试覆盖重复复制相同文字、超时、文本转换、模板光标、OCR 修改稿、TXT 文件、图片与图片文件。脚本会逐字节核对 TXT 和 PNG 文件，并检查取消「粘贴并删除」后原记录仍能重试。测试会在 QA 目录中保留合成记录。

## 图片文字预览

在单独的 QA 实例中确保启用图片采集、关闭固定窗口，并安装 Windows 英语 OCR 组件。保持上面的 Vite 和调试配置，运行以下命令。

```powershell
python native/tests/ocr_app_regression.py --probe native/target/debug/examples/focus_probe.exe
```

脚本创建一张含金额的测试图，检查 Windows OCR 输出、对照原图、选区复制与剪切、全文复制和原光标粘贴。脚本会临时删除这张图片并撤销删除，检查粘贴失败后能否复制修改稿。还会验证取消固定时失焦清除草稿、固定时切换输入框阻止粘贴，以及编辑后的文字没有进入历史。测试图片会留在 QA 数据目录中。

脚本还会主动保存纠正后的图片文字，在普通搜索和 `/ocr` 中查找原图，验证未保存的修改随预览关闭而丢弃。最后更新并移除已保存的文字，检查原图、剪贴板和两个输入框的内容保持不变。

前端模拟回归可在 Vite 运行时单独执行 `python ui/tests/ocr_smoke.py`，覆盖输入法、超长文本、资源管理器重命名、定位、重试、旧请求和保存失败等情况。

## 交付程序与报告

交付 EXE 启动后，还可运行 `focus_release_smoke.py --exe <交付EXE> --pid <已核实的修复版进程ID> --probe <focus_probe.exe>`。该检查通过真实单实例唤起和原生按键验证 Enter、Ctrl+1、Shift+Enter、Esc，断言窗口确实属于给定进程，且返回两个原生控件各自的光标位置。

默认报告和截图写到 `docs/focus-qa/`（本地忽略目录）。可用 `--output` 指定报告目录；两个浏览器测试均可用 `CLIPKEEP_QA_BROWSER_EXE` 指定独立 Chromium。Tauri 测试使用应用自身的 WebView2。测试结束后退出 QA 实例并停止 Vite，交付构建使用默认标识、不启用调试端口。
