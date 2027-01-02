import { getVersion } from "@tauri-apps/api/app";
import { invoke } from "@tauri-apps/api/core";
import { computed, ref, shallowReactive, watchEffect } from "vue";

export interface Clip {
  id: number;
  kind: "text" | "image";
  preview: string;
  size: number;
  truncated: boolean;
  width: number | null;
  height: number | null;
  favorite: boolean;
  pinned: boolean;
  updatedAt: number;
  source: string | null;
  appName: string | null;
  useCount: number;
  masked?: boolean;
  note?: string;
  template?: boolean;
  hasOcr?: boolean;
  groupId: number | null;
  extraGroupIds?: number[];
  thumb: string | null;
  color: string | null;
}

export interface TemplatePreview {
  text: string;
  cursorMoves: number;
  masked: boolean;
}

export interface OcrDraft {
  text: string;
  imageKey: string;
  session: number;
  revision?: string;
}

export interface Group {
  id: number;
  name: string;
  sortOrder: number;
}

export type Density = "compact" | "standard" | "comfortable";

export interface Settings {
  density: Density;
  hotkeyEnabled: boolean;
  hotkey: string;
  captureImages: boolean;
  linuxLocalCapture?: boolean;
  macLocalCapture?: boolean;
  macSimulatedPaste?: boolean;
  rememberPosition: boolean;
  keepOnBlur: boolean;
  windowX: number | null;
  windowY: number | null;
  maxStorageMb: number;
  retentionDays: number;
  ignoredApps: string[];
  maskSensitive: boolean;
  ignoreSensitive: boolean;
  blockSensitiveSync: boolean;
  theme: Theme;
  material: Material;
  panelOpacity: number;
  checkUpdateOnStart: boolean;
  pasteImageAsFile: boolean;
  confirmDelete: boolean;
  mcpEnabled: boolean;
}

export interface DuplicateItem {
  id: number;
  bytes: number;
  preview: string;
  favorite: boolean;
  hasNote: boolean;
  groupIds: number[];
  updatedAt: number;
}

export interface DuplicatePreview {
  revision: string;
  deleteCount: number;
  groups: { keep: DuplicateItem; remove: DuplicateItem[]; groupIds: number[] }[];
}

export interface CleanSummary {
  count: number;
  imageCount: number;
  totalBytes: number;
  protectedCount: number;
}

export interface ImportPreview {
  count: number;
  imageCount: number;
  ocrCount: number;
  duplicateCount: number;
  groupCount: number;
}

export interface CleanPreview extends CleanSummary {
  revision: string;
}

export interface CleanOutcome {
  deletedCount: number;
  imageCount: number;
  freedBytes: number;
  protectedCount: number;
}

export type Theme = "system" | "light" | "dark";
export type Material = "classic" | "mist" | "pure";

export interface SettingsView {
  macAccessibility?: boolean;
  macClipboardAccess?: "allowed" | "ask" | "denied";
  linuxBackend?: "x11" | "wayland" | "xwayland" | "unknown";
  linuxShortcuts?: boolean;
  linuxMonitor?: boolean;
  settings: Settings;
  hotkeys: { id: string; label: string }[];
  dataDir: string;
  portableData: boolean;
  mcpSupported: boolean;
}

export interface StorageUsage {
  ordinaryBytes: number;
  protectedBytes: number;
  databaseBytes: number;
}

export interface LanPeer {
  name: string;
  address: string;
}

export interface LanState {
  receiveEnabled: boolean;
  copyReceived: boolean;
  autoSend: string | null;
  lastSent: string | null;
  localCodes: { address: string; code: string }[];
  peers: LanPeer[];
}

export type BatchAction = "favorite" | "unfavorite" | "pin" | "unpin" | "move" | "delete";
export type Scope = "all" | "fav" | "group";

export type SettingsPatch = Partial<Omit<Settings, "windowX" | "windowY">>;
// Keep ordering across component unmounts too; each caller still receives its own failure.
let settingsWrites: Promise<unknown> = Promise.resolve();
async function updateSettings(patch: SettingsPatch): Promise<Settings> {
  const result = settingsWrites.then(() => invoke<Settings>("update_settings", { patch }));
  settingsWrites = result.catch(() => {});
  if (!patch.material && patch.panelOpacity === undefined) return result;

  // Writes are ordered. A successful earlier choice is still the rollback
  // target if the latest one fails, even after leaving Settings.
  ++appearanceRead;
  panelWrites.push(patch);
  try {
    const saved = await result;
    confirmPanel(saved);
    return saved;
  } finally {
    panelWrites.shift();
  }
}

