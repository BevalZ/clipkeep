## 拾贴 ClipFerry v0.25.0 · Windows、Linux 和 Android 收藏与分组筛选

| 平台 | 下载 |
| --- | --- |
| Windows x64 | [安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-windows-x64-setup.exe) · [便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-windows-x64-portable.exe) |
| Linux x64 | [deb](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-linux-x64.deb) · [AppImage](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-linux-x64.AppImage) |
| Android 9 及以上 | [安装 APK](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-android.apk) · [商店分发 AAB](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-android.aab) · [签名信息](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/android-signature.txt) |

macOS 暂缓发布，本版不含 DMG。下载后用 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/SHA256SUMS) 核对同名文件。

### 组合筛选记录

在 Windows、Linux 和 Android 的搜索框里，先写指令，再写关键词。可以单独使用，也可以把两个状态放在一起，顺序不限。

| 想找的记录 | 输入示例 |
| --- | --- |
| 已收藏、已分组 | `/fav /grouped` |
| 已收藏、未分组 | `/fav /ungrouped` |
| 未收藏、已分组，含「车票」 | `/unfav /grouped 车票` |
| 未收藏、未分组，含「发票」 | `/unfav /ungrouped 发票` |

- 筛选保留当前收藏或分组范围，不改变记录。置顶和收藏各自独立。要查找字面文字 `/grouped`，输入 `//grouped`。
- 桌面版可以点「筛选」选择条件。修复搜索结果超过 1,000 条时，滚到最后仍只显示 1,000 条的问题。
- Android 按相同条件翻页。定位到历史记录再返回时，会恢复原来的筛选和选中项。

APK 沿用原签名，可覆盖安装。Windows 文件未作 Authenticode 签名。Linux 复制后请手动粘贴。

---

## 拾贴 ClipFerry v0.24.1 · Windows、Linux 和 Android 分组目录与组内搜索

