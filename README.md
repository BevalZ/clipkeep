<p align="center">
  <img src="assets/brand/clipferry-512.png" width="84" alt="拾贴图标">
</p>

<h1 align="center">拾贴 ClipFerry</h1>

<p align="center"><strong>找回刚复制的内容，把常用资料分组，或把截图发到手机。</strong></p>
<p align="center">Windows · Linux · Android　｜　历史保存在本机，无需注册账号</p>
<p align="center">
  <a href="#开始使用">下载 v0.25.0</a>　·　
  <a href="#图解常用功能">看图上手</a>　·　
  <a href="GUIDE.md#常用快捷键">快捷键</a>　·　
  <a href="GUIDE.md">详细指南</a>　·　
  <a href="RELEASE_NOTES.md">更新说明</a>
</p>

<p align="center">
  <img src="assets/screenshots/clipferry-main.png" width="46%" alt="Windows 历史面板，置顶便签、图片、颜色和链接按卡片排列">
  &nbsp;&nbsp;
  <img src="assets/screenshots/clipferry-android.png" width="34.5%" alt="Android 历史列表，可搜索、粘贴保存、收藏和置顶">
</p>

## 开始使用

| 平台 | 下载 | 第一次使用 |
| --- | --- | --- |
| **Windows x64** | [安装版](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-windows-x64-setup.exe) · [便携版](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-windows-x64-portable.exe) | 复制两段文字，回到输入框按 `Win+V`，点第一段即可粘贴。安装版支持应用内更新。 |
| **Linux x64** | [deb](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-linux-x64.deb) · [AppImage](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-linux-x64.AppImage) | 在 X11 的设置中开启本机记录。选中内容复制后，切回目标窗口手动粘贴。 |
| **Android 9 及以上** | [安装 APK](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-android.apk) | 复制后点「粘贴保存」，也可从其他应用分享给拾贴。点记录复制，长按打开操作菜单。 |

**平台差异**　Windows 需要 WebView2，启动时会请求管理员权限，当前程序未作 Authenticode 签名。Linux 的 Wayland 和 XWayland 会话可在前台复制，暂不支持后台记录、全局快捷键和模拟粘贴。macOS 暂未提供正式下载。

<details>
<summary>核对下载文件、Android 签名和升级方式</summary>