export type ComboSeparator = "tab" | "space" | "enter" | "none" | { text: string };

export const api = {
  listClips: async (scope: Scope, groupId: number | null, query: string, offset: number, limit: number, request?: string) => {
    // A privacy change may still be saving when the user returns to the panel.
    await settingsWrites;
    return invoke<Clip[]>("list_clips", { scope, groupId, query, offset, limit, request });
  },
  cancelHistoryRead: (request: string) => invoke<void>("cancel_history_read", { request }),
  locateClip: async (id: number, limit: number, request: string) => {
    await settingsWrites;
    return invoke<{ offset: number; rows: Clip[] } | null>("locate_clip", { id, limit, request });
  },
  previewDuplicates: async (request: string) => {
    await settingsWrites;
    return invoke<DuplicatePreview>("preview_duplicates", { request });
  },
  clearDuplicates: (revision: string) => invoke<number | null>("clear_duplicates", { revision }),
  previewCleanClips: async (scope: Scope, groupId: number | null, query: string, limit: number, request: string) => {
    await settingsWrites;
    return invoke<{ rows: Clip[]; preview: CleanPreview }>("preview_clean_clips", { scope, groupId, query, limit, request });
  },
  cleanClips: (scope: Scope, groupId: number | null, query: string, revision: string) =>
    invoke<CleanOutcome | null>("clean_clips", { scope, groupId, query, revision }),
  getClipText: (id: number) => invoke<string>("get_clip_text", { id }),
  getClipImagePath: (id: number) => invoke<string>("get_clip_image_path", { id }),
  ocrImageText: (id: number) => invoke<OcrDraft>("ocr_image_text", { id }),
  getImageOcr: (id: number) => invoke<OcrDraft>("get_image_ocr", { id }),
  setImageOcr: (id: number, draft: OcrDraft, text: string | null) =>
    invoke<string | null>("set_image_ocr", {
      id, imageKey: draft.imageKey, revision: draft.revision ?? null, text,
    }),
  transferOcrText: (id: number, draft: OcrDraft, paste: boolean) =>
    invoke<void>("transfer_ocr_text", { id, draft, paste }),
  writeClipboardText: (text: string) => invoke<void>("write_clipboard_text", { text }),
  updateClipText: (id: number, text: string) => invoke<void>("update_clip_text", { id, text }),
  getCapturePaused: () => invoke<number>("get_capture_paused"),
  mcpSetSelection: (itemIds: number[]) => invoke<void>("mcp_set_selection", { itemIds }),
  mcpRespondConfirmation: (requestId: string, approved: boolean) => invoke<void>("mcp_respond_confirmation", { requestId, approved }),
  setCapturePause: (minutes: number) => invoke<void>("set_capture_pause", { minutes }),
  getLanState: () => invoke<LanState>("get_lan_state"),
  setLanAutoSend: (address: string | null) => invoke<LanState>("set_lan_auto_send", { address }),
  setLanCopyReceived: (enabled: boolean) => invoke<LanState>("set_lan_copy_received", { enabled }),
  setLanReceive: (enabled: boolean) => invoke<LanState>("set_lan_receive", { enabled }),
  addLanPeer: (name: string, code: string) => invoke<LanState>("add_lan_peer", { name, code }),
  removeLanPeer: (address: string) => invoke<LanState>("remove_lan_peer", { address }),
  rotateLanCode: () => invoke<LanState>("rotate_lan_code"),
  copyLanCode: (address: string) => invoke<void>("copy_lan_code", { address }),
  sendClipToPeer: (id: number, address: string) => invoke<void>("send_clip_to_peer", { id, address }),
  batchUpdate: (ids: number[], action: BatchAction, groupId: number | null) =>
    invoke<number | null>("batch_update", { ids, action, groupId }),
  saveSelection: (ids: number[], image: boolean) => invoke<boolean>("save_selection", { ids, image }),
  toggleFavorite: (id: number) => invoke<boolean>("toggle_favorite", { id }),
  togglePinned: (id: number) => invoke<boolean>("toggle_pinned", { id }),
  moveClip: (id: number, groupId: number | null) => invoke<void>("move_clip", { id, groupId }),
  deleteClip: (id: number) => invoke<number>("delete_clip", { id }),
  undoDelete: (deadline: number) => invoke<number>("undo_delete", { deadline }),
  getNote: (id: number) => invoke<string | null>("get_note", { id }),
  setDetails: (id: number, note: string, template: boolean) => invoke<void>("set_details", { id, note, template }),
  previewTemplate: (id: number) => invoke<TemplatePreview>("preview_template", { id }),
  reorderPins: (ids: number[]) => invoke<void>("reorder_pins", { ids }),
  previewExpiry: (days: number) => invoke<CleanSummary>("preview_expiry", { days }),
  clearData: (includePinned: boolean, includeGrouped: boolean, includeAll: boolean) =>
    invoke<void>("clear_data", { includePinned, includeGrouped, includeAll }),
  listGroups: () => invoke<Group[]>("list_groups"),
  createGroup: (name: string) => invoke<Group>("create_group", { name }),
  renameGroup: (id: number, name: string) => invoke<void>("rename_group", { id, name }),
  deleteGroup: (id: number, deleteItems: boolean) => invoke<void>("delete_group", { id, deleteItems }),
  reorderGroups: (ids: number[]) => invoke<void>("reorder_groups", { ids }),
  pasteClip: (id: number, replacement?: string) => invoke<void>("paste_clip", { id, replacement }),
  pasteTextFile: (id: number) => invoke<void>("paste_text_file", { id }),
  ocrAndPasteImage: (id: number) => invoke<void>("ocr_and_paste_image", { id }),
  pasteAndDelete: (id: number) => invoke<void>("paste_clip", { id, remove: true }),
  mergeClips: (ids: number[], separator: string) => invoke<void>("merge_clips", { ids, separator }),
  armPasteCombo: (picks: Pick<Clip, "id" | "updatedAt">[], separators: ComboSeparator[]) =>
    invoke<void>("arm_paste_combo", { picks, separators }),
  setPasteSequence: (active: boolean) => invoke<void>("set_paste_sequence", { active }),
  copyClip: (id: number) => invoke<void>("copy_clip", { id }),
  isMainVisible: () => invoke<boolean>("plugin:window|is_visible", { label: "main" }),
  quit: () => invoke<void>("tray_menu_action", { action: "quit" }),
  hideWindow: () => invoke<void>("hide_window"),
  getRenameSafeMode: () => invoke<boolean>("get_rename_safe_mode"),
  startDrag: () => invoke<void>("start_drag"),
  toggleKeepOnBlur: () => invoke<boolean>("toggle_keep_on_blur"),
  getAutostart: () => invoke<boolean>("get_autostart"),
  setAutostart: (enabled: boolean) => invoke<boolean>("set_autostart", { enabled }),
  openAccessibilitySettings: () => invoke<void>("open_accessibility_settings"),
  requestClipboardAccess: () => invoke<void>("request_clipboard_access"),
  getSettings: async () => {
    await settingsWrites;
    return invoke<SettingsView>("get_settings");
  },
  getStorageUsage: () => invoke<StorageUsage>("get_storage_usage"),
  updateSettings,
  exportData: () => invoke<string | null>("export_data"),
  previewImport: () => invoke<ImportPreview | null>("preview_import"),
  cancelImport: () => invoke<void>("cancel_import"),
  confirmImport: () => invoke<string | null>("confirm_import"),
  // In the browser, never inside our WebView: following a link there replaces the app's page.
  openReleasePage: () => invoke<void>("open_release_page"),
  openExternalUrl: (url: string) => invoke<void>("open_external_url", { url }),
  // Checking, downloading and installing run in the backend and report through `update-state`.
  getUpdateState: () => invoke<UpdateState>("get_update_state"),
  checkUpdate: () => invoke<void>("check_update"),
  downloadUpdate: () => invoke<void>("download_update"),
  cancelUpdate: () => invoke<void>("cancel_update"),
  installUpdate: () => invoke<void>("install_update"),

};

