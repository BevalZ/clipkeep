<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { listen, type EventCallback, type UnlistenFn } from "@tauri-apps/api/event";
import { api, loadAppearanceSettings, minOpacity, opacityDraft, panel, panelOpacity, type CleanSummary, type ImportPreview, type LanState, type Settings, type SettingsPatch, type SettingsView, type StorageUsage } from "../api";
import { formatSize, useUpdate } from "../update";
import ClipIcon from "./ClipIcon.vue";

defineEmits<{ back: []; dedup: []; notes: [] }>();

const appearance = {
  theme: {
    name: "外观", desc: "可随系统自动切换浅色和深色。",
    options: { system: "跟随系统", light: "浅色", dark: "深色" },
  },
  material: {
    name: "界面材质", desc: "",
    options: { classic: "经典", mist: "轻透", pure: "苹果风" },
  },
  density: {
    name: "列表密度", desc: "",
    options: { compact: "紧凑", standard: "标准", comfortable: "舒适" },
  },
} satisfies {
  [K in "theme" | "material" | "density"]: { name: string; desc: string; options: Record<Settings[K], string> }
};

const lifetime = new AbortController();
const { signal } = lifetime;
const view = ref<SettingsView | null>(null);
const s = computed(() => view.value?.settings);
const selectedAppearance = computed(() => ({
  theme: s.value?.theme,
  material: panel.value.material,
  density: s.value?.density ?? "standard",
}));
const autostart = ref(false);
const lan = ref<LanState | null>(null);
const peerName = ref("");
const peerCode = ref("");
const lanBusy = ref(false);
const error = ref("");
const notice = ref("");
const linux = computed(() => view.value?.linuxBackend);
const windows = navigator.userAgent.includes("Windows");
const appDraft = ref("");
const daysDraft = ref(0);
const expiry = ref<CleanSummary | null>(null);
const expiryError = ref("");
const validDays = computed(() => Number.isInteger(daysDraft.value) && daysDraft.value >= 0 && daysDraft.value <= 3650);
const expiryRevision = ref(0);
watch([daysDraft, () => s.value?.retentionDays, expiryRevision], ([days, saved], _, onCleanup) => {
  expiry.value = null;
  expiryError.value = "";
  if (!days || days === saved || !validDays.value) return;
  let stale = false;
  const timer = window.setTimeout(async () => {
    try {
      const result = await api.previewExpiry(days);
      if (!stale) expiry.value = result;
    } catch (e) {
      if (!stale) expiryError.value = `估算失败：${e}`;
    }
  }, 150);
  onCleanup(() => { stale = true; window.clearTimeout(timer); });
});
const storageDraft = ref(500);
const storageUsage = ref<StorageUsage | null>(null);
const storageError = ref("");
const busy = ref(false);
const importPreview = ref<ImportPreview | null>(null);
const importPreviewEl = ref<HTMLElement | null>(null);
const importBusy = ref(false);

const clearOpen = ref(false);
const clearFlags = reactive({ pinned: false, grouped: false, all: false });
const clearArmed = ref(false);
const { version: appVersion, state: update, newer } = useUpdate();
const aboutEl = ref<HTMLElement | null>(null);
const updateDesc = computed(() => {
  const s = update.value;
  switch (s.kind) {
    case "checking": return "正在检查最新版本…";
    case "upToDate": return "已是最新版";
    case "noPackage": return "新版本暂未提供适用于本机且可核验的 DMG";
    case "available":
      return s.portable
        ? `发现新版本 v${s.version}。请前往发布页下载适合当前平台的版本`
        : `发现新版本 v${s.version}${s.size ? `（${formatSize(s.size)}）` : ""}，下载完成后由你确认安装`;
    case "downloading": return `正在下载 v${s.version}`;
    case "ready": return `v${s.version} 已下载并通过校验。安装时拾贴会自动关闭，完成后重新启动，历史记录不受影响`;
    case "error": return s.message;
    default: return "从项目发布页检查更新，下载后可选择安装";
  }
});
const updatePercent = computed(() => {
  const s = update.value;
  return s.kind === "downloading" && s.total > 0 ? Math.min(100, (s.received / s.total) * 100) : 0;
});
type UpdateAction = { label: string; icon: "refresh" | "download" | "close" | "upload"; run: () => unknown; accent?: boolean; busy?: boolean };
const updateActions = computed<UpdateAction[]>(() => {
  const s = update.value;
  const check: UpdateAction = { label: "检查更新", icon: "refresh", run: api.checkUpdate };
  const browser: UpdateAction = { label: "浏览器下载", icon: "download", run: api.openReleasePage };
  switch (s.kind) {
    case "checking": return [{ label: "检查中…", icon: "refresh", run: () => {}, busy: true }];
    case "available":
      return s.portable
        ? [{ ...browser, label: "前往下载", accent: true }]
        : [{ label: "下载安装包", icon: "download", run: api.downloadUpdate, accent: true }];
    case "downloading": return [{ label: "取消", icon: "close", run: api.cancelUpdate }];
    case "ready": return [{ label: "立即安装", icon: "upload", run: install, accent: true }];
    case "error": return s.version ? [browser, { label: "重试", icon: "refresh", run: api.downloadUpdate }] : [{ ...check, label: "重试" }];
    default: return [check];
  }
});

function showError(cause: unknown, prefix = "") {
  if (!signal.aborted) error.value = prefix + String(cause);
}

async function runUpdateAction(action: UpdateAction) {
  try { await action.run(); } catch (e) { showError(e, "更新失败："); }
}

async function openCredit(url: string) {
  try { await api.openExternalUrl(url); } catch (e) { showError(e, "打开链接失败："); }
}

async function install() {
  try {
    await api.installUpdate();
  } catch (e) {
    showError(e, "安装失败：");
  }
}

// Opened from the tray's "new version" row: bring this card into view once the page has loaded.
const props = defineProps<{ focusAbout?: boolean }>();
watch(
  () => [props.focusAbout, aboutEl.value] as const,
  ([focus, el]) => {
    if (focus && el) nextTick(() => {
      if (!signal.aborted && aboutEl.value === el) el.scrollIntoView({ block: "center" });
    });
  },
  { immediate: true },
);
let clearTimer: number | undefined;
let noticeTimer: number | undefined;
let storageTimer: number | undefined;
let importExpiryTimer: number | undefined;
let storageRequest = 0;
let settingsRequest = 0;
const panelRequests = { material: 0, panelOpacity: 0 };
const unlisteners: UnlistenFn[] = [];

async function subscribe<T>(event: string, handler: EventCallback<T>) {
  if (signal.aborted) return;
  const off = await listen<T>(event, (e) => {
    if (!signal.aborted) handler(e);
  });
  // The native listener can be active before its acknowledgement arrives.
  if (signal.aborted) off();
  else unlisteners.push(off);
}