从[本版发布页](https://github.com/BevalZ/clipkeep/releases/tag/v0.25.0)下载 [SHA256SUMS](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/SHA256SUMS)。在下载目录运行对应命令，逐位比对同名文件的摘要，忽略大小写。摘要不一致时请勿运行。

```powershell
Get-FileHash .\clipkeep-0.25.0-windows-x64-setup.exe -Algorithm SHA256
```

```sh
sha256sum clipkeep-0.25.0-linux-x64.AppImage
```

其他文件请替换命令中的文件名。便携版更新时先退出程序。Android 沿用原签名，可直接覆盖安装，旧记录自动迁移。[签名指纹](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/android-signature.txt) · [商店分发用 AAB](https://github.com/BevalZ/clipkeep/releases/download/v0.25.0/clipkeep-0.25.0-android.aab)

</details>

## 图解常用功能

[状态筛选](#按收藏和分组状态查找) · [分组](#把卡片放进分组) · [查找上下文](#查看前后复制过什么) · [拆分和组合](#拆出一段文字或连续填表) · [图片识别](#从截图里找文字) · [备注和模板](#给常用内容加备注和模板) · [多选和清理](#多选和清理) · [设备互传](#在电脑和手机之间传送) · [隐私和备份](#数据备份与升级)

### 按收藏和分组状态查找

Windows、Linux 和 Android 都能在搜索框输入 `/fav`（已收藏）、`/unfav`（未收藏）、`/grouped`（已分组）或 `/ungrouped`（未分组）。先写条件，再写关键词。例如 `/unfav /grouped 车票` 只找已分组但未收藏的车票。

| 桌面版点「筛选」勾选条件 | 只保留同时符合条件的记录 |
| :---: | :---: |
| ![快速筛选中已勾选未收藏和已分组](assets/screenshots/clipferry-status-quick.png) | ![用两个状态和关键词车票找到四条记录](assets/screenshots/clipferry-status-results.png) |

只想整理还没归组的收藏？输入 `/fav /ungrouped`。清空搜索即可恢复当前列表，原记录的收藏和分组都不会改变。[更多组合与别名](GUIDE.md#按收藏和分组筛选)

### 把卡片放进分组

**桌面版**　点「分组 → 新建分组」。收起目录时搜组名，点开后搜组内内容。拖动时按 `Esc` 可以取消，松到高亮目录会替换原归属。

| 拖到目标目录 | 点目录展开卡片 | 在当前组里搜索 |
| :---: | :---: | :---: |
| ![拖动记录时右侧出现目标分组](assets/screenshots/clipferry-group-drag.png) | ![展开 project，组内记录缩进排列](assets/screenshots/clipferry-group-open.png) | ![输入关键词后只保留当前组的匹配项](assets/screenshots/clipferry-group-search.png) |

**Android**　长按文字或图片，选「移动到分组」。可直接新建分组并移入。点另一组可沿用当前关键词搜索，长按组名可重命名或删除分组。删除分组会保留记录。[手机操作指南](android/README.md#整理分组)

<p align="center">
  <img src="assets/screenshots/clipferry-android-group.png" width="31%" alt="Android 展开 Project 目录，下方显示已归组的卡片">
  &nbsp;&nbsp;
  <img src="assets/screenshots/clipferry-android-search.png" width="31%" alt="在 Project 中搜索 Atlas，其他分组和未分组记录不会混入">
</p>

### 查看前后复制过什么

只记得订单号，想找紧接着复制的地址？在 Android 上搜出订单号，长按选「定位到历史记录」。查看相邻卡片后，点「返回搜索结果」恢复关键词和原分组。Windows 上可按 `Ctrl+J` 定位，按 `Alt+←` 返回。

<p align="center">
  <img src="assets/screenshots/clipferry-android-locate.png" width="31%" alt="跳到全部历史，高亮原记录并显示前后的卡片">
  &nbsp;&nbsp;
  <img src="assets/screenshots/clipferry-android-return.png" width="31%" alt="返回后恢复组内搜索词和原记录的高亮">
</p>

### 拆出一段文字，或连续填表

| Windows · 只取地址或电话 | Windows · 用 Combo 连填多格 |
| --- | --- |
| 在列表按 `F4`，或在预览里按住 `Alt`。选中片段后按 `Enter` 粘贴，按 `Ctrl+C` 仅复制。 | 清空搜索框，点「Combo」按顺序选文字。点两条之间的 **＋** 设置分隔符，确认后在目标输入框按住 `Ctrl`，350 毫秒内连按两次 `V` 再松开。 |
| ![姓名、电话和地址被拆成可单独复制的片段](assets/screenshots/clipferry-parts.png) | ![Combo 中按顺序排列的文字与逐位置分隔选项](assets/screenshots/clipferry-combo.png) |

用 `Tab` 换格前先确认表单的焦点顺序。`Enter` 可能发送消息或提交表单。[查看填表示例](GUIDE.md#用-combo-连续填写表单)

### 从截图里找文字

Windows 在本机识别图片文字。打开图片预览，点「识别文字」，对照原图修改后可以复制或粘贴。想以后靠关键词找回原图，点「加入搜索」，下次输入关键词或 `/ocr`。

| 先对照原图 | 再校对、复制或保存到搜索 |
| :---: | :---: |
| ![图片预览中的识别文字入口](assets/screenshots/clipferry-ocr-image.png) | ![识别结果编辑器中的加入搜索、复制和粘贴按钮](assets/screenshots/clipferry-ocr-editor.png) |

### 给常用内容加备注和模板

| 给记录留个线索 | 把常用回复做成模板 |
| --- | --- |
| 给一段难记的文字加上「售后」备注，输入 `/note 售后` 就能找回。点标签可筛选同类记录。 | 在模板预览里确认展开结果。备注和标签只用来整理，粘贴时只发出正文。 |
| ![用备注搜索售后记录及其标签](assets/screenshots/clipferry-notes.png) | ![售后回复的模板设置和展开预览](assets/screenshots/clipferry-template.png) |

### 多选和清理

在 Windows 按住 `Shift` 点首尾连续选择，用 `Alt` 或 `Ctrl` 点选增减单条。按 `Delete` 删除所选记录后，搜索框为空时可在 5 秒内按 `Ctrl+Z` 撤销。

| 连续选择 | 批量移动或导出 | 先预览清理范围 |
| :---: | :---: | :---: |
| ![按 Shift 选中首尾之间的记录](assets/screenshots/clipferry-range.png) | ![多选后可归组、发送或导出 TXT](assets/screenshots/clipferry-batch.png) | ![深色主题中显示清理前的待删条数和保留条数](assets/screenshots/clipferry-clean.png) |

<a id="windows-v0200--一键清除重复"></a>

**清理历史和清除重复都无法撤销。** 普通清理会保留已分组、收藏或置顶的记录。Windows 输入 `/dedup` 可以预览全部历史中的重复项，确认前请核对保留记录。[搜索与清理指令](GUIDE.md#搜索与清理)

### 在电脑和手机之间传送

1. 让两台设备连接同一局域网。在 Windows 打开「设置 → 局域网传送」，在 Android 打开「设备」，在接收端开启接收。
2. 手机点「扫描响应设备」，选中电脑后填入电脑显示的完整配对码。配对码含密钥，请勿公开。
3. 电脑右键记录，或手机长按记录，选「发送到设备」。传送的是文字或图片，分组归属留在原设备。

<p align="center">
  <img src="assets/screenshots/clipferry-lan.png" width="52%" alt="Windows 局域网传送设置和接收开关">
  &nbsp;&nbsp;
  <img src="assets/screenshots/clipferry-android-lan.png" width="33.4%" alt="Android 设备菜单中的扫描、接收与配对管理">
</p>

自动发送默认关闭。Android 10 及以上限制后台读取剪贴板，后台接收与自动采集是两种独立功能。[配对、Tailscale 与省电设置](android/README.md#连接-windows--android) · [传输协议](LAN_PROTOCOL.md)

## 数据、备份与升级

| 控制哪些内容被记录 | 调整面板和记录选项 |
| --- | --- |
| 在 Windows 隐私设置中按应用排除，按需开启敏感内容遮罩。遮罩只影响显示。 | 在设置中调整主题、窗口位置和图片记录。Windows 迁移前请从「设置 → 数据」导出 `.ckbak`。 |
| ![敏感内容遮罩、自动发送限制和忽略应用](assets/screenshots/clipferry-privacy.png) | ![主题、开机自启、图片记录和删除确认设置](assets/screenshots/clipferry-settings.png) |

本机历史和备份文件均为明文，请妥善保存。Android 暂不支持桌面备份格式。准备回退版本时请先查看[数据位置和兼容性说明](GUIDE.md#数据备份与升级)。

## 拾贴在原作基础上增加了什么

拾贴由 [BevalZ](https://github.com/BevalZ) 维护，基于 [Fomovet/clipkeep](https://github.com/Fomovet/clipkeep) 二次开发。新增原生 Android 客户端、局域网加密互传、片段粘贴、图片文字纠错与搜索等功能。[上游对比](UPSTREAM_COMPARISON.md) · [移植记录](UPSTREAM_INTEGRATION.md)

截图取自示例界面、Windows v0.24.0 实窗和 Android 15 模拟器，均使用演示数据。不同平台和版本的按钮位置可能略有差异。

[从源码构建](GUIDE.md#从源码构建) · [Android 开发与测试](android/README.md#构建与签名) · [MCP 服务](MCP_SERVER.md) · [反馈问题](https://github.com/BevalZ/clipkeep/issues) · [MIT 许可证](LICENSE)

感谢原作者、所有上游贡献者和 [Linux.do](https://linux.do/) 社区的支持。