| 平台 | 下载 |
| --- | --- |
| Windows x64 | [安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.24.1/clipkeep-0.24.1-windows-x64-setup.exe) · [便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.24.1/clipkeep-0.24.1-windows-x64-portable.exe) |
| Linux x64 | [deb](https://github.com/BevalZ/clipkeep/releases/download/v0.24.1/clipkeep-0.24.1-linux-x64.deb) · [AppImage](https://github.com/BevalZ/clipkeep/releases/download/v0.24.1/clipkeep-0.24.1-linux-x64.AppImage) |
| Android 9 及以上 | [安装 APK](https://github.com/BevalZ/clipkeep/releases/download/v0.24.1/clipkeep-0.24.1-android.apk) · [商店分发 AAB](https://github.com/BevalZ/clipkeep/releases/download/v0.24.1/clipkeep-0.24.1-android.aab) · [签名信息](https://github.com/BevalZ/clipkeep/releases/download/v0.24.1/android-signature.txt) |

macOS 暂缓发布，本版不含 DMG。下载后用 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.24.1/SHA256SUMS) 核对同名文件。

### Android 上整理文字和图片

1. 点「分组 → 新建分组」，或长按记录，选「移动到分组 → ＋ 新建分组并移入」。改选另一个分组会替换原归属，取消不会移动。
2. 收起目录时搜组名，点开后只搜组内记录。点另一组可用相同关键词继续找。长按记录选「定位到历史记录」，看完上下文后点「返回搜索结果」回到原组。
3. 长按组名可重命名或删除分组。删除分组会保留记录。普通清理和容量回收都会保留已分组、收藏或置顶的记录。

APK 沿用原签名，覆盖升级时自动迁移旧数据库。分组只保存在本机，设备间传送文字和图片时不附带分组。

### 桌面版

Windows 和 Linux 共用分组目录，展开后可搜索，拖到高亮的目标分组后松开即可归组。Windows 保留 v0.24.0 的自定义 Combo。Windows 文件未作 Authenticode 签名。

- **Linux**　AppImage 在强制软件渲染的 X11 会话中保留 EGL 驱动发现，避免面板空白。在 X11 可从设置开启本机记录，选中内容复制后请手动粘贴。Wayland 和 XWayland 不支持后台记录、全局快捷键和模拟粘贴。

---

## 拾贴 ClipFerry v0.24.0 · 分组目录与自定义 Combo（Windows x64）

**[下载安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.24.0/clipkeep-0.24.0-windows-x64-setup.exe)**　·　[下载便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.24.0/clipkeep-0.24.0-windows-x64-portable.exe)　·　[SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.24.0/SHA256SUMS)

### 拖放卡片，直接归组

- 点「分组」直接进入目录页。每个分组占一行，点击后在下方展开缩进卡片。收起时可搜索分组名称，展开后可搜索组内记录、预览、多选或粘贴。
- 拖动卡片时右侧会显示分组栏。移到高亮的目标目录后松开，就能把卡片移过去，原分组归属会被替换。拖动已选卡片可以整组移动。按 Esc 可取消归组。

### 同一组里，先用顿号，再按 Tab

1. 按 `Win+V`，清空搜索框，点「Combo」，依次选好「苹果」「梨」「共两份」三条记录。
2. 保留底部默认的 `Tab`，点第一条和第二条之间的 **＋**，选「自定义文字」，点 `、` 再点「应用」。
3. 点「确认组合」，定位到第一格，按住 `Ctrl`，在 350 毫秒内连按两次 `V` 后松开。若表单用 Tab 换格，第一格会填入「苹果、梨」，第二格会填入「共两份」。

要给整组使用相同的符号，在底部把「默认」设为「自定义文字」，输入逗号、顿号或一段文字即可。单独设置的位置可以改回「跟随默认」。调换记录顺序时，分隔内容保留在原位置。最后一条之后不再插入。

**新增 Enter 回车键。** 在聊天框或表单中，Enter 可能发送消息或提交表单，请先确认目标应用的行为。组合仅生效一次，执行时可按 Esc 中止后续步骤。

### 如何升级

安装版可在「设置 → 关于与更新」检查更新，下载后点「立即安装」。便携版请先从托盘退出，再替换程序文件。使用便携数据时，请保留 `portable.flag` 和整个 `data` 文件夹。

Windows 程序未做 Authenticode 签名。手动下载后请按[校验步骤](https://github.com/BevalZ/clipkeep/blob/v0.23.0/README.md#开始使用)核对文件。Android 继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。

---

## 拾贴 ClipFerry v0.23.0 · 粘贴 Combo 与多选删除（Windows x64）

**[下载安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.23.0/clipkeep-0.23.0-windows-x64-setup.exe)**　·　[下载便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.23.0/clipkeep-0.23.0-windows-x64-portable.exe)　·　[SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.23.0/SHA256SUMS)

### 用 Combo 一次填好姓名、电话和地址

1. 按 `Win+V`，清空搜索框，点「Combo」。依次搜索并点选姓名、电话和地址。切换关键词会保留已选记录，可以拖动或用箭头调整顺序。
2. 确认表单按 `Tab` 能依次跳到这三格，保留默认的「Tab · 下一格」，点「确认组合」。
3. 把光标放在姓名栏，按住 `Ctrl`，在 350 毫秒内连按两次 `V`，再松开。拾贴会依次粘贴三条记录，最后一条粘贴完就停。

每组可选 2–32 条文字或图片。要粘贴在同一处，可选「Space · 空格」或「不插入」。组合只生效一次，触发前重开面板可取消。执行中按 `Esc` 可停止后续粘贴，已填入的内容会保留。遇到会自动提交或跳回第一格的表单，建议用「顺序粘贴」逐项核对。

### 多选删除与撤销

- 按住 `Shift` 点击首尾两条，可选中整个范围。按住 `Alt` 或 `Ctrl` 可逐条增减。松开修饰键后按 `Del`，只删除选中的记录。默认先确认，按 `Esc` 取消并保留选区。
- 误删后 5 秒内点「撤销」可恢复整组。搜索框为空时也可按 `Ctrl+Z`。修复了关闭删除提示后，右键点击记录再按 `Del` 会导致 `Ctrl+Z` 失效的问题。

### 预览与键盘操作

从文字编辑返回预览时，拾贴会保留阅读位置。对照原图查看识别文字时，选区和阅读位置也会保留。暂停记录菜单现在可以用键盘打开并选择暂停时长。

### 如何升级

安装版可在「设置 → 关于与更新」检查更新，下载后点「立即安装」。便携版请先从托盘退出，再替换程序文件。使用便携数据时，请保留 `portable.flag` 和整个 `data` 文件夹。

Windows 程序未做 Authenticode 签名。手动下载后请按[校验步骤](https://github.com/BevalZ/clipkeep/blob/v0.23.0/README.md#开始使用)核对文件。Android 继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。

---

## 拾贴 ClipFerry v0.22.0 · 图片翻页提速与更新说明（Windows x64）

**[下载安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.22.0/clipkeep-0.22.0-windows-x64-setup.exe)**　·　[下载便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.22.0/clipkeep-0.22.0-windows-x64-portable.exe)　·　[SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.22.0/SHA256SUMS)

### 在长列表里找回一张截图

按 `Win+V`，输入 `/img` 只看图片。用 `↑`、`↓` 选中一张，按空格看原图，再按一次空格继续翻。新版简化了卡片阴影，连续翻到较早的图片时，下一页能更快显示。图片顺序、搜索规则和原图质量保持不变。

在十万条历史的两组测试里，连续翻八页的总耗时（p95）从约 **1.09 秒**降到 **0.68 秒**。数据来自 Linux WebKitGTK，Windows 上的实际耗时会随设备和历史内容变化。[查看测量方法与结果](https://github.com/BevalZ/clipkeep/blob/v0.22.0/PERFORMANCE.md#p2-实测对照)

### 升级后，一眼看完本版变化

升级后首次打开主面板，会出现一个小窗。按 `Esc` 或点「知道了」就能继续搜索。每个版本只自动显示一次，全新安装时不会弹出。

- 从托盘启动时，小窗会等到你打开主面板。正在输入搜索词或给文件重命名时，提醒会顺延。
- 想再看一次，打开「设置 → 关于与更新 → 更新说明」。摘要可以离线阅读，点「完整说明」会在浏览器中打开本版发布页。

### 如何升级

- **安装版**　打开「设置 → 关于与更新」，点「检查更新」，下载后点「立即安装」。
- **便携版**　先从托盘退出拾贴，再替换程序文件。已启用便携数据的用户请保留 `portable.flag` 和整个 `data` 文件夹。

本版沿用现有数据格式。Windows 程序未做 Authenticode 签名，手动下载后可按[校验步骤](https://github.com/BevalZ/clipkeep/blob/v0.22.0/README.md#开始使用)核对文件。Android 继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。

---

## 拾贴 ClipFerry v0.21.0（Windows x64）

### 按 Alt 拆分文字

选中一条文字，按 `Space` 预览，再单按一次 `Alt` 或点「拆分」。输入快递信息时，点手机就只粘贴手机号，点地址就只粘贴地址。在列表里按 `F4` 可以直接拆分。

- 在本机识别姓名、地址、手机、座机和分机、网址、邮箱、密钥及验证码。图片识别结果支持拆分当前草稿。识别出的密钥和验证码在片段列表中遮罩，点选时传递完整值。
- 按 `1` 到 `9` 直接粘贴，或用 `↑`、`↓`、`Home`、`End` 选择后按 `Enter`。点击行尾的复制图标、按 `Ctrl+C` 或 `Shift+Enter` 只复制并保留列表。按 `Alt` 或 `Esc` 返回原文。
- 相同片段按首次出现的顺序显示，最多 80 项。拆分不会改写原记录。遇到复杂格式可返回原文手动选择。

### 快捷键与滚动

- 列表和文字预览中按 `F2` 可以直接编辑。原文预览支持 `Ctrl+O` 打开首个 HTTP 或 HTTPS 链接。
- 修复 `Alt+Enter`、`Alt+Space`、`Ctrl+Alt+D` 可能误触粘贴、预览和删除的问题。组合键不会触发拆分，搜索和编辑时单按 `Alt` 后仍能继续输入。选取片段时不会误删整条记录。
- 删除单条记录时，焦点在「取消」上按回车会取消删除。修复组合键可能误触单条删除、批量删除和「一键清除重复」确认按钮的问题。
- 历史、搜索、收藏和分组列表滚动到第一张或最后一张卡片就停止。定位时尽量居中，靠近首尾时贴边。「回到顶部」移至搜索栏，避免挡住末张卡片。

Windows 安装版支持应用内更新。使用便携版时请从托盘退出，再替换程序文件。Windows 发布包未做 Authenticode 签名，可用 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.21.0/SHA256SUMS) 核对下载。Android 保持 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.21.0/README.md)

---

## 拾贴 ClipFerry v0.20.0（Windows x64）

### 一键清除重复

在搜索框输入 `/dedup` 后按 Enter，或点「设置 → 存储 → 一键清除重复」。两处都会先列出全部历史中的重复组，标明保留项、待删项和预览文字。**点击「确认清理全部」后永久删除，无法撤销。** 如果重复组在预览后发生变化，拾贴会请你重新核对。

- 完全相同的文本，以及仅首尾空白、行尾空白或 CRLF/LF 换行格式不同的文本，会归入同一组。文章内部的重复行、缩进和空行保留。常用记录不会因为复制或粘贴次数多而被清理。
- 每组优先保留收藏、备注、分组信息最全的一条，同分选最近更新的原文。合并收藏、不同备注、分组、置顶和模板状态，累计使用次数。
- **如需保留清理前的记录和分组，请先在「设置 → 数据」导出备份。** 跨分组合并后，在本机各原分组中都能找到保留项。此后导出的备份只保存它的主分组。

### 外观与预览

- 在「设置 → 常规 → 界面材质」选择经典、轻透或苹果风。经典仍是默认选项。轻透背景不透明度可在 82%–100% 之间调节，默认 88%，正文和菜单保持实底。
- 双击预览中的正文即可编辑，按 Ctrl+Enter 保存，Esc 放弃修改。双击原图可编辑图片文字，优先打开当前草稿或已保存的文字。仅输入 `/img` 筛选时，按空格打开或关闭图片预览，按 Shift+Space 输入空格继续搜索。
- 启动时并行准备历史与面板，滚动时复用已测量的卡片高度。取消搜索后停止旧请求的后续翻页，隐藏面板时释放文本预览缓存。

Windows 安装版支持应用内更新。便携版请先从托盘退出，再替换程序文件。Windows 发布包未做 Authenticode 签名，可用 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.20.0/SHA256SUMS) 核对下载文件。Android 继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.20.0/README.md)

---

## 拾贴 ClipFerry v0.19.2（Windows x64）

- **备份与回退**　导出时提醒保留原始备份。Windows v0.17.0 导入新版备份后再导出会保留原图，但会丢失已保存的图片文字，包括手工修正的内容。
- **导入预览**　备份中有图片却没有已保存的文字时，预览会提示如何找回。选择含有这些文字的原始备份并确认合并，就能补回同一图片缺失的文字。本机已有文字优先保留。重新选文件时会清除上一份预览，避免读取失败后误认文件。
- **下载校验**　发布流程会重新下载公开文件，核对同次构建的文件、大小和 SHA-256。下载失败或内容不一致时，工作流会报告失败。

原有备份格式、数据库和设备配对保持兼容。Windows 发布包未做 Authenticode 签名。Android 沿用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。

---

## 拾贴 ClipFerry v0.19.1（Windows x64）

- **历史列表**　在「标准」和「舒适」密度下，单行文字卡片会自动变矮，一屏能看到更多记录。长文按窗口宽度换行，最多分别预览三行和四行。图片、色值和「紧凑」列表保留固定高度。
- **浏览与定位**　混排不同高度的记录时，翻页、方向键选择、定位到历史和返回搜索结果都按卡片的实际位置计算。支持恢复旧版保存的浏览位置。
- **紧凑模式**　缩小色块预览，避免它把卡片下方的操作按钮挤到下一条记录上。

Windows 安装版支持应用内更新。便携版请先从托盘退出，再替换程序文件。原有历史、备份和设备配对继续使用。Windows 发布包未做 Authenticode 签名，下载校验值见 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.19.1/SHA256SUMS)。Android 继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.19.1/README.md)