const storageLimitBytes = computed(() => (s.value?.maxStorageMb ?? 0) * 1024 * 1024);
const storagePercent = computed(() => storageUsage.value && storageLimitBytes.value > 0
  ? Math.min(100, (storageUsage.value.ordinaryBytes / storageLimitBytes.value) * 100)
  : 0);
const storageRemainingBytes = computed(() => Math.max(0, storageLimitBytes.value - (storageUsage.value?.ordinaryBytes ?? 0)));
const storagePercentLabel = computed(() => {
  if (storagePercent.value > 0 && storagePercent.value < 0.1) return "<0.1%";
  const digits = storagePercent.value < 10 || storagePercent.value > 99 ? 1 : 0;
  return `${Number(storagePercent.value.toFixed(digits))}%`;
});

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes;
  let unit = -1;
  do { value /= 1024; unit++; } while (value >= 1024 && unit < units.length - 1);
  return `${new Intl.NumberFormat("zh-CN", { maximumFractionDigits: value < 10 ? 2 : 1 }).format(value)} ${units[unit]}`;
}

async function refreshStorageUsage() {
  const request = ++storageRequest;
  try {
    const usage = await api.getStorageUsage();
    if (signal.aborted || request !== storageRequest) return;
    storageUsage.value = usage;
    storageError.value = "";
  } catch (e) {
    if (signal.aborted || request !== storageRequest) return;
    storageUsage.value = null;
    storageError.value = `读取存储用量失败：${String(e)}`;
  }
}

function queueStorageRefresh() {
  expiryRevision.value++;
  window.clearTimeout(storageTimer);
  storageTimer = window.setTimeout(() => { void refreshStorageUsage(); }, 120);
}

async function load(request?: number) {
  const v = await loadAppearanceSettings(signal);
  if (signal.aborted || (request !== undefined && request !== settingsRequest)) return;
  view.value = v;
  storageDraft.value = v.settings.maxStorageMb;
  daysDraft.value = v.settings.retentionDays ?? 0;
}

async function checkClipboardAccess() {
  try {
    error.value = "";
    if (view.value?.macClipboardAccess === "ask") await api.requestClipboardAccess();
    await load();
  } catch (e) {
    error.value = String(e);
  }
}

async function save(patch: SettingsPatch) {
  if (!view.value) return;
  const request = ++settingsRequest;
  const key = patch.material ? "material" : patch.panelOpacity !== undefined ? "panelOpacity" : null;
  if (key) panelRequests[key] = request;
  view.value.settings = { ...view.value.settings, ...patch };
  error.value = "";
  try {
    const saved = await api.updateSettings(patch);
    if (signal.aborted || request !== settingsRequest) return;
    view.value.settings = saved;
    storageDraft.value = view.value.settings.maxStorageMb;
  } catch (e) {
    if (signal.aborted || (key && request !== panelRequests[key])) return;
    error.value = String(e);
    if (request !== settingsRequest) return;
    try {
      await load(request);
    } catch (reloadError) {
      if (!signal.aborted && request === settingsRequest) error.value += `；重新读取设置失败：${String(reloadError)}`;
    }
  }
}

// A native range can keep sending input/change until the pointer is released
// even after Escape. Ignore the rest of that gesture, including its last value.
let canceled = false;
function cancelOpacity() {
  if (opacityDraft.value === undefined) return;
  canceled = true;
  opacityDraft.value = undefined;
}
watch(() => panel.value.material, cancelOpacity);

function opacityKey(event: KeyboardEvent) {
  if (event.key === "Escape" && opacityDraft.value !== undefined) {
    event.preventDefault();
    event.stopPropagation();
    cancelOpacity();
  } else if (/^(Arrow|Page|Home|End)/.test(event.key)) {
    canceled = false;
  }
}

function previewOpacity(event: Event) {
  const input = event.target as HTMLInputElement;
  if (canceled) input.valueAsNumber = panel.value.panelOpacity;
  else opacityDraft.value = input.valueAsNumber;
}

function commitOpacity() {
  const value = opacityDraft.value;
  opacityDraft.value = undefined;
  if (value !== undefined && value !== panel.value.panelOpacity) void save({ panelOpacity: value });
}

function addIgnoredApp() {
  const name = appDraft.value.trim().split(/[\\/]/).pop()?.trim();
  if (!name || !s.value) return;
  const exe = /\.exe$/i.test(name) ? name : name + ".exe";
  const apps = s.value.ignoredApps ?? [];
  if (!apps.some((app) => app.toLowerCase() === exe.toLowerCase())) {
    void save({ ignoredApps: [...apps, exe] });
  }
  appDraft.value = "";
}

function saveStorage() {
  save({ maxStorageMb: Math.max(0, Math.floor(Number(storageDraft.value) || 0)) });
}

async function toggleAutostart() {
  error.value = "";
  try {
    const enabled = await api.setAutostart(!autostart.value);
    if (!signal.aborted) autostart.value = enabled;
  } catch (e) {
    showError(e);
  }
}

async function lanAction(action: () => Promise<LanState>, success?: string) {
  lanBusy.value = true;
  error.value = "";
  try {
    const next = await action();
    if (signal.aborted) return;
    lan.value = next;
    if (success) flash(success);
  } catch (e) {
    showError(e);
  } finally {
    if (!signal.aborted) lanBusy.value = false;
  }
}

async function addPeer() {
  await lanAction(() => api.addLanPeer(peerName.value, peerCode.value), "设备已添加");
  if (!signal.aborted && !error.value) { peerName.value = ""; peerCode.value = ""; }
}

function changeAutoSend(event: Event) {
  const address = (event.target as HTMLSelectElement).value;
  lanAction(() => api.setLanAutoSend(address || null));
}

function toggleLanCopy() {
  if (lan.value) lanAction(() => api.setLanCopyReceived(!lan.value!.copyReceived));
}

function toggleLanReceive() {
  if (lan.value) lanAction(() => api.setLanReceive(!lan.value!.receiveEnabled));
}

function removePeer(address: string) {
  lanAction(() => api.removeLanPeer(address), "设备已移除");
}

async function copyCode(address: string) {
  error.value = "";
  try {
    await api.copyLanCode(address);
    flash("配对码已复制，请通过可信方式交给另一台设备");
  } catch (e) {
    showError(e);
  }
}

function flash(msg: string) {
  if (signal.aborted) return;
  notice.value = msg;
  window.clearTimeout(noticeTimer);
  noticeTimer = window.setTimeout(() => (notice.value = ""), 6000);
}

async function run(fn: () => Promise<string | null>) {
  busy.value = true;
  error.value = "";
  try {
    const msg = await fn();
    if (msg) flash(msg);
  } catch (e) {
    showError(e);
  } finally {
    if (!signal.aborted) busy.value = false;
  }
}

