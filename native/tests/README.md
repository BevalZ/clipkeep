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

## C4 中文输入法与资源管理器实机补测

[引导脚本](windows_interaction_regression.py)只补中文组词、真实资源管理器重命名，以及恢复原输入框后切换焦点的检查。它复用[粘贴保护脚本](paste_guard_regression.py)的文字对照组，无需 OCR 组件。已登记的图片、文件、模板和 OCR 验收见[可靠性记录](../../RELIABILITY.md#windows-桌面验收)。

使用没有日常数据的交互式 Windows 桌面。按上文[完整 Tauri 验收](#完整-tauri-验收)编译并启动同一提交的 QA 程序和 Vite，编译 `focus_probe.exe`。使用全新的 `%APPDATA%/com.clipkeep.clipboard.focus-qa`、默认列表、开启采集、取消固定，退出其他拾贴实例。准备一个可删除的临时文件，装好中文拼音输入法。测试会改写系统剪贴板并在结束时尝试还原，合成记录会留在 QA 历史中。

```powershell
git rev-parse HEAD
$ime = Read-Host '中文输入法名称和版本'
python -X utf8 -u native/tests/windows_interaction_regression.py --probe native/target/debug/examples/focus_probe.exe --ime "$ime"
```

1. **组词与返回**　面板显示后等脚本提示，在搜索框用真实输入法键入 `piao`，停一秒，浏览候选并选「票」，不再按回车。脚本观察组合开始、更新、结束和快速筛选禁用状态，核对命中项与排除项、焦点及光标。脚本连发两次 Esc，第一次清空搜索，第二次收起。原 EDIT、选区、文字、剪贴板序号和 Ctrl+V 计数应保持原样。
2. **重命名**　按提示在真实资源管理器选中临时文件，按 F2，等两秒，按 `Ctrl+Alt+V`。看到重命名提示后等两秒，再按相同快捷键收起。等待脚本确认后再按 Esc 取消重命名。检查显示前、显示中和收起后仍为同一窗口与 Edit，搜索框禁用，面板未获键盘焦点。脚本要求窗口和 Edit 与桌面外壳同进程，独立进程打开的文件夹可改用下方手工记录。
3. **发送前检查**　切回英文输入，回终端按回车，之后不要操作桌面。脚本在按住 Ctrl 时等待剪贴板写入并恢复原 EDIT，再按下表操作。按下到释放 Ctrl 的请求用时达到 500 ms 时该样本不通过，避免与单纯等待修饰键超时混淆。

| 释放 Ctrl 前的操作 | 测试窗口收到 Ctrl+V 次数 | 两个 EDIT 与剪贴板 |
|---|---:|---|
| 不干预 | 1 | 文字插入原光标，另一框不变 |
| 从探针复制不同文字 | 0 | 两框原样，保留新序号，提示剪贴板变化 |
| 从探针再次复制相同文字 | 0 | 两框原样，保留新序号，提示剪贴板变化 |
| 只将焦点移到同一窗口的另一个 EDIT | 0 | 两框文字不变，焦点留在新框，序号不变，返回焦点错误 |

**报告**　默认写入 `docs/focus-qa/c4-<UTC时间>.json`，保留检出提交、应用版本、Windows、WebView2、输入法、已测结果和停止阶段。输入法名称由操作者填写，组合事件本身不能证明使用了哪种输入法。Ctrl+V 按测试窗口实际收到的次数统计。最后一次检查与发送、接收程序读取之间仍有时间差。

手工报告可替代交互式 CI。记录日期、提交、QA 构建与系统环境、输入法、实际按键、组词和重命名时的焦点、四组对照各自的序号变化、按键次数及两个控件结果。附探针输出或脱敏观察记录，逐项标明通过、失败或未测。不能观察按键次数时写明未测，不能从输入框文字没变推断未收到按键。请勿附上真实剪贴板内容或配对信息。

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