export { getVersion };

/** Mirrors `update::State` in the backend. */
export type UpdateState =
  | { kind: "idle" }
  | { kind: "checking" }
  | { kind: "upToDate" }
  | { kind: "noPackage" }
  | { kind: "available"; version: string; size: number; portable: boolean }
  | { kind: "downloading"; version: string; received: number; total: number }
  | { kind: "ready"; version: string }
  | { kind: "error"; message: string; version: string | null };

// The chosen theme is cached so the next window paints in it before settings load.
const THEME_KEY = "clipkeep.theme";
const APPEARANCE_KEY = "clipferry.appearance";
const systemDark = window.matchMedia("(prefers-color-scheme: dark)");
let currentTheme: Theme = "system";
let appearanceRead = 0;
export const minOpacity = 82;
type Panel = Pick<Settings, "material" | "panelOpacity">;

function normalizePanel(value?: Partial<Panel> | null): Panel {
  const { material, panelOpacity: n = 88 } = value ?? {};
  return {
    material: material === "mist" || material === "pure" ? material : "classic",
    panelOpacity: Number.isInteger(n) && n >= minOpacity && n <= 100 ? n : 88,
  };
}

// Keep uncommitted drags separate from queued IPC writes and confirmed settings.
const savedPanel = ref(normalizePanel());
const panelWrites = shallowReactive<SettingsPatch[]>([]);
export const panel = computed(() => {
  const next = { ...savedPanel.value };
  for (const patch of panelWrites) {
    next.material = patch.material ?? next.material;
    next.panelOpacity = patch.panelOpacity ?? next.panelOpacity;
  }
  return next;
});
export const opacityDraft = ref<number>();
export const panelOpacity = computed(() => opacityDraft.value ?? panel.value.panelOpacity);