---

## 拾贴 ClipFerry v0.19.0（Windows x64）

在搜索框输入 `车票 -退票`，按 `Ctrl+Shift+F` 选「图片文字」，就能从已加入搜索的截图里找车票，同时排除包含「退票」的记录。

- **快速筛选**　输入关键词后，点「筛选」或按 `Ctrl+Shift+F`，即可加上或移除图片、图片文字、备注等条件。保留排除词和已有筛选，提示冲突，防止把普通搜索变成清理操作。
- **找不到记录时**　可以保留关键词从收藏或分组转到全部记录查找。读取失败时可按原条件重试。
- **键盘搜索**　按 `Ctrl+F` 回到搜索框并选中当前内容。修正翻到深层记录时 `Ctrl+数字` 可能粘贴范围外记录的问题。
- **启动与翻页**　修复启动时隐藏窗口抢走原输入框焦点的问题。降低启动期间的数据库缓存上限，优化图片列表和 `/ocr` 搜索结果的深层翻页，保留原有全文匹配规则。
- **局域网接收**　同一次运行中，近期已处理的传输再次到达时，桌面端不会重复保存、写剪贴板或恢复已移除的配对。仍可主动重发相同内容，兼容 Android v0.15.0。重启或记录被淘汰后保护失效。[保护范围](https://github.com/BevalZ/clipkeep/blob/v0.19.0/LAN_PROTOCOL.md#c3-桌面接收端防重放)
- **关于拾贴**　设置页说明桌面主体与界面的原作来源、二次开发者和新增能力，提供原作和拾贴两个项目链接。
- **Windows 程序名称**　安装后的程序和便携程序在文件属性中显示「拾贴 ClipFerry」。为兼容已有安装和自动更新，下载文件名、安装目录和 `clipkeep.exe` 沿用原名。原有历史、备份和设备配对继续使用。

Windows 安装版支持应用内更新。便携版请先从托盘退出，再替换程序文件。Windows 发布包未做 Authenticode 签名，下载校验值见 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.19.0/SHA256SUMS)。Android 继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.19.0/README.md)

---

## 拾贴 ClipFerry v0.18.2（Windows x64）