function clearImportExpiryTimer() {
  if (importExpiryTimer !== undefined) window.clearTimeout(importExpiryTimer);
  importExpiryTimer = undefined;
}

async function previewBackupImport() {
  clearImportExpiryTimer();
  // The backend discards the previous staged backup before opening the picker.
  importPreview.value = null;
  importBusy.value = true;
  error.value = "";
  try {
    const preview = await api.previewImport();
    if (preview && !signal.aborted) {
      importPreview.value = preview;
      importExpiryTimer = window.setTimeout(() => {
        importPreview.value = null;
        error.value = "导入预览已过期，请重新选择备份";
        void api.cancelImport().catch(() => {});
      }, 300_000);
      await nextTick();
      if (!signal.aborted) importPreviewEl.value?.scrollIntoView({ block: "nearest" });
    }
  } catch (e) {
    showError(e);
  } finally {
    if (!signal.aborted) importBusy.value = false;
  }
}

async function cancelBackupImport() {
  clearImportExpiryTimer();
  importBusy.value = true;
  try {
    await api.cancelImport();
    if (!signal.aborted) importPreview.value = null;
  } catch (e) {
    showError(e);
  } finally {
    if (!signal.aborted) importBusy.value = false;
  }
}

async function confirmBackupImport() {
  clearImportExpiryTimer();
  importBusy.value = true;
  error.value = "";
  try {
    const msg = await api.confirmImport();
    if (signal.aborted) return;
    importPreview.value = null;
    if (msg) flash(msg);
  } catch (e) {
    if (signal.aborted) return;
    const message = String(e);
    if (message.includes("已过期")) importPreview.value = null;
    error.value = message;
  } finally {
    if (!signal.aborted) importBusy.value = false;
  }
}

const clearSummary = computed(() => {
  if (clearFlags.all) return "将删除全部数据，包括收藏、置顶和分组内容。";
  const extra = [clearFlags.pinned ? "置顶" : "", clearFlags.grouped ? "分组内容" : ""].filter(Boolean);
  return extra.length ? `将删除未收藏的历史，以及${extra.join("、")}（收藏保留）。` : "将删除未收藏的历史（收藏、置顶、分组保留）。";
});

function armClear() {
  clearArmed.value = true;
  clearTimer = window.setTimeout(() => (clearArmed.value = false), 4000);
}
async function confirmClear() {
  window.clearTimeout(clearTimer);
  clearArmed.value = false;
  try {
    await api.clearData(clearFlags.pinned, clearFlags.grouped, clearFlags.all);
    if (signal.aborted) return;
    clearOpen.value = false;
    clearFlags.pinned = clearFlags.grouped = clearFlags.all = false;
    flash("已清空");
  } catch (e) {
    showError(e, "清空失败：");
  }
}

const hotkeyLabel = computed(() => view.value?.hotkeys.find((h) => h.id === s.value?.hotkey)?.label ?? "");

async function refreshLan() {
  try {
    const state = await api.getLanState();
    if (!signal.aborted) lan.value = state;
  } catch (e) {
    showError(e, "读取局域网状态失败：");
  }
}

onMounted(() => {
  void refreshStorageUsage();
  void (async () => {
    const [settingsResult, autostartResult, lanResult] = await Promise.allSettled([
      load(), api.getAutostart(), api.getLanState(),
    ]);
    if (signal.aborted) return;
    if (settingsResult.status === "rejected") error.value = `读取设置失败：${String(settingsResult.reason)}`;
    if (autostartResult.status === "fulfilled") autostart.value = autostartResult.value;
    else error.value = `读取开机自启状态失败：${String(autostartResult.reason)}`;
    if (lanResult.status === "fulfilled") lan.value = lanResult.value;
    else error.value = `读取局域网状态失败：${String(lanResult.reason)}`;
    try {
      await subscribe<boolean>("autostart-changed", (e) => (autostart.value = e.payload));
      await subscribe("lan-state-changed", refreshLan);
      await subscribe("clips-changed", queueStorageRefresh);
    } catch (e) {
      showError(e, "监听设置变化失败：");
    }
  })();
});

onBeforeUnmount(() => {
  lifetime.abort();
  cancelOpacity();
  clearImportExpiryTimer();
  if (importPreview.value || importBusy.value) void api.cancelImport().catch(() => {});
  window.clearTimeout(clearTimer);
  window.clearTimeout(noticeTimer);
  window.clearTimeout(storageTimer);
  storageRequest++;
  for (const off of unlisteners.splice(0)) off();
});
</script>

