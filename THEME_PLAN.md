# 拾贴 ClipFerry · Windows 轻量主题与性能优化

2026-12-29 · Windows 发布基线 v0.19.2，开发基线 `af33f0d`。下文保留五款材质和两轮性能优化的设计及伪代码，实际进度以本节和[交接记录](HANDOFF.md#轻透与预览编辑)为准。

**第 1 步「主题」· 体积达标，尚未发布**　[`a27820d`](https://github.com/BevalZ/clipkeep/commit/a27820d) 在「设置 → 常规」的外观选项下增加「界面材质」，并支持双击预览编辑和图片筛选时按空格预览。经典沿用实底，轻透的窗口背景固定为 85% 不透明度。正文卡片、选中项、搜索框、预览和菜单保持实底。系统强制颜色时使用实底，退出后恢复材质。无需新依赖或图片资源。[`6fdace1`](https://github.com/BevalZ/clipkeep/commit/6fdace1) 精简设置读取后，安装版与便携版均通过 [§6.1 体积核验](#61-安装包按字节比较)。

**待负责人决定**　是否增加背景不透明度滑块和苹果风、水晶、极光三款材质，以及何时发布。下文的减少效果开关和重置按钮也仍是设计稿。

**未测**　Windows WebView2 实窗的桌面透出、缩放、键盘焦点与真实输入法、系统 OCR，以及第 5 节的两轮性能实测。测量方法见 [§6.2](#62-windows-测量方法)。

| 顺序 | 工作 | 交付依据 |
|---|---|---|
| 1 · 主题 | Windows x64，主面板、设置、托盘、菜单和预览 | 经典和轻透已实现，兼容与模拟交互已验证，两个 EXE 均缩小。实窗待测，另三款待定 |
| 2 · 性能第一轮 | 列表滚动、重绘、重复请求 | 相同场景下的帧间隔、调用次数、搜索和翻页延迟 |
| 3 · 性能第二轮 | 依据数据选择启动或隐藏内存瓶颈 | 优化前后的整机配对测量、快速唤起和焦点回归 |

沿用 Windows 现有窗口和设置通道。Android、数据库结构、搜索规则、备份和局域网协议保持原样。版本号和发布范围留给开发完成时确定。

## 1. 用户能看到什么

保留「跟随系统 / 浅色 / 深色」作为**明暗模式**。新增独立的**界面材质**。切换系统明暗时保留材质，旧用户第一次启动保持原样。

| 名称与保存值 | 浅色 / 深色 | 最有辨识度的细节 | 背景不透明度 |
|---|---|---|---|
| 经典 `classic` | 沿用现有灰白 / 炭黑 | 保留现有字号、边线、选中条和圆角 | 固定 100% |
| 轻透 `mist` | 中性雾白 / 石墨灰 | 让窗口底和卡片间隙透出桌面，不加反光 | 当前固定 85%，后续可调 |
| 苹果风 `pure` | 瓷白 / 深空灰 | 胶囊搜索框、柔和分组和蓝色焦点环 | 固定 100% |
| 水晶 `crystal` | 冰蓝白 / 黑曜石 | 左上细亮边、右下淡紫反光，搜索框似一块圆润的玻璃 | 可调 |
| 极光 `aero` | Vista 风格的青蓝 / 深海蓝 | 标题栏上半段亮、下半段深，内嵌搜索框，浅蓝选中边 | 可调 |

**完整设计稿**　设置 → 常规 → 外观。复用现有分段按钮。材质用五个带文字的原生按钮，预览色块由同一组 CSS 变量绘制。窄窗两列，宽窗可排三列。预览只画标题条、搜索框和一条示例卡片，不显示真实剪贴板内容。

```text
明暗模式       [跟随系统] [浅色] [深色]
界面材质       [ 经典 ] [ 轻透 ] [苹果风]
               [✓水晶 ] [ 极光 ]
背景不透明度   ─────────●───  85%
减少视觉效果                       [关]
                             [恢复默认外观]
```

- 点选立即预览并保存。用 Tab 到达按钮，空格或 Enter 选中。选中项有勾选和 `aria-pressed`，键盘焦点有轮廓，色块标 `aria-hidden`。滑块用带标签的原生 range，显示百分比。
- 三种透明材质共享一个整数百分比，范围 65–100，初值 85。数值越高，桌面越不明显。100% 仍保留水晶或极光的静态高光。经典、苹果风隐藏滑块，记住上次的值。
- 「减少视觉效果」保留配色，关闭透出、装饰高光、额外阴影和过渡，滑块停用并提示原因。关闭后恢复原选择。系统强制颜色模式优先使用实底、系统文字色和焦点边框。系统要求减少动效时停用过渡。临时降级不写回偏好。
- 「恢复默认外观」只用一次补丁恢复下表四项，列表密度、窗口位置、快捷键和隐私设置不变。取消拖动只撤销当前预览。

## 2. 设置契约与兼容

| JSON / TypeScript | Rust 字段 | 合法值 | 缺省 |
|---|---|---|---|
| `theme` | `theme` | 现有 `system / light / dark` | `system` |
| `material` | `material` | 当前仅 `classic`、`mist` 两个小写字符串 | `classic` |
| `panelOpacity`（规划） | `panel_opacity` | 65–100 的整数 | `85` |
| `reduceEffects`（规划） | `reduce_effects` | 布尔值 | `false` |

在 [settings.rs](native/src/settings.rs) 扩展 `Settings`、`Default`、`SettingsPatch` 和 `apply`。在 [api.ts](ui/src/api.ts) 扩展 `Settings`，现有 `SettingsPatch` 从其派生。保留 `Theme` 枚举，避免旧版把材质值当成未知明暗模式。

```text
enum Material (serde lowercase) = Classic | Mist | Pure | Crystal | Aero
PanelOpacity = 单值类型，序列化为普通数字
PanelOpacity.try_from(u8 n):
    if n < 65 or n > 100: return Err("背景不透明度须为 65%–100%")
    return Ok(PanelOpacity(n))

Settings 默认新增 { material: Classic, panel_opacity: PanelOpacity(85), reduce_effects: false }
SettingsPatch 新增对应的 Option<Material>、Option<PanelOpacity>、Option<bool>
patch.apply(current):
    沿用现有字段合并规则
    对每个新增字段取 patch.field.unwrap_or(current.field)
    保留 ..current.clone() 和禁止从 IPC 写入窗口坐标的规则
```

让设置文件和 IPC **共用反序列化校验**，例如通过 Serde 的 `try_from = "u8"`。只在 `commit_settings` 检查范围会漏掉启动时的文件读取。

- 旧文件缺字段时沿用默认值。文件中单项非法时，由 `merge_tolerant` 只恢复该项并沿用现有坏文件备份流程。未知字段按原逻辑忽略。
- IPC 收到未知材质、非法数值或未知字段时，拒绝整次补丁，避免部分提交。沿用现有 `Option` 行为，省略或传入 `null` 表示不改，重置须显式传默认值。
- 回退到 v0.19.2 时旧版可忽略新字段，旧版重写设置后可能丢失材质偏好。重新升级后从经典开始，保留原明暗模式。无需迁移历史库。

## 3. 从首次绘制到保存

| 现有入口 | 后续接入点 |
|---|---|
| [main.ts](ui/src/main.ts) → [api.ts](ui/src/api.ts) 的 `initTheme` | 继续在加载视图前应用缓存。复用系统明暗监听器 |
| [App.vue](ui/src/App.vue) 的 `syncSettings` | 读取已确认的外观。仅密度变化时进入现有 `resizeCards` 分支 |
| [SettingsView.vue](ui/src/components/SettingsView.vue) 的 `load / save` | 复用现有保存、错误提示和请求序号，外观操作只提交改变的字段 |
| [lib.rs](native/src/lib.rs) 的 `commit_settings / apply_settings` | 沿用落盘成功后发出 `settings-changed` 的流程。纯外观变更无需发 `clips-changed` |
| [TrayMenu.vue](ui/src/components/TrayMenu.vue) 的 `refresh` | 读取已保存的设置，首次绘制完成后再通知 `tray_menu_ready`。托盘仍按需创建和销毁 |

### 3.1 首帧与有效值

保留[品牌兼容表](BRANDING.md)中的 `clipkeep.theme` 字符串和 `clipkeep.ui` 导航数据。`clipferry.appearance` 当前只缓存已确认的 `material`，后续可扩展另外两项。缓存键只放在 `api.ts`。缓存损坏、被禁用或缺失时允许打开窗口，随后以原生设置校正。主窗口只缓存已确认且有变化的外观字段。托盘只读缓存，防止较早的托盘请求写回旧值。

当前 `loadAppearanceSettings` 忽略迟到的外观快照，`updateSettings` 按选择顺序提交。点选立即修改 `data-material` 和按钮状态，只有最后一次选择可以结束预览。此前成功的写入仍会更新回退值，因此最后一次写入失败、重读失败或提前离开设置页时，均能恢复到最近一次已保存的材质。

```text
initTheme():
    confirmed = normalize({ ...安全读取三项材质缓存(), theme: 安全读取原明暗缓存() })
    pending = {}, dragDraft = {}, readVersion = 0
    paint()
    systemDark.change → paint()                     # 不落盘

在原有 getSettings() 读取处:
    ticket = ++readVersion
    view = await api.getSettings()
    if ticket == readVersion: accept(view.settings)
    继续处理其他设置

accept(settings):
    confirmed = normalize(仅取四个外观字段(settings))
    if 当前是主窗口: 尝试缓存变化的值，写缓存失败不影响保存结果
    paint()

paint():
    p = normalize({ ...confirmed, ...pendingValues(), ...dragDraft })
    mode = p.theme == "system" ? (systemDark.matches ? "dark" : "light") : p.theme
    translucent = p.material in ["mist", "crystal", "aero"] and not p.reduceEffects
    alpha = translucent ? p.panelOpacity / 100 : 1
    仅在值变化时更新 html 的 data-theme=mode、data-material=p.material、
    data-reduced=String(p.reduceEffects) 和 --panel-alpha=String(alpha)
```

`normalize` 逐项检查枚举、布尔值、整数和范围，缺失或无效的项单独回退。受控按钮和滑块使用合并后的 `p`，实际绘制使用有效值。根节点属性不参与列表的 Vue `key` 或 `.shell` 类名。托盘只使用已确认的值，不跟随主窗口的拖动草稿。

### 3.2 拖动、快速点选与乱序回包

`api.updateSettings` 已通过 `settingsWrites` 串行写入，历史查询和读取设置也会等待它。每个 `input` 都保存会让列表跟着等待。把草稿、已提交但未确认的字段、已确认设置分开。下列逻辑放进现有保存路径，每次只调用一次 `updateSettings`。

```text
滑块 input(n):
    dragDraft = { panelOpacity: clamp(round(n), 65, 100) }
    paint()                                        # 只动当前窗口，无 IPC、无缓存写入

滑块 change():
    if dragDraft 为空: return                       # 已取消，忽略迟到的 change
    patch = 取出并清空 dragDraft
    if patch 与当前已确认及待确认的合并值相同: return paint()
    save(patch)                                    # 一次鼠标拖动只落盘一次

取消拖动 / 隐藏 / 设置页卸载:
    清空 dragDraft，重绘，保留已进入写队列的操作
点选材质 / 切换减少效果 / 恢复默认:
    先清空未提交的 dragDraft，再 save(对应补丁)
```

在滑块的 `keydown` 处理拖动中的 Esc，撤销预览并阻止它冒泡到 `App.onKey`。取消后忽略同一次拖动剩余的 `input / change`，下一次按下指针或键盘调节时再接受输入。没有草稿时沿用原有 Esc 返回。键盘方向键按原生 `change` 提交，同值跳过。滑块读数和原生控件值一起回退。

```text
在现有 save(patch) 中处理外观部分:
    id = 递增的写入编号                         # 同一 WebView 内跨设置页重开保持唯一
    fields = patch 中属于外观的键
    for key in fields: pending[key] = { id, value: patch[key] }
    paint()
    try:
        saved = await api.updateSettings(patch)   # 沿用原队列和原返回值
        ++readVersion                             # 使更早发出的外观读取失效
        accept(saved)                             # 即使设置页已卸载也处理成功回包
    catch error:
        记下错误，待 finally 撤销预览后再按原有请求序号提示并重读
    finally:
        for key in fields:
            if pending[key]?.id == id: delete pending[key]
        paint()                                  # 后一次操作和新的拖动仍有优先权
```

只在含外观字段的补丁中启用预览逻辑。外观确认在组件因 `disposed` 或旧请求提前返回**之前**处理，卸载后不写组件状态。每个窗口独立维护 `readVersion`，只用于会应用外观的读取。重读也失败时保留最后的 `confirmed`。队列已保证写入顺序，旧写入成功仍须更新已确认值，但只能清理自己的待确认字段。

**手推一次失败场景**　已保存经典 → 点水晶 A → 点极光 B → A 成功 → B 失败。A 返回时屏幕仍显示待确认的极光，缓存记水晶。B 失败后回到水晶，显示保存失败。此时若另有 72% 的滑块草稿，仍预览 72%，取消后恢复已保存的不透明度。

## 4. 五款材质共用一套界面

[两个 Tauri 窗口](native/tauri.conf.json) 已经配置了透明背景。[styles.css](ui/src/styles.css) 中 `body` 透明，`.shell` 和 `.menu-surface` 仍有实底。只给窗口底、标题栏和搜索框增加材质变量。保留 `--surface`、`--surface-2`、`--elevated` 作为文字和菜单的实色底。透明度只给背景色，整窗使用 `opacity` 会连文字一起变淡。

下面的数值用于第一版打样。把全局变量放进 `styles.css`，组件内的选择器放回各自已有的 scoped 样式，避免优先级覆盖失败。

```css
/* styles.css · 经典无覆盖，最终使用现有 --surface */
:root { --mist-rgb: 246 248 252; --crystal-rgb: 232 244 255; --aero-rgb: 206 230 247; }
:root[data-theme="dark"] {
  --mist-rgb: 30 32 37; --crystal-rgb: 24 33 49; --aero-rgb: 19 42 62;
}
/* 预览色块也是独立的材质作用域，先清掉从当前窗口继承的装饰 */
[data-material] {
  --panel-fill: var(--surface);
  --glint: none; --rim: none; --bar-gloss: none; --search-inset: none;
  --search-radius: var(--r-md);
}
.material-sample { --panel-alpha: .85; }
[data-material="mist"] { --panel-rgb: var(--mist-rgb); }
[data-material="pure"] { --search-radius: 999px; --panel-fill: var(--bg); }
[data-material="crystal"] {
  --panel-rgb: var(--crystal-rgb);
  --search-radius: 999px;
  --glint: linear-gradient(135deg, #ffffff42, transparent 24%, transparent 78%, #a88bff24);
  --rim: inset 0 1px #ffffff73, inset 0 -1px #98bcff42;
}
[data-material="aero"] {
  --panel-rgb: var(--aero-rgb);
  --bar-gloss: linear-gradient(#ffffff52, #ffffff12 49%, #005e9e1c 50%, #55caff26);
  --search-inset: inset 0 1px 2px #001d4033;
}
:is([data-material="mist"], [data-material="crystal"], [data-material="aero"]) {
  --panel-fill: rgb(var(--panel-rgb) / var(--panel-alpha, 1));
}
.shell, .material-sample {
  background-color: var(--panel-fill, var(--surface));
  background-image: var(--glint, none);
  box-shadow: var(--rim, none);
}
:root[data-reduced="true"], :root[data-reduced="true"] .material-sample {
  --glint: none; --rim: none; --bar-gloss: none; --search-inset: none;
}
:root[data-reduced="true"] .material-sample { --panel-alpha: 1; }
@media (forced-colors: active) {
  [data-material] {
    --panel-fill: Canvas;
    --glint: none; --rim: none; --bar-gloss: none; --search-inset: none;
  }
}

/* App.vue 与 SettingsView.vue · 在相应原规则中追加 */
.topbar { background-image: var(--bar-gloss, none); }
.search { border-radius: var(--search-radius, var(--r-md)); box-shadow: var(--search-inset, none); }
```

- **先保证可读性。** 普通卡片、搜索输入框、右键菜单、删除确认、备注、图片及 OCR 预览用实底。当前 `.item.selected` 使用半透明 `--selected`，透明材质下可用 `linear-gradient(var(--selected), var(--selected)), var(--surface-2)` 叠在实底上。保留置顶条、定位框和键盘焦点环。设置页小标题、空状态等直接落在透明区域的文字，必要时局部补实底。
- **限制绘制范围。** 水晶只在外框用一次斜向亮边，极光反光只在标题栏。托盘使用 `.tray-shell` 单独接入同款边线和配色，保留菜单实底。把 `data-material` 直接放在按钮内的 `.material-sample` 上。强制颜色时用系统颜色标出选中及焦点。在组件现有过渡规则旁处理 `data-reduced` 和 `prefers-reduced-motion`。
- **稳定列表几何。** 不改卡片字号、行高、边框宽度、内外边距、窗口拖动和命中区域。`.item::before` 已用于选中和置顶。保留 `.preparing` 的隐藏及输入准备行为。静态渐变提供水晶和 Aero 的视觉风格，不承诺实时折射或桌面模糊。
- **体积与功耗。** 新增运行依赖、字体、位图、着色器和常驻任务均为零。避免逐卡片滤镜、整窗持续动画、桌面截图及额外 WebView。降级时直接回实底。先在 Windows 窗口后放置黑白格和文字窗口，验证背景确实透出且文字清楚。

## 5. 主题完成后的两轮性能优化

### 第一轮 · 滚动、绘制和无效查询

当前 [cardLayout.ts](ui/src/cardLayout.ts) 已批量测量可见文字，紧凑模式跳过测量。[App.vue](ui/src/App.vue) 已有虚拟列表、80 条分页、最多 1,000 条的滑动窗口及请求取消。先测这些路径的调用次数，再决定是否改动。

1. **绘制。** 同一版分别录制五种材质下的滚动。若水晶额外耗时明显，依次关闭外框阴影和渐变，每次只改一个因素。保留辨识度最高且能通过滚动对照的效果。不要逐行加图层。
2. **列表。** 记录 `measure`、`resizeCards` 和 `itemHint` 的次数、耗时。只切材质、明暗或不透明度时不主动清空测量表。宽度、密度、内容或高亮变化仍须测量。若耗时集中在 `itemHint` 的本地时间格式化，试验复用一个格式化器，核对显示格式和快捷键提示。不要缓存整条含备注的提示。
3. **取消后停止补读。** `reload` 恢复选中项时可能依次试读两个邻近位置。当前循环完成后有序号检查。可在每次等待返回后提前退出，避免隐藏或更换查询后再发下一次旧请求。

```text
# 仅示意 reload 中恢复 ID 的分支，readPage 读取外层 offset
stillCurrent() = windowShown && page == "list" && seq == loadSeq && activeRead == request
found = false
for candidate in 原有去重后的候选位置:
    if not stillCurrent(): return
    offset = candidate
    result = await readPage(pageLimit)
    if not stillCurrent(): return
    if result.rows 包含原选中 ID: found = true; break
if not found and stillCurrent(): 按原 offset 和 limit 补读并再次检查
# 保留外层 finally 中的 finishRead(request)，避免清掉更新的请求
```

用模拟 IPC 卡住第一次邻近页读取，隐藏窗口或输入新词，再放行旧结果。核对旧请求没有继续读第二页、覆盖新结果或改变键盘选择。用未取消的对照组确认原记录跨页后仍可找回。

### 第二轮 · 启动、唤起和隐藏内存

先分段计时。`native/src/lib.rs` 的启动路径包含设置、托盘、数据库恢复、图片引用与清理、历史读取和窗口显示。前端分开记录订阅事件、首屏 IPC、返回至可操作三个时段。各阶段可能重叠，以实际端到端时间为准。

- **若事件订阅占时明显**，试验让互不依赖的监听器并行注册。保留先订阅再查询初始可见性、`initialGeneration == visibilityGeneration` 保护和预备输入框。部分订阅失败或组件提前卸载时释放已取得的监听器。不能丢失首字、重复执行 `onShown` 或抢走原窗口焦点。
- **若隐藏后内存持续上涨**，按纯文本、图片预览、OCR、设置、托盘逐组隔离。现有 `onHidden`、`discardPreview` 已清空列表和预览，Windows 已调用 `set_low_memory`。查看迟到回包、事件监听和图片引用是否仍持有对象。用相同循环复测修复，保留撤销计时和后台采集。
- **若瓶颈在原生启动**，优先消除重复读取。数据库完整性检查、恢复、待删文件保护和采集时序都保留。不要把图片清理直接移到并发写入之后，以免使用旧引用列表清理新文件。

```text
for 场景 in [文本, 大图预览, 图片文字, 设置往返, 托盘开关]:
    预热后记录隐藏状态下的进程树和内存
    repeat 100 次:
        唤起 → 完成该操作 → 隐藏 → 确认原输入框恢复
        每 10 次在相同空闲时长采样，记录窗口数、监听数及内存
    比较前后两段趋势，检查残留对象，再重跑一次确认
```

第二轮优先处理能稳定复现的最大瓶颈。若没有可重复收益，记录对照并放弃相应改动。性能探针只用于测试，正式版不常驻采样。

## 6. 体积与性能怎样验收

### 6.1 安装包按字节比较

[发布核验记录](HANDOFF.md#v0192-正式发布核验) 中，Windows v0.19.2 安装版为 **3,008,749 字节**，便携版为 **8,580,096 字节**。安装包零增长是本次要求，便携版也以不增长为目标。记录未取整的字节数。

**2026-12-29 核验通过**　同环境重建的[基线 `af33f0d`](https://github.com/BevalZ/clipkeep/actions/runs/52551778231) 与公开版提交 `40c1f5c` 仅相差三份文档。重建的安装版为 3,007,663 字节，便携版为 8,580,096 字节。首包 `a27820d` 的安装版比重建基线多 2,847 字节。下表记录精简设置读取后 [`6fdace1` 的 Release 52557202318](https://github.com/BevalZ/clipkeep/actions/runs/52557202318) 产物实测值。

| 文件 | 实测字节 | 较重建基线（字节） | 较公开版（字节） |
|---|---:|---:|---:|
| `setup.exe` | 3,002,057 | -5,606 | -6,692 |
| `portable.exe` | 8,565,760 | -14,336 | -14,336 |

两项均已达到零增长目标，本轮无需继续精简。构建环境、各次差值与文件摘要见[交接记录](HANDOFF.md#windows-x64-体积)。

**复测方法**　在同一个 Windows x64 环境分别构建基线和候选提交。使用独立目录、相同工具链、换行规则、构建参数和各自锁文件。沿用 [Release 的 desktop 步骤](.github/workflows/release.yml) 和 [Windows 打包脚本](scripts/package-windows.ps1)，手动指定 `publish=false`、`include_android=false`。检查解压后实际的 setup.exe 和 portable.exe，压缩包或前端目录大小只能辅助定位。

```text
for kind in [setup, portable]:
    base  = sizeInBytes(同环境重建的基线[kind])
    next  = sizeInBytes(候选构建[kind])
    print(kind, base, next, next - base, next - 公开版字节数[kind])
    if kind == setup and (next > base or next > 3008749):
        标为未达标，分别解释环境差异和代码增量
```

超出时先检查打包文件清单、重复样式、无用图标和重复逻辑，再精简装饰。按「原版 → 仅设置与切换 → 全部材质」比较，判断增量来自哪一步。不以删功能、取消校验或更换计量单位换取达标。无法抵消就报告差额。

### 6.2 Windows 测量方法

沿用 [既有整机抽测方法](PERFORMANCE.md#n3-windows-整机抽测)。同时做两类对照，一类是原版与候选版的经典外观，另一类是候选版的经典与各新材质。两轮优化还要各自与上一阶段比较。记录提交、系统、WebView2 版本、刷新率、缩放、窗口尺寸及数据集。

```text
同一桌面，固定 400×600、标准密度、10 万条合成记录（含 1 万张图片）
第 0 轮分别记录首次启动，不混入重复启动统计
for i in 1..21:
    奇数轮先 A 后 B，偶数轮先 B 后 A，每次重新启动应用
    记录启动到首屏可输入、Win+V 到可输入、输入到首条正确结果可见
    测普通查询、/img、/ocr 票据、浅页 160 和深页 640，逐项核对结果 ID
    按同样轨迹滚动 10 秒，记录帧间隔和超过 50 ms 的次数
    隐藏后第 2–3 秒、9–10 秒采样，验证焦点，退出并等待进程树结束
每项各自排序，21 个样本取第 11 / 20 个为 p50 / p95，另报配对差
```

- 主进程和 WebView2 子进程分别记录工作集、私有提交量。整机对照使用同一时刻的进程树合计值，峰值取合计曲线的最高点。首屏 IPC、渲染和端到端耗时分开报。
- 60 Hz 时以约 16.7 ms 为一帧参考。每轮先算滚动帧间隔 p95，再比较各轮统计。测试用帧回调仅代表观测到的间隔，不能单独证明 GPU 耗时。静止时主题不应持续请求新帧。
- **优化目标，待实测**　首屏 p50 缩短 10%–15%，隐藏 9–10 秒及峰值进程树工作集 p50 降低 5%–10%，搜索和翻页 p95 缩短 10%。经典模式若持续变慢，先排查回退。若两次方向不一致，保留原始结果并注明波动。

## 7. 回归清单与接续

本轮已在 Rust 和模拟 IPC 的 Chromium 中验证两款材质、三种明暗模式、三档密度、首帧兼容、保存时序、失败回退、焦点和长列表。下表还包含未来材质、滑块及 Windows 实窗的验收目标。双击预览和图片筛选的键盘回归见 [clipboard_actions_smoke.py](ui/tests/clipboard_actions_smoke.py) 与 [ocr_smoke.py](ui/tests/ocr_smoke.py)。

| 场景 | 操作与通过条件 | 可扩展的现有用例 |
|---|---|---|
| 设置兼容 | 旧文件仅有深色仍为深色经典。65 和 100 可保存，64、101、小数、字符串和未知材质被拒。损坏文件中其他偏好保留 | [settings.rs](native/src/settings.rs) |
| 保存时序 | 连续 50 个 input 加一次 change 只写一次。取消零写入。延迟成功、后一次失败、旧读取迟到、设置页重开后控件与缓存一致 | [upstream_smoke.py](ui/tests/upstream_smoke.py) |
| 主窗和托盘 | 缓存为空、损坏、不可写时可打开。托盘先应用设置再就绪。打开托盘、关闭、修改材质、再次打开时一致 | [upstream_smoke.py](ui/tests/upstream_smoke.py) |
| 在列表中收到外观变化 | 只发 `settings-changed`，原搜索词、选择 ID、滚动位置不变，不增加 `list_clips`，不重建搜索框 | [search_tools_smoke.py](ui/tests/search_tools_smoke.py) |
| 进入设置再返回 | `openSettings` 会清空列表和多选，`backToList` 会正常重读。用深滚动后可见的单选记录验证 ID 一致、纵向误差 ≤1 px。不要断言此路径零查询 | [history_location_smoke.py](ui/tests/history_location_smoke.py) |
| 混排与定位 | 五种材质 × 三档密度，单行、多行、备注、色值、图片高度与经典一致。前后翻页、返回、定位、取消后迟到回包均正确 | [history_location_smoke.py](ui/tests/history_location_smoke.py) |
| 键盘与焦点 | Win+V 后立即输入、中文输入法、Esc、资源管理器 F2、原输入框恢复和粘贴目标均正常 | [focus_ipc_smoke.py](ui/tests/focus_ipc_smoke.py) 与 [Windows 桌面验收](RELIABILITY.md#windows-桌面验收) |
| 视觉 | 五种材质 × 浅深两色，另测跟随系统切换。覆盖 340×380、400×600、125% / 150% 缩放、黑白和复杂背景。检查正文、菜单、选中、焦点、错误和删除确认。验证减少效果及强制颜色 | Windows 实窗，截图只用合成内容 |

后续开发按 [CI](.github/workflows/ci.yml) 做前端构建、Rust 设置与桌面测试、六组浏览器回归。现有模拟 IPC 在更新设置时未必发事件，新增用例要显式模拟 `settings-changed` 和可控延迟。浏览器回归不能替代 Windows 桌面合成及焦点检查。

**每阶段交接**　把提交、测试环境、两份 EXE 大小与差值、性能样本、失败项及回退决定写入 [HANDOFF.md](HANDOFF.md) 和 [PERFORMANCE.md](PERFORMANCE.md)。明确区分跑过的验证、未测平台和剩余工作。本草案不改变现有发布安排。