- **快速搜索**　修复按 `Win+V` 唤起面板后立即打字时，开头字符偶尔丢失或顺序错乱的问题。例如，输入 `/img` 时可能丢掉斜杠，变成普通文字搜索。输入新词后会选中第一条匹配结果。
- **启动时的焦点**　修复启动时窗口状态更新较晚，导致搜索词被清空、已收起的列表重新加载或资源管理器重命名保护被打断的问题。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。Android 继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。下载校验值见 `SHA256SUMS`。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.18.2/README.md)

---

## 拾贴 ClipFerry v0.18.1（Windows x64）

- **避免粘贴其他程序刚复制的内容**　在等待原输入框恢复焦点或松开快捷键时，如果剪贴板被改写，拾贴会取消自动粘贴，保留新的剪贴板内容。使用「粘贴并删除」时也会保留原记录。看到提示后请重新选择记录。
- **图片和文件**　图片的 PNG、位图和可选文件路径会一次写入剪贴板。普通文字、模板、OCR 文字、图片和 TXT 文件都会在发送 `Ctrl+V` 前检查剪贴板。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。Android 继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。下载校验值见 `SHA256SUMS`。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.18.1/README.md)

---

## 拾贴 ClipFerry v0.18.0（Windows x64）

在图片预览中点「识别文字」，核对后点「加入搜索」。下次输入截图里的票据号或地名就能找到原图，也可以用 `/ocr 发票` 只查已保存的图片文字。

- **按需保存**　识别、编辑、复制和粘贴不会自动保存文字。打开带 OCR 标记的原图，点「查看文字」，可继续修改并「更新文字」，或点「移出搜索」保留原图、删除本机保存的文字。
- **备份与隐私**　保存的图片文字计入历史容量，随明文 `.ckbak` 备份导出，不随图片发送给其他设备。导入预览会显示含文字的图片数，合并重复图片时优先保留本机已有的文字。移出搜索不会修改旧备份。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。Android 用户继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。校验值见 `SHA256SUMS`。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.18.0/README.md)

---

## 拾贴 ClipFerry v0.17.0（Windows x64）

- **深层筛选分页**　搜索、收藏和分组结果可以继续滚动到第 1000 条以后。每次读取保持小页，窗口最多同时保留 1000 条记录，向上滚动可以取回较新的结果。
- **按记录恢复位置**　新匹配项进入当前列表时，正在查看的记录按 ID 恢复。目标删除或移出筛选范围后会清除选中项并提示重新选择，避免把操作落到相邻记录。多选和清理确认保持现有边界。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。Android 用户继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。校验值见 SHA256SUMS。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.17.0/README.md)

---

## 拾贴 ClipFerry v0.16.0（Windows x64）

在 Windows 的图片预览里点「识别文字」，可以先纠正错字和换行，再点「仅复制」或按 `Ctrl+Enter` 粘贴到原输入框。右键「识别并粘贴为文字」仍可一步完成。

- **对照原图**　按 `Esc` 返回图片，点「继续编辑」即可接着修改，无需重新识别。关闭预览或收起面板会清除草稿，原图不变，识别文字不会自动加入拾贴历史。
- **只取一部分**　选中文字后按 `Ctrl+C` 复制或按 `Ctrl+X` 剪切。点击「仅复制」会复制全文，并保留编辑框。
- **粘贴前检查**　原图失效或输入目标改变时会停止自动粘贴。面板仍打开时可保留修改稿，选择仅复制。支持最多 2 MiB 的 UTF-8 文字。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。Android 用户继续使用 [v0.15.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.15.0)。校验值见 SHA256SUMS。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.16.0/README.md)

---

## 拾贴 ClipFerry v0.15.0（Windows x64 和 Android）

从搜索结果定位到全部历史，查看前后复制的内容，再点「返回搜索结果」就能回到刚才那条记录。支持恢复搜索词、收藏筛选和 Windows 分组。Windows 也可以按 `Alt+←`。

- **Windows 搜索**　换词或收起面板时可取消旧查询。复制和接收新内容时，搜索可以先显示结果，再合并刷新。定位较早的记录、筛选备注和模板时会使用新索引。
- **Windows 历史**　普通历史可以连续滚动到第 1000 条以后。多选期间保留已选记录。清理确认的列表和统计来自同一份数据，执行前仍会复核。
- **Android 定位**　切回前台、转屏或收到新内容时，保持已定位记录居中。返回搜索时会重新查找它所在的页。原记录已删除或不再匹配时会提示重新选择。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。首次升级会更新历史索引，数据量大时可能稍慢。Android 9 及以上请选择 APK，AAB 用于商店分发。校验值见 `SHA256SUMS`。

特别感谢 [Linux.do](https://linux.do/) 社区各位佬友的分享与支持。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.15.0/README.md)

---

## 拾贴 ClipFerry v0.14.1（Windows x64）

- **搜索快捷键**　更换搜索词或切换分组时，旧结果立即失效。输入后快速按回车、复制或删除，不再操作上一轮的记录。
- **恢复选中项**　定位到历史记录并收起面板后，重新打开时按记录 ID 恢复可见选择。原记录已移出范围时会提示重新选择，避免粘贴屏幕外的内容。
- **批量清理确认**　删除前核对匹配记录的身份、内容和保护状态。新增、替换、重新复制或编辑匹配项后，旧确认会失效，需重新核对预览。

Windows 安装版可在应用内升级，便携版请退出后替换程序文件。校验值见 `SHA256SUMS`。Android 用户可继续使用 [v0.14.0](https://github.com/BevalZ/clipkeep/releases/tag/v0.14.0)。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.14.1/README.md)

---

## 拾贴 ClipFerry v0.14.0（Windows x64 和 Android）

找到一张图或一段文字后，选择「定位到历史记录」，即可在全部历史中居中查看这条记录和它前后复制的内容。目标带有「已定位」标记。定位会退出搜索和筛选，保留置顶顺序、复制时间和剪贴板内容。

- **Windows**　右键记录、点击搜索结果上的定位图标，或按 `Ctrl+J`。支持从收藏、分组、全文和大图预览跳转。即使目标在最近 1000 条以外，也能直接加载附近的记录。
- **Android**　长按记录或在预览里选择定位。搜索「图片」可以找到图片记录。定位时会跨原来的分页边界显示邻近内容。

Windows 安装版可在应用内升级，便携版请退出后替换程序文件。Android 9 及以上请选择 APK，AAB 用于商店分发。校验值见 `SHA256SUMS`。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.14.0/README.md)

---

## 拾贴 ClipFerry v0.13.0（Windows x64）

- **OCR 排版恢复**　图片 OCR 会利用 Windows 返回的文字框恢复换行，并识别明显的多栏空白。多栏按列从上到下、再从左到右整理后粘贴。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。校验值见 SHA256SUMS。Android 用户可继续使用 [v0.6.3](https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3)。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.13.0/README.md)