<template>
  <div class="settings">
    <header class="topbar" @mousedown.self.left="api.startDrag()">
      <button class="icon-btn" title="返回 (Esc)" aria-label="返回 (Esc)" @click="$emit('back')"><ClipIcon name="back" /></button>
      <ClipIcon name="settings" class="title-icon" /><span class="title" @mousedown.left="api.startDrag()">设置</span>
      <div class="spacer" @mousedown.left="api.startDrag()"></div>
    </header>

    <p v-if="error && !view" class="banner error">{{ error }}</p>

    <div v-if="s && view" class="scroll">
      <transition name="fade">
        <p v-if="error" class="banner error">{{ error }}</p>
      </transition>
      <transition name="fade">
        <p v-if="notice" class="banner notice"><ClipIcon name="download" class="tiny" />{{ notice }}</p>
      </transition>

      <h3><ClipIcon name="general" />常规</h3>
      <div class="card">
        <template v-for="(row, key) in appearance" :key="key">
          <div class="row">
            <div class="label">
              <div class="name">{{ row.name }}</div>
              <div v-if="row.desc" class="desc">{{ row.desc }}</div>
            </div>
            <div class="segmented" role="group" :aria-label="row.name">
              <button v-for="(label, id) in row.options" :key="id" type="button"
                :class="{ active: selectedAppearance[key] === id }" :aria-pressed="selectedAppearance[key] === id"
                @click="selectedAppearance[key] !== id && save({ [key]: id })">{{ label }}</button>
            </div>
          </div>
          <div v-if="key === 'material' && panel.material === 'mist'" class="row opacity-row">
            <label class="name" for="panel-opacity">背景不透明度</label>
            <input id="panel-opacity" type="range" :min="minOpacity" max="100" step="1"
              :value="panelOpacity" :aria-valuetext="panelOpacity + '%'"
              @pointerdown="canceled = false" @pointercancel="cancelOpacity" @keydown="opacityKey"
              @input="previewOpacity" @change="commitOpacity" />
            <span>{{ panelOpacity }}%</span>
          </div>
        </template>
        <label class="row">
          <div class="label">
            <div class="name">开机自启</div>
            <div class="desc">登录后自动启动到托盘。macOS 使用登录启动项，可从菜单栏或 Dock 重开。</div>
          </div>
          <input type="checkbox" class="switch" :checked="autostart" @change="toggleAutostart" />
        </label>
        <label class="row">
          <div class="label">
            <div class="name">固定窗口（失焦不隐藏）</div>
            <div class="desc">点击别处窗口不自动隐藏，方便连续操作；也可点标题栏图钉快速切换。</div>
          </div>
          <input type="checkbox" class="switch" :checked="s.keepOnBlur" @change="save({ keepOnBlur: !s.keepOnBlur })" />
        </label>
        <label class="row">
          <div class="label">
            <div class="name">记住窗口位置</div>
            <div class="desc">开：总在上次拖到的位置打开；关：在鼠标旁弹出。按住标题栏空白处拖动。</div>
          </div>
          <input type="checkbox" class="switch" :checked="s.rememberPosition" @change="save({ rememberPosition: !s.rememberPosition })" />
        </label>
        <label class="row">
          <div class="label">
            <div class="name">记录图片</div>
            <div class="desc">复制截图/图片时保存为 PNG，列表显示缩略图。</div>
          </div>
          <input type="checkbox" class="switch" :checked="s.captureImages" @change="save({ captureImages: !s.captureImages })" />
        </label>
        <label v-if="!linux && s.macSimulatedPaste === undefined" class="row">
          <div class="label"><div class="name">图片粘贴时附带文件名</div><div class="desc">Windows 下同时提供 PNG 文件，便于上传网站识别图片名称</div></div>
          <input type="checkbox" class="switch" :checked="s.pasteImageAsFile" @change="save({ pasteImageAsFile: !s.pasteImageAsFile })" />
        </label>
        <label class="row">
          <div class="label">
            <div class="name">按 Delete 键删除前弹窗确认</div>
            <div class="desc">开启时按 Delete 键会先弹窗确认；关闭后将直接删除当前选中的记录。</div>
          </div>
          <input type="checkbox" class="switch" :checked="s.confirmDelete ?? true" @change="save({ confirmDelete: !(s.confirmDelete ?? true) })" />
        </label>
      </div>

      <h3><ClipIcon name="eye" />隐私</h3>
      <div class="card">
        <div v-if="linux" class="row">
          <div class="label">
            <div class="name">{{ linux === "x11" ? "X11" : linux === "wayland" ? "Wayland" : linux === "xwayland" ? "XWayland" : "未知桌面" }} · 仅复制</div>
            <div v-if="linux === 'x11'" class="desc">{{ view.linuxMonitor ? "监听已连接" : "监听暂不可用" }}。请切回目标窗口手动粘贴。</div>
            <div v-else class="desc">后台记录、全局快捷键和模拟粘贴不可用。可查看历史，从启动器重开。</div>
          </div>
        </div>
        <div v-if="s.macSimulatedPaste !== undefined" class="row">
          <div class="label">
            <div class="name">模拟粘贴到原输入框</div>
            <div class="desc">默认仅复制。开启后请从目标输入框重新唤起拾贴。仅向原窗口发出 ⌘V，无法确认接收，不会自动删除记录。</div>
            <div class="desc">{{ view.macAccessibility ? "辅助功能已授权" : "未获辅助功能授权，仍可用 Shift+Enter 仅复制" }}</div>
            <div class="accessibility-actions">
              <button v-if="!view.macAccessibility" class="btn" type="button" @click="api.openAccessibilitySettings().catch(e => error = String(e))">打开辅助功能设置</button>
              <button class="btn" type="button" @click="load().catch(e => error = String(e))">重新检查</button>
            </div>
          </div>
          <input aria-label="模拟粘贴到原输入框" type="checkbox" class="switch" :checked="s.macSimulatedPaste"
                 :disabled="!s.macSimulatedPaste && !view.macAccessibility" @change="save({ macSimulatedPaste: !s.macSimulatedPaste })" />
        </div>
        <label v-if="s.macLocalCapture !== undefined" class="row">
          <div class="label">
            <div class="name">在本机记录 macOS 剪贴板</div>
            <div class="desc">来源应用无法确认，仅存本机，不自动发送。有忽略应用时停止记录。受保护、文件及多项内容会跳过。</div>
          </div>
          <input class="switch" type="checkbox" :checked="s.macLocalCapture && !s.ignoredApps.length"
                 :disabled="!!s.ignoredApps.length" @change="save({ macLocalCapture: !s.macLocalCapture })" />
        </label>
        <div v-if="s.macLocalCapture && !s.ignoredApps.length && view.macClipboardAccess !== 'allowed'" class="row">
          <div class="label">
            <div class="name">剪贴板读取已暂停</div>
            <div class="desc">请在系统设置中允许拾贴始终读取剪贴板。检查时只请求当前项目列表，不保存内容。</div>
          </div>
          <button type="button" class="btn" @click="checkClipboardAccess">{{ view.macClipboardAccess === "ask" ? "请求读取" : "重新检查" }}</button>
        </div>
        <label v-if="linux === 'x11'" class="row">
          <div class="label">
            <div class="name">在本机记录 X11 剪贴板</div>
            <div class="desc">无法可靠识别来源应用。开启后仅保存在本机，不自动发送。设置了忽略应用时停止记录。</div>
          </div>
          <input class="switch" type="checkbox" :checked="s.linuxLocalCapture && !s.ignoredApps.length"
                 :disabled="!!s.ignoredApps.length" @change="save({ linuxLocalCapture: !s.linuxLocalCapture })" />
        </label>
        <label class="row">
          <div class="label"><div class="name">遮罩敏感内容</div><div class="desc">按列表预览的前 400 个字符识别验证码、手机号、卡号和密钥。预览可查看原文，数据库和备份仍保存原文。</div></div>
          <input class="switch" type="checkbox" :checked="s.maskSensitive" @change="save({ maskSensitive: !s.maskSensitive })" />
        </label>
        <label class="row">
          <div class="label"><div class="name">敏感文本禁止自动发送</div><div class="desc">根据本机复制的全文判断，可能误判或漏判。</div></div>
          <input class="switch" type="checkbox" :checked="s.blockSensitiveSync" @change="save({ blockSensitiveSync: !s.blockSensitiveSync })" />
        </label>
        <label class="row">
          <div class="label"><div class="name">忽略敏感文本</div><div class="desc">跳过本机复制的疑似敏感文本，同时跳过自动发送。</div></div>
          <input class="switch" type="checkbox" :checked="s.ignoreSensitive" @change="save({ ignoreSensitive: !s.ignoreSensitive })" />
        </label>
        <label v-if="view.mcpSupported" class="row">
          <div class="label"><div class="name">本机 AI 接入（MCP）</div><div class="desc">默认关闭。开启后仅允许经本机身份核验的客户端申请读取你手选的历史文本，每次操作都要确认。不提供剪贴板写入、置顶、分组或联网功能。</div></div>
          <input class="switch" type="checkbox" :checked="s.mcpEnabled" @change="save({ mcpEnabled: !s.mcpEnabled })" />
        </label>
        <form v-if="windows" class="row lan-form" @submit.prevent="addIgnoredApp">
          <div class="label"><div class="name">忽略以下应用</div><div class="desc">跳过来自这些程序的复制记录和自动发送。按 Windows 剪贴板所有者的文件名匹配。</div></div>
          <div class="ignored-entry">
            <input v-model="appDraft" class="lan-input" placeholder="例如 KeePass.exe" aria-label="应用程序文件名" />
            <button type="submit" class="btn" :disabled="!appDraft.trim()">添加</button>
          </div>
          <div v-for="app in s.ignoredApps" :key="app" class="ignored-entry">
            <span class="sel">{{ app }}</span>
            <button class="btn" type="button" :aria-label="`移除 ${app}`" @click="save({ ignoredApps: s.ignoredApps.filter((name) => name !== app) })">移除</button>
          </div>
        </form>
      </div>

      <h3><ClipIcon name="storage" />存储</h3>
      <div class="card">
        <div class="row storage-overview">
          <template v-if="storageUsage">
            <div class="storage-header">
              <div class="storage-primary">
                <span class="storage-label">普通历史已用</span>
                <strong class="storage-value">{{ formatBytes(storageUsage.ordinaryBytes) }}</strong>
              </div>
              <div v-if="s.maxStorageMb > 0" class="storage-limit">
                <span>清理上限</span>
                <strong>{{ formatBytes(storageLimitBytes) }}</strong>
              </div>
              <span v-else class="storage-unlimited">不限容量</span>
            </div>
            <template v-if="s.maxStorageMb > 0">
              <div class="storage-track" role="progressbar" aria-label="普通历史容量"
                :aria-valuenow="storagePercent" aria-valuemin="0" aria-valuemax="100"
                :aria-valuetext="`${formatBytes(storageUsage.ordinaryBytes)}，上限 ${formatBytes(storageLimitBytes)}`">
                <div class="storage-fill" :style="{ width: `${storagePercent}%` }"></div>
              </div>
              <div class="storage-caption"><span>{{ storagePercentLabel }} 已用</span><span>剩余 {{ formatBytes(storageRemainingBytes) }}</span></div>
            </template>
            <p v-else class="storage-caption">普通历史不会按容量自动清理。</p>
            <div class="storage-details">
              <span>数据库文件 <strong>{{ formatBytes(storageUsage.databaseBytes) }}</strong></span>
              <span>收藏等保留内容 <strong>{{ formatBytes(storageUsage.protectedBytes) }}</strong></span>
            </div>
            <p class="storage-note">进度按普通历史内容计算；数据库文件含写入日志，两者大小不必相同。</p>
          </template>
          <div v-else-if="storageError" class="storage-unavailable" role="alert">
            <span>{{ storageError }}</span>
            <button class="btn" aria-label="重试读取存储用量" @click="refreshStorageUsage">重试</button>
          </div>
          <p v-else class="storage-loading" role="status">正在读取存储用量…</p>
        </div>
        <div class="row">
          <div class="label">
            <label class="name" for="storage-mb">自动清理阈值</label>
            <div id="storage-help" class="desc">普通历史超过此容量时删除最旧的。<b>收藏、置顶、分组不计入也不清理。</b><code>0</code> = 不限制。</div>
          </div>
          <div class="num">
            <input id="storage-mb" v-model.number="storageDraft" type="number" min="0" step="50"
              aria-describedby="storage-unit storage-help" @change="saveStorage" />
            <span id="storage-unit">MB</span>
          </div>
        </div>
        <div class="row lan-form">
          <div class="label"><div class="name">普通历史保留天数</div><div class="desc">按最近更新时间清理。0 表示不限天数，收藏、置顶和分组受保护。</div></div>
          <div class="num">
            <input v-model.number="daysDraft" type="number" aria-label="保留天数" min="0" max="3650" step="1" /> 天
            <div class="segmented" role="group" aria-label="保留天数预设">
              <button v-for="n in [0, 7, 30, 90]" :key="n" type="button"
                :class="{ active: daysDraft === n }" :aria-pressed="daysDraft === n"
                :aria-label="n ? `${n} 天` : '不限天数'" @click="daysDraft = n">{{ n || '不限' }}</button>
            </div>
          </div>
          <template v-if="daysDraft !== (s.retentionDays ?? 0)">
            <span v-if="!validDays" class="desc">请输入 0 到 3650 之间的整数。</span>
            <template v-else>
              <div v-if="daysDraft" class="desc" aria-live="polite">
                <template v-if="expiry">预计清理 {{ expiry.count }} 条，含 {{ expiry.imageCount }} 张图片，约 {{ formatBytes(expiry.totalBytes) }}。</template>
                <div v-else-if="expiryError" class="storage-unavailable">
                  <span>{{ expiryError }}</span>
                  <button class="btn" aria-label="重试估算清理范围" @click="expiryRevision++">重试</button>
                </div>
                <template v-else>正在估算清理范围…</template>
              </div>
              <button class="btn" :disabled="!!daysDraft && !expiry" :class="{ danger: daysDraft > 0 }" @click="save({ retentionDays: daysDraft })">{{ daysDraft ? `保存并永久删除 ${daysDraft} 天前的普通历史` : '关闭按天清理' }}</button>
            </template>
          </template>
        </div>
        <div class="row">
          <div class="label">
            <div class="name">重复记录</div>
            <div class="desc">预览全部历史，合并内容相同或仅空白、换行格式不同的记录。也可输入 <code>/dedup</code>。</div>
          </div>
          <button type="button" class="btn" @click="$emit('dedup')"><ClipIcon name="copy" class="tiny" />一键清除重复</button>
        </div>
      </div>

      <h3><ClipIcon name="network" />局域网传送</h3>
      <div v-if="lan" class="card">
        <label class="row">
          <div class="label">
            <div class="name">接收其他设备的文本和图片</div>
            <div class="desc">默认关闭。开启后，同一 Wi-Fi 或 Tailnet 内持有配对码的设备可发送文本和图片，默认只存入历史；可在下方开启收到后复制。</div>
          </div>
          <input type="checkbox" class="switch" :checked="lan.receiveEnabled" :disabled="lanBusy" @change="toggleLanReceive" />
        </label>
        <label class="row">
          <div class="label"><div class="name">收到后复制到剪贴板</div><div class="desc">文本和图片自动进入系统剪贴板，随后可在其他应用粘贴。不会模拟按键，也不会回传收到的内容。</div></div>
          <input type="checkbox" class="switch" :checked="lan.copyReceived" :disabled="lanBusy" @change="toggleLanCopy" />
        </label>
        <label class="row">
          <div class="label"><div class="name">本机复制后自动发送</div><div class="desc">默认关闭，仅发送本机新复制的文本和图片；连续复制时优先同步最新内容。收到的内容不回传，发送失败不自动重试。</div></div>
          <select :value="lan.autoSend || ''" :disabled="lanBusy" @change="changeAutoSend">
            <option value="">关闭</option><option v-for="peer in lan.peers" :key="peer.address" :value="peer.address">{{ peer.name }}</option>
          </select>
        </label>
        <div v-if="lan.receiveEnabled" class="row lan-code-row">
          <div class="label">
            <div class="name">本机配对码</div>
            <div class="desc">在另一台设备的拾贴 ClipFerry 中添加；请通过可信方式传递。TCP/UDP 端口 45788，首次接收可能需要允许系统防火墙访问。安卓可扫描发现；输入本机配对码后可建立双向配对。</div>
          </div>
          <div v-if="lan.localCodes.length" class="lan-addresses">
            <button v-for="item in lan.localCodes" :key="item.address" class="btn" @click="copyCode(item.address)">复制 {{ item.address }}</button>
          </div>
          <p v-else class="desc">未找到局域网 IPv4 地址，请检查网络连接。</p>
        </div>
        <div class="row lan-form">
          <div class="label">
            <div class="name">添加接收设备</div>
            <div class="desc">从另一台设备复制配对码，填写一个易辨认的名称。</div>
          </div>
          <label class="lan-field"><span>设备名称</span><input v-model="peerName" class="lan-input" type="text" maxlength="40" autocomplete="off" placeholder="例如：笔记本" /></label>
          <label class="lan-field"><span>配对码</span><input v-model="peerCode" class="lan-input" type="text" spellcheck="false" autocomplete="off" autocapitalize="off" placeholder="粘贴 cklan1:// 配对码" /></label>
          <button class="btn lan-add" :disabled="lanBusy || !peerName.trim() || !peerCode.trim()" @click="addPeer">添加设备</button>
        </div>
        <div v-for="peer in lan.peers" :key="peer.address" class="row">
          <div class="label"><div class="name lan-peer-name" :title="peer.name">{{ peer.name }}</div><div class="desc lan-peer-address">{{ peer.address }}</div></div>
          <button class="btn" :disabled="lanBusy" :aria-label="`移除 ${peer.name}`" @click="removePeer(peer.address)">移除</button>
        </div>
        <div v-if="lan.receiveEnabled" class="row">
          <div class="label"><div class="name">重置本机配对码</div><div class="desc">旧配对码立即失效，已配对的发送设备需要重新添加本机。</div></div>
          <button class="btn" :disabled="lanBusy" @click="lanAction(api.rotateLanCode, '配对码已重置')">重置</button>
        </div>
      </div>

      <h3><ClipIcon name="keyboard" />快捷键</h3>
      <div class="card">
        <label class="row">
          <div class="label">
            <div class="name">全局快捷键{{ s.hotkeyEnabled ? `（${hotkeyLabel}）` : "" }}</div>
            <div class="desc">Windows 默认 Win+V，可能与系统面板冲突；macOS / Linux 默认 Ctrl+Shift+V。遇到冲突可更换快捷键，关闭后可从托盘打开。</div>
          </div>
          <input type="checkbox" class="switch" :disabled="view.linuxShortcuts === false" :checked="s.hotkeyEnabled" @change="save({ hotkeyEnabled: !s.hotkeyEnabled })" />
        </label>
        <div class="row">
          <label class="label name" for="hotkey">组合键</label>
          <select id="hotkey" :value="s.hotkey" :disabled="!s.hotkeyEnabled || view.linuxShortcuts === false" @change="save({ hotkey: ($event.target as HTMLSelectElement).value })">
            <option v-for="h in view.hotkeys" :key="h.id" :value="h.id">{{ h.label }}</option>
          </select>
        </div>
        <p class="hint">
          <kbd>↑</kbd><kbd>↓</kbd> 选择 ·
          <template v-if="linux || s.macSimulatedPaste === false"><kbd>Enter</kbd> 复制 · <kbd>Ctrl+1–9</kbd> 快速复制 · </template>
          <template v-else><kbd>Enter</kbd> 粘贴 · <kbd>Shift+Enter</kbd> 仅复制 · <kbd>Ctrl+1–9</kbd> 快速粘贴 · </template>
          <kbd>Ctrl+点击</kbd> 多选 · <kbd>Shift+点击</kbd> 连选 · <kbd>Ctrl+E</kbd> 发送到上次设备 ·
          <kbd>Ctrl+P</kbd> 置顶 · <kbd>Ctrl+S</kbd> 收藏 · <kbd>Ctrl+D</kbd> 删除 · <kbd>Tab</kbd> 切分组 · <kbd>Esc</kbd> 关闭
        </p>
        <p class="hint">
          <kbd>Space</kbd> 预览 · <kbd>F2</kbd> 编辑文字 · <kbd>F4</kbd> 直接拆分 · <kbd>Alt</kbd> 在预览中切换拆分与原文<br>
          拆分后按 <kbd>1–9</kbd> 直接粘贴，或用 <kbd>↑</kbd><kbd>↓</kbd> 选取片段，再按 <kbd>Enter</kbd> 粘贴、<kbd>Ctrl+C</kbd> 复制。
        </p>
      </div>

      <h3><ClipIcon name="database" />数据</h3>
      <div class="card">
        <div class="row">
          <div class="label">
            <div class="name">导出备份</div>
            <div class="desc">记录、收藏、分组、图片和已加入搜索的图片文字会写入明文 .ckbak 文件。</div>
            <div class="desc"><b>请保留原始备份。</b>用 v0.17.0 导入再导出会丢失已保存的图片文字。</div>
          </div>
          <button class="btn" :disabled="busy" @click="run(api.exportData)"><ClipIcon name="download" class="tiny" />导出</button>
        </div>
        <div class="row">
          <div class="label"><div class="name">导入备份</div><div class="desc">先预览记录、图片和重复项，再确认合并导入。</div></div>
          <button class="btn" :disabled="busy || importBusy" @click="previewBackupImport"><ClipIcon name="upload" class="tiny" />选择备份</button>
        </div>
        <div v-if="importPreview" ref="importPreviewEl" class="row confirm" role="dialog" aria-label="备份导入预览">
          <div class="label">
            <div class="name">备份导入预览</div>
            <div class="desc">{{ importPreview.count }} 条记录，{{ importPreview.imageCount }} 张图片，{{ importPreview.groupCount }} 个分组。</div>
            <div v-if="importPreview.ocrCount" class="desc">其中 {{ importPreview.ocrCount }} 张图片带有可搜索的文字。合并后可在本机搜索，已有图片文字优先保留。</div>
            <div v-else-if="importPreview.imageCount" class="desc"><b>这份备份不含已保存的图片文字。</b>如需找回，请选择含有这些文字的原始备份。</div>
            <div class="desc">其中 {{ importPreview.duplicateCount }} 条已存在。重复内容会合并，已有备注优先，模板、收藏和置顶状态会合并，使用次数取较大值。</div>
            <div class="desc">其他记录将添加到本机。若记录超过容量上限，普通历史仍按当前存储设置清理。</div>
          </div>
          <div class="confirm-btns">
            <button class="btn" :disabled="importBusy" @click="cancelBackupImport">取消</button>
            <button class="btn" :disabled="importBusy" @click="confirmBackupImport">{{ importBusy ? '处理中…' : '确认合并导入' }}</button>
          </div>
        </div>
        <div class="row">
          <div class="label"><div class="name">{{ view.portableData ? '便携数据目录' : '数据目录' }}</div><div v-if="view.portableData" class="desc">设备配对和自动发送设置保存在当前电脑。</div><div class="desc sel">{{ view.dataDir }}</div></div>
        </div>
      </div>

      <h3>关于与更新</h3>
      <div ref="aboutEl" class="card">
        <div v-if="linux || s.macLocalCapture !== undefined" class="row">
          <div class="label">
            <div class="name">后台运行</div>
            <div class="desc">面板隐藏后，可从应用启动器重新打开拾贴。</div>
          </div>
          <button class="btn" @click="api.quit().catch(e => error = String(e))">退出拾贴</button>
        </div>
        <div class="row update-row">
          <div class="label">
            <div class="name">拾贴 ClipFerry <span v-if="appVersion" class="app-version">v{{ appVersion }}</span><span v-if="newer" class="update-dot" aria-label="有新版本"></span></div>
            <div class="desc update-desc" :class="update.kind" aria-live="polite">{{ updateDesc }}</div>
            <button type="button" class="credit-link notes-trigger" aria-haspopup="dialog" @click="$emit('notes')">更新说明</button>
            <template v-if="update.kind === 'downloading'">
              <div class="storage-track" role="progressbar" aria-label="下载进度" :aria-valuenow="Math.round(updatePercent)" aria-valuemin="0" aria-valuemax="100">
                <div class="storage-fill" :style="{ width: `${updatePercent}%` }"></div>
              </div>
              <div class="storage-caption">
                <span>{{ formatSize(update.received) }}{{ update.total ? ` / ${formatSize(update.total)}` : "" }}</span>
                <span>{{ Math.floor(updatePercent) }}%</span>
              </div>
            </template>
          </div>
          <div class="update-actions">
            <button
              v-for="a in updateActions"
              :key="a.label"
              class="btn"
              :class="{ accent: a.accent }"
              :disabled="a.busy"
              @click="runUpdateAction(a)"
            >
              <ClipIcon :name="a.icon" class="tiny" :class="{ spin: a.busy }" />{{ a.label }}
            </button>
          </div>
        </div>
        <label class="row">
          <div class="label">
            <div class="name">启动时检查更新</div>
            <div class="desc">启动约 15 秒后检查一次。有新版本时托盘图标显示红点，不会自动下载或安装。</div>
          </div>
          <input type="checkbox" class="switch" :checked="s.checkUpdateOnStart" @change="save({ checkUpdateOnStart: !s.checkUpdateOnStart })" />
        </label>
        <div class="row">
          <div class="label">
            <div class="name">项目来源与致谢</div>
            <div class="desc">桌面端主体和界面源自 <button type="button" class="credit-link" @click="openCredit('https://github.com/Fomovet/clipkeep')">Fomovet/clipkeep</button>，感谢原作者和所有贡献者。</div>
            <div class="desc"><button type="button" class="credit-link" @click="openCredit('https://github.com/BevalZ/clipkeep')">BevalZ 维护的拾贴</button> 新增了 Android 客户端、跨设备互传、图片文字纠错与搜索。</div>
            <div class="desc">特别感谢 <button type="button" class="credit-link" @click="openCredit('https://linux.do/')">Linux.do</button> 社区各位佬友的分享与支持。</div>
          </div>
        </div>
      </div>

      <h3 class="danger-heading"><ClipIcon name="trash" />清空记录</h3>
      <div class="card danger-card">
        <div v-if="!clearOpen" class="row">
          <div class="label"><div class="name">清空历史</div><div class="desc">默认只清未收藏的历史；可勾选扩大范围。</div></div>
          <button class="btn danger" @click="clearOpen = true"><ClipIcon name="trash" class="tiny" />清空</button>
        </div>
        <template v-else>
          <label class="row check"><input type="checkbox" v-model="clearFlags.pinned" :disabled="clearFlags.all" /><span>同时删除置顶数据</span></label>
          <label class="row check"><input type="checkbox" v-model="clearFlags.grouped" :disabled="clearFlags.all" /><span>同时删除分组数据</span></label>
          <label class="row check danger-check"><input type="checkbox" v-model="clearFlags.all" /><span>删除所有数据（含收藏）</span></label>
          <div class="row confirm">
            <p class="desc">{{ clearSummary }}</p>
            <div class="confirm-btns">
              <button class="btn" @click="clearOpen = false">取消</button>
              <button v-if="!clearArmed" class="btn danger" @click="armClear">清空</button>
              <button v-else class="btn danger solid" @click="confirmClear">确认删除？再点一次</button>
            </div>
          </div>
        </template>
      </div>

      <p class="foot">拾贴 ClipFerry · 数据默认只保存在本机 · 跨设备传送需手动启用</p>
    </div>
  </div>
