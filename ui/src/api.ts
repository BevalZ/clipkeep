import { getVersion } from "@tauri-apps/api/app";
import { invoke } from "@tauri-apps/api/core";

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
  checkUpdateOnStart: boolean;
  pasteImageAsFile: boolean;
  confirmDelete: boolean;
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

export interface SettingsView {
  settings: Settings;
  hotkeys: { id: string; label: string }[];
  dataDir: string;
  portableData: boolean;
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
function updateSettings(patch: SettingsPatch): Promise<Settings> {
  const result = settingsWrites.then(() => invoke<Settings>("update_settings", { patch }));
  settingsWrites = result.catch(() => {});
  return result;
}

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
  setPasteSequence: (active: boolean) => invoke<void>("set_paste_sequence", { active }),
  copyClip: (id: number) => invoke<void>("copy_clip", { id }),
  isMainVisible: () => invoke<boolean>("plugin:window|is_visible", { label: "main" }),
  hideWindow: () => invoke<void>("hide_window"),
  getRenameSafeMode: () => invoke<boolean>("get_rename_safe_mode"),
  startDrag: () => invoke<void>("start_drag"),
  toggleKeepOnBlur: () => invoke<boolean>("toggle_keep_on_blur"),
  getAutostart: () => invoke<boolean>("get_autostart"),
  setAutostart: (enabled: boolean) => invoke<boolean>("set_autostart", { enabled }),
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
  | { kind: "available"; version: string; size: number; portable: boolean }
  | { kind: "downloading"; version: string; received: number; total: number }
  | { kind: "ready"; version: string }
  | { kind: "error"; message: string; version: string | null };

// The chosen theme is cached so the next window paints in it before settings load.
const THEME_KEY = "clipkeep.theme";
const systemDark = window.matchMedia("(prefers-color-scheme: dark)");
let currentTheme: Theme = "system";

function paintTheme() {
  const dark = currentTheme === "dark" || (currentTheme === "system" && systemDark.matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

export function applyTheme(theme: Theme) {
  currentTheme = theme;
  paintTheme();
  try {
    localStorage.setItem(THEME_KEY, theme);
  } catch {
    // The cache only avoids a flash on open.
  }
}

export function initTheme() {
  try {
    const cached = localStorage.getItem(THEME_KEY);
    if (cached === "light" || cached === "dark" || cached === "system") currentTheme = cached;
  } catch {
    // Fall back to following the system.
  }
  paintTheme();
  systemDark.addEventListener("change", paintTheme);
}

// Navigation state belongs to the frontend, not backend settings.
const UI_KEY = "clipkeep.ui";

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