---

## 拾贴 ClipFerry v0.12.0（Windows x64）

- **图片 OCR**　在 Windows 图片记录上右键选择「识别并粘贴为文字」，调用 Windows 自带 OCR 按用户语言设置识别，然后粘贴到原输入框。识别结果只用于本次粘贴，不修改图片历史。需要系统已安装对应语言的 OCR 组件。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。校验值见 SHA256SUMS。Android 用户可继续使用 [v0.6.3](https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3)。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.12.0/README.md)

---

## 拾贴 ClipFerry v0.11.0（Windows x64）

- **粘贴为 TXT 文件**　在 Windows 右键一条文本记录，选择「粘贴为 TXT 文件」，即可粘贴到当前应用的文件上传位置。TXT 保存在本机临时文件缓存，最多保留 24 小时。
- **合并多个文本**　多选至少两条纯文本后，可按选择顺序用换行、空格、逗号或自定义分隔符合并复制。批量菜单也可将所选文本导出为 TXT 文件。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。校验值见 `SHA256SUMS`。Android 用户可继续使用 [v0.6.3](https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3)。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.11.0/README.md)

---

## 拾贴 ClipFerry v0.10.0（Windows x64）

本次完善备注与标签、文本模板和备份导入流程。数据库 schema 沿用 v0.9.0 的 schema 6，旧版 `.ckbak` 仍可导入。

- **标签补全**　搜索框输入 `#` 或标签前缀，可用方向键和回车选择。候选来自面板已加载记录，最多保留 100 个，不建后台索引。
- **模板展开预览**　在已启用模板的备注设置中预览日期、剪贴板等变量的最终展开结果与光标移动距离。预览不会改剪贴板、历史或目标窗口。敏感内容遵守遮罩和忽略设置。
- **备份导入预览**　导入前查看记录、图片、分组和已存在的重复项，确认后再合并。重复记录保留本机备注与模板，收藏和置顶状态合并，使用次数取较大值。取消或离开设置页会清理暂存文件，预览有效 5 分钟。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。校验值见 `SHA256SUMS`。Android 用户可继续使用 [v0.6.3](https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3)。

