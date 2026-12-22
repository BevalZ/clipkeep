<p align="center">
  <img src="assets/brand/clipferry-512.png" width="96" alt="拾贴的蓝绿色双页纸飞机图标">
</p>
<h1 align="center">拾贴 ClipFerry</h1>
<p align="center">按 Win+V 找回复制过的文字和图片，在 Windows 与 Android 之间加密互传。</p>
<p align="center">
  <a href="https://github.com/BevalZ/clipkeep/releases/latest">下载 Windows 版</a> ·
  <a href="https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3">下载 Android 版</a> ·
  <a href="RELEASE_NOTES.md">更新说明</a> ·
  <a href="https://github.com/BevalZ/clipkeep/issues">反馈问题</a>
</p>

> **二次开发说明**　拾贴由 [BevalZ](https://github.com/BevalZ) 基于 [Fomovet/clipkeep](https://github.com/Fomovet/clipkeep) 二次开发，沿用 [MIT 许可证](LICENSE)。本项目新增原生 Android 客户端和跨设备加密互传，并优化存储、内存占用和数据恢复。[上游对比](UPSTREAM_COMPARISON.md) · [移植记录](UPSTREAM_INTEGRATION.md)

<p align="center">
  <img src="assets/screenshots/clipferry-main.png" width="50%" alt="Windows 历史面板中的置顶便签、图片缩略图、色值和链接">
  &nbsp;
  <img src="assets/screenshots/clipferry-android.png" width="37.5%" alt="Android 历史列表中的置顶、收藏、搜索和粘贴保存入口">
</p>

截图展示当前源码中的界面。桌面端在浏览器中使用模拟数据，手机端在 Android 15 模拟器中使用示例记录。从 v0.6.3 起，clipkeep 更名为拾贴 ClipFerry。

## 开始使用

历史记录保存在本机，无需注册账号。两端可以独立使用，配对后可以按条发送文字和图片。

| 平台 | 下载文件 | 第一次使用 |
| --- | --- | --- |
| Windows x64 安装版 | `clipkeep-<版本>-windows-x64-setup.exe` | 安装后复制一段文字，按 `Win+V` 呼出面板，点击记录即可粘贴。支持应用内更新。 |
| Windows x64 便携版 | `clipkeep-<版本>-windows-x64-portable.exe` | 直接运行，点击托盘图标打开面板。更新时退出应用并替换程序文件。 |
| Android 9 及以上 | `clipkeep-<版本>-android.apk` | 复制内容后点「粘贴保存」，或从其他应用分享给拾贴。点记录复制，长按可预览、收藏、置顶或发送。 |

Windows 需要 WebView2 Runtime，启动时会请求管理员权限，以便向管理员窗口粘贴。当前 Windows 发布包未做 Authenticode 签名。Android 的 `.aab` 用于商店分发，手机安装请选择 APK。两端分别发布，部分版本只包含 Windows。校验文件 `SHA256SUMS` 随安装包提供。[全部版本](https://github.com/BevalZ/clipkeep/releases) · [Android 签名指纹](RELEASE_NOTES.md#安装包)

## 在 Windows 上查找和整理记录

按 `Win+V` 或点击托盘图标打开面板。常用内容可以置顶或收藏，同一项目的记录可以放进分组。点击标题栏的图钉固定面板，方便连续粘贴。右键托盘图标可以暂停记录。

### Windows v0.10.0 · 标签、模板和备份预览

- **标签补全**　搜索框输入 `#` 或标签前缀，可用方向键和回车补全。候选来自面板已加载记录，最多保留 100 个，不扫描或索引全部历史。
- **模板预览**　在已有模板的「备注与模板」里点击「预览展开结果」。预览会显示最终文本和光标移动距离，不会改剪贴板、历史或目标窗口。敏感剪贴板内容会遮罩，启用敏感忽略规则时拒绝预览。
- **备份导入预览**　选择 `.ckbak` 后先看记录、图片、分组数量和已存在的重复项，再确认导入。预览有效 5 分钟，过期后需重新选择。旧版备份仍可导入。

### 用备注和标签找记录 · Windows v0.9.0

1. 右键一条文字，选择「备注与模板」。图片选择「编辑备注」。在「备注或别名」里输入 `售后回复 #退款 #电商`，点「保存」。备注和标签共用 120 字的输入框，多个标签用空格分开。清空后保存即可移除。
2. 直接搜索 `退款`，可以找到正文、图片文件名或备注里带这个词的记录。只查备注时输入 `/note 退款`，也可以点击卡片上的 `#退款`。单独输入 `/note` 可以查看所有有备注的记录。
3. 点击记录粘贴时只会发出记录内容。备注和标签随 `.ckbak` 备份保存，重复复制相同内容会保留原备注。需要长期保存的记录可以收藏、置顶或移入分组，只有备注的普通记录仍适用容量和按天清理规则。

<p align="center">
  <img src="assets/screenshots/clipferry-template.png" width="45%" alt="给售后回复添加退款和电商标签，并查看模板展开预览">
  &nbsp;
  <img src="assets/screenshots/clipferry-notes.png" width="45%" alt="用 /note 售后 只查备注，卡片上显示可点击的标签">
</p>

### 模板、撤销和整理 · Windows v0.9.0

- **文本模板**　在「查看 / 编辑」里写入 `您好，您的申请已于 {{date}} 受理。`，再在「备注与模板」里勾选「作为文本模板」。启用时自动收藏。输入 `/template` 查找模板。普通粘贴和顺序粘贴会展开变量，智能粘贴处理模板原文，复制、发送和导出保留变量。
- **变量**　`{{date}}`、`{{time}}`、`{{datetime}}` 使用本地日期和时间。`{{clipboard}}` 插入当前可用的剪贴板文字，遵守忽略应用和忽略敏感文本的设置。结果上限 2 MiB。`{{cursor}}` 可以出现一次，后面最多 256 个字符。拾贴用向左键移动光标，复杂表情和部分编辑器可能出现偏移。
- **撤销删除**　单条或批量删除后，5 秒内点「撤销」，或在搜索框为空时按 `Ctrl+Z`。连续删除可从最近一次开始逐次撤销。清理历史、随分组删除内容、粘贴并删除均为永久操作。
- **粘贴并删除**　右键选择该操作后，拾贴会在成功发送粘贴按键后删除记录。收藏、置顶和分组记录会再次确认。目标程序是否接收了内容由该程序决定。
- **排列和显示**　在「剪贴板」清空搜索并退出多选，拖动置顶卡片调整顺序。在「设置 → 列表密度」选择紧凑、标准或舒适，默认标准。
- **来源与清理**　右键有来源的记录可直接忽略该应用后续的复制。修改按天清理的天数时，设置页会先估算待清理的条数、图片数和空间。

### Windows v0.8.0 新功能

- **复制来源与应用黑名单**　Windows 在卡片上显示可识别的剪贴板所有者。用 `/app:chrome` 搜索程序名片段。在「设置 → 隐私 → 忽略以下应用」填入 `KeePass.exe` 一类的文件名，命中后跳过记录和自动发送。所有者可能是中转程序，也可能无法识别，此时按实际识别结果处理。
- **多选管理**　按 `Ctrl` 点击进入多选，再点「批量操作」。可以全选已加载记录（`Ctrl+A`，最多 1000 条）、反选、收藏、置顶、移入或移出分组、发送到设备。选中两条及以上纯文本可按选择顺序逐行导出 TXT。确认批量删除会移除选中的全部记录，包含收藏、置顶和分组记录。v0.9.0 起可在 5 秒内撤销。
- **图片保存**　右键图片或打开大图预览，点「另存为 PNG」保存历史中的原图。
- **保留天数**　在「设置 → 存储」选择 7、30、90 天或自定义 1～3650 天，默认 `0` 表示不限。点击保存会立即按最近更新时间清理过期的普通历史，收藏、置顶和分组记录受保护。启动时再次检查，之后每隔至少 24 小时在保存新记录时检查。
- **便携数据**　将 `portable.flag` 空文件放在程序旁，历史、图片和常规设置随文件夹携带。切换步骤见下方「数据、备份与升级」。
- **常用排序**　用 `/freq` 按累计次数排序，重复采集和使用都会计数。用 `/old` 看最早更新的记录，`/large` 看体积最大的记录。排序可与筛选组合，单独排序无法触发清理。
- **隐私保护**　点击标题栏暂停按钮，选「忽略下一次复制」，跳过下一次可采集的外部复制后自动恢复。「设置 → 隐私」可分别开启列表遮罩、忽略敏感文本、禁止敏感文本自动发送。三项默认关闭。规则识别疑似验证码、手机号、卡号和密钥，可能漏判或误判。列表只检查预览的前 400 个字符，按 `Space` 可看原文。忽略和自动发送规则检查本机复制的全文。手动粘贴、发送和导出仍使用原文。
- **清除链接追踪参数**　右键文本选「智能粘贴 → 清除链接追踪参数」。一次可以处理多个 HTTP 或 HTTPS 链接，去掉 `utm_*`、`gclid`、`fbclid` 等参数，保留其他参数、原编码和页内定位。

<p align="center">
  <img src="assets/screenshots/clipferry-batch.png" width="45%" alt="多选两条文本后，通过批量操作菜单管理记录、发送或导出 TXT">
  &nbsp;
  <img src="assets/screenshots/clipferry-privacy.png" width="45%" alt="隐私设置中的敏感内容遮罩、自动发送限制和应用黑名单">
</p>

### Windows v0.7.0 新功能

- **多选与合并**　按 `Ctrl` 点击记录，或右键选「多选」。继续点击可增减条目，按 `Shift` 点击可连续选择。卡片上的数字表示选择顺序，可点「反序」倒过来。选中至少两条纯文本后，可以用换行、空格、逗号或自定义字符分隔，也可以直接拼接。合并复制上限为 2 MiB。
- **顺序粘贴**　在 Windows 上选中多条文字或图片，点「顺序粘贴」送出第一条。把光标移到下一个输入位置，按呼出面板的快捷键（默认 `Win+V`）或点「粘贴下一条」。失败时可以重试当前条目。点击多选栏的关闭按钮，或在面板内按 `Esc` 退出。
- **智能粘贴**　右键文本选择「智能粘贴」，可以去空白、合为一行、去空行、去重复行、转换大小写、提取数字、去外层引号，或进行 URL 编解码。处理只作用于本次粘贴，历史保留原文。
- **定时暂停**　点击标题栏的暂停按钮，选择 5、15、30 或 60 分钟，到期自动恢复。也可以手动暂停，点击面板提示条提前恢复。重启应用会恢复记录。
- **快速发送**　按 `Ctrl+E` 或右键选「发送到上次设备」，目标为上次手动发送成功的设备。首次使用时，只有一台已配对设备就直接发送，多台则打开设备列表。自动同步独立设置。
- **按大小查找和清理**　用 `/size>1mb` 查找大于 1 MiB 的记录，或用 `/size>1kb /size<10kb` 组合上下限。大小使用整数，默认单位为字节，KB、MB、GB 逐级按 1024 换算。输入 `/img /size>1mb clean` 可以预览可清理的大图。

### 搜索与清理

在搜索框输入关键词查找正文、图片文件名、备注或标签。多个词用空格分隔，所有词都要匹配。输入 `/` 打开指令列表，用方向键选择，按 `Tab` 或 `Enter` 补全。可以组合多个条件。

| 想做什么 | 输入示例 |
| --- | --- |
| 只看备注中含「发票」的图片 | `/img /note 发票` |
| 只看带退款标签的模板 | `/template /note #退款` |
| 包含「会议」和「纪要」，排除草稿 | `会议 纪要 -草稿` |
| 匹配连续短语 | `"release notes"` |
| 整条备注与短语完全相符 | `/note ="release notes"` |
| 找到 Chrome 中最常用的链接 | `/app:chrome /freq /link` |
| 找到最大的图片 | `/large /img` |
| 找到今天的会议记录 | `/today 会议` |
| 找最近 7 天文件名含「截图」的图片 | `/7d /img 截图` |
| 找收藏过的 GitHub 链接 | `/fav /link github` |
| 按月份查找发票 | `/2026-01to2026-03 发票` |
| 搜索字面文本 `/img` | `//img` |
| 预览近 7 天可清理的链接 | `/7d /link clean` |

还可以用 `/text`、`/pin`、`/git`、`/cmd`、`/ip`、`/json`、`/path`、`/email`、`/color` 和 `/key` 筛选。选中 HEX 色值后可预览颜色，复制为 HEX、RGB 或 HSL。

**批量清理**需要在筛选条件后追加 `clean` 或 `/clean`。面板会显示待删条数、图片数量、预计释放空间和受保护条数。点击「确认清理」或按 `Ctrl+Enter` 会永久删除全部匹配的普通记录，包括尚未滚动加载的记录。收藏、置顶和已分组的记录会保留。按 `Esc` 可取消清理并保留筛选条件。

<p align="center">
  <img src="assets/screenshots/clipferry-clean.png" width="46%" alt="深色模式下预览近七天链接的清理范围，三条待删，两条保留">
  &nbsp;
  <img src="assets/screenshots/clipferry-settings.png" width="44%" alt="常规设置中的主题、开机自启、窗口位置、图片记录与删除确认">
</p>

### 常用快捷键

| 按键 | 操作 |
| --- | --- |
| `↑` / `↓`、`PageUp` / `PageDown` | 选择记录或翻页 |
| `Enter` / `Shift+Enter` | 粘贴到原输入位置 / 仅复制 |
| `Ctrl+1` ～ `Ctrl+9` | 按卡片上的数字粘贴第 1～9 条 |
| `Space` / `Ctrl+Space` | 预览全文或图片，在搜索框输入关键词时用 `Ctrl+Space` |
| `Ctrl+O` | 用默认浏览器打开记录中的首个 HTTP 或 HTTPS 链接 |
| `Ctrl+P` / `Ctrl+S` | 切换置顶 / 收藏 |
| `Delete` / `Ctrl+D` | 删除选中记录。`Delete` 默认弹窗确认，`Ctrl+D` 直接删除 |
| `Ctrl+Z` | 搜索框为空时，在 5 秒内撤销最近一次单条或批量删除 |
| `Tab` / `Shift+Tab` | 切换剪贴板、收藏和分组 |
| `Esc` | 关闭当前菜单、清空搜索或收起面板 |

## 在电脑和手机之间传送

1. 在电脑上打开「设置 → 局域网传送」，启用「接收其他设备的文本和图片」。在「本机配对码」下选择手机可访问的地址，点击复制。
2. 让手机和电脑连上同一 Wi-Fi。在手机上点「设备 → 扫描响应设备」，选中电脑，粘贴完整配对码，勾选「建立双向配对」并点「添加」。手机接收内容时需开启「后台接收」。
3. 在电脑上右键点击记录，或在手机上长按记录，选择「发送到设备」并选中对方。收到的内容默认存入历史。开启「收到后复制」后，可直接在目标应用中粘贴。

<p align="center">
  <img src="assets/screenshots/clipferry-lan.png" width="52%" alt="电脑端的局域网传送设置，包含接收、自动发送和本机配对码">
  &nbsp;
  <img src="assets/screenshots/clipferry-android-lan.png" width="33.4%" alt="手机端的设备菜单，包含后台接收、扫描、手动添加和配对管理">
</p>

- **自动发送**默认关闭。电脑可以指定「本机复制后自动发送」的目标，手机可在「设备 → 复制与同步设置」中开启前台监听。收到的内容不会自动回传。Android 10 及以上限制后台读取剪贴板，省电策略或强制停止也可能中断后台接收。
- **连接方式**支持局域网和可达的私网 IPv4。防火墙需允许 TCP 和 UDP 端口 `45788`。使用 Tailscale 时，在手机扫描框填入目标设备的 Tailscale IPv4 或 MagicDNS 名称。[Android 配对指南](android/README.md)
- **传输范围**为单条文本或图片。Windows 批量发送时按选择顺序逐条传输，失败后保留未成功的条目，方便重试。单条文本上限 2 MiB，PNG 上限 8 MiB 和 1600 万像素。支持 256 KiB 加密分块，完整校验后保存。当前不支持断点续传、任意文件或整库同步。[传输协议](LAN_PROTOCOL.md)
- **配对码含接收密钥**，请通过可信渠道传递。设备发现仅广播发现请求，配对码由用户提供。若配对码泄露，可重置本机配对码并重新配对。

## 数据、备份与升级

| | Windows | Android |
| --- | --- | --- |
| 数据位置 | 默认使用 `%APPDATA%\com.clipkeep.clipboard\` | 应用私有目录 |
| 普通历史容量 | 默认 500 MiB，可调整，设为 `0` 表示不限容量 | 默认 50 MiB |
| 自动清理时保留 | 收藏、置顶、已分组的记录 | 收藏、置顶的记录 |
| 备份 | 在设置中导出或合并导入 `.ckbak`，包含记录、图片、收藏、分组、备注和模板 | 暂不支持桌面备份格式 |

两端按完整文本和图片内容去重，超出容量时从最早的普通记录开始清理。本地数据库和备份文件均为明文，跨设备传输采用认证加密。

**启用便携数据（Windows）**　先从托盘退出拾贴，把便携程序放在可写文件夹，同目录新建名为 `portable.flag` 的空文件，再运行程序。「设置 → 数据 → 便携数据目录」会显示程序旁的 `data` 文件夹。首次使用时可通过 `.ckbak` 导入原历史。更新时退出后只替换程序，迁移时带上标记文件与整个 `data` 文件夹。退出后移除标记即可切回默认目录，两份历史相互独立。设备配对、密钥和自动发送配置单独存于当前电脑的 `%APPDATA%\com.clipkeep.clipboard\portable-lan\`。

拾贴沿用原应用标识、数据目录和备份格式。Windows 安装目录、程序文件和发布包名称中仍可见 `clipkeep`，应用内更新来源为本仓库。Android 正式版可覆盖同签名旧版。上游程序与本项目可能共用 Windows 数据目录，切换前请退出旧实例并导出备份。

**升级到 Windows v0.10.0 前请先导出备份。** 数据库 schema 仍为 6，旧版可能无法打开升级后的数据库。仍可导入早期 `.ckbak`。新版备份还会保存备注、标签、模板状态、来源、使用次数和置顶顺序。合并相同内容时优先保留已有备注和本地模板状态，使用次数取较大值。

## 从源码构建

### 桌面端

需要 Node.js 24、Rust stable 和 [Tauri 2 平台依赖](https://v2.tauri.app/start/prerequisites/)。前端使用 Vue 3、TypeScript 和 Vite，历史存储使用 SQLite。以下命令从仓库根目录运行。

```sh
npm --prefix ui ci
cd native
node ../ui/node_modules/@tauri-apps/cli/tauri.js dev
```

退出开发模式后，在 `native` 目录执行 `node ../ui/node_modules/@tauri-apps/cli/tauri.js build -- --locked` 构建发布包。仅检查前端时，在仓库根目录运行 `npm --prefix ui run build`。

### Android

需要 JDK 17 或 21、Android SDK Platform 35 和 Build Tools 35.0.0。从仓库根目录运行以下命令，调试包生成在 `android/app/build/outputs/apk/debug/`。

```sh
cd android
./gradlew :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
```

[Android 构建与测试](android/README.md) · [持续集成](.github/workflows/ci.yml) · [发布流程](.github/workflows/release.yml) · [性能基准](PERFORMANCE.md) · [内存说明](MEMORY.md) · [可靠性记录](RELIABILITY.md)

## 许可证与致谢

本项目保留上游版权声明，按 [MIT 许可证](LICENSE) 开源。感谢 [Fomovet/clipkeep](https://github.com/Fomovet/clipkeep) 的原作者及所有上游贡献者。