function confirmPanel(settings: Settings) {
  savedPanel.value = normalizePanel(settings);
  try {
    const entry = JSON.stringify(savedPanel.value);
    if (localStorage.getItem(APPEARANCE_KEY) !== entry) localStorage.setItem(APPEARANCE_KEY, entry);
  } catch {
    // Native settings remain authoritative when browser storage is disabled.
  }
}

// Main window only. getSettings waits for already queued writes, but a
// read in flight can return after a later preview or settings change.
export async function loadAppearanceSettings(signal?: AbortSignal) {
  const read = ++appearanceRead;
  const view = await api.getSettings();
  if (!signal?.aborted && read === appearanceRead) {
    currentTheme = view.settings.theme;
    paintTheme();
    try {
      if (localStorage.getItem(THEME_KEY) !== currentTheme) localStorage.setItem(THEME_KEY, currentTheme);
    } catch {
      // Only the main window writes this cache. The tray can read an older snapshot.
    }
    confirmPanel(view.settings);
  }
  return view;
}

function paintTheme() {
  const dark = currentTheme === "dark" || (currentTheme === "system" && systemDark.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function applyTrayAppearance(settings: Settings) {
  currentTheme = settings.theme;
  savedPanel.value = normalizePanel(settings);
  paintTheme();
}

export function initTheme() {
  try {
    const cached = localStorage.getItem(THEME_KEY);
    if (cached === "light" || cached === "dark" || cached === "system") currentTheme = cached;
    const appearance = localStorage.getItem(APPEARANCE_KEY);
    if (appearance) savedPanel.value = normalizePanel(JSON.parse(appearance));
  } catch {
    // A malformed material cache must not discard a valid light/dark choice.
  }
  paintTheme();
  const root = document.documentElement;
  watchEffect(() => {
    const material = panel.value.material;
    if (root.dataset.material !== material) root.dataset.material = material;
    const alpha = panelOpacity.value + "%";
    if (root.style.getPropertyValue("--panel-alpha") !== alpha) root.style.setProperty("--panel-alpha", alpha);
  });
  systemDark.addEventListener("change", paintTheme);
}

// Navigation state belongs to the frontend, not backend settings.
const UI_KEY = "clipkeep.ui";
const RELEASE_KEY = "clipferry.lastRelease";

// Check once in the main window, before its first settings read populates the theme cache.
export function releaseNotesPending(version: string) {
  try {
    const previous = localStorage.getItem(RELEASE_KEY);
    if (previous && /^\d+\.\d+\.\d+$/.test(previous)) {
      return previous.localeCompare(version, "en", { numeric: true }) < 0;
    }
    // Older builds kept UI preferences but no version. A clean profile starts silently.
    if ([THEME_KEY, APPEARANCE_KEY, UI_KEY].some(key => localStorage.getItem(key) !== null)) return true;
    rememberRelease(version);
  } catch {
    // If storage is disabled, the notes remain available in Settings.
  }
  return false;
}

export function rememberRelease(version: string) {
  try {
    localStorage.setItem(RELEASE_KEY, version);
  } catch {
    // Local UI preferences are best effort.
  }
}

export interface UiState {
  scope: Scope;
  groupId: number | null;
  scrollTop: number;
}

export function loadUi(): UiState {
  try {
    const raw = localStorage.getItem(UI_KEY);
    if (raw) return { scope: "all", groupId: null, scrollTop: 0, ...JSON.parse(raw) };
  } catch {
    // Corrupt or unavailable browser storage should not prevent the window from opening.
  }
  return { scope: "all", groupId: null, scrollTop: 0 };
}

export function saveUi(state: Partial<UiState>) {
  try {
    localStorage.setItem(UI_KEY, JSON.stringify({ ...loadUi(), ...state }));
  } catch {
    // UI preferences are best effort.
  }
}