[查看操作指南和界面截图](https://github.com/BevalZ/clipkeep/blob/v0.10.0/README.md)

---

## 拾贴 ClipFerry v0.9.0（Windows x64）

**升级前请导出 `.ckbak` 备份。** 首次启动会升级到数据库 schema 6，旧版可能无法打开升级后的数据库。

- **备注与标签**　右键文字选「备注与模板」，图片选「编辑备注」。写入 `售后回复 #退款 #电商` 后，搜 `退款` 即可找到。点击标签或输入 `/note 退款` 可只查备注。粘贴时只发出原内容。
- **组合搜索**　用 `会议 纪要 -草稿` 查找同时包含两个词的记录并排除草稿。双引号匹配连续短语，`=` 匹配整个字段。可与图片、来源、日期等筛选条件组合。
- **文本模板**　手动启用后自动收藏，用 `/template` 查找。粘贴时支持 `{{date}}`、`{{time}}`、`{{datetime}}`、`{{clipboard}}` 和 `{{cursor}}`。复制、发送和导出保留原文。
- **撤销删除**　单删或批删后 5 秒内可点「撤销」，搜索框为空时可按 `Ctrl+Z`。清理历史和随分组删除内容为永久操作。
- **粘贴并删除**　右键可选此操作，成功发送粘贴按键后永久删除，收藏、置顶和分组记录会再次确认。目标应用可能自行拦截粘贴。
- **面板与隐私**　拖动置顶记录调整顺序，设置中可选三种列表密度。右键记录可直接忽略该来源应用后续的复制。
- **清理和备份**　调整保留天数时先预估清理数量和空间。备份增加备注、标签、模板、来源、使用次数和置顶顺序，兼容旧备份。仅添加备注的记录仍会按普通历史规则清理。

Windows 安装版支持应用内升级，便携版请退出后替换程序文件。校验值见 `SHA256SUMS`。Android 用户可继续使用 [v0.6.3](https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3)。

[查看操作指南和界面截图](https://github.com/BevalZ/clipkeep/blob/v0.9.0/README.md)

---

## 拾贴 ClipFerry v0.8.0（Windows x64）

**升级提示**　首次启动会将历史数据库从 schema 4 升级到 schema 5。旧版可能无法打开升级后的数据库，如需保留回退选项，请在升级前导出 `.ckbak` 备份。

- **复制来源与应用黑名单**　卡片显示可识别的 Windows 剪贴板所有者。输入 `/app:chrome` 按程序名查找。在「设置 → 隐私」添加要忽略的应用，命中后跳过记录和自动发送。
- **隐私保护**　从暂停菜单选择「忽略下一次复制」，跳过一次后自动恢复。可分别开启敏感内容遮罩、忽略敏感文本和禁止敏感文本自动发送。规则可能误判或漏判。遮罩只检查列表预览的前 400 个字符，历史和备份仍保存原文。
- **批量管理和导出**　按 `Ctrl` 点击记录进入多选，可批量收藏、置顶、移动分组、发送到设备或导出 TXT。批量删除会永久删除所有选中项，包含收藏、置顶和分组记录。右键图片可另存为 PNG。
- **排序与清理**　输入 `/freq` 按使用次数排序，`/old` 看最早更新的记录，`/large` 看最大的记录。按天清理默认关闭，启用后保留收藏、置顶和分组记录。
- **便携数据**　退出拾贴，在便携程序旁创建空文件 `portable.flag`，重启后历史和常规设置保存在同目录的 `data` 文件夹。设备配对与自动发送配置保存在当前电脑。
- **智能粘贴**　右键文本选择「清除链接追踪参数」，可一次处理多个链接，历史保留原文。

Windows 安装版支持应用内升级。便携版请退出后替换程序文件。校验值见 `SHA256SUMS`。Android 用户可继续使用 [v0.6.3](https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3)。

[查看操作指南和界面截图](https://github.com/BevalZ/clipkeep/blob/v0.8.0/README.md)

---

## 拾贴 ClipFerry v0.7.0（Windows x64）

本次更新让你可以按顺序填写多个输入框，也可以把多条记录合成一段文字。

- **多选与合并**　用 `Ctrl+点击` 多选，`Shift+点击` 连选。支持反转顺序，用换行、空格、逗号或自定义字符分隔，合并上限为 2 MiB。
- **顺序粘贴**　选好文字或图片，点「顺序粘贴」送出第一条。移到下一个输入框后，按呼出面板的快捷键（默认 `Win+V`）继续。也可点击「粘贴下一条」。
- **智能粘贴**　右键文本可去空白、去重复行、转换大小写、提取数字、进行 URL 编解码等，共 11 种操作，历史保留原文。
- **定时暂停**　点击标题栏的暂停按钮，选择 5、15、30 或 60 分钟，到期自动恢复记录。
- **按大小清理**　输入 `/img /size>1mb clean` 可预览大于 1 MiB 的图片，确认后清理。收藏、置顶和已分组的记录会保留。
- **快速发送**　用 `Ctrl+E` 发送到上次手动发送成功的设备。首次使用时，只有一台配对设备就直接发送，多台则打开列表。

Windows 安装版可在应用内更新。便携版请退出后替换程序文件。下载文件的校验值见 `SHA256SUMS`。Android 用户可继续使用 [v0.6.3](https://github.com/BevalZ/clipkeep/releases/tag/v0.6.3)。

[查看操作指南](https://github.com/BevalZ/clipkeep/blob/v0.7.0/README.md)

---

## 拾贴 ClipFerry v0.6.3（Windows 和 Android）

clipkeep 正式更名为 **拾贴 ClipFerry**。蓝绿色双页和纸飞机是新的应用图标。感谢上游 [Fomovet/clipkeep](https://github.com/Fomovet/clipkeep) 的原作者和贡献者。

- **Windows** 更新了主面板、托盘、开始菜单和备份对话框。已有安装版可通过应用内更新升级，便携版请退出后替换程序文件。
- **Android** 更新了启动图标、应用名称和后台接收通知。使用原签名发布，可从 v0.5.0 覆盖升级。
- **数据和互传** 沿用原有应用标识、历史库、备份格式和配对协议。安装目录和下载文件仍使用 `clipkeep` 名称，方便旧版识别更新。

Windows x64 请选择 `windows-x64-setup.exe` 安装版或 `windows-x64-portable.exe` 便携版。Android 9 及以上手机请选择 `android.apk`，`android.aab` 用于商店分发。校验信息见 `SHA256SUMS` 和 `android-signature.txt`。

[查看新版界面、搜索指令和跨设备配对指南](https://github.com/BevalZ/clipkeep/blob/v0.6.3/README.md)

---

## clipkeep v0.6.2 (Windows)

本次为 **Windows 桌面端功能更新**（Android 端无改动，继续使用 `v0.5.0`），新增按搜索标签批量清理历史记录（自动保护收藏/置顶/分组）以及全局 `Delete` 键删除与确认开关。

### 新增功能

- **按标签批量清理（`/... clean` / `/... /clean`）**：
  - 在任意筛选标签后追加 `clean` 或 `/clean`（例如 `/img clean`、`/link clean`、`/key clean`、`/7d /img clean`、`/2026-01to2026-06 clean`、`/img 截图 clean`），即可按条件完整清理全部同类普通记录（不受列表 80/1000 条分页上限限制）；清理图片时会同步删除磁盘上的原图与缩略图文件。
  - **自动保护**：与设置页「清空普通历史」一致，**收藏、置顶、已分组**记录全部保留，不会被删除。
  - **先预览、再确认**：输入 `clean` 时不会自动删除，列表实时过滤展示待清理条目，顶部显示待删数量、图片张数、释放空间及受保护条数，需点击「确认清理」或按 `Ctrl+Enter` 才执行删除；按 `Esc` 或点击「取消」退出清理模式并保留当前筛选标签。单独输入 `clean` 或 `/clean` 不会触发清理。
- **全模式 `Delete` 键快捷删除与确认设置**：
  - 在任意视图（全部/收藏/分组/搜索结果/右键菜单/非编辑状态的文本或图片预览）中选中记录，按 `Delete` 键即可删除（搜索框内光标位于文本中间或有选中文本时仍正常执行文字删除，互不冲突）。
  - **默认弹窗确认**：弹窗展示待删条目预览及收藏/置顶/分组提醒，支持 `Enter` 确认、`Esc` 取消，并可在弹窗内一键勾选「不再提示，以后按 Delete 直接删除」。
  - **设置可切换**：在「设置 → 常规」新增「按 Delete 键删除前弹窗确认」开关，关闭后按 `Delete` 将不弹窗直接删除。

### 升级说明

- **数据库与协议兼容**：继续使用 schema 4，无结构变更，可从 `v0.5.0` / `v0.6.0` / `v0.6.1` 直接平滑升级，保留全部历史记录、收藏、置顶与分组；应用内更新也可自动检测并下载本版本。
- **安装包说明**：本版本仅包含 Windows x64 安装包（`clipkeep-0.6.2-windows-x64-setup.exe`）与便携版（`clipkeep-0.6.2-windows-x64-portable.exe`）及 `SHA256SUMS`。Android 端无变化，请继续使用 `v0.5.0` 的 APK/AAB，LAN 协议完全兼容。

---

## clipkeep v0.6.1 (Windows)

本次为 **Windows 桌面端性能与体验更新**（Android 端无改动，继续使用 `v0.5.0`），零新增外部依赖、零数据库 schema 变更，同时继续保持低内存常驻设计。

### 性能优化

- **列表首屏分页与滚动按需加载**：呼出面板和检索时优先仅加载首批 `80` 条记录，滚动接近底部或键盘翻页时自动增量加载后续分页（上限仍为 1000 条），减少 IPC 序列化、前端数组占用与首屏等待时间。
- **缩略图路径内存缓存**：`ImageStore` 新增有界缩略图路径缓存（上限 2048 条，删除和垃圾回收时自动失效，命中时校验文件存在），减少列表刷新时的重复文件系统检查开销。
- **搜索防抖与命中计数优化**：将普通输入防抖缩短至 `100ms`，点选/移除指令芯片或清空搜索框时 `0ms` 立即刷新；输入未完成的 `/` 指令且补全菜单展开时暂不触发无效数据库查询，并在搜索框右侧展示当前匹配条数（如 `12 条`、`80+ 条`）。

### 体验提升

- **前 9 条数字角标**：前 9 条记录左下方展示 `1`–`9` 快捷键提示，配合 `Ctrl+1`～`Ctrl+9` 盲按更直观。
- **搜索关键词高亮**：列表中的匹配文本与图片名称按不区分大小写高亮显示（纯文本节点渲染，无 XSS 风险）。
- **`Space` / `Ctrl+Space` 快速预览（文本 + 图片原图）**：支持按空格一键预览文本全文或全分辨率图片原图（再按 `Space` 或 `Esc` 关闭；图片预览支持 `Enter` 直接粘贴、`Shift+Enter` 仅复制）。原图通过 Tauri `asset:` 协议按需流式加载，关闭预览或隐藏窗口时立即释放解码内存。
- **内容一键动作**：
  - **打开链接**：选中包含 `http(s)://` 网址的条目可按 `Ctrl+O`、右键菜单或预览面板按钮在默认浏览器中直接打开。
  - **JSON 格式化**：在预览面板中自动识别合法 JSON 对象/数组，支持一键切换「格式化 JSON / 查看原文」并复制格式化结果。
  - **色值多格式复制**：色值条目的预览面板提供 `HEX`、`RGB(A)`、`HSL(A)` 一键复制按钮。

### 升级说明

- **数据库与协议兼容**：继续使用 schema 4，无结构变更，可从 `v0.5.0` / `v0.6.0` 直接平滑升级，保留全部历史记录、收藏、置顶与分组；应用内更新也可自动检测并下载本版本。
- **安装包说明**：本版本仅包含 Windows x64 安装包（`clipkeep-0.6.1-windows-x64-setup.exe`）与便携版（`clipkeep-0.6.1-windows-x64-portable.exe`）及 `SHA256SUMS`。Android 端无变化，请继续使用 `v0.5.0` 的 APK/AAB，LAN 协议完全兼容。

---

## clipkeep v0.6.0 (Windows)

本次为 **Windows 桌面端更新**（Android 端无改动，继续使用 `v0.5.0`），在搜索框中新增 `/` 指令筛选与日期范围查询。

### 新增功能

- **类型与状态筛选**：支持 `/img`（`/image`，可接关键词匹配图片文件名）、`/text`（`/txt`）、`/pin`（置顶）、`/fav`（`/star` 收藏）、`/color`（`/hex` 色值）。
- **内容模式识别**：
  - `/key`（`/token`、`/secret`）：筛选 `sk-`、`ghp_`/`github_pat_`、`AKIA`、`Bearer`/JWT、PEM/SSH 私钥与常见 API Token，预览保持原样不打码。
  - `/link`（`/url`）：筛选 `http(s)://`、`ftp://`、`ws(s)://`、`www.` 链接。
  - `/git`：筛选 `git` 子命令、SSH/HTTPS `.git` 仓库地址与 `diff --git` 片段。
  - `/cmd`（`/sh`）、`/ip`（IPv4/IPv6 与 CIDR）、`/json`（严格 JSON 对象/数组）、`/path`（Windows / Unix 路径）、`/email`（邮箱地址）。
- **日期与日期范围筛选**（按本机时区计算，可与任意指令或关键词组合）：
  - 相对时间：`/today`（`/td`）、`/yesterday`（`/yestoday`、`/yd`）、`/7d`（`/week`）、`/30d`（`/month`），以及任意 `/Nd`（如 `/14d`）。
  - 单日 / 单月 / 单年：`/2026`、`/2026-01`、`/2026-01-15`。
  - 时间区间：`/2026-01to2026-12`、`/2026-01..2026-12`、`/2026-01to`、`/to2026-06`、`/2026-01totoday`（例如 `/2026-01to2026-12 发票` 或 `/today /link github`）。
- **搜索交互与兼容**：
  - 输入 `/` 弹出指令联想菜单，支持方向键、`Tab` / `Enter` 补全与中文别名检索；已生效指令以标签展示并支持一键移除。
  - 多指令自动取交集；未识别的 `/...` 文本（如 `/api/v1/key`）自动回退为普通全文搜索；双斜杠 `//`（如 `//img`）可强制按字面搜索。
- **发布流程**：Release 工作流新增 `include_android` 开关，支持仅打包并发布 Windows 桌面版本。

### 升级说明

- **数据库兼容**：继续使用 schema 4，无结构变更，可从 `v0.5.0` 直接平滑升级，保留全部历史记录、收藏、置顶与分组；应用内更新也可自动检测并下载本版本。
- **安装包说明**：本版本仅包含 Windows x64 安装包（`clipkeep-0.6.0-windows-x64-setup.exe`）与便携版（`clipkeep-0.6.0-windows-x64-portable.exe`）及 `SHA256SUMS`。Android 端无变化，请继续使用 `v0.5.0` 的 APK/AAB，LAN 协议与现有 Android 端完全兼容。

---

## clipkeep v0.5.0

本版本基于 [Fomovet/clipkeep](https://github.com/Fomovet/clipkeep) 二次开发，由 [BevalZ/clipkeep](https://github.com/BevalZ/clipkeep) 发布，包含原生 Android、跨端图片互传及本 fork 的存储与可靠性改进。

- 补齐上游 Windows 粘贴焦点与 Explorer 重命名、DIB 截图兼容、固定面板交互、热键唤醒、隐藏窗口内存和 WebView2 故障恢复。
- 增加指向 BevalZ/clipkeep 的应用内更新、下载校验、托盘提示和安装自启维护。
- 增加 HEX 色值预览、可选图片粘贴文件命名，并行首屏读取和托盘就绪显示；保留 Android、LAN、存储与虚拟列表优化。
- 桌面增加精确内容匹配索引、事务内增量容量统计和列表索引，将列表及全文读取移出 UI 线程。Android 常规文本保存避免遍历图片目录，图片删除和保存失败后仍能清理无引用文件。
- 桌面损坏数据库连同 WAL、原图和缩略图归档保留，未完成的恢复可续做；图片写入至入库完成期间受到保护。容量不足时回滚保存，避免误报成功；修复输入法快捷键和设置并发保存。
- Android 图片分享 URI 绑定记录与内容，避免记录 ID 复用后访问到其他图片。
- README 重写并在开头明确上游来源，补充平台差异、使用步骤和验证范围。
- 改动与验证范围见 [上游移植记录](https://github.com/BevalZ/clipkeep/blob/v0.5.0/UPSTREAM_INTEGRATION.md)。

### 升级说明

- Windows 首次打开时将数据库迁移到 schema 4。建议先导出 `.ckbak` 备份；迁移后旧程序会拒绝打开新库，不能直接覆盖旧 exe 降级。本 fork 与原始仓库可能共用 `%APPDATA%\com.clipkeep.clipboard\`，切换前先正常退出旧实例。
- Android 保持本 fork 既有正式签名，可覆盖同签名旧版本；升级前复制的旧式图片 URI 将失效，需要从历史重新复制或分享，原图不受影响。
- 本轮不更改 LAN 协议；旧文本传输继续兼容，双方为 0.4.0+ 时可用分块。全文搜索仍采用原子串语义；数据库索引会占用额外空间，并增加批量写入成本。
- CI 已覆盖 Windows Rust、前端、存储、浏览器模拟 IPC，以及 Android 构建、单元测试和 Lint。真实 Windows GUI/安装升级和多厂商 Android 后台行为仍需设备验证，Android 一项生命周期时序检查待复核。

## clipkeep v0.4.2

- Windows 与 Android 默认在启动时清理旧重复项，保存 / 接收时合并当前同内容；Windows 还支持导入和编辑合并。保留收藏 / 置顶等状态，Windows 分组取最近有分组记录的分组。文本按全文精确比较，空格与大小写不忽略；图片沿用 Windows 像素哈希、Android PNG 字节哈希规则，相同图片文件仍保留引用。
- Windows 编辑文本遇到已有相同内容时自动合并，保留编辑行 ID。事务失败完整回滚；去重比较留在数据库，避免把重复长文本读入应用内存。

## clipkeep v0.4.1

- Android 图片预览新增按实际位图分配字节计数的 4 MiB LRU 缓存；重复打开复用，退后台、内存压力及删除 / 清理历史时释放缓存。关闭预览解除图片视图引用，淘汰不回收仍在显示的位图。
- 修正部分边界尺寸预览超过 1024 像素的问题；预览保持原始文件不变。退后台前排队或正在加载的预览不会在返回时意外弹出。

- 0.4.0 新增大内容分块协议：256 KiB 加密分块、顺序 / 长度 / 总大小校验、能力协商和旧版单帧回退；完整接收前不会写入历史，安卓手动发送支持取消。分块确认绑定传输 ID；上传完成后的取消不能撤回已保存记录。此版本不支持断点续传。
- Android 后台接收开关持久保存；系统重建服务时恢复，主动停止不自动重开。网络状态写入无声常驻通知；监听失败最多按 1 / 3 / 6 秒恢复三次，新增系统电池优化设置入口。
- Android 新增加密连接测试：随机挑战与独立响应验证配对密钥，不写入历史或修改剪贴板。测试接收端需 0.3.1+，旧版传输仍兼容。
- Android 和 Windows 配对地址支持 MagicDNS 短名称及 `.ts.net` 完整名称，只连接解析得到的私网 / Tailnet IPv4；DNS 等待有界，解析不占用界面线程。
- 建立连接失败最多尝试三次；内容开始发送后不自动重发，避免 ACK 丢失造成重复副作用。
- Android 新增图片导入、收发、预览、复制和分享；Windows 设备发送支持图片。PNG 最多 8 MiB、1600 万像素，文本最多 2 MiB。
- 支持 Tailscale 100.64.0.0/10 IPv4 地址。Android 可广播发现同 Wi-Fi 的响应客户端，并探测输入的 Tailnet 地址列表。
- Android 扫描选择设备后，输入接收方配对码即可建立加密双向配对。发现响应不包含密钥；0.2.0 的手动文本传输仍兼容。
- Android 新增无声常驻通知的后台接收服务，离开应用后继续接收；双方可选择收到后写入剪贴板。Windows 可选择自动发送本机复制内容，Android 提供前台监听与指定设备自动发送。
- 图片私有文件存储、只读 URI 授权、分页列表，旧文本数据库原位迁移。

## 安装包

Windows x64 提供 `windows-x64-setup.exe` 和 `windows-x64-portable.exe`；Android 9+ 提供正式签名 `android.apk` 与商店用 `android.aab`。两端需升级到 0.4.0 才能使用分块传输；0.3.x 继续使用原有文本和图片传输，0.2.0 继续支持文本。

安卓沿用 v0.2.0 密钥，可覆盖同签名旧版本。证书 SHA-256：

```
1acac42eccdc8cd63b98d86a4fb5831e6637fbeabd71c81d8fecf6442c1385ee
```

## 使用边界

- Android 10+ 不允许普通应用持续读取后台剪贴板。后台可接收，主动分享/粘贴或应用前台监听可发送；不是完全后台自动双向同步。前台服务有常驻通知，厂商省电策略或 Doze 仍可能限制连接。
- Tailnet 需设备各自运行 Tailscale，ACL 和防火墙允许 TCP/UDP 45788。不自动枚举 Tailscale 的设备列表：Wi-Fi 自动广播，Tailnet 用输入并记住的 IPv4 / MagicDNS 目标探测；暂不支持 IPv6。
- 配对码授权对方传送内容并建立回向配对，请通过可信渠道传递。收到后复制与自动发送均为可选开关，不会模拟按键粘贴到正在编辑的窗口。
- Windows 没有 Authenticode 签名。Android 已验证 API 35 模拟器链路；真实 Tailnet、多厂商后台策略、API 28 真机和 Windows GUI 仍需实际设备验证。