</template>

<style scoped>
.app-version { white-space: nowrap; color: var(--muted); font-weight: 400; }
.settings {
  display: flex;
  flex-direction: column;
  height: 100%;
}
.topbar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 10px 8px;
  border-bottom: 1px solid var(--divider);
  background: var(--surface-2);
}
.title {
  font-weight: 600;
  font-size: var(--fs-lg);
}
.title-icon { width: 16px; height: 16px; color: var(--accent); }
.spacer {
  flex: 1;
  align-self: stretch;
  cursor: grab;
}
.scroll {
  flex: 1;
  overflow-y: auto;
  padding: 2px 12px 16px;
}
h3 {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 16px 2px 7px;
  font-size: var(--fs-xs);
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--muted);
}
h3 svg { width: 14px; height: 14px; }
h3.danger-heading { color: var(--danger); }
.card {
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: var(--r-md);
  overflow: hidden;
}
.danger-card {
  border-color: var(--danger-soft);
}
.row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 13px;
}
.row + .row,
.check + .check,
.check + .confirm {
  border-top: 1px solid var(--border);
}
.storage-overview {
  display: block;
  padding-top: 14px;
  padding-bottom: 12px;
}
.storage-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
}
.storage-primary,
.storage-limit {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.storage-limit { text-align: right; }
.storage-label,
.storage-limit span {
  color: var(--muted);
  font-size: var(--fs-xs);
}
.storage-value {
  color: var(--text);
  font-size: 20px;
  line-height: 1.15;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
.storage-limit strong {
  color: var(--text-2);
  font-size: var(--fs-md);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.storage-unlimited {
  align-self: center;
  padding: 4px 9px;
  border-radius: var(--r-pill);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: var(--fs-xs);
  font-weight: 600;
  white-space: nowrap;
}
.storage-track {
  height: 8px;
  margin-top: 12px;
  overflow: hidden;
  border-radius: var(--r-pill);
  background: var(--border-strong);
}
.storage-fill {
  height: 100%;
  min-width: 0;
  border-radius: inherit;
  background: var(--accent);
}
.storage-caption {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  margin: 6px 0 0;
  color: var(--muted);
  font-size: var(--fs-xs);
  line-height: 1.4;
}
.storage-details {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 16px;
  margin-top: 11px;
  padding-top: 9px;
  border-top: 1px solid var(--border);
  color: var(--muted);
  font-size: var(--fs-xs);
}
.storage-details strong {
  color: var(--text-2);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.storage-note {
  margin: 7px 0 0;
  color: var(--muted);
  font-size: var(--fs-xs);
  line-height: 1.5;
}
.storage-unavailable {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  overflow-wrap: anywhere;
  color: var(--danger);
  font-size: var(--fs-sm);
}
.storage-loading {
  margin: 0;
  color: var(--muted);
  font-size: var(--fs-sm);
}
label.row {
  cursor: pointer;
}
label.row:has(input:disabled),
.switch:disabled {
  cursor: not-allowed;
}
.switch:disabled {
  opacity: 0.55;
}
.label {
  flex: 1;
  min-width: 0;
}
.name {
  font-weight: 500;
}
.desc {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: var(--fs-sm);
  line-height: 1.55;
}
.sel {
  user-select: text;
  word-break: break-all;
}
.desc b {
  color: var(--text-2);
  font-weight: 600;
}
.credit-link {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 2px;
}
code {
  font-family: "Cascadia Mono", Consolas, monospace;
  font-size: 10.5px;
  padding: 0 3px;
  border-radius: 4px;
  background: var(--hover);
}
.hint {
  margin: 0;
  padding: 11px 13px;
  border-top: 1px solid var(--border);
  color: var(--muted);
  font-size: var(--fs-sm);
  line-height: 2.1;
}
.banner {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 10px 0 0;
  padding: 9px 11px;
  border-radius: var(--r-sm);
  font-size: var(--fs-sm);
}
.error {
  background: var(--danger-soft);
  color: var(--danger);
}
.notice {
  background: color-mix(in srgb, var(--ok) 15%, transparent);
  color: var(--ok);
}
.tiny {
  width: 13px;
  height: 13px;
}

select,
.num input {
  color: var(--text);
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: var(--r-sm);
  padding: 5px 9px;
}
.lan-code-row,
.lan-form { flex-direction: column; align-items: stretch; }
.lan-addresses { display: flex; flex-wrap: wrap; gap: 6px; }
.lan-field { display: flex; flex-direction: column; gap: 4px; color: var(--text-2); font-size: var(--fs-xs); }
.lan-peer-name, .lan-peer-address { overflow-wrap: anywhere; }
.lan-input {
  width: 100%;
  padding: 7px 9px;
  border: 1px solid var(--border-strong);
  border-radius: var(--r-sm);
  background: var(--surface);
  color: var(--text);
}
.lan-input:focus { border-color: var(--accent); }
.ignored-entry { display: flex; align-items: center; gap: 8px; justify-content: space-between; }
.ignored-entry .lan-input { min-width: 0; }
.ignored-entry .btn { flex: none; }
.ignored-entry .sel { overflow-wrap: anywhere; }
.lan-add { align-self: flex-end; }
select:focus,
.num input:focus {
  border-color: var(--accent);
}
select:disabled {
  opacity: 0.5;
}
.num {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  color: var(--muted);
}
.num input {
  width: 84px;
  text-align: right;
}

.btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 13px;
  border-radius: var(--r-sm);
  border: 1px solid var(--border-strong);
  color: var(--text);
  white-space: nowrap;
  transition: background 0.14s var(--ease);
}
.btn:hover:not(:disabled) {
  background: var(--hover);
}
.segmented {
  display: inline-flex;
  flex-shrink: 0;
  padding: 2px;
  gap: 2px;
  border-radius: var(--r-sm);
  background: var(--hover);
  border: 1px solid var(--border);
}
.segmented button {
  padding: 4px 9px;
  border-radius: 4px;
  color: var(--text-2);
  font-size: var(--fs-sm);
  white-space: nowrap;
  transition: background 0.14s var(--ease), color 0.14s var(--ease);
}
.segmented button:hover:not(.active) {
  color: var(--text);
}
.segmented button.active {
  background: var(--elevated);
  color: var(--text);
  box-shadow: var(--shadow-sm), 0 0 0 1px var(--border-strong);
}
.opacity-row input {
  flex: 1;
  min-width: 0;
  margin: 0;
  accent-color: var(--accent);
  cursor: pointer;
}
.opacity-row span {
  width: 4.5ch;
  text-align: right;
  font-variant-numeric: tabular-nums;
}
@media (forced-colors: active) {
  .segmented button.active { text-decoration: underline; }
}
.btn:disabled {
  opacity: 0.5;
  cursor: default;
}
.btn.danger {
  color: var(--danger);
  border-color: var(--danger-soft);
}
.btn.danger:hover {
  background: var(--danger-soft);
}
.btn.danger.solid {
  background: var(--danger-fill);
  color: var(--surface);
  border-color: var(--danger-fill);
}
.check {
  gap: 9px;
}
.check span {
  flex: 1;
}
.check input {
  width: 16px;
  height: 16px;
  accent-color: var(--accent);
}
.danger-check span {
  color: var(--danger);
}
.confirm {
  flex-direction: column;
  align-items: stretch;
  gap: 9px;
}
.confirm .desc {
  margin: 0;
}
.accessibility-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.confirm-btns {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
.foot {
  margin: 20px 0 4px;
  text-align: center;
  color: var(--muted);
  font-size: var(--fs-xs);
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s var(--ease);
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

.update-row { align-items: flex-start; flex-wrap: wrap; }
.update-row .label { flex: 1 1 156px; overflow-wrap: anywhere; }
.notes-trigger { margin-top: 5px; }
.update-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-left: auto; }
.update-dot { display: inline-block; margin-left: 6px; width: 7px; height: 7px; border-radius: 50%; background: #e5484d; }
.update-desc.error { color: var(--danger); }
.update-desc.upToDate { color: var(--ok); }
</style>
