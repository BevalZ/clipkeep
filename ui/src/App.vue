<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, onUnmounted, reactive, ref, shallowRef, watch } from "vue";
import { convertFileSrc } from "@tauri-apps/api/core";
import { listen, type EventCallback, type UnlistenFn } from "@tauri-apps/api/event";
import { api, loadAppearanceSettings, loadUi, releaseNotesPending, rememberRelease, saveUi, type BatchAction, type CleanPreview, type Clip, type Density, type Group, type LanPeer, type OcrDraft, type Scope, type TemplatePreview } from "./api";
import {
  applySuggestion,
  DEDUP_COMMAND,
  filterSuggestions,
  parseSearchState,
  quickFilterBlock,
  removeActiveToken,
  type ActiveFilterToken,
  type SlashCommand,
} from "./commands";
import {
  extractHttpUrl,
  formatBytes,
  formatColorVariants,
  highlightPattern,
  tryParseJsonContainer,
} from "./utils";
import { cardGap, isTextCard, rowAt, slotLimits, useCardLayout } from "./cardLayout";
import { useCapturePause } from "./pause";
import { textActions } from "./smartPaste";
import { useUpdate } from "./update";
import { version as releaseVersion } from "./releaseNotes.json";
import ReleaseNotes from "./components/ReleaseNotes.vue";
import EmptyHistory from "./components/EmptyHistory.vue";
import HighlightText from "./components/HighlightText.vue";
import QuickFilters from "./components/QuickFilters.vue";
import ClipIcon from "./components/ClipIcon.vue";
import PreviewParts from "./components/PreviewParts.vue";
import type { PreviewPart } from "./previewParts";

const DuplicateReview = defineAsyncComponent(() => import("./components/DuplicateReview.vue"));
const reviewingDuplicates = ref(false);
const PasteCombo = defineAsyncComponent(() => import("./components/PasteCombo.vue"));
const SettingsView = defineAsyncComponent(() => import("./components/SettingsView.vue"));
const { newer: newerVersion } = useUpdate();
const notesOpen = ref(false);
let notesPending = releaseNotesPending(releaseVersion);
const focusAbout = ref(false);
const preserveExplorerRename = ref(false);
const transferBusy = ref(false);
let transferGeneration = 0;
let pendingFocusError = "";
let visibilityGeneration = 0;
let groupGeneration = 0;
let restoring = false;
const page = ref<"list" | "settings" | "combo">("list");
const scope = ref<Scope>("all");
const activeGroup = ref<number | null>(null);
const query = ref("");
const clips = shallowRef<Clip[]>([]);
const groups = ref<Group[]>([]);
const selected = ref(0);
const pinnedWindow = ref(false);
const confirmDelete = ref(true);
const searchEl = ref<HTMLInputElement | null>(null);
const paletteEl = ref<HTMLElement | null>(null);
const listEl = ref<HTMLElement | null>(null);
const searchState = computed(() => parseSearchState(query.value));
const activeKeyword = computed(() => highlightPattern(searchState.value.keyword));
const commandSuggestions = computed(() => filterSuggestions(searchState.value));
const knownTags = shallowRef<string[]>([]);
const searchFocused = ref(false);
const composingSearch = ref(false);
// Arrows and hover select a result while keyboard focus stays in Search.
let browsedId: number | null = null;
const quickFiltersOpen = ref(false);
const tagQuery = computed(() => {
  const keyword = searchState.value.keyword;
  const match = keyword.match(/(?:^|\s)(#[^\s"]*)$/u);
  if (!match) return null;
  return {
    value: match[1],
    start: query.value.length - keyword.length + match.index! + match[0].lastIndexOf(match[1]),
  };
});
const tagSuggestions = computed(() => {
  if (!tagQuery.value) return [];
  const prefix = tagQuery.value.value.toLocaleLowerCase();
  return knownTags.value.filter((tag) => tag.toLocaleLowerCase().startsWith(prefix)).slice(0, 8);
});
const tagsOpen = computed(() => searchFocused.value && !!tagQuery.value && tagSuggestions.value.length > 0);
const paletteDismissed = ref(false);
const paletteIndex = ref(0);
const paletteOpen = computed(
  () =>
    !preserveExplorerRename.value &&
    !paletteDismissed.value &&
    Boolean(searchState.value.pending) &&
    commandSuggestions.value.length > 0,
);
const suggestionsOpen = computed(() => tagsOpen.value || (windowShown.value && paletteOpen.value));
const resultsPending = ref(false);
const historyError = ref("");
const resultCountLabel = computed(() => {
  if (resultsPending.value || historyError.value || paletteOpen.value) return "";
  if (searchState.value.clean && cleanSummary.value) return `待清理 ${cleanSummary.value.count} 条`;
  if (!query.value.trim()) return "";
  return `${clips.value.length}${hasMore.value ? "+" : ""} 条`;
});
const showBackToTop = ref(false);
// Only mount visible rows and a small overscan; decoded thumbnails leave the DOM on scroll.
const density = ref<Density>("standard");
const viewportWidth = ref(0);
const { limit: slotLimit, offsets, measure } = useCardLayout(clips, density, viewportWidth, activeKeyword);
const scrollTop = ref(0);
const viewportHeight = ref(600);
const historyOffset = ref(0);
const fullHistory = computed(() => scope.value === "all" && !query.value);
// Normal lists use the same bounded sliding window, including searches,
// favorites, and groups. Clean previews remain a single reviewed result set.
const pagedHistory = computed(() => !searchState.value.clean);
const locatedId = ref<number | null>(null);
let pendingLocation: number | null = null;
let centeredTop: number | null = null;
// Slots include the gap to the next card. The final card ends the scroll range.
const listHeight = computed(() => Math.max(0, offsets.value[clips.value.length] - cardGap));
const OVERSCAN = 2;
const startRow = computed(() => Math.max(0, rowAt(offsets.value, scrollTop.value) - OVERSCAN));
const endRow = computed(() => Math.min(clips.value.length, rowAt(offsets.value, scrollTop.value + viewportHeight.value) + 1 + OVERSCAN));
const visibleClips = computed(() => clips.value.slice(startRow.value, endRow.value).map((c, index) => ({ c, i: startRow.value + index })));
watch([visibleClips, viewportWidth, density, activeKeyword], () => {
  const list = listEl.value;
  if (!list) return;
  const old = offsets.value;
  if (measure(list)) resizeCards(old);
}, { flush: "post" });
const listResize = new ResizeObserver(([entry]) => {
  if (!entry) return;
  viewportHeight.value = entry.target.clientHeight;
  viewportWidth.value = entry.target.clientWidth;
  if (centeredTop !== null) centerLocation();
});
watch(listEl, (element, previous) => {
  if (previous) listResize.unobserve(previous);
  if (element) listResize.observe(element);
});
const groupPicker = reactive({ open: false, x: 0, y: 0 });
const groupPickerSearchEl = ref<HTMLInputElement | null>(null);
const groupFilter = ref("");
const moveFilter = ref("");

const groupInput = ref<HTMLInputElement | null>(null);
const groupEditor = reactive({ open: false, mode: "create" as "create" | "rename", groupId: 0, name: "", error: "", busy: false, x: 0, y: 0 });
const groupMenu = reactive({ open: false, groupId: 0, confirming: false, x: 0, y: 0 });
const moveMenu = reactive({ open: false, clipId: 0, x: 0, y: 0 });
const sendMenu = reactive({ open: false, clipId: 0, x: 0, y: 0 });
const clipMenu = reactive({ open: false, clipId: 0, x: 0, y: 0 });
let menuGeneration = 0;
const windowShown = ref(false);
const menuClip = computed(() => clips.value.find((c) => c.id === clipMenu.clipId));
const menuClipUrl = computed(() =>
  menuClip.value?.kind === "text" ? extractHttpUrl(menuClip.value.preview) : null,
);
const moveClip = computed(() => clips.value.find((c) => c.id === moveMenu.clipId));
const menuGroup = computed(() => groups.value.find((g) => g.id === groupMenu.groupId));
const visibleGroups = computed(() => {
  const filter = groupFilter.value.trim().toLocaleLowerCase();
  return groups.value.map((group, index) => ({ group, index })).filter(({ group }) => !filter || group.name.toLocaleLowerCase().includes(filter));
});
const visibleMoveGroups = computed(() => {
  const filter = moveFilter.value.trim().toLocaleLowerCase();
  return groups.value.filter((group) => !filter || group.name.toLocaleLowerCase().includes(filter));
});
const lanPeers = ref<LanPeer[]>([]);
const sendLoading = ref(false);
const sendBusy = ref(false);
const sendTarget = ref("");
const sendError = ref("");
const sendLoadError = ref(false);
const { paused, showPause, refreshPause } = useCapturePause();
const batchButton = ref<HTMLButtonElement | null>(null);
const batchMenu = reactive({ open: false, confirming: false, x: 0, y: 0 });
const pauseMenu = reactive({ open: false, x: 0, y: 0 });
const smartMenu = ref(false);
const copyMode = ref(false);
const mac = ref(false);
const captureHint = ref("");
const mcpEnabled = ref(false);
type McpConfirmation = { requestId: string; count: number };
const mcpConfirmation = ref<McpConfirmation | null>(null);
const mcpDialog = ref<HTMLDialogElement>();
const mcpReject = ref<HTMLButtonElement>();
const mcpAllow = ref<HTMLButtonElement>();

watch(mcpConfirmation, (pending) => {
  if (!pending) mcpDialog.value?.close();
  else void nextTick(() => mcpDialog.value?.showModal());
});

watch(mcpEnabled, async (enabled, _, onCleanup) => {
  if (!enabled) return;
  let active = true;
  let off: UnlistenFn | undefined;
  onCleanup(() => {
    active = false;
    off?.();
    mcpConfirmation.value = null;
  });
  try {
    off = await listen<McpConfirmation>("mcp-confirmation-request", ({ payload }) => {
      if (!active || !listening || !mcpEnabled.value) return;
      if (!windowShown.value || mcpConfirmation.value) {
        void api.mcpRespondConfirmation(payload.requestId, false).catch(() => {});
        return;
      }
      cancelAlt();
      mcpConfirmation.value = payload;
    });
    if (!active) off();
  } catch {
    if (active) {
      mcpEnabled.value = false;
      flash("无法接收本机 MCP 请求，请关闭后重试");
    }
  }
});
const windows = navigator.userAgent.includes("Windows");
// A new DOM input on each hide also drops the previous selection and undo stack.
const searchGeneration = ref(0);
watch(searchEl, input => {
  // Keep just a fresh empty field ready in the hidden Windows WebView.
  if (windows && !windowShown.value) input?.focus({ preventScroll: true });
}, { flush: "post" });
const hotkey = ref("");
const picked = shallowRef<number[]>([]);
let anchor: number | undefined;
const separator = ref("\n");
const customSeparator = ref("");
const sequenceIndex = ref(-1);
const sequencing = computed(() => sequenceIndex.value >= 0);
const batchBusy = computed(() => sequencing.value || transferBusy.value || sendBusy.value);
const canMerge = computed(() => {
  if (picked.value.length < 2) return false;
  const ids = new Set(picked.value);
  return !clips.value.some((c) => ids.has(c.id) && c.kind === "image");
});
const showSize = computed(() => searchState.value.active.some((t) => t.canonical.startsWith("/size") || t.canonical === "/large"));
const showFrequency = computed(() => searchState.value.active.some((t) => t.canonical === "/freq"));
const notice = ref("");
const pendingDeletes = shallowRef<{ deadline: number; count: number }[]>([]);
const latestDelete = computed(() => pendingDeletes.value[pendingDeletes.value.length - 1]);
let undoTimer: number | undefined;
const details = shallowRef<Pick<Clip, "id" | "kind" | "template"> | null>(null);
const noteDraft = ref("");
const noteLimit = ref(120);
const templateDraft = ref(false);
const templatePreviewResult = shallowRef<TemplatePreview | null>(null);
const templatePreviewError = ref("");
const templatePreviewBusy = ref(false);
let templatePreviewGeneration = 0;
const templatePreviewButton = ref<HTMLButtonElement | null>(null);
const noteInput = ref<HTMLInputElement | null>(null);
const noteCancel = ref<HTMLButtonElement | null>(null);
const detailsError = ref("");
const detailsState = ref<"loading" | "ready" | "saving" | "unavailable">("loading");
const pinDrag = ref<number | null>(null);
const canSortPins = computed(() => fullHistory.value && !historyOffset.value && !picked.value.length);
const variables = ["{{date}}", "{{time}}", "{{datetime}}", "{{clipboard}}", "{{cursor}}"];

let noticeTimer: number | undefined;
const previewClip = ref<Clip | null>(null);
const previewPanel = ref<HTMLElement | null>(null);
const previewContent = ref<HTMLElement | null>(null);
const previewImageSrc = ref("");
const fullText = ref("");
const draftText = ref("");
const editing = ref(false);
const jsonFormatted = ref(false);
const previewBusy = ref(false);
const previewError = ref("");
const editError = ref("");
const editorEl = ref<HTMLTextAreaElement | null>(null);
const ocrOpenButton = ref<HTMLButtonElement | null>(null);
const ocrDraft = ref<OcrDraft | null>(null);
const savedOcrText = ref<string | null>(null);
const ocrSaved = computed(() => savedOcrText.value !== null);
const ocrUnchanged = computed(() => savedOcrText.value === ocrDraft.value?.text);
const showOcr = ref(false);
const canOpenImageText = computed(() => windows || (mac.value && !!(previewClip.value?.hasOcr || ocrDraft.value)));
const ocrBusy = ref(false);
const splitting = ref(false);
const partsPanel = ref<InstanceType<typeof PreviewParts> | null>(null);
const partMessage = ref("");
const partError = ref("");
const canSplit = computed(() => !editing.value && (previewClip.value?.kind === "text" || showOcr.value));
let previewScroll = 0;
let altPending: "split" | "ignore" | null = null;
const ocrError = ref("");
const ocrStatus = ref("");
const ocrValidation = computed(() => {
  if (!showOcr.value || !ocrDraft.value) return "";
  const text = ocrDraft.value.text;
  if (!text.trim()) return "请输入有效文字";
  if (text.includes("\0")) return "请移除文字中的空字符";
  if (text.length * 3 > MAX_TEXT_BYTES && new Blob([text]).size > MAX_TEXT_BYTES) {
    return "识别结果超过 2 MiB，请缩短文字";
  }
  return "";
});
const ocrAlert = computed(() => ocrError.value || (splitting.value ? "" : ocrValidation.value));
let previewGeneration = 0;
const previewJsonValue = computed(() =>
  previewClip.value?.kind === "text" && fullText.value ? tryParseJsonContainer(fullText.value) : null,
);
const previewDisplayText = computed(() =>
  jsonFormatted.value && previewJsonValue.value !== null
    ? JSON.stringify(previewJsonValue.value, null, 2)
    : fullText.value,
);
const previewUrl = computed(() =>
  previewClip.value?.kind === "text" ? extractHttpUrl(fullText.value || previewClip.value.preview) : null,
);
const previewColorVariants = computed(() =>
  previewClip.value?.color ? formatColorVariants(previewClip.value.color) : null,
);
let dragIndex = -1;
let searchTimer: number | undefined;
let scrollTimer: number | undefined;
let restoreScroll = 0;
// The query itself never survives a hide. Remember only the visible card ID
// within this session, so a restored offset cannot select an offscreen row.
let resumeCard: { id: number; top: number; located: boolean } | null = null;
// Remember the filter and the chosen ID only while this panel is open.
// Always read fresh rows (and a fresh cleanup review) on the way back.
const searchOrigin = shallowRef<{
  query: string; scope: Scope; group: number | null; id: number; offset: number; index: number; top: number;
} | null>(null);

function visibleSelection() {
  const list = listEl.value;
  const card = list?.querySelector<HTMLElement>(".item.selected");
  const row = clips.value[selected.value];
  if (!list || !card || !row || card.dataset.id !== String(row.id)) return;
  const top = card.getBoundingClientRect().top - list.getBoundingClientRect().top;
  if (top >= list.clientHeight || top + card.offsetHeight <= 0) return;
  return row;
}

function rememberCard() {
  resumeCard = null;
  if (!listEl.value || (!historyScroll() && locatedId.value === null)) return;
  const row = visibleSelection();
  if (row) resumeCard = {
    id: row.id, top: offsets.value[selected.value] - scrollTop.value,
    located: centeredTop !== null && locatedId.value === row.id,
  };
}

const groupName = (id: number | null) => groups.value.find((g) => g.id === id)?.name ?? null;

function clipGroups(clip: Clip) {
  if (!clip.groupId) return "";
  return [clip.groupId, ...(clip.extraGroupIds ?? [])].map(groupName).filter(Boolean).join("、");
}

const cleanSummary = ref<CleanPreview | null>(null);
const cleanLoading = ref(false);
const cleanBusy = ref(false);
const filterBlock = computed(() => {
  if (preserveExplorerRename.value || composingSearch.value) return "请先结束输入";
  if (picked.value.length) return "请先退出多选";
  if (cleanBusy.value) return "正在清理";
  return quickFilterBlock(query.value, searchState.value);
});
watch(filterBlock, reason => { if (reason) quickFiltersOpen.value = false; });
const deleteDialog = reactive({
  open: false,
  clip: null as Clip | null,
  fromPreview: false,
  afterPaste: false,
  dontAskAgain: false,
  busy: false,
});

const MAX_TEXT_BYTES = 2 * 1024 * 1024;
const PAGE_SIZE = 80;
const MAX_LIST_ROWS = 1000;
const hasMore = ref(false);
let loadSeq = 0;
let activeRead: string | null = null;
let refreshPending = false;
const readSession = crypto.getRandomValues(new Uint32Array(2)).join("-");
let readNumber = 0;

function cancelRead() {
  ++loadSeq;
  window.clearTimeout(searchTimer);
  refreshPending = false;
  if (activeRead) void api.cancelHistoryRead(activeRead).catch(() => {});
  activeRead = null;
}

function startRead() {
  // A reloaded WebView must never reuse an ID still marked as cancelled.
  activeRead = `${readSession}-${++readNumber}`;
  return activeRead;
}

function finishRead(request: string) {
  if (activeRead !== request) return;
  activeRead = null;
  cleanLoading.value = false;
  if (refreshPending) void reload(true);
}

function historyChanged(reason: string | null) {
  if (reason === "privacy") {
    knownTags.value = [];
    reviewingDuplicates.value = false;
  }
  if (!windowShown.value || page.value !== "list" || sequencing.value) return;
  if (reason === "privacy") {
    invalidateResults();
    void reload();
    return;
  }
  // Do not bypass the debounce or reopen a dismissed view on a capture.
  if (paletteOpen.value || (resultsPending.value && !activeRead)) return;
  // Capture the visible record before the refresh. A new match can push it
  // across a page boundary, so the selected ID must travel with the request.
  rememberCard();
  if (activeRead && reason !== "edit") {
    // Let the first result reach the screen even under continuous capture.
    // A cleanup confirmation must wait for a fresh review.
    refreshPending = true;
    if (searchState.value.clean) cleanLoading.value = true;
    return;
  }
  void reload(true);
}

let updatingSelection: number[] | null = null;

function resetLocation() {
  pendingLocation = null;
  centeredTop = null;
  locatedId.value = null;
}

function locateClip(clip: Clip) {
  if (picked.value.length || editing.value || cleanBusy.value || transferBusy.value || ocrBusy.value) return;
  closeMenus();
  // Keep the edited text available if the original has disappeared.
  if (previewClip.value && !ocrDraft.value) exitPreview();
  window.clearTimeout(searchTimer);
  pendingLocation = clip.id;
  void reload(true);
}

async function returnToResults() {
  const origin = searchOrigin.value;
  if (!origin || picked.value.length) return;
  if (origin.scope === "group" && !groups.value.some((g) => g.id === origin.group)) {
    searchOrigin.value = null;
    flash("原分组已删除，请重新选择");
    return;
  }
  invalidateResults();
  restoring = true;
  selectScope(origin.scope, origin.group);
  query.value = origin.query;
  paletteDismissed.value = true;
  resumeCard = { id: origin.id, top: origin.top, located: false };
  restoreScroll = (origin.offset + origin.index) * slotLimit.value;
  const seq = loadSeq;
  await nextTick();
  restoring = false;
  if (seq !== loadSeq) return;
  searchEl.value?.focus({ preventScroll: true });
  void reload();
}

// Encode the first visible row and its pixel inset in the legacy slot units.
// This also works when preceding pages are no longer in memory.
function historyScroll() {
  const top = Math.max(0, listEl.value?.scrollTop ?? scrollTop.value);
  const index = rowAt(offsets.value, top);
  return (historyOffset.value + index) * slotLimit.value + top - offsets.value[index];
}

function resizeCards(old: number[]) {
  const list = listEl.value;
  if (!list || !clips.value.length) return;
  if (centeredTop !== null) return centerLocation();
  // Rows just mounted above the viewport may be shorter than their estimate.
  // Keep the same record at the same screen position as measurements settle.
  const anchor = rowAt(old, scrollTop.value);
  const shift = rowTop(anchor, scrollTop.value - old[anchor]) - scrollTop.value;
  if (!shift) return;
  scrollTop.value += shift;
  const target = scrollTop.value;
  const seq = loadSeq;
  nextTick(() => {
    if (seq === loadSeq && list === listEl.value && centeredTop === null && target === scrollTop.value) setListScroll(target);
  });
}

// A saved inset may be taller than today's reflowed card. In that case
// show the start of the same record instead of skipping to its neighbor.
function rowTop(index: number, inset: number) {
  const y = offsets.value[index];
  return y + (y + inset < offsets.value[index + 1] ? inset : 0);
}

function setListScroll(top: number) {
  const list = listEl.value;
  if (!list) return;
  list.scrollTop = top;
  scrollTop.value = list.scrollTop;
  showBackToTop.value = historyOffset.value > 0 || scrollTop.value > 0;
}

function centerLocation() {
  const list = listEl.value;
  const index = clips.value.findIndex((clip) => clip.id === locatedId.value);
  if (!list || index < 0) return;
  const seq = loadSeq;
  const center = (offsets.value[index] + offsets.value[index + 1] - cardGap) / 2;
  // Mount the destination before applying scrollTop. Never add blank rows
  // to force a centered first or last card, even while sizes are estimates.
  const maxTop = Math.max(0, listHeight.value - list.clientHeight);
  centeredTop = scrollTop.value = Math.max(0, Math.min(maxTop, center - list.clientHeight / 2));
  nextTick(() => {
    if (seq !== loadSeq || locatedId.value === null || centeredTop === null) return;
    setListScroll(centeredTop);
    centeredTop = scrollTop.value;
    saveUi({ scrollTop: historyScroll() });
  });
}

async function showLocation(id: number, seq: number, request: string) {
  const preview = previewGeneration;
  const limit = PAGE_SIZE * 2;
  const result = await api.locateClip(id, limit + 1, request);
  if (seq !== loadSeq) return;
  pendingLocation = null;
  const index = result?.rows.findIndex((row) => row.id === id) ?? -1;
  if (preview !== previewGeneration) return;
  if (!result || index < 0 || index >= limit) {
    if (ocrDraft.value) ocrError.value = "这条记录已不存在";
    else flash("这条记录已不存在");
    return;
  }
  if (previewClip.value?.id === id) discardPreview();

  // Commit the new view only after finding the exact ID. The query and scope
  // watchers must not replace this window with the first page of history.
  if (!fullHistory.value) {
    const index = clips.value.findIndex((clip) => clip.id === id);
    searchOrigin.value = {
      query: query.value, scope: scope.value, group: activeGroup.value, id, index,
      offset: historyOffset.value, top: offsets.value[index] - scrollTop.value,
    };
  }
  restoring = true;
  selectScope("all");
  query.value = "";
  cleanSummary.value = null;
  restoreScroll = 0;
  resumeCard = null;
  resultsPending.value = false;
  historyOffset.value = result.offset;
  hasMore.value = result.rows.length > limit;
  clips.value = result.rows.slice(0, limit);
  rememberTags(clips.value);
  selected.value = index;
  locatedId.value = id;
  centeredTop = null;
  await nextTick();
  restoring = false;
  if (seq !== loadSeq) return;
  centerLocation();
  if (!preserveExplorerRename.value) searchEl.value?.focus({ preventScroll: true });
}

async function reload(keepScroll = false) {
  if (!windowShown.value || page.value !== "list" || sequencing.value) return;
  cancelRead();
  const seq = loadSeq;
  const request = startRead();
  const stillCurrent = () => windowShown.value && page.value === "list" &&
    seq === loadSeq && activeRead === request;
  historyError.value = "";
  if (!clips.value.length && pendingLocation === null) resultsPending.value = true;
  const prev = keepScroll ? (listEl.value?.scrollTop ?? 0) : 0;
  const restoreRow = Math.floor(restoreScroll / slotLimit.value);
  let offset = !pagedHistory.value ? 0 : keepScroll ? historyOffset.value : Math.max(0, restoreRow - PAGE_SIZE);
  const inset = restoreScroll % slotLimit.value;
  const desiredRows = keepScroll
    ? Math.max(PAGE_SIZE, clips.value.length)
    : restoreScroll > 0
      ? Math.max(PAGE_SIZE, restoreRow - offset + Math.ceil(viewportHeight.value / slotLimits.compact) + 10)
      : PAGE_SIZE;
  let pageLimit = Math.min(MAX_LIST_ROWS, desiredRows);
  try {
    if (pendingLocation !== null) {
      await showLocation(pendingLocation, seq, request);
      await nextTick();
      return;
    }
    const wantsClean = searchState.value.clean && !paletteOpen.value;
    cleanLoading.value = wantsClean;
    cleanSummary.value = null;
    const readPage = async (limit: number) => wantsClean
      ? api.previewCleanClips(scope.value, activeGroup.value, query.value, limit, request)
      : { rows: await api.listClips(scope.value, activeGroup.value, query.value, offset, limit, request), preview: null };
    let result = await readPage(Math.min(pageLimit + 1, MAX_LIST_ROWS));
    if (!stillCurrent()) return;
    // The chosen result may have crossed a page boundary while new matching
    // records arrived. Re-read one bounded neighborhood by ID instead of
    // loading every match from the beginning.
    const resume = resumeCard;
    if (resume && pagedHistory.value &&
        !result.rows.slice(0, pageLimit).some((c) => c.id === resume.id)) {
      const originalOffset = offset;
      const originalPageLimit = pageLimit;
      const candidates = [...new Set([
        Math.max(0, offset - PAGE_SIZE),
        offset + MAX_LIST_ROWS - PAGE_SIZE,
      ])];
      pageLimit = MAX_LIST_ROWS;
      let found = false;
      // A cancelled IPC can still resolve. Never reuse its request ID with
      // the next view's query, even if the old result missed the target.
      for (const candidate of candidates) {
        if (!stillCurrent()) return;
        offset = candidate;
        result = await readPage(pageLimit);
        if (!stillCurrent()) return;
        if (result.rows.some((c) => c.id === resume.id)) {
          found = true;
          break;
        }
      }
      if (!found) {
        if (!stillCurrent()) return;
        offset = originalOffset;
        pageLimit = originalPageLimit;
        result = await readPage(pageLimit);
        if (!stillCurrent()) return;
      }
    }
    const { rows, preview } = result;
    if (offset && !rows.length && !resume) {
      restoreScroll = 0;
      void reload();
      return;
    }
    resultsPending.value = false;
    historyOffset.value = offset;
    if (!keepScroll) resetLocation();
    cleanSummary.value = preview;
    const selectedId = clips.value[selected.value]?.id;
    hasMore.value = !wantsClean && (rows.length > pageLimit || (pagedHistory.value && rows.length === MAX_LIST_ROWS));
    clips.value = rows.length > pageLimit ? rows.slice(0, pageLimit) : rows;
    const first = Math.min(clips.value.length, Math.max(0, restoreRow - offset));
    resumeCard = null;
    if (resume) {
      selected.value = clips.value.findIndex((clip) => clip.id === resume.id);
      if (selected.value < 0) flash("原记录已变化，请重新选择");
      else if (resume.located) locatedId.value = resume.id;
    } else if (keepScroll && selectedId !== undefined) {
      selected.value = clips.value.findIndex((clip) => clip.id === selectedId);
      if (locatedId.value !== null && !clips.value.some((clip) => clip.id === locatedId.value)) resetLocation();
    } else if (!keepScroll) {
      selected.value = restoreScroll ? -1 : 0;
    }
    rememberTags(clips.value);
    if (picked.value.length && picked.value !== updatingSelection) {
      const loaded = new Set(clips.value.map((c) => c.id));
      if (picked.value.some((id) => !loaded.has(id))) {
        clearSelection();
        flash("列表已变化，请重新选择记录");
      }
    }
    if (selected.value >= clips.value.length) selected.value = Math.max(0, clips.value.length - 1);
    // Resolve the same row twice, first to mount its neighborhood, then with
    // actual heights. Rows between the viewport top and the selection may
    // also have shrunk, so a correction to the first visible row isn't enough.
    const restoreTop = () => {
      if (resume && selected.value >= 0) {
        const y = offsets.value[selected.value];
        const height = offsets.value[selected.value + 1] - y - cardGap;
        return y - Math.max(0, Math.min(resume.top, viewportHeight.value - height));
      }
      return rowTop(first, inset);
    };
    if (centeredTop === null) scrollTop.value = keepScroll && !resume ? prev : restoreTop();
    await nextTick();
    if (!stillCurrent()) return;
    if (centeredTop !== null || (resume?.located && selected.value >= 0)) {
      centerLocation();
      await nextTick();
    } else setListScroll(keepScroll && !resume ? scrollTop.value : restoreTop());
    restoreScroll = 0;
  } catch (error) {
    if (windowShown.value && seq === loadSeq) {
      pendingLocation = null;
      resultsPending.value = false;
      if (ocrDraft.value) ocrError.value = `读取历史失败：${error}`;
      else if (!clips.value.length) historyError.value = String(error) || "请重试";
      else flash(`读取历史失败：${error}`);
    }
  } finally {
    finishRead(request);
  }
}

// Deep matches start with a small window. Fetch in either direction and
// compensate for rows added or evicted above the viewport. Never evict a
// multi-selection, and never paginate a search past its normal result limit.
async function loadMore(before = false) {
  if (!windowShown.value || page.value !== "list" || sequencing.value || activeRead) return;
  const start = historyOffset.value;
  if (before ? !start || !pagedHistory.value : !hasMore.value) return;
  const canSlide = pagedHistory.value && !picked.value.length;
  const capacity = canSlide ? PAGE_SIZE : MAX_LIST_ROWS - clips.value.length;
  const limit = Math.min(capacity, before ? start : PAGE_SIZE, PAGE_SIZE);
  if (limit <= 0) return;

  const seq = loadSeq;
  const offset = before ? start - limit : start + clips.value.length;
  const request = startRead();
  try {
    const rows = await api.listClips(scope.value, activeGroup.value, query.value, offset, before ? limit : limit + 1, request);
    if (seq !== loadSeq || !windowShown.value) return;
    const seen = new Set(clips.value.map((c) => c.id));
    const pageRows = rows.slice(0, limit).filter((c) => !seen.has(c.id));
    const overflow = Math.max(0, clips.value.length + pageRows.length - MAX_LIST_ROWS);
    if (overflow && picked.value.length) return;
    const shift = before ? pageRows.length : -overflow;
    const top = (listEl.value?.scrollTop ?? 0) - (before ? 0 : offsets.value[overflow]);
    if (before) {
      clips.value = [...pageRows, ...clips.value].slice(0, MAX_LIST_ROWS);
      if (overflow) hasMore.value = true;
    } else {
      clips.value = [...clips.value.slice(overflow), ...pageRows];
      hasMore.value = rows.length > limit && pageRows.length > 0;
    }
    rememberTags(pageRows);
    if (shift) {
      historyOffset.value -= shift;
      if (selected.value >= 0) {
        const index = selected.value + shift;
        selected.value = index >= 0 && index < clips.value.length ? index : -1;
      }
      scrollTop.value = top + (before ? offsets.value[shift] : 0);
      await nextTick();
      if (seq === loadSeq) setListScroll(scrollTop.value);
    }
  } catch {
    // Keep already loaded rows usable if a background page fetch fails.
  } finally {
    finishRead(request);
  }
}

async function reloadGroups() {
  const generation = ++groupGeneration;
  const visibility = visibilityGeneration;
  const rows = await api.listGroups();
  if (!windowShown.value || visibility !== visibilityGeneration || generation !== groupGeneration) return;
  groups.value = rows;
  if (scope.value === "group" && !groups.value.some((g) => g.id === activeGroup.value)) selectScope("all");
}

function clearSearch() {
  query.value = "";
  searchEl.value?.focus({ preventScroll: true });
}

function recoverSearch(action: "retry" | "all" | "clear") {
  if (!windowShown.value || resultsPending.value || clips.value.length) return;
  if (action === "retry") void reload();
  else if (!searchState.value.clean) {
    if (action === "all") selectScope("all");
    else return clearSearch();
  }
  searchEl.value?.focus({ preventScroll: true });
}

function selectScope(s: Scope, groupId: number | null = null) {
  scope.value = s;
  activeGroup.value = groupId;
  saveUi({ scope: s, groupId });
}

// Invalidate synchronously with the new view, before the debounce or IPC.
// Removing stale rows protects pointer actions as well as keyboard shortcuts.
function invalidateResults() {
  browsedId = null;
  cancelRead();
  historyError.value = "";
  searchOrigin.value = null;
  resetLocation();
  closeMenus();
  clearSelection();
  resumeCard = null;
  restoreScroll = 0;
  clips.value = [];
  historyOffset.value = 0;
  selected.value = 0;
  hasMore.value = false;
  resultsPending.value = true;
  cleanSummary.value = null;
  cleanLoading.value = false;
}

watch([scope, activeGroup], () => {
  if (restoring || !windowShown.value) return;
  invalidateResults();
  void reload();
});
// Debounced so a full-text LIKE scan doesn't run on every keystroke.
// Skip querying while the user is mid-typing a slash command with the palette open.
watch(query, (next) => {
  if (restoring || !windowShown.value) return;
  invalidateResults();
  paletteDismissed.value = false;
  paletteIndex.value = 0;
  if (paletteEl.value) paletteEl.value.scrollTop = 0;
  window.clearTimeout(searchTimer);
  if (!next) {
    void reload();
    return;
  }
  if (paletteOpen.value) return;
  searchTimer = window.setTimeout(reload, 100);
});

function rememberTags(rows: Clip[]) {
  const tags = new Set(knownTags.value);
  for (const clip of rows) {
    if (!clip.note) continue;
    for (const match of clip.note.matchAll(/(?:^|\s)(#[^\s"]+)/gu)) {
      tags.add(match[1]);
      if (tags.size >= 100) break;
    }
    if (tags.size >= 100) break;
  }
  if (tags.size !== knownTags.value.length) {
    knownTags.value = [...tags].sort((a, b) => a.localeCompare(b, "zh-CN"));
  }
}

function pickTag(tag: string) {
  const active = tagQuery.value;
  if (!active) return;
  query.value = query.value.slice(0, active.start) + tag + " " + query.value.slice(active.start + active.value.length);
  nextTick(() => {
    searchEl.value?.focus();
    searchEl.value?.setSelectionRange(query.value.length, query.value.length);
    window.clearTimeout(searchTimer);
    void reload();
  });
}

function pickCommand(item: SlashCommand) {
  const pending = searchState.value.pending;
  if (!pending) return;
  if (item.cmd === DEDUP_COMMAND.cmd) {
    if (picked.value.length || cleanBusy.value || transferBusy.value || sendBusy.value) {
      flash("请先完成当前操作");
      return;
    }
    closeMenus();
    query.value = "";
    reviewingDuplicates.value = true;
    return;
  }
  query.value = applySuggestion(query.value, pending, item);
  paletteIndex.value = 0;
  nextTick(() => {
    const input = searchEl.value;
    if (input) {
      input.focus();
      input.setSelectionRange(query.value.length, query.value.length);
    }
    window.clearTimeout(searchTimer);
    void reload();
  });
}

function removeFilterChip(token: ActiveFilterToken) {
  const next = removeActiveToken(query.value, token);
  // The query watcher already reloads immediately for an empty search.
  if (!next) return clearSearch();
  query.value = next;
  nextTick(() => {
    searchEl.value?.focus();
    window.clearTimeout(searchTimer);
    void reload();
  });
}

function toggleQuickFilters() {
  if (filterBlock.value) return;
  if (quickFiltersOpen.value) {
    quickFiltersOpen.value = false;
    searchEl.value?.focus({ preventScroll: true });
    return;
  }
  closeMenus();
  quickFiltersOpen.value = true;
}

function applyQuickFilter(next: string) {
  if (!quickFiltersOpen.value || filterBlock.value || parseSearchState(next).clean) return;
  quickFiltersOpen.value = false;
  query.value = next;
  // Use the normal query watcher to invalidate the previous rows and read once.
  nextTick(() => searchEl.value?.focus({ preventScroll: true }));
}

function movePalette(delta: number) {
  const total = tagsOpen.value ? tagSuggestions.value.length : commandSuggestions.value.length;
  if (!total) return;
  paletteIndex.value = (paletteIndex.value + delta + total) % total;
  nextTick(() => {
    const active = paletteEl.value?.querySelector(".palette-row.active") as HTMLElement | null;
    active?.scrollIntoView({ block: "nearest" });
  });
}

function reportFocusError(error: unknown) {
  const message = String(error);
  if (message === "操作已取消") return;
  if (windowShown.value) flash(message);
  else pendingFocusError = message;
}

async function runTransfer(work: (generation: number) => Promise<void>) {
  if (transferBusy.value) return;
  const generation = ++transferGeneration;
  transferBusy.value = true;
  try {
    await work(generation);
  } catch (error) {
    if (generation === transferGeneration) reportFocusError(error instanceof URIError ? "URL 编码无效" : error);
  } finally {
    if (generation === transferGeneration) transferBusy.value = false;
  }
}

function transfer(c: Clip | undefined, paste: boolean, transform?: (text: string) => string) {
  if (!c || picked.value.length) return;
  return runTransfer(async (generation) => {
    if (transform) {
      const text = await api.getClipText(c.id);
      if (generation !== transferGeneration || !windowShown.value || page.value !== "list") return;
      const result = transform(text);
      if (!result || result.includes("\0")) return flash("处理结果为空或含空字符");
      // A UTF-16 code unit takes at most three bytes in UTF-8.
      if (result.length * 3 > MAX_TEXT_BYTES && new Blob([result]).size > MAX_TEXT_BYTES) {
        return flash("处理结果超过 2 MiB");
      }
      if (copyMode.value) {
        await api.writeClipboardText(result);
        flash("已复制，请手动粘贴");
      } else await api.pasteClip(c.id, result);
    } else if (paste && !copyMode.value) await api.pasteClip(c.id);
    else await api.copyClip(c.id);
  });
}

function ocrAndPasteImage(clip: Clip) {
  closeMenus();
  void runTransfer(() => api.ocrAndPasteImage(clip.id));
}

function pasteTextFile(clip: Clip) {
  closeMenus();
  void runTransfer(() => api.pasteTextFile(clip.id));
}

function smartPaste(transform: (text: string) => string) {
  const clip = menuClip.value;
  closeMenus();
  void transfer(clip, true, transform);
}

function clearSelection() {
  if (picked.value.length) closeMenus();
  if (sequencing.value) {
    sequenceIndex.value = -1;
    void api.setPasteSequence(false).then(() => reload(true)).catch(reportFocusError);
  }
  picked.value = [];
  anchor = undefined;
  customSeparator.value = "";
  separator.value = "\n";
}

function chooseClip(c: Clip, e: MouseEvent) {
  if (batchBusy.value) return;
  const selecting = e.ctrlKey || e.metaKey || e.shiftKey || (windows && e.altKey);
  if (!picked.value.length && !selecting) return paste(c);
  if (searchState.value.clean) return;
  const ids = new Set(picked.value);
  if (e.shiftKey && anchor !== undefined) {
    const start = clips.value.findIndex((row) => row.id === anchor);
    const end = clips.value.indexOf(c);
    if (start < 0 || end < 0) return clearSelection();
    const step = start <= end ? 1 : -1;
    for (let i = start; i !== end + step; i += step) ids.add(clips.value[i].id);
  } else if (ids.delete(c.id)) {
    anchor = undefined;
  } else {
    ids.add(c.id);
    anchor = c.id;
  }
  if (!ids.size) return clearSelection();
  picked.value = [...ids];
  anchor ??= picked.value[picked.value.length - 1];
}

function openBatchMenu(mode: "actions" | "delete") {
  const open = mode === "delete" || !batchMenu.open;
  closeMenus();
  if (!open || !batchButton.value) return;
  batchMenu.open = true;
  batchMenu.confirming = mode === "delete";
  const r = batchButton.value.getBoundingClientRect();
  placeMenu(batchMenu, r.right - 188, r.bottom + 4, ".batch-menu");
  if (batchMenu.confirming) nextTick(() => document.querySelector<HTMLButtonElement>(".batch-menu .group-cancel")?.focus());
}

const mcpSelectionReady = computed(() =>
  mcpEnabled.value && picked.value.length > 0 && picked.value.every((id) => clips.value.find((clip) => clip.id === id)?.kind === "text"),
);

async function publishMcpSelection() {
  if (!mcpSelectionReady.value) return;
  try {
    await api.mcpSetSelection(picked.value.slice(0, 20));
    flash(`已提供 ${Math.min(picked.value.length, 20)} 条文本给本机 MCP，读取前仍需逐次确认`);
  } catch (error) {
    flash(`无法提供给本机 MCP：${String(error)}`);
  }
}

function selectLoaded(invert = false) {
  closeMenus();
  const exclude = new Set(invert ? picked.value : []);
  picked.value = clips.value.filter((c) => !exclude.has(c.id)).map((c) => c.id);
  anchor = picked.value[0];
  if (!picked.value.length) clearSelection();
}

function applyBatch(action: BatchAction, groupId: number | null = null) {
  const ids = picked.value;
  if (!ids.length || batchBusy.value) return;
  closeMenus();
  void runTransfer(async () => {
    updatingSelection = ids;
    try {
      const deadline = await api.batchUpdate(ids, action, groupId);
      if (deadline) offerUndo(deadline, ids.length);
    } finally {
      if (updatingSelection === ids) updatingSelection = null;
    }
    if (picked.value !== ids) return;
    clearSelection();
    if (action !== "delete") flash(`已更新 ${ids.length} 条记录`);
  });
}

function saveSelection(image?: Clip) {
  closeMenus();
  const ids = image ? [image.id] : picked.value;
  void runTransfer(async (generation) => {
    const saved = await api.saveSelection(ids, Boolean(image));
    if (saved && generation === transferGeneration && windowShown.value) flash(image ? "已保存 PNG 原图" : "已导出文本");
  });
}

function mergePicked() {
  if (!canMerge.value) return;
  const ids = picked.value;
  void runTransfer(async () => {
    await api.mergeClips(ids, separator.value === "custom" ? customSeparator.value : separator.value);
    if (ids !== picked.value) return;
    clearSelection();
    flash(`已合并复制 ${ids.length} 条文本`);
  });
}

function pasteNext(start = false) {
  if (!windowShown.value || !picked.value.length) return;
  // Ignore hotkey messages queued before cancellation or after the last item.
  if (!start && !sequencing.value) return;
  const ids = picked.value;
  void runTransfer(async () => {
    if (start) {
      cancelRead();
      sequenceIndex.value = 0;
      try {
        await api.setPasteSequence(true);
      } catch (error) {
        if (ids === picked.value) sequenceIndex.value = -1;
        throw error;
      }
      if (ids !== picked.value) return;
    }
    await api.pasteClip(ids[sequenceIndex.value]);
    if (ids !== picked.value) return;
    if (sequenceIndex.value + 1 === ids.length) {
      clearSelection();
      flash("顺序粘贴完成");
    } else {
      sequenceIndex.value++;
      notice.value = "";
    }
  });
}

const paste = (c?: Clip) => transfer(c, true);
const copyOnly = (c?: Clip) => transfer(c, false);
function remove(c?: Clip) {
  if (c) void deleteClipNow(c, false).catch(reportFocusError);
}
const toggleFav = (c?: Clip) => c && api.toggleFavorite(c.id);
const togglePin = (c?: Clip) => c && api.togglePinned(c.id);

function cancelClean() {
  const token = searchState.value.cleanToken;
  if (token) {
    query.value = removeActiveToken(query.value, token);
  }
  cleanSummary.value = null;
  cleanLoading.value = false;
  nextTick(() => {
    searchEl.value?.focus();
    window.clearTimeout(searchTimer);
    void reload();
  });
}

async function executeClean() {
  if (cleanLoading.value || cleanBusy.value || !searchState.value.clean || !cleanSummary.value?.count) return;
  cleanBusy.value = true;
  const currentQuery = query.value;
  const currentScope = scope.value;
  const group = activeGroup.value;
  const generation = visibilityGeneration;
  try {
    const res = await api.cleanClips(currentScope, group, currentQuery, cleanSummary.value.revision);
    if (generation !== visibilityGeneration || currentQuery !== query.value ||
        currentScope !== scope.value || group !== activeGroup.value) return;
    if (!res) {
      cleanSummary.value = null;
      flash("待清理记录已变化，未删除。请核对新预览后再确认");
      void reload(true);
      return;
    }
    const token = searchState.value.cleanToken;
    if (token) {
      query.value = removeActiveToken(query.value, token);
    }
    cleanSummary.value = null;
    const extra = res.protectedCount > 0 ? `，保留 ${res.protectedCount} 条受保护记录` : "";
    flash(`已清理 ${res.deletedCount} 条记录（释放 ${formatBytes(res.freedBytes)}）${extra}`);
    nextTick(() => {
      searchEl.value?.focus();
      window.clearTimeout(searchTimer);
      void reload();
    });
  } catch (error) {
    if (generation === visibilityGeneration) flash(`清理失败：${error}`);
  } finally {
    if (generation === visibilityGeneration) cleanBusy.value = false;
  }
}

async function deleteClipNow(c: Clip, fromPreview: boolean) {
  const deadline = await api.deleteClip(c.id);
  offerUndo(deadline, 1);
  if (fromPreview || previewClip.value?.id === c.id) {
    closePreview();
  }
}

function refreshUndo() {
  window.clearTimeout(undoTimer);
  const now = Date.now();
  pendingDeletes.value = pendingDeletes.value.filter((item) => item.deadline > now);
  const first = pendingDeletes.value[0];
  if (first) undoTimer = window.setTimeout(refreshUndo, first.deadline - now);
}

function offerUndo(deadline: number, count: number) {
  notice.value = "";
  pendingDeletes.value = [...pendingDeletes.value, { deadline, count }].sort((a, b) => a.deadline - b.deadline);
  refreshUndo();
}

async function undoDelete() {
  const item = latestDelete.value;
  if (!item) return;
  try {
    const restored = await api.undoDelete(item.deadline);
    pendingDeletes.value = pendingDeletes.value.filter((entry) => entry.deadline !== item.deadline);
    refreshUndo();
    flash(restored ? `已恢复 ${restored} 条记录` : "记录已过期或已重新复制");
  } catch (error) { reportFocusError(error); }
}

function requestDelete(c?: Clip, fromPreview = false, afterPaste = false) {
  if (!c) return;
  if (afterPaste && !c.favorite && !c.pinned && !c.groupId) {
    void runTransfer(() => api.pasteAndDelete(c.id));
    return;
  }
  if (!afterPaste && !confirmDelete.value) {
    void deleteClipNow(c, fromPreview).catch((error) => flash(`删除失败：${error}`));
    return;
  }
  closeMenus();
  deleteDialog.clip = c;
  deleteDialog.afterPaste = afterPaste;
  deleteDialog.fromPreview = fromPreview;
  deleteDialog.dontAskAgain = false;
  deleteDialog.busy = false;
  deleteDialog.open = true;
  nextTick(() => document.querySelector<HTMLButtonElement>(".delete-confirm-modal .group-cancel")?.focus());
}

function cancelDeleteDialog() {
  deleteDialog.open = false;
  deleteDialog.clip = null;
  deleteDialog.busy = false;
  nextTick(() => (previewPanel.value ?? searchEl.value)?.focus({ preventScroll: true }));
}

async function confirmDeleteAction() {
  if (!deleteDialog.open || !deleteDialog.clip || deleteDialog.busy) return;
  deleteDialog.busy = true;
  const target = deleteDialog.clip;
  const fromPreview = deleteDialog.fromPreview;
  const disablePrompt = deleteDialog.dontAskAgain;
  try {
    if (disablePrompt) {
      confirmDelete.value = false;
      await api.updateSettings({ confirmDelete: false });
    }
    if (deleteDialog.afterPaste) await runTransfer(() => api.pasteAndDelete(target.id));
    else await deleteClipNow(target, fromPreview);
    deleteDialog.open = false;
    deleteDialog.clip = null;
    if (!fromPreview) {
      nextTick(() => searchEl.value?.focus());
    }
  } catch (error) {
    flash(`删除失败：${error}`);
  } finally {
    deleteDialog.busy = false;
  }
}

function canTriggerDeleteOnKey(e: KeyboardEvent): boolean {
  if (e.key !== "Delete" || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey) return false;
  const active = document.activeElement;
  if (active === searchEl.value && searchEl.value) {
    const start = searchEl.value.selectionStart;
    const end = searchEl.value.selectionEnd;
    if (start !== null && end !== null && (start !== end || start < searchEl.value.value.length)) {
      return false;
    }
    return true;
  }
  if (active instanceof HTMLInputElement || active instanceof HTMLTextAreaElement) {
    return false;
  }
  return true;
}

function trapDialogTab(event: KeyboardEvent, selector: string) {
  if (event.key !== "Tab") return;
  const dialog = document.querySelector<HTMLElement>(selector);
  if (!dialog) return;
  const controls = Array.from(dialog.querySelectorAll<HTMLElement>(
    'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [href], [tabindex]:not([tabindex="-1"])',
  )).filter((control) => control.getClientRects().length);
  if (!controls.length) {
    event.preventDefault();
    return;
  }
  const index = controls.indexOf(document.activeElement as HTMLElement);
  if (event.shiftKey ? index <= 0 : index === controls.length - 1 || index < 0) {
    event.preventDefault();
    controls[event.shiftKey ? controls.length - 1 : 0].focus();
  }
}

function flash(message: string) {
  notice.value = message;
  window.clearTimeout(noticeTimer);
  noticeTimer = window.setTimeout(() => (notice.value = ""), 4500);
}

async function openUrl(url: string) {
  try {
    await api.openExternalUrl(url);
  } catch (error) {
    flash(`打开链接失败：${error}`);
  }
}

async function copyPlainText(text: string, label: string) {
  try {
    await api.writeClipboardText(text);
    flash(`已复制${label}`);
  } catch (error) {
    flash(`复制失败：${error}`);
  }
}

function toggleParts() {
  if (!canSplit.value || transferBusy.value || ocrBusy.value || (!splitting.value && previewError.value)) return;
  partError.value = partMessage.value = "";
  if (!splitting.value) {
    previewScroll = previewContent.value?.scrollTop ?? 0;
    previewPanel.value?.focus({ preventScroll: true });
    splitting.value = true;
  } else {
    splitting.value = false;
    nextTick(() => {
      if (previewContent.value) previewContent.value.scrollTop = previewScroll;
      (showOcr.value && !preserveExplorerRename.value ? editorEl : previewPanel).value?.focus({ preventScroll: true });
    });
  }
}

function transferPart(part: PreviewPart, paste: boolean) {
  paste = paste && !copyMode.value;
  const target = previewClip.value;
  if (!target || !splitting.value || transferBusy.value || previewBusy.value || ocrBusy.value) return;
  const generation = previewGeneration;
  partError.value = partMessage.value = "";
  void runTransfer(async () => {
    try {
      if (target.kind === "image") {
        const draft = ocrDraft.value;
        if (!draft || !showOcr.value) return;
        await api.transferOcrText(target.id, { ...draft, text: part.value }, paste);
      } else if (paste) await api.pasteClip(target.id, part.value);
      else await api.writeClipboardText(part.value);
      if (generation !== previewGeneration) return;
      if (paste) exitPreview();
      else partMessage.value = `已复制${part.label}，可继续选择`;
    } catch (error) {
      if (generation !== previewGeneration) throw error;
      partError.value = String(error);
    }
  });
}

async function openPreview(c: Clip, mode: "view" | "split" | "edit" = "view") {
  discardPreview();
  const generation = previewGeneration;
  previewClip.value = c;
  splitting.value = mode === "split";
  previewBusy.value = true;
  nextTick(() => previewPanel.value?.focus());
  try {
    if (c.kind === "image") {
      const path = await api.getClipImagePath(c.id);
      if (generation !== previewGeneration) return;
      previewImageSrc.value = convertFileSrc(path);
    } else {
      const text = await api.getClipText(c.id);
      if (generation !== previewGeneration) return;
      fullText.value = text;
      draftText.value = text;
    }
  } catch (e) {
    if (generation === previewGeneration) {
      splitting.value = false;
      previewError.value = String(e);
    }
  } finally {
    if (generation === previewGeneration) {
      previewBusy.value = false;
      if (mode === "edit" && !splitting.value) startEditing();
    }
  }
}

function focusOcrEditor() {
  if (!preserveExplorerRename.value) editorEl.value?.focus({ preventScroll: true });
}

async function openImageText() {
  if (!canOpenImageText.value) return;
  const target = previewClip.value;
  if (!target || target.kind !== "image" || previewBusy.value || (previewError.value && !target.hasOcr && !ocrDraft.value) ||
      ocrBusy.value || transferBusy.value) return;
  const generation = previewGeneration;
  ocrBusy.value = true;
  ocrError.value = "";
  if (!preserveExplorerRename.value) ocrOpenButton.value?.focus({ preventScroll: true });
  try {
    const result = ocrDraft.value ?? await (target.hasOcr ? api.getImageOcr(target.id) : api.ocrImageText(target.id));
    if (generation !== previewGeneration || previewClip.value?.id !== target.id) return;
    if (!ocrDraft.value) savedOcrText.value = result.revision ? result.text : null;
    ocrDraft.value = result;
    showOcr.value = true;
    nextTick(focusOcrEditor);
  } catch (e) {
    if (generation === previewGeneration) ocrError.value = String(e);
  } finally {
    if (generation === previewGeneration) ocrBusy.value = false;
  }
}

async function saveImageText(remove = false) {
  const target = previewClip.value;
  const draft = ocrDraft.value;
  if (!target || !draft || !showOcr.value || ocrBusy.value || transferBusy.value ||
      (remove ? !ocrSaved.value : !!ocrValidation.value || ocrUnchanged.value)) return;
  const generation = previewGeneration;
  const text = remove ? null : draft.text;
  const wasSaved = ocrSaved.value;
  ocrBusy.value = true;
  ocrError.value = "";
  ocrStatus.value = remove ? "正在移出搜索…" : wasSaved ? "正在更新文字…" : "正在加入搜索…";
  focusOcrEditor();
  try {
    const revision = await api.setImageOcr(target.id, draft, text);
    if (generation !== previewGeneration) return;
    const bytes = (value: string | null) => value ? new Blob([value]).size : 0;
    previewClip.value = { ...target, hasOcr: !remove, size: target.size + bytes(text) - bytes(savedOcrText.value) };
    draft.revision = revision ?? undefined;
    savedOcrText.value = text;
    ocrStatus.value = remove ? "已移出搜索" : wasSaved ? "已更新文字" : "已加入搜索";
  } catch (e) {
    if (generation === previewGeneration) {
      ocrStatus.value = "";
      ocrError.value = String(e);
    }
  } finally {
    if (generation === previewGeneration) ocrBusy.value = false;
  }
}

function transferOcrResult(paste: boolean, selection?: "copy" | "cut") {
  paste = paste && !copyMode.value;
  const target = previewClip.value;
  const draft = ocrDraft.value;
  const editor = editorEl.value;
  if (!target || !draft || !editor || !showOcr.value || transferBusy.value || ocrBusy.value ||
      (paste && previewError.value)) return;
  const start = editor.selectionStart;
  const end = editor.selectionEnd;
  if (selection === "cut" && editor.readOnly) return;
  if (selection ? start === end : !!ocrValidation.value) return;
  // Native WebView copy/cut would bypass the clipboard writeback guard.
  const payload = selection ? { ...draft, text: editor.value.slice(start, end) } : draft;
  const generation = previewGeneration;
  ocrStatus.value = paste ? "正在粘贴…" : selection === "cut" ? "正在剪切…" : "正在复制…";
  ocrError.value = "";
  focusOcrEditor();
  // Keep only the IPC promise across the wait. The panel may be hidden
  // while the native clipboard operation is still pending.
  const transfer = api.transferOcrText(target.id, payload, paste);
  void runTransfer(async () => {
    try {
      await transfer;
      if (generation !== previewGeneration) return;
      if (paste) discardPreview();
      else {
        if (selection === "cut") {
          const current = editorEl.value;
          if (!current || !ocrDraft.value) return;
          current.setRangeText("", start, end, "start");
          ocrDraft.value.text = current.value;
        }
        ocrStatus.value = selection === "cut" ? "已剪切选区" : selection ? "已复制选区" : "已复制 OCR 结果";
      }
    } catch (error) {
      if (generation !== previewGeneration) throw error;
      ocrStatus.value = "";
      ocrError.value = String(error);
    }
  });
}

function discardPreview() {
  const wasText = previewClip.value?.kind === "text";
  previewGeneration++;
  cancelAlt();
  splitting.value = false;
  partMessage.value = partError.value = "";
  previewScroll = 0;
  previewClip.value = null;
  previewImageSrc.value = "";
  previewBusy.value = false;
  previewError.value = "";
  editError.value = "";
  editing.value = false;
  ocrDraft.value = null;
  savedOcrText.value = null;
  showOcr.value = false;
  ocrStatus.value = "";
  ocrBusy.value = false;
  ocrError.value = "";
  jsonFormatted.value = false;
  fullText.value = "";
  draftText.value = "";
  if (wasText) {
    // Once the panel disappears Vue no longer reads these lazy caches.
    // Replace the previous text, parsed JSON and URL with their empty values.
    void previewJsonValue.value;
    void previewDisplayText.value;
    void previewUrl.value;
  }
}

function exitPreview() {
  discardPreview();
  nextTick(() => searchEl.value?.focus());
}

function finishEditing(top = previewScroll) {
  editing.value = false;
  editError.value = "";
  draftText.value = fullText.value;
  nextTick(() => {
    if (previewContent.value) previewContent.value.scrollTop = top;
    previewPanel.value?.focus({ preventScroll: true });
  });
}

function closePreview() {
  if (splitting.value) return toggleParts();
  if (showOcr.value) {
    if (transferBusy.value || ocrBusy.value) return;
    showOcr.value = false;
    ocrError.value = "";
    ocrStatus.value = "";
    nextTick(() => previewPanel.value?.focus());
    return;
  }
  if (editing.value) finishEditing();
  else exitPreview();
}

function startEditing(event?: MouseEvent) {
  if (previewClip.value?.kind !== "text" || previewBusy.value || previewError.value || editing.value) return;
  const source = event?.currentTarget instanceof HTMLElement ? event.currentTarget : null;
  const selection = window.getSelection();
  const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
  previewScroll = previewContent.value?.scrollTop ?? 0;
  draftText.value = previewDisplayText.value;
  // Preserve the double-clicked word, including after CRLFs normalized by textarea.
  const offset = (n: number) => draftText.value.slice(0, n).replace(/\r\n/g, "\n").length;
  const word = source && range && range.startContainer === source.firstChild && range.endContainer === source.firstChild
    ? [offset(range.startOffset), offset(range.endOffset)] : null;
  editError.value = "";
  editing.value = true;
  nextTick(() => {
    const editor = editorEl.value;
    if (!editor || !editing.value) return;
    editor.focus({ preventScroll: true });
    if (word) editor.setSelectionRange(word[0], word[1]);
    editor.scrollTop = previewScroll;
  });
}

function transferFromPreview(shouldPaste: boolean) {
  const target = previewClip.value;
  if (!target) return;
  closePreview();
  if (shouldPaste) paste(target);
  else copyOnly(target);
}

async function savePreview() {
  if (!previewClip.value || previewBusy.value) return;
  const generation = previewGeneration;
  const id = previewClip.value.id;
  const text = draftText.value;
  previewBusy.value = true;
  editError.value = "";
  editorEl.value?.focus({ preventScroll: true });
  try {
    await api.updateClipText(id, text);
    if (generation !== previewGeneration) return;
    fullText.value = text;
    if (editing.value) finishEditing(editorEl.value?.scrollTop);
    flash("文本已更新");
  } catch (e) {
    if (generation === previewGeneration) editError.value = String(e);
  } finally {
    if (generation === previewGeneration) previewBusy.value = false;
  }
}

async function loadSendPeers(generation: number, quick = false) {
  sendLoading.value = true;
  sendLoadError.value = false;
  sendError.value = "";
  try {
    const { peers, lastSent } = await api.getLanState();
    if (generation !== menuGeneration) return;
    lanPeers.value = peers;
    if (quick) {
      const peer = peers.find((p) => p.address === lastSent) ?? (peers.length === 1 ? peers[0] : null);
      if (peer) {
        sendLoading.value = false;
        void sendTo(peer);
      }
    }
  } catch (error) {
    if (generation !== menuGeneration) return;
    sendLoadError.value = true;
    sendError.value = `读取设备失败：${error}`;
  } finally {
    if (generation === menuGeneration) {
      sendLoading.value = false;
      fitMenu(sendMenu, ".send-menu");
      nextTick(() => {
        if (generation === menuGeneration && sendMenu.open)
          (document.querySelector(".send-menu .menu-row:not(:disabled)") as HTMLButtonElement | null)?.focus();
      });
    }
  }
}

function openSendMenu(c: Clip | null, e?: MouseEvent, quick = false) {
  if (sendBusy.value) return;
  closeMenus();
  const generation = menuGeneration;
  const target = (e?.currentTarget as HTMLElement | undefined) ?? searchEl.value;
  if (!target) return;
  const r = target.getBoundingClientRect();
  sendMenu.clipId = c?.id ?? 0;
  lanPeers.value = [];
  sendLoading.value = true;
  sendError.value = "";
  sendLoadError.value = false;
  sendMenu.open = true;
  placeMenu(sendMenu, r.right - 184, r.bottom + 4, ".send-menu");
  nextTick(() => {
    if (generation === menuGeneration) (document.querySelector(".send-menu") as HTMLElement | null)?.focus();
  });
  void loadSendPeers(generation, quick);
}

async function sendTo(peer: LanPeer) {
  if (sendBusy.value || sendLoading.value) return;
  const generation = menuGeneration;
  const ids = sendMenu.clipId ? [sendMenu.clipId] : picked.value;
  if (!ids.length) return;
  let sent = 0;
  sendBusy.value = true;
  sendTarget.value = peer.name;
  sendError.value = "";
  fitMenu(sendMenu, ".send-menu");
  try {
    for (const id of ids) {
      if (generation !== menuGeneration) return;
      if (ids.length > 1) sendTarget.value = `${peer.name}（${sent + 1}/${ids.length}）`;
      await api.sendClipToPeer(id, peer.address);
      sent++;
    }
    if (generation === menuGeneration) {
      closeMenus();
      flash(`已发送到 ${peer.name}`);
    }
  } catch (e) {
    if (generation === menuGeneration) {
      sendError.value = sent ? `已发送 ${sent} 条，剩余条目发送失败：${e}` : `发送失败：${e}`;
      fitMenu(sendMenu, ".send-menu");
    } else if (windowShown.value && page.value === "list") flash(`发送失败：${e}`);
  } finally {
    // Closing the menu stops after the current send. Keep just the unsent items for retry.
    if (sent && ids === picked.value) {
      if (sent === ids.length) clearSelection();
      else {
        picked.value = ids.slice(sent);
        anchor = picked.value[0];
      }
    }
    sendBusy.value = false;
    sendTarget.value = "";
  }
}

function openLanSettings() {
  closeMenus();
  openSettings();
}

async function togglePinnedWindow() {
  pinnedWindow.value = await api.toggleKeepOnBlur();
}

function showGroupEditor(mode: "create" | "rename", group: Group | null, x: number, y: number) {
  closeMenus();
  groupEditor.mode = mode;
  groupEditor.groupId = group?.id ?? 0;
  groupEditor.name = group?.name ?? "";
  groupEditor.error = "";
  groupEditor.busy = false;
  groupEditor.open = true;
  placeMenu(groupEditor, x, y, ".group-editor");
  nextTick(() => groupInput.value?.select());
}

function openNewGroup(e: MouseEvent) {
  e.stopPropagation();
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
  showGroupEditor("create", null, r.right - 228, r.bottom + 5);
}

function openGroupPicker(e: MouseEvent) {
  e.stopPropagation();
  if (groupPicker.open) {
    groupPicker.open = false;
    return;
  }
  closeMenus();
  groupFilter.value = "";
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
  groupPicker.open = true;
  placeMenu(groupPicker, r.left, r.bottom + 5, ".group-picker");
  nextTick(() => {
    if (groups.value.length >= 7) groupPickerSearchEl.value?.focus();
    else (document.querySelector(".group-picker .group-picker-row.active .group-picker-name, .group-picker .group-picker-name, .group-picker .group-picker-add") as HTMLButtonElement | null)?.focus();
  });
}

function chooseGroup(id: number) {
  closeMenus();
  selectScope("group", id);
}

function closeGroupEditor() {
  groupEditor.open = false;
  nextTick(() => searchEl.value?.focus({ preventScroll: true }));
}

function renameFromGroupMenu() {
  const group = menuGroup.value;
  if (group) showGroupEditor("rename", group, groupMenu.x, groupMenu.y);
}

watch(() => groupEditor.error, (error) => {
  if (error && groupEditor.open) fitMenu(groupEditor, ".group-editor");
});

async function saveGroup() {
  if (groupEditor.busy) return;
  const name = groupEditor.name.trim();
  if (!name) {
    groupEditor.error = "请输入分组名称";
    groupInput.value?.focus();
    return;
  }
  if (groups.value.some((g) => g.id !== groupEditor.groupId && g.name.trim().toLocaleLowerCase() === name.toLocaleLowerCase())) {
    groupEditor.error = "已有同名分组";
    groupInput.value?.focus();
    return;
  }
  const generation = menuGeneration;
  groupEditor.busy = true;
  groupEditor.error = "";
  groupInput.value?.focus({ preventScroll: true });
  try {
    let created: Group | undefined;
    if (groupEditor.mode === "create") created = await api.createGroup(name);
    else await api.renameGroup(groupEditor.groupId, name);
    if (windowShown.value) await reloadGroups();
    if (generation !== menuGeneration || !groupEditor.open) return;
    if (created) selectScope("group", created.id);
    closeGroupEditor();
  } catch (error) {
    if (generation === menuGeneration && groupEditor.open) groupEditor.error = String(error);
  } finally {
    if (generation === menuGeneration) groupEditor.busy = false;
  }
}

function openGroupMenu(g: Group, e: MouseEvent) {
  e.preventDefault();
  e.stopPropagation();
  closeMenus();
  groupMenu.groupId = g.id;
  groupMenu.confirming = false;
  groupMenu.open = true;
  if (e.type === "contextmenu") {
    placeMenu(groupMenu, e.clientX + 4, e.clientY + 4, ".group-menu", true);
  } else {
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    placeMenu(groupMenu, r.right - 184, r.bottom + 5, ".group-menu");
  }
  nextTick(() => (document.querySelector(".group-menu .menu-row") as HTMLButtonElement | null)?.focus());
}

function requestDeleteGroup() {
  groupMenu.confirming = true;
  fitMenu(groupMenu, ".group-menu");
  nextTick(() => (document.querySelector(".group-menu .group-delete-confirm") as HTMLButtonElement | null)?.focus());
}

async function deleteGroup() {
  const group = menuGroup.value;
  if (!group) return;
  groupMenu.open = false;
  try {
    await api.deleteGroup(group.id, false);
    await reloadGroups();
    flash(`已删除分组「${group.name}」，条目仍保留`);
  } catch (error) {
    flash(`删除分组失败：${error}`);
  }
}

function onDragStart(i: number, e: DragEvent) {
  dragIndex = i;
  e.dataTransfer!.effectAllowed = "move";
}
// Like the pin handler, keep this callback outside the row's render scope.
function endGroupDrag() {
  dragIndex = -1;
}
async function onDrop(i: number) {
  if (dragIndex < 0 || dragIndex === i) return;
  const arr = [...groups.value];
  const [moved] = arr.splice(dragIndex, 1);
  arr.splice(i, 0, moved);
  groups.value = arr;
  endGroupDrag();
  await api.reorderGroups(arr.map((g) => g.id));
}

function openMoveMenu(c: Clip | null, e: MouseEvent) {
  closeMenus();
  moveFilter.value = "";
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
  moveMenu.open = true;
  moveMenu.clipId = c?.id ?? 0;
  placeMenu(moveMenu, r.right - 224, r.bottom + 4, ".move-menu");
  nextTick(() => (document.querySelector(".move-menu .menu-search input, .move-menu .menu-row:not(:disabled)") as HTMLElement | null)?.focus());
}

function dismissMenuBeforeItemClick(e: MouseEvent) {
  if (!quickFiltersOpen.value && !batchMenu.open && !pauseMenu.open && !paletteOpen.value && !clipMenu.open && !moveMenu.open && !sendMenu.open && !groupMenu.open && !groupEditor.open && !groupPicker.open) return;
  e.preventDefault();
  e.stopImmediatePropagation();
  if (quickFiltersOpen.value || pauseMenu.open) searchEl.value?.focus({ preventScroll: true });
  closeMenus();
}

function closeMenus() {
  menuGeneration++;
  quickFiltersOpen.value = false;
  batchMenu.open = false;
  batchMenu.confirming = false;
  pauseMenu.open = false;
  smartMenu.value = false;
  lanPeers.value = [];
  paletteDismissed.value = true;
  groupPicker.open = false;
  moveMenu.open = false;
  sendMenu.open = false;
  sendLoading.value = false;
  sendError.value = "";
  sendLoadError.value = false;
  clipMenu.open = false;
  groupMenu.open = false;
  groupEditor.open = false;
}

function startWindowDrag() {
  // Native dragging can consume the click event used by the outside-click handler.
  closeMenus();
  void api.startDrag();
}

function fitMenu(menu: { x: number; y: number }, selector: string, fromPointer = false) {
  nextTick(() => {
    const el = document.querySelector(selector) as HTMLElement | null;
    if (!el) return;
    let x = menu.x;
    let y = menu.y;
    if (fromPointer) {
      // Keep the menu's nearest corner beside the pointer when the bottom or
      // right edge cannot fit the preferred placement.
      if (x + el.offsetWidth > window.innerWidth - 8) x -= el.offsetWidth + 8;
      if (y + el.offsetHeight > window.innerHeight - 8) y -= el.offsetHeight + 8;
    }
    menu.x = Math.max(8, Math.min(x, window.innerWidth - el.offsetWidth - 8));
    menu.y = Math.max(8, Math.min(y, window.innerHeight - el.offsetHeight - 8));
  });
}

function placeMenu(menu: { x: number; y: number }, x: number, y: number, selector: string, fromPointer = false) {
  menu.x = x;
  menu.y = y;
  fitMenu(menu, selector, fromPointer);
}

function focusPauseAction() {
  document.querySelector<HTMLButtonElement>(".pause-menu .menu-row")?.focus({ preventScroll: true });
}

// A timer or a tray action may remove the focused resume button or banner.
watch(paused, async () => {
  const active = document.activeElement;
  if (!active?.matches(".pause-menu .menu-row, .pause-banner")) return;
  await nextTick();
  if (active.isConnected || !windowShown.value || document.activeElement !== document.body) return;
  if (pauseMenu.open) focusPauseAction();
  else searchEl.value?.focus({ preventScroll: true });
});

function openPauseMenu(e: MouseEvent) {
  const open = !pauseMenu.open;
  closeMenus();
  if (!open) return;
  pauseMenu.open = true;
  const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
  placeMenu(pauseMenu, r.right - 158, r.bottom + 4, ".pause-menu");
  nextTick(focusPauseAction);
}

function navigatePauseMenu(e: KeyboardEvent) {
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === "Escape" || e.key === "Tab") {
    e.preventDefault();
    closeMenus();
    searchEl.value?.focus({ preventScroll: true });
    return;
  }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
  e.preventDefault();
  const items = Array.from(document.querySelectorAll<HTMLButtonElement>(".pause-menu .menu-row"));
  const index = items.indexOf(document.activeElement as HTMLButtonElement);
  const next = e.key === "Home" ? 0 : e.key === "End" ? items.length - 1 :
    index + (e.key === "ArrowDown" ? 1 : -1);
  items[(next + items.length) % items.length]?.focus();
}

function setPause(minutes: number) {
  closeMenus();
  searchEl.value?.focus({ preventScroll: true });
  void api.setCapturePause(minutes).catch(reportFocusError);
}

function switchSmartMenu(open: boolean) {
  smartMenu.value = open;
  fitMenu(clipMenu, ".clip-menu");
  nextTick(() => document.querySelector<HTMLButtonElement>(".clip-menu .menu-row")?.focus());
}

function searchTag(tag: string) {
  query.value = `/note ${tag}`;
  nextTick(() => searchEl.value?.focus());
}

function resetTemplatePreview() {
  templatePreviewGeneration++;
  templatePreviewResult.value = null;
  templatePreviewError.value = "";
  templatePreviewBusy.value = false;
}

function resetDetails() {
  details.value = null;
  noteDraft.value = "";
  resetTemplatePreview();
}

function closeDetails() {
  resetDetails();
  nextTick(() => searchEl.value?.focus({ preventScroll: true }));
}

async function previewSavedTemplate() {
  const clip = details.value;
  if (!clip?.template || !templateDraft.value || templatePreviewBusy.value) return;
  const generation = templatePreviewGeneration;
  templatePreviewBusy.value = true;
  templatePreviewResult.value = null;
  templatePreviewError.value = "";
  try {
    const result = await api.previewTemplate(clip.id);
    if (generation === templatePreviewGeneration) templatePreviewResult.value = result;
  } catch (error) {
    if (generation === templatePreviewGeneration) templatePreviewError.value = String(error);
  } finally {
    if (generation === templatePreviewGeneration) {
      templatePreviewBusy.value = false;
      nextTick(() => {
        if (generation === templatePreviewGeneration) templatePreviewButton.value?.scrollIntoView({ block: "start" });
      });
    }
  }
}

async function editDetails({ id, kind, template }: Clip) {
  closeMenus();
  // Reopening the same row must not reuse the previous dialog's identity.
  const dialog = { id, kind, template };
  details.value = dialog;
  templateDraft.value = !!template;
  resetTemplatePreview();
  noteDraft.value = "";
  detailsError.value = "";
  detailsState.value = "loading";
  nextTick(() => {
    if (details.value === dialog && detailsState.value !== "ready") noteCancel.value?.focus();
  });
  try {
    const note = await api.getNote(id);
    if (details.value !== dialog) return;
    noteDraft.value = note ?? "";
    noteLimit.value = Math.max(120, noteDraft.value.length);
    detailsState.value = "ready";
    nextTick(() => noteInput.value?.focus());
  } catch (error) {
    if (details.value !== dialog) return;
    detailsState.value = "unavailable";
    detailsError.value = String(error);
  }
}

async function saveDetails() {
  const c = details.value;
  if (!c || detailsState.value !== "ready") return;
  detailsState.value = "saving";
  detailsError.value = "";
  noteInput.value?.focus();
  try {
    await api.setDetails(c.id, noteDraft.value, templateDraft.value);
    if (details.value !== c) return;
    closeDetails();
    flash("已保存");
  } catch (error) {
    if (details.value !== c) return;
    detailsState.value = "ready";
    detailsError.value = String(error);
  }
}

async function ignoreSource(name: string) {
  closeMenus();
  try {
    const { settings } = await api.getSettings();
    const apps = settings.ignoredApps ?? [];
    if (!apps.some((app) => app.toLowerCase() === name.toLowerCase())) {
      await api.updateSettings({ ignoredApps: [...apps, name] });
    }
    flash(`已忽略 ${name} 的后续复制`);
  } catch (error) { reportFocusError(error); }
}

// An inline dragend callback cached inside v-for keeps the first row alive.
function endPinDrag() {
  pinDrag.value = null;
}

function dragPin(c: Clip, event: DragEvent) {
  if (!canSortPins.value || !c.pinned || !event.dataTransfer) return;
  pinDrag.value = c.id;
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("application/x-clipferry-pin", String(c.id));
}

async function dropPin(c: Clip) {
  const id = pinDrag.value;
  endPinDrag();
  if (!id || id === c.id || !canSortPins.value || !c.pinned) return;
  const ids = clips.value.filter((row) => row.pinned).map((row) => row.id);
  const from = ids.indexOf(id);
  const to = ids.indexOf(c.id);
  if (from < 0 || to < 0) return;
  ids.splice(from, 1);
  ids.splice(to, 0, id);
  try { await api.reorderPins(ids); }
  catch (error) { reportFocusError(error); void reload(true); }
}

function openClipMenu(c: Clip, e: MouseEvent) {
  e.preventDefault();
  if (picked.value.length) return;
  e.stopPropagation();
  closeMenus();
  clipMenu.clipId = c.id;
  clipMenu.open = true;
  selected.value = Math.max(0, clips.value.findIndex((row) => row.id === c.id));
  if (e.type === "contextmenu") {
    placeMenu(clipMenu, e.clientX + 4, e.clientY + 4, ".clip-menu", true);
  } else {
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
    placeMenu(clipMenu, r.right - 188, r.bottom + 4, ".clip-menu");
  }
  nextTick(() => (document.querySelector(".clip-menu .menu-row") as HTMLButtonElement | null)?.focus());
}

function menuAction(action: "select" | "copy" | "preview" | "open-url" | "favorite" | "pin" | "delete") {
  const c = menuClip.value;
  const url = menuClipUrl.value;
  closeMenus();
  if (!c) return;
  if (action === "select") {
    anchor = c.id;
    picked.value = [c.id];
  } else if (action === "copy") copyOnly(c);
  else if (action === "preview") openPreview(c);
  else if (action === "open-url" && url) void openUrl(url);
  else if (action === "favorite") toggleFav(c);
  else if (action === "pin") togglePin(c);
  else remove(c);
}
async function moveTo(groupId: number | null) {
  if (!moveMenu.clipId) return applyBatch("move", groupId);
  await api.moveClip(moveMenu.clipId, groupId);
  moveMenu.open = false;
}

function move(delta: number) {
  if (!clips.value.length) return;
  centeredTop = null;
  if (!visibleSelection()) {
    // If the old card was removed or scrolled away, resume at a visible row.
    const first = rowAt(offsets.value, scrollTop.value);
    selected.value = Math.min(clips.value.length - 1, first + Number(offsets.value[first] < scrollTop.value));
  } else {
    selected.value = Math.min(clips.value.length - 1, Math.max(0, selected.value + delta));
  }
  browsedId = clips.value[selected.value].id;
  const list = listEl.value;
  if (!list) return;
  const top = offsets.value[selected.value];
  const bottom = offsets.value[selected.value + 1] - cardGap;
  if (top < list.scrollTop) list.scrollTop = top;
  else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
  scrollTop.value = list.scrollTop;
  if (selected.value < 10 && historyOffset.value) void loadMore(true);
  if (selected.value >= clips.value.length - 10) void loadMore();
}

const tabKeys = computed<Array<Scope | number>>(() => ["all", "fav", ...groups.value.map((g) => g.id)]);
function cycleTab(dir: number) {
  const keys = tabKeys.value;
  const cur = scope.value === "group" ? activeGroup.value! : scope.value;
  const next = keys[(keys.indexOf(cur) + dir + keys.length) % keys.length];
  if (next === "all" || next === "fav") selectScope(next);
  else selectScope("group", next as number);
}

function pasteNumbered(index: number) {
  if (!historyOffset.value) return paste(clips.value[index]);
  // The first nine rows may already have left the sliding window. Keep
  // the original filters and guard the entire lookup against repeated keys.
  const seq = loadSeq;
  const menu = menuGeneration;
  return runTransfer(async (generation) => {
    const [clip] = await api.listClips(scope.value, activeGroup.value, query.value, index, 1);
    if (generation !== transferGeneration || seq !== loadSeq || menu !== menuGeneration ||
        !windowShown.value || page.value !== "list" || picked.value.length || previewClip.value ||
        deleteDialog.open || details.value || preserveExplorerRename.value) return;
    if (clip) await (copyMode.value ? api.copyClip(clip.id) : api.pasteClip(clip.id));
  });
}

function spacePreviewsImage(e: KeyboardEvent, clip: Clip) {
  const input = searchEl.value;
  const { active, keyword, pending, clean } = searchState.value;
  if (e.shiftKey || e.altKey || clip.kind !== "image" || !input || pending || clean || tagsOpen.value ||
      !active.some(token => token.canonical === "/img")) return false;
  if (input.selectionStart !== input.selectionEnd) return false;
  return browsedId === clip.id || (active.length === 1 && !keyword && input.selectionEnd === query.value.length);
}

// Decide on release so Alt+Tab, Alt+V, Alt+Left and AltGr never count as a tap.
function cancelAlt() {
  altPending = null;
}

function onKeyUp(e: KeyboardEvent) {
  if (!altPending) return;
  const action = altPending;
  cancelAlt();
  if (e.key !== "Alt" || e.ctrlKey || e.metaKey || e.shiftKey || e.isComposing || e.keyCode === 229 ||
      !windowShown.value || preserveExplorerRename.value) return;
  e.preventDefault();
  if (action === "split" && canSplit.value && !deleteDialog.open && !reviewingDuplicates.value) toggleParts();
}

function onKey(e: KeyboardEvent) {
  if (page.value === "combo") return;
  if (e.key !== "Alt" || !e.repeat) cancelAlt();
  const space = e.key === " " || e.code === "Space";
  const ctrl = e.ctrlKey || e.metaKey;
  // WebView can synthesize a click on a focused button even when a dialog
  // ignores the shortcut. Keep explicit actions such as Shift+Enter below.
  if (e.target instanceof HTMLButtonElement && (space || e.key === "Enter") &&
      (e.repeat || ctrl || e.shiftKey || e.altKey || e.isComposing || e.keyCode === 229)) {
    e.preventDefault();
  }
  if (mcpConfirmation.value) {
    if (e.key === "Escape") {
      e.preventDefault();
      void respondMcpConfirmation(false);
    }
    return;
  }
  if (!windowShown.value) {
    // WebView2 can focus the page just before the prepared input. Redirect
    // focus during keydown so the browser itself inserts the character once.
    if (windows && e.target === document.body && !e.ctrlKey && !e.altKey && !e.metaKey &&
        !e.isComposing && e.keyCode !== 229 && e.key.length === 1) {
      searchEl.value?.focus({ preventScroll: true });
    }
    return;
  }
  // IME confirmation/navigation belongs to the input method, including WebView's 229 fallback.
  if (e.isComposing || e.keyCode === 229 || composingSearch.value) return;
  if (notesOpen.value) {
    if (e.key === "Alt" && windows) e.preventDefault();
    return;
  }
  const key = e.key.toLowerCase();
  const back = e.altKey && !ctrl && !e.shiftKey && e.key === "ArrowLeft";
  if (e.key === "Alt" && !ctrl && !e.shiftKey && !e.getModifierState("AltGraph") && !preserveExplorerRename.value) {
    // An unhandled Alt tap puts WebView2 in system menu mode, swallowing
    // subsequent typing even in the editor. Keep the current control active.
    const split = canSplit.value && !deleteDialog.open && !reviewingDuplicates.value && !transferBusy.value && !ocrBusy.value;
    if (windows || split) {
      if (!e.repeat) altPending = split ? "split" : "ignore";
      e.preventDefault();
    }
    return;
  }
  if (reviewingDuplicates.value) return;
  // Extra modifiers must never turn a system shortcut into paste or deletion.
  if ((e.altKey && !back) || e.getModifierState("AltGraph") || (ctrl && e.shiftKey && key !== "f")) return;
  if (e.repeat && (e.key === "Escape" || (e.key === "Enter" && !editing.value && !showOcr.value) ||
      (ctrl && ["s", "d", "p", "o", "j"].includes(key)))) {
    e.preventDefault();
    return;
  }
  if (e.target === searchEl.value && !space) browsedId = null;
  if (details.value) {
    if (e.key === "Tab") {
      trapDialogTab(e, ".details");
    } else if (e.key === "Escape") {
      closeDetails();
      e.preventDefault();
    }
    return;
  }
  if (deleteDialog.open) {
    if (e.key === "Tab") {
      trapDialogTab(e, ".delete-confirm-modal");
    } else if (e.key === "Escape") {
      cancelDeleteDialog();
      e.preventDefault();
    } else if (e.key === "Enter") {
      // Respect the focused action, especially Cancel.
      if (e.target instanceof HTMLButtonElement && e.target.closest(".delete-modal-actions")) return;
      if (!ctrl && !e.shiftKey && !e.repeat) void confirmDeleteAction();
      e.preventDefault();
    }
    return;
  }
  if (previewClip.value) {
    if (e.key === "Tab" && !ctrl && previewPanel.value) {
      const controls = Array.from(previewPanel.value.querySelectorAll<HTMLElement>("button:enabled, textarea, [role=alert], pre"))
        .filter(el => el.tabIndex >= 0 && el.getClientRects().length &&
          (!el.matches("[role=alert], pre") || el.scrollHeight > el.clientHeight));
      const index = controls.indexOf(document.activeElement as HTMLElement);
      const next = index < 0 ? (e.shiftKey ? controls.length - 1 : 0) : index + (e.shiftKey ? -1 : 1);
      controls[(next + controls.length) % controls.length]?.focus();
      e.preventDefault();
      return;
    }
    // Let the user scroll an error without activating the selected clip or part.
    if (e.key !== "Escape" && e.target instanceof HTMLElement && e.target.matches("[role=alert]")) return;
    if (!editing.value && ctrl && key === "j") {
      if (!e.repeat) locateClip(previewClip.value);
      e.preventDefault();
      return;
    }
    if (canSplit.value && e.key === "F4" && !ctrl && !e.shiftKey && !preserveExplorerRename.value) {
      if (!e.repeat) toggleParts();
      e.preventDefault();
      return;
    }
    if (splitting.value) {
      if (e.key === "Escape") {
        closePreview();
        e.preventDefault();
      } else if (!preserveExplorerRename.value) partsPanel.value?.onKey(e);
      return;
    }
    if (!editing.value && previewClip.value.kind === "text" && !e.shiftKey && !preserveExplorerRename.value) {
      // Hand the first navigation key to the native scroller when the panel opens.
      if (!ctrl && e.target === previewPanel.value &&
          ["PageUp", "PageDown", "Home", "End", "ArrowUp", "ArrowDown"].includes(e.key)) {
        const content = previewContent.value;
        if (content && content.scrollHeight > content.clientHeight) content.focus({ preventScroll: true });
        return;
      }
      if (e.key === "F2" && !ctrl) {
        if (!e.repeat) startEditing();
        e.preventDefault();
        return;
      }
      if (ctrl && key === "o") {
        if (previewUrl.value && !previewBusy.value && !previewError.value) void openUrl(previewUrl.value);
        e.preventDefault();
        return;
      }
    }
    // Ctrl+Enter belongs to OCR text only. While comparing the original,
    // never fall through to pasting the image or activating a focused button.
    if (previewClip.value.kind === "image" && e.ctrlKey && e.key === "Enter") {
      if (showOcr.value && !preserveExplorerRename.value && !e.repeat && !e.altKey && !e.shiftKey) {
        transferOcrResult(true);
      }
      e.preventDefault();
      return;
    }
    if (showOcr.value) {
      if (e.key === "Escape") {
        if (!e.repeat) closePreview();
        e.preventDefault();
      } else if (e.repeat && e.key === "Enter" && e.target instanceof HTMLButtonElement) {
        e.preventDefault();
      }
      return;
    }
    if (e.key === "Escape") {
      if (!e.repeat) closePreview();
      e.preventDefault();
    } else if (e.target instanceof HTMLButtonElement && e.target.closest(".preview-panel") &&
               (e.key === "Enter" || e.key === " ")) {
      // Let a focused preview button perform its own keyboard action.
      if (e.repeat) e.preventDefault();
    } else if (!editing.value && canTriggerDeleteOnKey(e)) {
      if (!e.repeat) requestDelete(previewClip.value, true);
      e.preventDefault();
    } else if (!editing.value && space) {
      if (!e.repeat) closePreview();
      e.preventDefault();
    } else if (!editing.value && e.key === "Enter" && previewClip.value.kind === "image") {
      if (!e.repeat && !ocrBusy.value && !previewBusy.value && !previewError.value && !transferBusy.value) {
        transferFromPreview(!e.shiftKey);
      }
      e.preventDefault();
    } else if (editing.value && e.ctrlKey && e.key === "Enter") {
      if (!e.repeat) savePreview();
      e.preventDefault();
    }
    return;
  }
  if (pauseMenu.open) return navigatePauseMenu(e);
  if (batchMenu.open || sendMenu.open) {
    if (e.key === "Escape") {
      closeMenus();
      e.preventDefault();
      nextTick(() => searchEl.value?.focus());
    }
    return;
  }
  if (moveMenu.open) {
    if (e.key === "Escape") {
      moveMenu.open = false;
      e.preventDefault();
      nextTick(() => searchEl.value?.focus());
    }
    return;
  }
  if (clipMenu.open) {
    if (e.key === "Escape") {
      if (smartMenu.value) {
        switchSmartMenu(false);
        e.preventDefault();
        return;
      }
      clipMenu.open = false;
      e.preventDefault();
      nextTick(() => searchEl.value?.focus());
    } else if (!smartMenu.value && e.key === "Delete" && menuClip.value) {
      requestDelete(menuClip.value, false);
      e.preventDefault();
    }
    return;
  }
  if (groupMenu.open) {
    if (e.key === "Escape") {
      groupMenu.open = false;
      e.preventDefault();
      nextTick(() => searchEl.value?.focus());
    }
    return;
  }
  if (groupEditor.open) {
    if (e.key === "Escape") {
      closeGroupEditor();
      e.preventDefault();
    }
    return;
  }
  if (groupPicker.open) {
    if (e.key === "Escape") {
      groupPicker.open = false;
      e.preventDefault();
      nextTick(() => searchEl.value?.focus());
    }
    return;
  }
  if (page.value === "settings") {
    if (e.key === "Escape") {
      e.preventDefault();
      backToList();
    }
    return;
  }
  // Let the browser scroll history errors and tab between recovery actions.
  if (["Tab", "PageUp", "PageDown", "ArrowUp", "ArrowDown"].includes(e.key) &&
      e.target instanceof HTMLElement && e.target.closest(".list .empty")) return;
  // A held key may outlive the popup and reach freshly loaded rows.
  if (e.repeat && (e.key === "Enter" || e.key === "Escape")) {
    e.preventDefault();
    return;
  }
  // Let the focused button handle activation. Cleanup has its own confirmation keys below.
  if (e.target instanceof HTMLButtonElement && (e.key === "Enter" || space) &&
      !e.target.closest(".clean-banner")) return;
  if (ctrl && key === "f" && !picked.value.length && !preserveExplorerRename.value) {
    e.preventDefault();
    if (e.shiftKey) {
      if (e.repeat) return;
      if (filterBlock.value) flash(filterBlock.value);
      else toggleQuickFilters();
      return;
    }
    quickFiltersOpen.value = false;
    searchEl.value?.focus({ preventScroll: true });
    searchEl.value?.select();
    return;
  }
  if (quickFiltersOpen.value) {
    if (e.key === "Escape") {
      e.preventDefault();
      toggleQuickFilters();
    }
    return;
  }
  if (suggestionsOpen.value && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    movePalette(e.key === "ArrowDown" ? 1 : -1);
    e.preventDefault();
    return;
  }
  if (tagsOpen.value) {
    if ((e.key === "Enter" || e.key === "Tab") && tagSuggestions.value[paletteIndex.value]) {
      pickTag(tagSuggestions.value[paletteIndex.value]);
      e.preventDefault();
      return;
    }
    if (e.key === "Escape") {
      query.value = query.value.slice(0, tagQuery.value?.start ?? query.value.length).trimEnd();
      e.preventDefault();
      return;
    }
  }
  if (paletteOpen.value) {
    if (e.key === "Escape") {
      paletteDismissed.value = true;
      window.clearTimeout(searchTimer);
      void reload();
      e.preventDefault();
      return;
    }
    if (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey)) {
      const item = commandSuggestions.value[paletteIndex.value];
      if (item) {
        pickCommand(item);
        e.preventDefault();
        return;
      }
    }
  }
  if (picked.value.length) {
    const editingSeparator = e.target instanceof HTMLInputElement && e.target !== searchEl.value;
    if (ctrl && key === "a" && !editingSeparator && !batchBusy.value) {
      selectLoaded();
      e.preventDefault();
    } else if (e.key === "Escape") {
      clearSelection();
      e.preventDefault();
    } else if (windows && canTriggerDeleteOnKey(e) && !(e.target instanceof HTMLSelectElement)) {
      e.preventDefault();
      if (e.repeat || batchBusy.value) return;
      if (confirmDelete.value) openBatchMenu("delete");
      else applyBatch("delete");
    }
    return;
  }
  if (searchState.value.clean && !paletteOpen.value) {
    if (ctrl && e.key === "Enter") {
      if (!e.repeat) void executeClean();
      e.preventDefault();
      return;
    }
    if (e.key === "Enter" && !e.shiftKey && !ctrl) {
      e.preventDefault();
      return;
    }
    if (e.key === "Escape") {
      cancelClean();
      e.preventDefault();
      return;
    }
  }
  if (ctrl && key === "z" && latestDelete.value && !query.value) {
    e.preventDefault();
    if (!e.repeat) void undoDelete();
    return;
  }
  const current = visibleSelection();
  if (current && canTriggerDeleteOnKey(e)) {
    if (!e.repeat) requestDelete(current, false);
    e.preventDefault();
    return;
  }
  let handled = true;
  if (e.key === "Escape") query.value ? clearSearch() : hideWindow();
  else if (back && searchOrigin.value) {
    if (!e.repeat) void returnToResults();
  } else if (!ctrl && !e.shiftKey && (e.key === "F2" || e.key === "F4") && current?.kind === "text" &&
             !preserveExplorerRename.value && !transferBusy.value && !resultsPending.value) {
    if (!e.repeat) void openPreview(current, e.key === "F4" ? "split" : "edit");
  } else if (ctrl && key === "j" && current) {
    if (!e.repeat) locateClip(current);
  } else if (e.key === "ArrowDown") move(1);
  else if (e.key === "ArrowUp") move(-1);
  else if (e.key === "PageDown") move(8);
  else if (e.key === "PageUp") move(-8);
  else if (e.key === "Enter" && !ctrl) e.shiftKey ? copyOnly(current) : paste(current);
  else if (e.key === "Tab" && !ctrl && !(e.target instanceof HTMLElement && e.target.closest(".search-wrap, .topbar .actions"))) {
    e.preventDefault();
    cycleTab(e.shiftKey ? -1 : 1);
    return;
  } else if (ctrl && key === "e" && current) {
    if (!e.repeat && !e.altKey && !e.shiftKey) openSendMenu(current, undefined, true);
  } else if (ctrl && key === "p") togglePin(current);
  else if (ctrl && key === "s") toggleFav(current);
  else if (ctrl && key === "d") remove(current);
  else if (ctrl && key === "o") {
    const url = current?.kind === "text" ? extractHttpUrl(current.preview) : null;
    if (url) void openUrl(url);
    else handled = false;
  } else if (
    current &&
    space &&
    (ctrl || !query.value || document.activeElement !== searchEl.value || spacePreviewsImage(e, current))
  ) {
    if (!e.repeat) void openPreview(current);
  } else if (ctrl && !e.altKey && !e.shiftKey && /^[1-9]$/.test(e.key)) {
    if (!e.repeat && !resultsPending.value && clips.value.length) pasteNumbered(Number(e.key) - 1);
  } else handled = false;
  if (handled) e.preventDefault();
}

function onScroll() {
  const list = listEl.value;
  scrollTop.value = list?.scrollTop ?? 0;
  if (centeredTop !== null && Math.abs(scrollTop.value - centeredTop) > 1) centeredTop = null;
  showBackToTop.value = historyOffset.value > 0 || scrollTop.value > 0;
  if (historyOffset.value && scrollTop.value < 420) void loadMore(true);
  else if (list && list.scrollHeight - (list.scrollTop + list.clientHeight) < 420) void loadMore();
  window.clearTimeout(scrollTimer);
  scrollTimer = window.setTimeout(() => saveUi({ scrollTop: historyScroll() }), 200);
}

function backToTop() {
  if (!listEl.value) return;
  resetLocation();
  restoreScroll = 0;
  if (historyOffset.value) void reload();
  else setListScroll(0);
  selected.value = 0;
  showBackToTop.value = false;
  window.clearTimeout(scrollTimer);
  saveUi({ scrollTop: 0 });
  nextTick(() => searchEl.value?.focus());
}

async function respondMcpConfirmation(approved: boolean) {
  const pending = mcpConfirmation.value;
  if (!pending) return;
  mcpConfirmation.value = null;
  try {
    await api.mcpRespondConfirmation(pending.requestId, approved);
    if (approved) flash("已允许本次 MCP 读取");
  } catch (error) {
    flash(`MCP 确认未完成：${String(error)}`);
  }
}

function onHidden() {
  if (mcpConfirmation.value) {
    const pending = mcpConfirmation.value;
    mcpConfirmation.value = null;
    void api.mcpRespondConfirmation(pending.requestId, false).catch(() => {});
  }
  notesOpen.value = false;
  reviewingDuplicates.value = false;
  historyError.value = "";
  browsedId = null;
  composingSearch.value = false;
  searchOrigin.value = null;
  knownTags.value = [];
  sequenceIndex.value = -1;
  resetDetails();
  endGroupDrag();
  endPinDrag();
  clearSelection();
  showPause(0);
  ++visibilityGeneration;
  ++groupGeneration;
  preserveExplorerRename.value = false;
  if (windowShown.value && listEl.value) {
    rememberCard();
    if (query.value) resumeCard = null;
    saveUi({ scrollTop: query.value ? 0 : historyScroll() });
  }
  resultsPending.value = false;
  resetLocation();
  historyOffset.value = 0;
  cancelRead();
  window.clearTimeout(scrollTimer);
  clips.value = [];
  hasMore.value = false;
  cleanSummary.value = null;
  cleanLoading.value = false;
  cleanBusy.value = false;
  deleteDialog.open = false;
  deleteDialog.clip = null;
  deleteDialog.busy = false;
  page.value = "list"; // Unmount settings listeners while the window is hidden.
  scrollTop.value = 0;
  windowShown.value = false;
  ++searchGeneration.value;
  groups.value = [];
  query.value = "";
  showBackToTop.value = false;
  closeMenus();
  paletteDismissed.value = false;
  paletteIndex.value = 0;
  discardPreview();
  groupFilter.value = "";
  moveFilter.value = "";
  // Closed menus no longer render. Refresh their lazy results against the
  // empty lists so the hidden WebView releases the last row and group arrays.
  void menuClipUrl.value;
  void moveClip.value;
  void menuGroup.value;
  void visibleGroups.value;
  void visibleMoveGroups.value;
  notice.value = "";
  window.clearTimeout(noticeTimer);
}

async function hideWindow() {
  try { await api.hideWindow(); }
  catch (error) { reportFocusError(error); }
}

function timeAgo(ms: number) {
  const s = (Date.now() - ms) / 1000;
  if (s < 60) return "刚刚";
  if (s < 3600) return `${Math.floor(s / 60)} 分钟前`;
  if (s < 86400) return `${Math.floor(s / 3600)} 小时前`;
  if (s < 86400 * 7) return `${Math.floor(s / 86400)} 天前`;
  const d = new Date(ms);
  const sameYear = d.getFullYear() === new Date().getFullYear();
  return sameYear ? `${d.getMonth() + 1}月${d.getDate()}日` : `${d.getFullYear()}/${d.getMonth() + 1}/${d.getDate()}`;
}

// Only reuse the localized timestamp. Notes and shortcuts depend on the
// current row and index, and an open panel can cross a time zone change.
const hintDates = new WeakMap<Clip, { ms: number; offset: number; text: string }>();
function hintTime(c: Clip) {
  const date = new Date(c.updatedAt);
  const offset = date.getTimezoneOffset();
  const saved = hintDates.get(c);
  if (saved && saved.ms === c.updatedAt && saved.offset === offset) return saved.text;
  const text = date.toLocaleString("zh-CN");
  hintDates.set(c, { ms: c.updatedAt, offset, text });
  return text;
}

function itemHint(c: Clip, index: number) {
  return [
    `记录于 ${hintTime(c)}`,
    c.kind === "image" ? `${c.width}×${c.height}` : "",
    c.note ?? "",
    c.appName ? `来源应用 ${c.appName}` : "",
    c.source ? `来自 ${c.source}` : "",
    !historyOffset.value && index < 9 ? `Ctrl+${index + 1} 快速${copyMode.value ? "复制" : "粘贴"}` : "",
    c.kind === "text" ? "Space 预览 · F4 拆分 · F2 编辑" : "Space 预览",
    "Ctrl+点击多选 · Shift+点击连选",
  ].filter(Boolean).join(" · ");
}

function notesShown() {
  if (!notesPending) return;
  notesPending = false;
  rememberRelease(releaseVersion);
}

function closeNotes() {
  notesOpen.value = false;
  nextTick(() => {
    if (windowShown.value && page.value === "list") searchEl.value?.focus({ preventScroll: true });
  });
}

function openCombo() {
  if (!windows || transferBusy.value || sequencing.value) return;
  clearSelection();
  closeMenus();
  rememberCard();
  restoreScroll = historyScroll();
  cancelRead();
  clips.value = [];
  hasMore.value = false;
  page.value = "combo";
}

function openSettings(about = false) {
  clearSelection();
  closeMenus();
  focusAbout.value = about;
  cancelRead();
  rememberCard();
  restoreScroll = historyScroll();
  resetLocation();
  clips.value = [];
  hasMore.value = false;
  page.value = "settings";
}
function backToList() {
  focusAbout.value = false;
  page.value = "list";
  nextTick(() => {
    void reload();
    searchEl.value?.focus();
  });
}

async function onShown(renameSafeMode = false) {
  if (windowShown.value && notesOpen.value && !renameSafeMode) return;
  // A normal show can already have received text in the prepared input.
  // Keep that same DOM node (including its IME composition and caret).
  if (windowShown.value || renameSafeMode) onHidden();
  refreshUndo();
  const generation = ++visibilityGeneration;
  ++transferGeneration;
  transferBusy.value = false;
  windowShown.value = true;
  resultsPending.value = true;
  preserveExplorerRename.value = renameSafeMode;
  if (notesPending && !renameSafeMode && !query.value && !composingSearch.value && !pendingFocusError && page.value === "list") {
    notesOpen.value = true;
  }
  if (pendingFocusError) { flash(pendingFocusError); pendingFocusError = ""; }
  if (!renameSafeMode && !notesOpen.value) nextTick(() => {
    if (windowShown.value && generation === visibilityGeneration) searchEl.value?.focus();
  });
  const ui = loadUi();
  restoreScroll = query.value ? 0 : ui.scrollTop;
  if (query.value) resumeCard = null;
  selected.value = 0;
  // Restore the saved ID immediately. Fresh groups correct a deleted group below.
  restoring = true;
  scope.value = ui.scope;
  activeGroup.value = ui.scope === "group" ? ui.groupId : null;
  await nextTick();
  restoring = false;
  if (!windowShown.value || generation !== visibilityGeneration) return;
  window.clearTimeout(searchTimer);
  try {
    await Promise.all([reloadGroups(), paletteOpen.value ? undefined : reload(), refreshPause()]);
  } catch (error) {
    if (windowShown.value && generation === visibilityGeneration) flash(`读取状态失败：${error}`);
  }
}

function preventNativeContextMenu(event: MouseEvent) {
  event.preventDefault();
}

const unlisteners: UnlistenFn[] = [];
let listening = true;

function stopListening() {
  listening = false;
  window.removeEventListener("keydown", onKey);
  window.removeEventListener("keyup", onKeyUp);
  window.removeEventListener("blur", cancelAlt);
  window.removeEventListener("pointerdown", cancelAlt, true);
  window.removeEventListener("click", closeMenus);
  document.removeEventListener("contextmenu", preventNativeContextMenu);
  for (const off of unlisteners.splice(0)) off();
}

async function subscribe<T>(event: string, handler: EventCallback<T>) {
  const off = await listen<T>(event, (e) => {
    if (listening) handler(e);
  });
  // A sibling can fail or the component can disappear while IPC is pending.
  if (listening) unlisteners.push(off);
  else off();
}

onMounted(async () => {
  const initialGeneration = visibilityGeneration;
  window.addEventListener("keydown", onKey);
  window.addEventListener("keyup", onKeyUp);
  window.addEventListener("blur", cancelAlt);
  window.addEventListener("pointerdown", cancelAlt, true);
  window.addEventListener("click", closeMenus);
  if (import.meta.env.PROD) document.addEventListener("contextmenu", preventNativeContextMenu);
  try {
    await Promise.all([
      subscribe("window-hidden", onHidden),
      subscribe<boolean>("window-shown", (e) => onShown(e.payload ?? false)),
      subscribe<string | null>("clips-changed", (e) => historyChanged(e.payload)),
      subscribe("groups-changed", () => { if (windowShown.value) void reloadGroups(); }),
      subscribe<boolean>("rename-safe-mode-changed", (e) => { preserveExplorerRename.value = e.payload; }),
      subscribe<string>("focus-error", (e) => reportFocusError(e.payload)),
      subscribe("open-about", () => openSettings(true)),
      subscribe("settings-changed", syncSettings),
      subscribe<string>("lan-sync-error", (e) => { if (windowShown.value) flash(`自动发送失败：${e.payload}`); }),
      subscribe<number>("capture-paused-changed", (e) => { if (windowShown.value) showPause(e.payload); }),
      subscribe("sequence-next", () => pasteNext()),
    ]);
  } catch (error) {
    if (listening) {
      stopListening();
      if (windowShown.value) onHidden();
      console.error("监听窗口事件失败", error);
    }
    return;
  }
  if (!listening) return;
  const [visible, rename] = await Promise.all([api.isMainVisible(), api.getRenameSafeMode()]);
  if (!listening) return;
  // Startup is a fallback for a show that happened before we subscribed.
  // Replaying it after a show/hide event resets the live query and focus.
  if (initialGeneration === visibilityGeneration && (visible || rename)) await onShown(rename);
  if (listening) await syncSettings();
});

let settingsRead = 0;
async function syncSettings() {
  const read = ++settingsRead;
  const view = await loadAppearanceSettings().catch((error) => {
    if (read === settingsRead && windowShown.value) flash(`读取设置失败：${error}`);
  });
  if (!view || read !== settingsRead) return;
  const { settings, hotkeys } = view;
  mac.value = settings.macSimulatedPaste !== undefined;
  captureHint.value = !mac.value ? ""
    : settings.ignoredApps.length ? "当前无法识别复制来源。设置了忽略应用时，拾贴会停止记录。"
    : !settings.macLocalCapture ? "如需保存复制的内容，请在设置的「隐私」中开启「在本机记录 macOS 剪贴板」。"
    : view.macClipboardAccess !== "allowed" ? "请到设置的「隐私」中检查剪贴板读取权限。"
    : "";
  copyMode.value = settings.linuxLocalCapture !== undefined || settings.macSimulatedPaste === false;
  hotkey.value = settings.hotkeyEnabled ? hotkeys.find((h) => h.id === settings.hotkey)?.label ?? "" : "";
  const nextDensity = settings.density ?? "standard";
  if (page.value === "settings" && density.value !== nextDensity) {
    restoreScroll = Math.floor(restoreScroll / slotLimit.value) * slotLimits[nextDensity];
  }
  if (density.value !== nextDensity) {
    const old = offsets.value;
    density.value = nextDensity;
    resizeCards(old);
  }
  pinnedWindow.value = settings.keepOnBlur;
  confirmDelete.value = settings.confirmDelete ?? true;
  mcpEnabled.value = view.mcpSupported && settings.mcpEnabled;
}

onUnmounted(() => {
  stopListening();
  ++visibilityGeneration;
  cancelRead();
  window.clearTimeout(noticeTimer);
  window.clearTimeout(searchTimer);
  window.clearTimeout(scrollTimer);
  window.clearTimeout(undoTimer);
  listResize.disconnect();
});
</script>

<template>
  <div v-if="windows || windowShown" class="shell" :class="[density, { preparing: !windowShown }]" :style="{ '--slot-limit': slotLimit + 'px', '--card-gap': cardGap + 'px' }">
    <ReleaseNotes v-if="notesOpen" @shown="notesShown" @close="closeNotes" />
    <PasteCombo v-if="page === 'combo'" @back="backToList" />
    <SettingsView :focus-about="focusAbout" v-else-if="page === 'settings'" @back="backToList" @dedup="reviewingDuplicates = true" @notes="notesOpen = true" />

    <template v-else>
      <header v-if="windowShown" class="topbar" @mousedown.self.left="startWindowDrag">
        <nav class="tabs" aria-label="剪贴板视图">
          <button class="tab primary-tab" :class="{ active: scope === 'all' }" aria-label="剪贴板" title="拾贴 ClipFerry · 剪贴板" :aria-current="scope === 'all' ? 'page' : undefined" @click="selectScope('all')"><img src="/brand/clipferry.svg" alt="" draggable="false" /><span>剪贴板</span></button>
          <button class="tab primary-tab" :class="{ active: scope === 'fav' }" aria-label="收藏" title="收藏" :aria-current="scope === 'fav' ? 'page' : undefined" @click="selectScope('fav')"><ClipIcon name="star" /><span>收藏</span></button>
          <span class="tab-sep"></span>
          <button class="tab group-trigger" :class="{ active: scope === 'group', open: groupPicker.open }" :title="scope === 'group' ? groupName(activeGroup) ?? '分组' : `查看分组（${groups.length}）`" aria-label="选择分组" :aria-current="scope === 'group' ? 'page' : undefined" :aria-expanded="groupPicker.open" @click="openGroupPicker">
            <ClipIcon name="folder" /><span class="group-trigger-name">{{ scope === 'group' ? groupName(activeGroup) ?? '分组' : '分组' }}</span><ClipIcon name="chevron-down" class="group-trigger-chevron" />
          </button>
        </nav>
        <div class="spacer" @mousedown.left="startWindowDrag"></div>
        <div class="actions">
          <button class="icon-btn" :class="{ on: paused }" :title="paused ? '调整暂停时间' : '暂停记录'" :aria-label="paused ? '调整暂停时间' : '暂停记录'"
            aria-haspopup="menu" :aria-controls="pauseMenu.open ? 'pause-menu' : undefined" :aria-expanded="pauseMenu.open" @click.stop="openPauseMenu">
            <ClipIcon name="pause" />
          </button>
          <button
            class="icon-btn"
            :class="{ on: pinnedWindow }"
            :title="pinnedWindow ? '已固定（失焦不隐藏）' : '固定窗口'"
            :aria-label="pinnedWindow ? '取消固定窗口' : '固定窗口'"
            :aria-pressed="pinnedWindow ? 'true' : 'false'"
            @click="togglePinnedWindow"
          >
            <ClipIcon name="pin" />
          </button>
          <button class="icon-btn settings-btn" title="设置" aria-label="设置" @click="openSettings()"><ClipIcon name="settings" /><span v-if="newerVersion" class="update-dot" aria-label="有新版本"></span></button>
          <button class="icon-btn" title="隐藏 (Esc)" aria-label="隐藏窗口" @click="hideWindow"><ClipIcon name="close" /></button>
        </div>
      </header>

      <div class="search-wrap" @click.stop="quickFiltersOpen && toggleQuickFilters()">
        <div class="search">
          <button v-if="searchOrigin && !picked.length" type="button" class="return-results"
            title="返回搜索结果 (Alt+←)" aria-label="返回搜索结果" @click="returnToResults">
            <ClipIcon name="back" />返回搜索结果
          </button>
          <ClipIcon v-else-if="windowShown" name="search" />
          <input
            ref="searchEl"
            :key="`search-${searchGeneration}`"
            :disabled="preserveExplorerRename"
            v-model="query"
            placeholder="搜索内容或备注，输入 / 筛选…" title='空格组合关键词，-排除，双引号匹配短语，=精确匹配'
            spellcheck="false"
            role="combobox"
            aria-label="搜索内容或备注"
            aria-autocomplete="list"
            :aria-expanded="suggestionsOpen"
            :aria-controls="suggestionsOpen ? 'search-suggestions' : undefined"
            :aria-activedescendant="suggestionsOpen ? `search-option-${paletteIndex}` : undefined"
            @compositionstart="composingSearch = true"
            @compositionend="composingSearch = false"
            @pointerdown="browsedId = null"
            @focus="searchFocused = true; quickFiltersOpen = false"
            @blur="searchFocused = false"
          />
          <span v-if="windowShown && resultCountLabel" class="search-count" aria-live="polite">{{ resultCountLabel }}</span>
          <button v-if="windowShown && query" class="icon-btn clear" title="清除" aria-label="清除搜索" @click="clearSearch"><ClipIcon name="close" /></button>
          <button v-if="showBackToTop && clips.length" class="icon-btn back-to-top" type="button"
            title="回到顶部" aria-label="回到列表顶部" @click="backToTop"><ClipIcon name="back-to-top" /></button>
          <button v-if="windows && windowShown && !picked.length && !query && !preserveExplorerRename"
            class="filter-trigger combo-trigger" title="粘贴 Combo" aria-label="粘贴 Combo"
            :disabled="transferBusy" @click.stop="openCombo">Combo</button>
          <button v-if="windowShown" type="button" class="filter-trigger"
            aria-label="快速筛选" aria-haspopup="dialog" aria-keyshortcuts="Control+Shift+F"
            :aria-expanded="quickFiltersOpen" :aria-controls="quickFiltersOpen ? 'quick-filters' : undefined"
            :disabled="!!filterBlock" :title="filterBlock || '快速筛选 (Ctrl+Shift+F)'"
            @pointerdown.prevent @click.stop="toggleQuickFilters">
            <ClipIcon name="filter" />筛选
          </button>
          <QuickFilters v-if="quickFiltersOpen" :query="query" :state="searchState" @apply="applyQuickFilter" />
        </div>

        <div v-if="windowShown && searchState.active.length" class="active-filters" aria-label="已启用的筛选指令">
          <span v-for="(token, idx) in searchState.active" :key="`${token.start}-${idx}`" class="filter-chip"
            :title="token.canonical === '/img' ? token.raw + ' · 选图后按 Space 预览，Shift+Space 输入空格' : token.raw">
            <ClipIcon :name="token.icon" class="tiny" />
            <span>{{ token.label }}</span>
            <button
              type="button"
              class="filter-chip-remove"
              :title="`移除 ${token.raw}`"
              :aria-label="`移除 ${token.raw}`"
              @click="removeFilterChip(token)"
            >
              <ClipIcon name="close" />
            </button>
          </span>
        </div>

        <div
          v-if="tagsOpen"
          ref="paletteEl"
          id="search-suggestions"
          class="menu-surface command-palette tag-palette"
          role="listbox"
          aria-label="标签建议"
        >
          <div class="palette-head"><span>标签</span><span class="palette-tip">来自已加载的记录</span></div>
          <button
            v-for="(tag, idx) in tagSuggestions"
            :key="tag"
            :id="`search-option-${idx}`"
            tabindex="-1"
            :title="tag"
            type="button"
            class="menu-row palette-row"
            :class="{ active: idx === paletteIndex }"
            role="option"
            :aria-selected="idx === paletteIndex"
            @mousemove="paletteIndex = idx"
            @mousedown.prevent="pickTag(tag)"
          >
            <ClipIcon name="file-text" />
            <code class="palette-cmd menu-text">{{ tag }}</code>
          </button>
        </div>

        <div
          v-else-if="suggestionsOpen"
          ref="paletteEl"
          id="search-suggestions"
          class="menu-surface command-palette"
          role="listbox"
          aria-label="搜索指令"
        >
          <div class="palette-head">
            <span>搜索指令</span>
            <span class="palette-tip">Tab / Enter 补全 · // 转义字面搜索</span>
          </div>
          <button
            v-for="(item, idx) in commandSuggestions"
            :key="item.cmd"
            :id="`search-option-${idx}`"
            tabindex="-1"
            type="button"
            class="menu-row palette-row"
            :class="{ active: idx === paletteIndex }"
            role="option"
            :aria-selected="idx === paletteIndex"
            @mousemove="paletteIndex = idx"
            @mousedown.prevent="pickCommand(item)"
          >
            <ClipIcon :name="item.icon" />
            <code class="palette-cmd">{{ item.cmd }}</code>
            <span class="palette-desc">{{ item.description }}</span>
          </button>
        </div>
      </div>

      <div v-if="pauseMenu.open" id="pause-menu" role="menu" aria-label="暂停记录" class="menu menu-surface pause-menu"
        :style="{ left: pauseMenu.x + 'px', top: pauseMenu.y + 'px' }" @click.stop>
        <button v-if="paused" role="menuitem" tabindex="-1" class="menu-row" @click="setPause(0)"><ClipIcon name="play" />恢复记录</button>
        <button v-if="paused !== -2" role="menuitem" tabindex="-1" class="menu-row" @click="setPause(-2)">忽略下一次复制</button>
        <button v-for="minutes in [5, 15, 30, 60]" :key="minutes" role="menuitem" tabindex="-1" class="menu-row" @click="setPause(minutes)">暂停 {{ minutes }} 分钟</button>
        <button role="menuitem" tabindex="-1" class="menu-row" @click="setPause(-1)">暂停至手动恢复</button>
      </div>
      <button v-if="paused === -2" class="pause-banner" @click="setPause(0)"><ClipIcon name="pause" />将忽略下一次复制 · 点击取消</button>
      <button v-else-if="paused" class="pause-banner" @click="setPause(0)">
        <ClipIcon name="play" /> 记录已暂停<span v-if="paused > 0">至 {{ new Date(paused).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }) }}</span> · 点击继续
      </button>
      <div v-if="picked.length" class="batch" role="group" aria-label="多选操作">
        <template v-if="sequencing">
          <span>顺序粘贴 {{ sequenceIndex + 1 }} / {{ picked.length }}</span>
          <button :disabled="transferBusy" @click="pasteNext()">粘贴下一条 {{ hotkey }}</button>
        </template>
        <template v-else>
          <span>已选 {{ picked.length }}</span>
          <button ref="batchButton" :disabled="batchBusy" :aria-expanded="batchMenu.open" @click.stop="openBatchMenu('actions')">批量操作</button>
          <button :disabled="picked.length < 2 || transferBusy || sendBusy" title="反转选择顺序" @click="picked = picked.slice().reverse()">反序</button>
          <button v-if="windows" :disabled="picked.length < 2 || transferBusy || sendBusy" @click="pasteNext(true)">顺序粘贴</button>
          <button v-if="mcpEnabled" :disabled="!mcpSelectionReady || transferBusy || sendBusy" title="只提供手选文本引用，客户端读取前仍需确认" @click="publishMcpSelection">提供给本机 MCP</button>
        </template>
        <button class="icon-btn sm" title="取消多选 (Esc)" @click="clearSelection"><ClipIcon name="close" /></button>
        <div v-if="!sequencing && canMerge" class="merge">
          <select v-model="separator" aria-label="分隔符">
            <option :value="'\n'">换行</option><option value=" ">空格</option><option value=",">逗号</option>
            <option value="">无分隔</option><option value="custom">自定义</option>
          </select>
          <input v-if="separator === 'custom'" v-model="customSeparator" maxlength="64" placeholder="分隔符" />
          <button :disabled="transferBusy || sendBusy" @click="mergePicked">合并复制</button>
        </div>
      </div>
      <div v-if="windowShown && searchState.clean && !paletteOpen" class="clean-banner" :class="{ empty: cleanSummary && cleanSummary.count === 0 }" role="region" aria-label="批量清理确认">
        <div class="clean-banner-info">
          <ClipIcon name="trash" class="tiny" />
          <span v-if="cleanLoading && !cleanSummary">正在统计待清理条目…</span>
          <span v-else-if="cleanSummary && cleanSummary.count > 0">
            将永久删除 <strong>{{ cleanSummary.count }}</strong> 条记录（<template v-if="cleanSummary.imageCount > 0">含 {{ cleanSummary.imageCount }} 张图片，</template>释放 {{ formatBytes(cleanSummary.totalBytes) }}）<template v-if="cleanSummary.protectedCount > 0"> · 已保留 {{ cleanSummary.protectedCount }} 条收藏/置顶/分组</template><template v-else> · 已保护收藏/置顶/分组</template>
          </span>
          <span v-else-if="cleanSummary">
            没有可清理的普通记录<template v-if="cleanSummary.protectedCount > 0">（匹配到的 {{ cleanSummary.protectedCount }} 条均为收藏/置顶/分组，已受保护）</template>
          </span>
        </div>
        <div class="clean-banner-actions">
          <button type="button" class="clean-cancel" :disabled="cleanBusy" @click="cancelClean">取消</button>
          <button
            v-if="cleanSummary && cleanSummary.count > 0"
            type="button"
            class="clean-confirm"
            :disabled="cleanBusy || cleanLoading"
            title="确认清理 (Ctrl+Enter)"
            @click="executeClean"
          >
            {{ cleanBusy ? '清理中…' : '确认清理 (Ctrl+Enter)' }}
          </button>
        </div>
      </div>
      <div v-if="windowShown && latestDelete" class="notice-banner undo" role="status">
        已删除 {{ latestDelete.count }} 条记录
        <button @click="undoDelete" title="撤销最近一次删除 (Ctrl+Z)">撤销 · 5 秒内</button>
      </div>
      <div v-if="windowShown && notice" class="notice-banner" role="status">{{ notice }}</div>
      <div v-else-if="windowShown && transferBusy" class="notice-banner" role="status">正在准备内容…</div>
      <div v-else-if="preserveExplorerRename" class="notice-banner" role="status">资源管理器正在重命名，点击记录粘贴；键盘仍由资源管理器接收</div>

      <ul v-if="windowShown" ref="listEl" class="list" @scroll="onScroll">
        <!-- Keep the scroll range stable until new card measurements and the
             scroll anchor can be applied together, even at the very end. -->
        <li v-if="clips.length" aria-hidden="true" :style="{ height: `${listHeight}px` }"></li>
        <li
          v-for="{ c, i } in visibleClips"
          :key="c.id"
          :data-id="c.id"
          :style="{ top: `${offsets[i]}px` }"
          class="item"
          :class="{ 'text-card': isTextCard(c), selected: picked.length ? picked.includes(c.id) : i === selected, pinned: c.pinned, located: !picked.length && c.id === locatedId }"
          :title="itemHint(c, i)"
          @mousemove="selected = i; browsedId = c.id"
          @click.capture="dismissMenuBeforeItemClick"
          @click="chooseClip(c, $event)"
          :draggable="canSortPins && c.pinned"
          @dragstart="dragPin(c, $event)"
          @dragover="pinDrag && c.pinned && $event.preventDefault()"
          @drop.prevent="dropPin(c)"
          @dragend="endPinDrag"
          @contextmenu="openClipMenu(c, $event)"
        >
          <div class="body" :class="{ 'image-body': c.kind === 'image' && c.thumb, annotated: c.note || c.template }">
            <img v-if="c.kind === 'image' && c.thumb" class="thumb" :src="convertFileSrc(c.thumb)" :alt="c.source ? `${c.source} 的缩略图` : '剪贴板图片缩略图'" width="76" height="76" loading="lazy" draggable="false" />
            <div v-if="c.kind === 'image'" class="image-summary">
              <div v-if="c.note" class="note" :title="c.note">
                <HighlightText :text="c.note" :pattern="activeKeyword" :tags="!picked.length" @tag="searchTag" />
              </div>
              <span class="image-name" :title="c.source || '剪贴板图片'">
                <HighlightText :text="c.source || '剪贴板图片'" :pattern="activeKeyword" />
              </span>
              <span v-if="c.width && c.height" class="image-dimensions">{{ c.width }} × {{ c.height }}</span>
            </div>
            <div v-else-if="c.note || c.template" class="note" :title="c.note">
              <span v-if="c.template">模板</span>
              <HighlightText v-if="c.note" :text="c.note" :pattern="activeKeyword" :tags="!picked.length" @tag="searchTag" />
            </div>
            <div v-if="c.kind === 'text' && c.masked" class="text masked"><ClipIcon name="eye" />{{ c.preview }}</div>
            <div v-else-if="c.color" class="hex-preview"><span class="hex-swatch"><span :style="{ background: c.color }"></span></span><code>{{ c.preview }}</code></div>
            <div v-else-if="c.kind === 'text'" class="text"><HighlightText :text="c.preview" :pattern="activeKeyword" /><span v-if="c.truncated" class="more">…</span></div>
            <div class="item-footer">
              <div class="meta">
                <strong v-if="picked.includes(c.id)" class="pick-number">{{ picked.indexOf(c.id) + 1 }}</strong>
                <span v-else-if="!picked.length && !historyOffset && i < 9" class="shortcut-badge" aria-hidden="true">{{ i + 1 }}</span>
                <span v-if="!picked.length && c.id === locatedId" class="meta-flag location-flag"><ClipIcon name="locate" class="tiny" />已定位</span>
                <span v-if="c.hasOcr" class="meta-flag ocr-flag" title="已保存图片文字，按空格查看">OCR</span>
                <span v-if="showSize">{{ formatBytes(c.size) }}</span>
                <span v-if="showFrequency">{{ c.useCount }} 次</span>
                <span class="meta-time">{{ timeAgo(c.updatedAt) }}</span>
                <span class="meta-dot" aria-hidden="true">·</span>
                <span v-if="c.appName" class="app-name" :title="c.appName">{{ c.appName }}</span>
                <span v-else class="meta-type"><ClipIcon :name="c.kind === 'image' ? 'image' : 'file-text'" class="tiny" />{{ c.kind === 'image' ? '图片' : '文本' }}</span>
                <span v-if="c.pinned" class="meta-flag pin-flag" :title="canSortPins ? '拖动卡片调整置顶顺序' : '置顶'"><ClipIcon name="pin" class="tiny" />置顶</span>
                <span v-if="scope !== 'group' && clipGroups(c)" class="meta-flag group-flag" :title="clipGroups(c)"><ClipIcon name="folder" class="tiny" /><span class="group-label">{{ clipGroups(c) }}</span></span>
              </div>
              <div v-if="!picked.length" class="ops">
                <button v-if="!fullHistory" class="icon-btn sm" title="定位到历史记录 (Ctrl+J)" aria-label="定位到历史记录" @click.stop="locateClip(c)"><ClipIcon name="locate" /></button>
                <button class="icon-btn sm" :title="c.kind === 'image' ? '查看大图 (Space)' : '查看全文 / 编辑 (Space)'" :aria-label="c.kind === 'image' ? '查看大图 (Space)' : '查看全文 / 编辑 (Space)'" @click.stop="openPreview(c)"><ClipIcon name="eye" /></button>
                <button
                  class="icon-btn sm star-op"
                  :class="{ active: c.favorite }"
                  :title="c.favorite ? '取消收藏 (Ctrl+S)' : '收藏 (Ctrl+S)'"
                  :aria-label="c.favorite ? '取消收藏' : '收藏'"
                  :aria-pressed="c.favorite"
                  @click.stop="toggleFav(c)"
                >
                  <ClipIcon :name="c.favorite ? 'star-fill' : 'star'" />
                </button>
                <button class="icon-btn sm more-op" title="更多操作 · 也可右键条目" aria-label="更多操作" @click.stop="openClipMenu(c, $event)"><ClipIcon name="more" /></button>
              </div>
            </div>
          </div>
        </li>
        <EmptyHistory v-if="!clips.length" :capture-hint="captureHint" :scope="scope" :searching="!!query.trim()" :paused="paused"
          :loading="resultsPending" :choosing="paletteOpen" :cleaning="searchState.clean"
          :filtered="!!searchState.active.length" :error="historyError"
          @retry="recoverSearch('retry')" @all="recoverSearch('all')" @clear="recoverSearch('clear')" />
      </ul>
    </template>

    <div v-if="groupPicker.open" class="menu menu-surface group-picker" :style="{ left: groupPicker.x + 'px', top: groupPicker.y + 'px' }" @click.stop>
      <div class="menu-label group-picker-head">分组 <span>{{ groups.length }}</span></div>
      <div v-if="groups.length >= 7" class="menu-search"><ClipIcon name="search" /><input ref="groupPickerSearchEl" v-model="groupFilter" aria-label="搜索分组" placeholder="查找分组…" spellcheck="false" /></div>
      <div class="group-picker-scroll" @dragover.prevent>
        <div v-for="{ group: g, index: i } in visibleGroups" :key="g.id" class="group-picker-row" :class="{ active: scope === 'group' && activeGroup === g.id }" :draggable="!groupFilter" :title="groupFilter ? g.name : `${g.name} · 拖动排序`" @dragstart="onDragStart(i, $event)" @dragend="endGroupDrag" @drop.prevent="onDrop(i)" @contextmenu="openGroupMenu(g, $event)">
          <button class="group-picker-name" :aria-label="`打开分组 ${g.name}`" :title="g.name" @click.stop="chooseGroup(g.id)"><ClipIcon name="folder" /><span>{{ g.name }}</span></button>
          <button class="group-picker-more" :aria-label="`管理分组 ${g.name}`" :title="`管理 ${g.name}`" @click.stop="openGroupMenu(g, $event)"><ClipIcon name="more" /></button>
        </div>
        <p v-if="!groups.length" class="group-picker-empty">还没有分组</p>
        <p v-else-if="!visibleGroups.length" class="group-picker-empty">没有匹配的分组</p>
      </div>
      <div class="menu-divider"></div>
      <button class="menu-row group-picker-add" @click.stop="openNewGroup($event)"><ClipIcon name="folder-plus" /><span class="menu-text">新建分组</span></button>
    </div>

    <div v-if="batchMenu.open && picked.length" class="menu menu-surface batch-menu" :style="{ left: batchMenu.x + 'px', top: batchMenu.y + 'px' }" @click.stop>
      <div v-if="batchMenu.confirming" class="group-confirm">
        <p>删除所选 {{ picked.length }} 条记录？包含选中的收藏、置顶和分组记录，5 秒内可撤销。</p>
        <div class="group-confirm-actions">
          <button class="group-cancel" @click="closeMenus">取消</button>
          <button class="group-delete-confirm" @click="applyBatch('delete')">确认删除</button>
        </div>
      </div>
      <template v-else>
        <button class="menu-row" @click="selectLoaded()">全选已加载的 {{ clips.length }} 条<span class="menu-shortcut">Ctrl+A</span></button>
        <button class="menu-row" @click="selectLoaded(true)">反选已加载记录</button>
        <div class="menu-divider"></div>
        <button class="menu-row" @click="applyBatch('favorite')"><ClipIcon name="star" />全部收藏</button>
        <button class="menu-row" @click="applyBatch('unfavorite')"><ClipIcon name="star" />取消收藏</button>
        <button class="menu-row" @click="applyBatch('pin')"><ClipIcon name="pin" />全部置顶</button>
        <button class="menu-row" @click="applyBatch('unpin')"><ClipIcon name="pin" />取消置顶</button>
        <button class="menu-row" @click="openMoveMenu(null, $event)"><ClipIcon name="folder" />移动到分组<ClipIcon name="chevron" class="menu-chevron" /></button>
        <button class="menu-row" @click="openSendMenu(null, $event)"><ClipIcon name="send" />发送到设备<ClipIcon name="chevron" class="menu-chevron" /></button>
        <button v-if="canMerge" class="menu-row" @click="saveSelection()"><ClipIcon name="download" />导出为 TXT</button>
        <div class="menu-divider"></div>
        <button class="menu-row danger" @click="openBatchMenu('delete')"><ClipIcon name="trash" />批量删除</button>
      </template>
    </div>

    <div v-if="clipMenu.open && menuClip" class="menu menu-surface clip-menu" :style="{ left: clipMenu.x + 'px', top: clipMenu.y + 'px' }" @click.stop>
      <template v-if="smartMenu">
        <button class="menu-row" @click="switchSmartMenu(false)"><ClipIcon name="back" />{{ copyMode ? "智能复制" : "智能粘贴" }}</button>
        <div class="menu-divider"></div>
        <button v-for="(transform, label) in textActions" :key="label" class="menu-row" @click="smartPaste(transform)">{{ label }}</button>
      </template>
      <template v-else>
        <button class="menu-row" @click="menuAction('copy')"><ClipIcon name="copy" /><span class="menu-text">仅复制</span><span class="menu-shortcut">Shift+Enter</span></button>
        <button class="menu-row" @click="locateClip(menuClip)"><ClipIcon name="locate" /><span class="menu-text">定位到历史记录</span><span class="menu-shortcut">Ctrl+J</span></button>
        <button v-if="windows" class="menu-row" @click="requestDelete(menuClip, false, true); closeMenus()"><ClipIcon name="clipboard" />粘贴并删除</button>
        <button class="menu-row" @click="editDetails(menuClip)"><ClipIcon name="edit" />{{ menuClip.kind === 'text' ? '备注与模板' : '编辑备注' }}</button>
        <button v-if="windows && menuClip.kind === 'text'" class="menu-row" @click="pasteTextFile(menuClip)"><ClipIcon name="file-text" />粘贴为 TXT 文件</button>
        <button v-if="windows && menuClip.appName" class="menu-row" :title="menuClip.appName" @click="ignoreSource(menuClip.appName)"><ClipIcon name="pause" /><span class="menu-text">忽略来自 {{ menuClip.appName }} 的复制</span></button>
        <button v-if="windows && menuClip.kind === 'image'" class="menu-row" @click="ocrAndPasteImage(menuClip)"><ClipIcon name="file-text" />识别并粘贴为文字</button>
        <button v-if="menuClip.kind === 'image'" class="menu-row" @click="saveSelection(menuClip)"><ClipIcon name="download" />另存为 PNG</button>
        <button v-if="menuClip.kind === 'text'" class="menu-row" @click="switchSmartMenu(true)"><ClipIcon name="clipboard" />{{ copyMode ? "智能复制" : "智能粘贴" }}<ClipIcon name="chevron" class="menu-chevron" /></button>
        <button v-if="!searchState.clean" class="menu-row" @click="menuAction('select')"><ClipIcon name="check" />多选<span class="menu-shortcut">Ctrl+点击</span></button>
        <button class="menu-row" @click="menuAction('preview')"><ClipIcon name="eye" /><span class="menu-text">{{ menuClip.kind === 'image' ? '查看大图' : '查看 / 编辑' }}</span><span class="menu-shortcut">Space</span></button>
        <button v-if="menuClipUrl" class="menu-row" :title="menuClipUrl" @click="menuAction('open-url')"><ClipIcon name="external-link" /><span class="menu-text">打开链接</span><span class="menu-shortcut">Ctrl+O</span></button>
        <div class="menu-divider"></div>
        <button class="menu-row" @click="openSendMenu(menuClip, $event)"><ClipIcon name="send" /><span class="menu-text">发送到设备</span><ClipIcon name="chevron" class="menu-chevron" /></button>
        <button class="menu-row" @click="openSendMenu(menuClip, $event, true)"><ClipIcon name="send" /><span class="menu-text">发送到上次设备</span><span class="menu-shortcut">Ctrl+E</span></button>
        <button class="menu-row" @click="openMoveMenu(menuClip, $event)"><ClipIcon name="folder" /><span class="menu-text">移动到分组</span><ClipIcon name="chevron" class="menu-chevron" /></button>
        <div class="menu-divider"></div>
        <button class="menu-row" @click="menuAction('favorite')"><ClipIcon :name="menuClip.favorite ? 'star-fill' : 'star'" /><span class="menu-text">{{ menuClip.favorite ? '取消收藏' : '收藏' }}</span></button>
        <button class="menu-row" @click="menuAction('pin')"><ClipIcon name="pin" /><span class="menu-text">{{ menuClip.pinned ? '取消置顶' : '置顶' }}</span></button>
        <div class="menu-divider"></div>
        <button class="menu-row danger" @click="menuAction('delete')"><ClipIcon name="trash" /><span class="menu-text">删除条目</span><span class="menu-shortcut">Del</span></button>
      </template>
    </div>
    <div v-if="moveMenu.open" class="menu menu-surface move-menu" :style="{ left: moveMenu.x + 'px', top: moveMenu.y + 'px' }" @click.stop>
      <div class="menu-label">移动到</div>
      <div v-if="groups.length >= 7" class="menu-search"><ClipIcon name="search" /><input v-model="moveFilter" aria-label="搜索目标分组" placeholder="查找分组…" spellcheck="false" /></div>
      <div class="move-menu-scroll">
        <button v-for="g in visibleMoveGroups" :key="g.id" class="menu-row" :title="g.name" @click="moveTo(g.id)"><ClipIcon name="folder" /><span class="menu-text">{{ g.name }}</span><ClipIcon v-if="moveClip?.groupId === g.id || moveClip?.extraGroupIds?.includes(g.id)" name="check" class="menu-chevron" /></button>
        <div v-if="!groups.length" class="menu-label">先在分组菜单中新建分组</div>
        <div v-else-if="!visibleMoveGroups.length" class="menu-label">没有匹配的分组</div>
      </div>
      <div class="menu-divider"></div>
      <button class="menu-row" @click="moveTo(null)"><ClipIcon name="close" /><span class="menu-text">移出分组</span></button>
    </div>
    <div v-if="sendMenu.open" class="menu menu-surface send-menu" :style="{ left: sendMenu.x + 'px', top: sendMenu.y + 'px' }" role="group" aria-label="发送到设备" tabindex="-1" @click.stop>
      <div class="menu-label">发送到</div>
      <div v-if="sendLoading" class="send-menu-message" role="status">正在读取设备…</div>
      <template v-else>
        <button v-for="peer in lanPeers" :key="peer.address" class="menu-row" :disabled="sendBusy" :title="`${peer.name} · ${peer.address}`" :aria-label="`发送到 ${peer.name}（${peer.address}）`" @click="sendTo(peer)"><ClipIcon name="send" /><span class="menu-text">{{ peer.name }}</span></button>
        <div v-if="!lanPeers.length && !sendLoadError" class="send-menu-message">还没有接收设备</div>
        <div v-if="sendBusy" class="send-menu-message" role="status">正在发送到 {{ sendTarget }}…</div>
        <button v-if="sendBusy && !sendMenu.clipId && picked.length > 1" class="menu-row" @click="closeMenus">停止后续发送</button>
        <div v-if="sendError" class="send-menu-message send-menu-error" role="alert">{{ sendError }}</div>
        <template v-if="!lanPeers.length">
          <div class="menu-divider"></div>
          <button v-if="sendLoadError" class="menu-row" @click="loadSendPeers(menuGeneration)"><ClipIcon name="refresh" /><span class="menu-text">重试读取</span></button>
          <button v-else class="menu-row" @click="openLanSettings"><ClipIcon name="plus" /><span class="menu-text">添加设备</span></button>
        </template>
      </template>
    </div>
    <div v-if="groupMenu.open && menuGroup" class="menu menu-surface group-menu" :style="{ left: groupMenu.x + 'px', top: groupMenu.y + 'px' }" @click.stop>
      <div class="menu-label group-menu-title" :title="menuGroup.name">{{ menuGroup.name }}</div>
      <template v-if="!groupMenu.confirming">
        <button class="menu-row" @click="renameFromGroupMenu"><ClipIcon name="edit" /><span class="menu-text">重命名</span></button>
        <div class="menu-divider"></div>
        <button class="menu-row danger" @click="requestDeleteGroup"><ClipIcon name="trash" /><span class="menu-text">删除分组</span></button>
      </template>
      <div v-else class="group-confirm">
        <p>删除分组后，其中的条目会保留在剪贴板。</p>
        <div class="group-confirm-actions">
          <button class="group-cancel" @click="groupMenu.confirming = false">取消</button>
          <button class="group-delete-confirm" @click="deleteGroup">确认删除</button>
        </div>
      </div>
    </div>
    <form v-if="groupEditor.open" class="menu menu-surface group-editor" :style="{ left: groupEditor.x + 'px', top: groupEditor.y + 'px' }" @click.stop @submit.prevent="saveGroup">
      <label class="group-editor-label" for="group-name-input">{{ groupEditor.mode === 'create' ? '新建分组' : '重命名分组' }}</label>
      <input id="group-name-input" ref="groupInput" v-model="groupEditor.name" class="group-editor-input" placeholder="输入分组名称" maxlength="60" autocomplete="off" spellcheck="false"
             :readonly="groupEditor.busy" :aria-invalid="Boolean(groupEditor.error)" :aria-describedby="groupEditor.error ? 'group-editor-error' : undefined" @input="groupEditor.error = ''" />
      <p v-if="groupEditor.error" id="group-editor-error" class="group-editor-error" role="alert">{{ groupEditor.error }}</p>
      <div class="group-editor-actions">
        <button type="button" class="group-cancel" :disabled="groupEditor.busy" @click="closeGroupEditor">取消</button>
        <button type="submit" class="group-submit" :disabled="groupEditor.busy">{{ groupEditor.busy ? '保存中…' : groupEditor.mode === 'create' ? '创建' : '保存' }}</button>
      </div>
    </form>

    <section v-if="previewClip" ref="previewPanel" tabindex="-1" class="preview-panel" @compositionstart="cancelAlt" :aria-label="showOcr ? 'OCR 文字预览' : previewClip.kind === 'image' ? '图片预览' : '文本全文预览'">
      <header class="preview-head">
        <button class="icon-btn" :title="splitting ? '返回原文 (Esc)' : showOcr ? '返回原图 (Esc)' : '返回 (Esc / Space)'" :aria-label="splitting ? '返回原文 (Esc)' : showOcr ? '返回原图 (Esc)' : '返回 (Esc / Space)'" :disabled="(showOcr || splitting) && (transferBusy || ocrBusy)" @click="closePreview"><ClipIcon name="back" /></button>
        <div class="preview-title">
          <ClipIcon :name="showOcr ? 'file-text' : previewClip.kind === 'image' ? 'image' : editing ? 'edit' : 'file-text'" />
          <span class="preview-title-text">{{ splitting ? '选择片段' : showOcr ? '识别结果' : previewClip.kind === 'image' ? (previewClip.source || '剪贴板图片') : editing ? '编辑文本' : '文本全文' }}</span>
        </div>
        <button v-if="canSplit" class="preview-action split-toggle" :aria-pressed="splitting"
                :title="splitting ? '返回原文 (Alt / Esc)' : '拆分文字 (Alt / F4)'" aria-keyshortcuts="Alt F4"
                :disabled="transferBusy || ocrBusy || !!previewError" @click="toggleParts">
          {{ splitting ? '原文' : '拆分' }}<kbd aria-hidden="true">Alt</kbd>
        </button>
        <button v-if="!editing" class="icon-btn" title="定位到历史记录 (Ctrl+J)" aria-label="定位到历史记录" :disabled="transferBusy || ocrBusy" @click="locateClip(previewClip)"><ClipIcon name="locate" /></button>
        <button v-if="previewClip.kind === 'image' && !showOcr" class="icon-btn" title="另存为 PNG" aria-label="另存为 PNG" :disabled="previewBusy || transferBusy" @click="saveSelection(previewClip)"><ClipIcon name="download" /></button>
        <span v-if="!splitting" class="preview-size" :class="{ 'with-split': canSplit }">
          <template v-if="showOcr">{{ !ocrSaved ? '仅本次预览' : ocrUnchanged ? '已加入搜索' : '修改未保存' }}</template>
          <template v-else-if="previewClip.kind === 'image'">
            {{ previewClip.width && previewClip.height ? `${previewClip.width}×${previewClip.height}` : '' }}{{ previewClip.size ? ` · ${formatBytes(previewClip.size)}` : '' }}
          </template>
          <template v-else>{{ (editing ? draftText.length : fullText.length).toLocaleString() }} 字符</template>
        </span>
        <button class="icon-btn" :title="editing ? '取消编辑' : '关闭'" :aria-label="editing ? '取消编辑' : '关闭'" :disabled="(showOcr || splitting) && (transferBusy || ocrBusy)" @click="showOcr || splitting ? exitPreview() : closePreview()"><ClipIcon name="close" /></button>
      </header>
      <div v-if="previewError || editError" id="preview-error" class="preview-error" role="alert" tabindex="0">{{ previewError || editError }}</div>
      <div v-if="ocrAlert" id="ocr-error" class="preview-error" role="alert" tabindex="0">{{ ocrAlert }}</div>
      <PreviewParts :copy-only="copyMode" v-if="splitting && !previewBusy" ref="partsPanel" :text="ocrDraft?.text ?? fullText"
                    :busy="transferBusy" :error="partError" :message="partMessage" @transfer="transferPart" />
      <template v-if="previewClip.kind === 'image'">
        <!-- Preserve undo, selection and scroll while comparing the image or picking parts. -->
        <div v-if="ocrDraft" v-show="showOcr && !splitting" class="ocr-view">
          <div v-if="preserveExplorerRename" class="preview-loading" role="note">资源管理器正在重命名，键盘仍由它接收。识别结果暂时只读。</div>
          <textarea ref="editorEl" v-model="ocrDraft.text" class="preview-editor" aria-label="OCR 识别结果"
                    :aria-describedby="ocrAlert ? 'ocr-error' : undefined"
                    :aria-invalid="!!ocrValidation" :readonly="transferBusy || ocrBusy || preserveExplorerRename" spellcheck="false"
                    @copy.prevent="transferOcrResult(false, 'copy')" @cut.prevent="transferOcrResult(false, 'cut')"
                    @input="ocrError = ''; ocrStatus = ''"></textarea>
          <div class="ocr-search">
            <span id="ocr-storage-hint">{{ ocrSaved ? '图片文字保存在本机，随明文备份导出。' : '加入后可在本机搜索，文字会写入明文备份。' }}</span>
            <button v-if="ocrSaved" class="preview-action secondary" title="删除本机保存的文字，保留原图和当前草稿。已有备份不变。"
                    :disabled="ocrBusy || transferBusy" @click="saveImageText(true)">移出搜索</button>
            <button v-if="!ocrUnchanged" class="preview-action" aria-describedby="ocr-storage-hint"
                    :disabled="!!ocrValidation || ocrBusy || transferBusy || !!previewError" @click="saveImageText()">{{ ocrSaved ? '更新文字' : '加入搜索' }}</button>
          </div>
          <footer class="preview-foot">
            <span v-if="ocrStatus" class="ocr-copied" role="status">{{ ocrStatus }}</span>
            <span v-else-if="preserveExplorerRename">仅可点击操作</span>
            <span v-else>Esc 查看原图</span>
            <div class="preview-actions">
              <button class="preview-action secondary" :disabled="!!ocrValidation || transferBusy || ocrBusy" @click="transferOcrResult(false)">仅复制</button>
              <button v-if="!copyMode" class="preview-action" :title="preserveExplorerRename ? '粘贴到原输入框' : '粘贴 (Ctrl+Enter)'" :disabled="!!ocrValidation || transferBusy || ocrBusy || !!previewError" @click="transferOcrResult(true)">粘贴<kbd v-if="!preserveExplorerRename" aria-hidden="true">Ctrl+Enter</kbd></button>
            </div>
          </footer>
        </div>
        <template v-if="!showOcr">
          <div v-if="previewBusy && !previewImageSrc" class="preview-loading">正在加载原图…</div>
          <div v-else-if="previewImageSrc" class="preview-image-stage"
            :title="canOpenImageText ? '双击编辑图片文字' : undefined" @dblclick.left="canOpenImageText && openImageText()">
            <img class="preview-image" :src="previewImageSrc" :alt="previewClip.source || '剪贴板图片'" draggable="false" />
          </div>
          <footer class="preview-foot">
            <span :title="copyMode ? 'Enter 复制 · Space / Esc 关闭' : 'Enter 粘贴 · Shift+Enter 仅复制 · Space / Esc 关闭'">Esc 关闭</span>
            <div class="preview-actions">
              <button v-if="canOpenImageText" ref="ocrOpenButton" class="preview-action secondary"
                      :aria-disabled="ocrBusy" :aria-describedby="ocrError ? 'ocr-error' : undefined"
                      :disabled="previewBusy || (!!previewError && !previewClip.hasOcr && !ocrDraft) || transferBusy" @click="openImageText">
                <ClipIcon name="file-text" class="tiny" />{{ ocrBusy ? (previewClip.hasOcr ? '读取中…' : '识别中…') : ocrDraft ? '继续编辑' : previewClip.hasOcr ? '查看文字' : '识别文字' }}
              </button>
              <button class="preview-action secondary" title="仅复制图片 (Shift+Enter)" :disabled="previewBusy || !!previewError || ocrBusy || transferBusy" @click="transferFromPreview(false)">仅复制</button>
              <button v-if="!copyMode" class="preview-action" title="粘贴图片 (Enter)" :disabled="previewBusy || !!previewError || ocrBusy || transferBusy" @click="transferFromPreview(true)">粘贴</button>
            </div>
          </footer>
        </template>
      </template>
      <template v-else-if="!splitting || previewBusy">
        <div v-if="previewColorVariants && !editing" class="color-bar">
          <span class="color-bar-swatch"><span :style="{ background: previewColorVariants.hex }"></span></span>
          <button type="button" class="color-copy-btn" :title="`复制 ${previewColorVariants.hex}`" @click="copyPlainText(previewColorVariants.hex, ' HEX')">HEX <code>{{ previewColorVariants.hex }}</code></button>
          <button type="button" class="color-copy-btn" :title="`复制 ${previewColorVariants.rgb}`" @click="copyPlainText(previewColorVariants.rgb, ' RGB')">RGB</button>
          <button type="button" class="color-copy-btn" :title="`复制 ${previewColorVariants.hsl}`" @click="copyPlainText(previewColorVariants.hsl, ' HSL')">HSL</button>
        </div>
        <div v-if="previewBusy && !fullText" class="preview-loading">正在读取全文…</div>
        <textarea v-else-if="editing" ref="editorEl" v-model="draftText" class="preview-editor" aria-label="编辑文本" spellcheck="false"
                  :readonly="previewBusy" :aria-describedby="editError ? 'preview-error' : undefined"></textarea>
        <pre v-else ref="previewContent" class="preview-content" tabindex="0" title="双击或按 F2 编辑文本" @dblclick.left="startEditing">{{ previewDisplayText }}</pre>
        <footer class="preview-foot">
          <span>{{ editing ? 'Ctrl+Enter 保存 · Esc 取消' : 'Space / Esc 关闭 · 可选区复制' }}</span>
          <div class="preview-actions">
            <button v-if="!editing && previewUrl" class="preview-action secondary" :title="previewUrl + ' (Ctrl+O)'" @click="openUrl(previewUrl)"><ClipIcon name="external-link" class="tiny" />打开链接</button>
            <button v-if="!editing && previewJsonValue !== null" class="preview-action secondary" @click="jsonFormatted = !jsonFormatted">{{ jsonFormatted ? '查看原文' : '格式化 JSON' }}</button>
            <button v-if="!editing && previewJsonValue !== null && jsonFormatted" class="preview-action secondary" @click="copyPlainText(previewDisplayText, '格式化 JSON')">复制格式化</button>
            <button v-if="editing" class="preview-action" :disabled="previewBusy" @click="savePreview">{{ previewBusy ? '保存中…' : '保存' }}</button>
            <button v-else class="preview-action" :disabled="previewBusy || !!previewError" title="编辑 (F2)" @click="startEditing()">编辑</button>
          </div>
        </footer>
      </template>
    </section>

    <DuplicateReview v-if="reviewingDuplicates" :groups="groups" @close="reviewingDuplicates = false" />

    <div v-if="details" class="delete-backdrop" role="dialog" aria-modal="true" aria-label="记录备注" @click.self="closeDetails">
      <form class="delete-modal menu-surface details" @submit.prevent="saveDetails">
        <label for="note-input">备注或别名</label>
        <input id="note-input" ref="noteInput" class="group-editor-input" v-model="noteDraft" :maxlength="noteLimit" placeholder="例如 客户回复 #售后 #退款"
               :disabled="detailsState === 'loading' || detailsState === 'unavailable'" :readonly="detailsState === 'saving'"
               :aria-describedby="detailsError ? 'details-error' : undefined" @input="detailsError = ''" />
        <div class="details-body">
          <p class="help">用空格分隔 #标签。直接搜关键词，或用 /note 只搜备注。留空保存可清除备注。</p>
          <template v-if="details.kind === 'text'">
            <label class="delete-modal-opt"><input type="checkbox" v-model="templateDraft" :disabled="detailsState !== 'ready'" @change="detailsError = ''; resetTemplatePreview()" />作为文本模板</label>
            <p class="help">启用时自动收藏。用「查看 / 编辑」修改正文，粘贴时展开变量，输入 /template 查找。</p>
            <p v-if="templateDraft" class="help">{{ variables.join(' · ') }}<br />依次为日期、时间、日期时间、剪贴板文本和光标位置。</p>
            <button v-if="details.template && templateDraft" ref="templatePreviewButton" type="button" class="preview-action secondary" :aria-disabled="templatePreviewBusy" @click="previewSavedTemplate">{{ templatePreviewBusy ? '正在展开…' : '预览展开结果' }}</button>
            <p v-if="templatePreviewError" class="group-editor-error" role="alert">{{ templatePreviewError }}</p>
            <div v-if="templatePreviewResult" class="template-preview-result" role="status" tabindex="0">
              <div class="template-preview-label">{{ templatePreviewResult.masked ? '剪贴板变量已遮罩' : '粘贴内容预览' }}<span v-if="templatePreviewResult.cursorMoves">光标将左移 {{ templatePreviewResult.cursorMoves }} 个字符</span></div>
              <pre>{{ templatePreviewResult.text }}</pre>
            </div>
          </template>
        </div>
        <p v-if="detailsError" id="details-error" role="alert" class="group-editor-error">{{ detailsError }}</p>
        <div class="delete-modal-actions">
          <button ref="noteCancel" class="group-cancel" type="button" @click="closeDetails">取消</button>
          <button class="group-submit" type="submit" :disabled="detailsState !== 'ready'">{{ detailsState === 'saving' ? '保存中…' : '保存' }}</button>
        </div>
      </form>
    </div>

    <dialog v-if="mcpConfirmation" ref="mcpDialog" class="delete-modal menu-surface mcp-confirm-modal"
            aria-labelledby="mcp-confirm-title" aria-describedby="mcp-confirm-description"
            @cancel.prevent="respondMcpConfirmation(false)">
      <div class="delete-modal-head">
        <ClipIcon name="key" />
        <h2 id="mcp-confirm-title">确认本次 MCP 读取？</h2>
      </div>
      <div id="mcp-confirm-description" class="mcp-confirm-description">
        <p>本机客户端申请读取你手选的 <strong>{{ mcpConfirmation.count }} 条文本</strong>。</p>
        <p>拾贴只能核对本机用户。请确认客户端离线处理、不会上传内容，再允许读取。</p>
      </div>
      <div class="delete-modal-actions">
        <button ref="mcpReject" type="button" class="group-cancel" autofocus
                @keydown.shift.tab.exact.prevent="mcpAllow?.focus()" @click="respondMcpConfirmation(false)">拒绝</button>
        <button ref="mcpAllow" type="button" class="group-submit"
                @keydown.tab.exact.prevent="mcpReject?.focus()" @click="respondMcpConfirmation(true)">仅允许这一次</button>
      </div>
    </dialog>

    <div v-if="deleteDialog.open && deleteDialog.clip" class="delete-backdrop" role="dialog" aria-modal="true" aria-labelledby="delete-dialog-title" @click.self="cancelDeleteDialog">
      <div class="delete-modal delete-confirm-modal menu-surface">
        <div class="delete-modal-head">
          <ClipIcon name="trash" />
          <h2 id="delete-dialog-title">{{ deleteDialog.afterPaste ? '粘贴后永久删除这条记录？' : '确认删除这条记录？' }}</h2>
        </div>
        <p class="delete-modal-preview">
          <template v-if="deleteDialog.clip.kind === 'image'">
            图片：{{ deleteDialog.clip.source || '剪贴板图片' }}<template v-if="deleteDialog.clip.width && deleteDialog.clip.height">（{{ deleteDialog.clip.width }}×{{ deleteDialog.clip.height }}）</template>
          </template>
          <template v-else>{{ deleteDialog.clip.preview }}</template>
        </p>
        <p v-if="deleteDialog.clip.favorite || deleteDialog.clip.pinned || deleteDialog.clip.groupId" class="delete-modal-warn">
          注意：该记录处于{{ [deleteDialog.clip.favorite ? '收藏' : '', deleteDialog.clip.pinned ? '置顶' : '', deleteDialog.clip.groupId ? '分组' : ''].filter(Boolean).join(' / ') }}状态。{{ deleteDialog.afterPaste ? '发送粘贴按键后立即删除。' : '删除后 5 秒内可撤销。' }}
        </p>
        <label v-if="!deleteDialog.afterPaste" class="delete-modal-opt">
          <input v-model="deleteDialog.dontAskAgain" type="checkbox" />
          <span>不再提示，以后按 Delete 直接删除（可在设置中重新开启）</span>
        </label>
        <div class="delete-modal-actions">
          <button type="button" class="group-cancel" :disabled="deleteDialog.busy" @click="cancelDeleteDialog">取消 (Esc)</button>
          <button type="button" class="group-delete-confirm" :disabled="deleteDialog.busy" @click="confirmDeleteAction">
            {{ deleteDialog.busy ? '处理中…' : deleteDialog.afterPaste ? '粘贴并删除' : '确认删除 (Enter)' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* Keep the input focusable without painting a partially mounted panel. */
.preparing { opacity: 0; pointer-events: none; }
.topbar {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 9px 8px 7px;
  border-bottom: 1px solid var(--divider);
  background: var(--surface-2);
}
.spacer {
  flex: 1;
  align-self: stretch;
  min-width: 4px;
  cursor: grab;
}
.tabs {
  display: flex;
  align-items: center;
  flex: 0 1 auto;
  min-width: 0;
  gap: 2px;
}
.tab {
  flex-shrink: 0;
  white-space: nowrap;
  padding: 5px 6px;
  border-radius: var(--r-sm);
  color: var(--text-2);
  font-weight: 500;
  transition: background 0.14s var(--ease), color 0.14s var(--ease);
}
.tab:hover {
  background: var(--hover);
  color: var(--text);
}
.tab.active {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}
.primary-tab img { width: 17px; height: 17px; display: block; }
.primary-tab,
.group-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
}
.primary-tab svg,
.group-trigger svg { width: 14px; height: 14px; }
.primary-tab.active svg { stroke-width: 2.1; }
.tab-sep {
  width: 1px;
  height: 16px;
  margin: 0 3px;
  background: var(--border);
  flex-shrink: 0;
}
.group-trigger { width: auto; max-width: 120px; min-width: 0; }
.group-trigger-name { min-width: 0; flex: 0 1 auto; overflow: hidden; text-overflow: ellipsis; text-align: left; }
.group-trigger .group-trigger-chevron { width: 12px; height: 12px; }
.group-trigger.open { background: var(--hover); }
.actions {
  display: flex;
  gap: 1px;
}
@media (max-width: 370px) {
  .primary-tab { width: 30px; padding: 5px 6px; }
  .primary-tab span { display: none; }
  .group-trigger { max-width: 96px; }
}

.search-wrap {
  position: relative;
}
.search {
  position: relative;
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 10px 10px 6px;
  padding: 0 6px 0 10px;
  height: 36px;
  background: var(--surface-2);
  border: 1px solid var(--border-strong);
  border-radius: var(--r-md);
  color: var(--muted);
  transition: border-color 0.14s var(--ease), background 0.14s var(--ease);
}
.search:focus-within {
  border-color: var(--accent);
  background: var(--surface);
}
.search input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: none;
  color: var(--text);
}
.search .clear {
  width: 24px;
  height: 24px;
}
.filter-trigger {
  display: inline-flex;
  align-items: center;
  flex: none;
  gap: 4px;
  padding: 5px 6px;
  border-radius: var(--r-sm);
  color: var(--text-2);
  font-size: var(--fs-sm);
}
.filter-trigger svg { width: 14px; height: 14px; }
.filter-trigger:enabled:hover, .filter-trigger[aria-expanded=true] { background: var(--accent-soft); color: var(--accent); }
.filter-trigger:disabled { opacity: .55; cursor: not-allowed; }
.return-results {
  display: inline-flex;
  align-items: center;
  flex: none;
  gap: 3px;
  padding: 3px 6px;
  margin-left: -5px;
  color: var(--accent);
  background: var(--accent-soft);
  border-radius: var(--r-sm);
  font-size: var(--fs-xs);
}
.return-results:hover { background: var(--hover); }
.search-count {
  flex: none;
  padding: 1px 6px;
  border-radius: var(--r-pill);
  background: var(--hover);
  color: var(--text-2);
  font-size: var(--fs-xs);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.active-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding: 0 10px 4px;
  max-height: 80px;
  overflow-y: auto;
}
.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  padding: 2px 5px 2px 7px;
  border-radius: var(--r-pill);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: var(--fs-xs);
  font-weight: 500;
  line-height: 1.4;
}
.filter-chip > svg {
  width: 12px;
  height: 12px;
}
.filter-chip > span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.filter-chip-remove {
  flex: none;
  display: grid;
  place-items: center;
  width: 15px;
  height: 15px;
  border-radius: 50%;
  color: var(--accent);
  opacity: 0.72;
  transition: background 0.12s var(--ease), opacity 0.12s var(--ease);
}
.filter-chip-remove:focus-visible { outline-offset: 0; }
.filter-chip-remove:focus-visible,
.filter-chip-remove:hover {
  background: var(--accent-soft);
  opacity: 1;
}
.filter-chip-remove svg {
  width: 11px;
  height: 11px;
}
.command-palette {
  position: absolute;
  left: 10px;
  right: 10px;
  top: calc(100% + 2px);
  z-index: 20;
  /* 100% includes the search bar and any wrapped filters. Reserve the toolbar and bottom gap. */
  max-height: min(272px, calc(100vh - 100% - 60px));
  overflow-y: auto;
}
.palette-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 3px 8px 4px;
  color: var(--muted);
  font-size: var(--fs-xs);
  font-weight: 600;
}
.palette-tip {
  font-weight: 400;
  opacity: 0.85;
}
.palette-row {
  gap: 7px;
  min-height: 30px;
}
.palette-row.active {
  background: var(--accent-soft);
  color: var(--accent);
}
.palette-row.active > svg {
  color: var(--accent);
}
.palette-cmd {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: var(--fs-xs);
  font-weight: 600;
  color: var(--text);
}
.palette-row.active .palette-cmd,
.palette-row:hover .palette-cmd {
  color: var(--accent);
}
.palette-desc {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--muted);
  font-size: var(--fs-xs);
}
.palette-row.active .palette-desc,
.palette-row:hover .palette-desc {
  color: var(--text-2);
}
.pause-banner,
.notice-banner.undo {
  display: flex;
  align-items: center;
  gap: 6px;
}
.pause-banner,
.notice-banner {
  margin: 4px 10px;
  padding: 6px 10px;
  border-radius: var(--r-sm);
  font-size: var(--fs-sm);
  text-align: left;
}
.pause-banner {
  background: var(--accent-soft);
  color: var(--accent);
}
.batch, .merge { display: flex; align-items: center; gap: 6px; }
.batch { flex-wrap: wrap; margin: 4px 10px; padding: 6px 8px; font-size: var(--fs-sm); background: var(--accent-soft); border-radius: var(--r-sm); }
.batch > span { margin-right: auto; color: var(--accent); font-weight: 600; }
.batch button:not(.icon-btn), .merge input, .merge select { font: inherit; color: var(--text); background: var(--surface); border: 1px solid var(--border); padding: 4px 7px; border-radius: var(--r-sm); }
.batch button:disabled { opacity: .5; }
.batch button:hover:not(:disabled) { color: var(--accent); border-color: var(--accent); }
.merge { width: 100%; }
.merge input, .merge select { min-width: 0; flex: 1; }
.pick-number { color: var(--accent); }
.pause-banner svg { width: 12px; height: 12px; }
.notice-banner { background: var(--surface-2); color: var(--text-2); }
.notice-banner:not(.undo) {
  max-height: 25%;
  overflow-y: auto;
  overflow-wrap: anywhere;
}
.clean-banner {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin: 4px 10px 6px;
  padding: 8px 10px;
  border: 1px solid var(--danger);
  border-radius: var(--r-md);
  background: var(--danger-soft);
  color: var(--text);
  font-size: var(--fs-xs);
  line-height: 1.45;
}
.clean-banner.empty {
  border-color: var(--border-strong);
  background: var(--surface-2);
  color: var(--text-2);
}
.clean-banner-info {
  display: flex;
  align-items: flex-start;
  gap: 6px;
}
.clean-banner-info svg {
  margin-top: 2px;
  color: var(--danger);
}
.clean-banner.empty .clean-banner-info svg {
  color: var(--muted);
}
.clean-banner-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}
.clean-cancel,
.clean-confirm {
  min-height: 26px;
  padding: 4px 10px;
  border: 1px solid var(--border-strong);
  border-radius: var(--r-sm);
  font-size: var(--fs-xs);
  font-weight: 600;
}
.clean-cancel {
  background: var(--surface);
  color: var(--text-2);
}
.clean-cancel:hover:not(:disabled) {
  background: var(--hover);
  color: var(--text);
}
.clean-confirm {
  border-color: var(--danger-fill);
  background: var(--danger-fill);
  color: var(--surface);
}
.clean-confirm:hover:not(:disabled) {
  filter: brightness(0.93);
}
.clean-cancel:disabled,
.clean-confirm:disabled {
  opacity: 0.55;
}
.delete-backdrop {
  position: absolute;
  inset: 0;
  z-index: 60;
  display: grid;
  place-items: center;
  padding: 16px;
  background: rgba(0, 0, 0, 0.36);
}
.delete-modal {
  width: min(320px, 100%);
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.delete-modal-head {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--danger);
}
.delete-modal-head svg {
  width: 16px;
  height: 16px;
  flex: none;
}
.delete-modal-head h2 {
  margin: 0;
  font-size: var(--fs-lg);
  font-weight: 600;
  color: var(--text);
}
.delete-modal-preview {
  margin: 0;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--r-sm);
  background: var(--surface-2);
  color: var(--text-2);
  font-size: var(--fs-xs);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}
.mcp-confirm-modal {
  max-width: calc(100% - 32px);
  max-height: calc(100% - 32px);
  margin: auto;
  color: var(--text);
  overflow: auto;
}
.mcp-confirm-modal:not([open]) { display: none; }
.mcp-confirm-modal::backdrop { background: rgb(0 0 0 / 36%); }
.mcp-confirm-modal .delete-modal-head { color: var(--accent); }
.mcp-confirm-description p { margin: 0; line-height: 1.55; }
.mcp-confirm-description p + p { margin-top: 6px; color: var(--text-2); font-size: var(--fs-sm); }
.delete-modal-warn {
  margin: 0;
  color: var(--danger);
  font-size: var(--fs-xs);
  line-height: 1.45;
}
.delete-modal-opt {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  color: var(--text-2);
  font-size: var(--fs-xs);
  line-height: 1.45;
  cursor: pointer;
}
.delete-modal-opt input {
  margin-top: 2px;
  accent-color: var(--accent);
}
.delete-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

.list {
  --list-side: 9px;
  position: relative;
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overflow-anchor: none;
  list-style: none;
  margin: 0;
  padding: 0 var(--list-side);
  overscroll-behavior: none;
}
.search .back-to-top { width: 24px; height: 24px; color: var(--accent); }
.item {
  height: calc(var(--slot-limit) - var(--card-gap));
  box-sizing: border-box;
  position: absolute;
  inset-inline: var(--list-side);
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 9px 10px 9px 12px;
  border: 1px solid var(--border);
  border-radius: var(--r-md);
  background: var(--surface-2);
  box-shadow: 0 1px 0 rgba(0, 0, 0, .025);
  cursor: default;
}
.undo { justify-content: space-between; }
.undo button { color: var(--accent); font-weight: 600; }
.details { max-height: calc(100vh - 32px); gap: 8px; }
.details > :not(.details-body) { flex-shrink: 0; }
.details-body {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  margin: -4px;
  padding: 4px;
}
.details-body > * { flex-shrink: 0; }
.details-body .preview-action { align-self: flex-start; padding-block: 4px; scroll-margin-top: 4px; font-size: var(--fs-sm); }
.template-preview-result:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.template-preview-result { min-width: 0; padding: 8px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--surface-2); }
.template-preview-label { display: flex; justify-content: space-between; gap: 8px; color: var(--muted); font-size: var(--fs-xs); }
.template-preview-result pre { white-space: pre-wrap; overflow-wrap: anywhere; margin: 6px 0 0; font: inherit; line-height: 1.45; }
.help { font-size: var(--fs-sm); color: var(--muted); line-height: 1.5; margin: 0; }
.note { color: var(--accent); font-weight: 600; font-size: var(--fs-sm); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; line-height: 20px; }
.note span { margin-right: 6px; padding: 1px 4px; border-radius: 4px; background: var(--accent-soft); }
.standard .text-card, .comfortable .text-card {
  height: auto;
  max-height: calc(var(--slot-limit) - var(--card-gap));
}
.annotated .text { -webkit-line-clamp: 2; line-clamp: 2; }
.item[draggable="true"] .pin-flag { cursor: grab; }
.compact .item { padding-block: 7px; }
.compact .text { line-height: 20px; -webkit-line-clamp: 1; line-clamp: 1; }
.compact .annotated .text, .compact .image-dimensions, .compact .annotated .image-name, .compact .annotated .hex-preview { display: none; }
.compact .image-body { min-height: 48px; grid-template-columns: 48px minmax(0,1fr); }
.compact .thumb { width: 48px; height: 48px; }
.compact .hex-preview { min-height: 24px; }
.compact .hex-swatch { width: 24px; height: 24px; }
.compact .item-footer { margin-top: 2px; }
.comfortable .item { padding-block: 12px; }
.comfortable .text-card .item-footer { margin-top: 6px; }
.comfortable .text { line-height: 24px; -webkit-line-clamp: 4; line-clamp: 4; }
.comfortable .annotated .text { -webkit-line-clamp: 3; line-clamp: 3; }
.comfortable .image-body { min-height: 108px; grid-template-columns: 108px minmax(0,1fr); }
.comfortable .thumb { width: 108px; height: 108px; }
.item.selected {
  background: var(--selected);
  border-color: var(--accent);
  box-shadow: 0 0 0 1px var(--accent-soft);
}
.item.located { border-color: var(--accent); box-shadow: inset 0 0 0 1px var(--accent); }
.meta-flag.location-flag { color: var(--accent); background: var(--accent-soft); }
.item::before {
  content: "";
  position: absolute;
  left: -1px;
  top: 10px;
  bottom: 10px;
  width: 3px;
  border-radius: var(--r-pill);
  background: var(--accent);
  opacity: 0;
  transition: opacity 0.14s var(--ease);
}
.item.selected::before {
  opacity: 1;
}
.item.pinned::before {
  opacity: 1;
  background: var(--pin);
}
.body {
  flex: 1;
  min-width: 0;
}
.text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 21px;
  color: var(--text);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.more {
  color: var(--muted);
}
.shortcut-badge {
  flex: none;
  display: inline-grid;
  place-items: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  border-radius: 4px;
  background: var(--hover);
  color: var(--muted);
  font-size: 10px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1;
}
.item.selected .shortcut-badge {
  background: var(--accent-soft);
  color: var(--accent);
}
.thumb {
  display: block;
  width: 76px;
  height: 76px;
  object-fit: contain;
  border-radius: var(--r-sm);
  border: 1px solid var(--border);
  background: repeating-conic-gradient(var(--hover) 0% 25%, transparent 0% 50%) 0 0 / 14px 14px;
}
.image-body {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr) auto;
  column-gap: 10px;
  min-height: 76px;
}
.image-body .thumb { grid-row: 1 / 3; }
.image-summary {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  grid-column: 2;
  min-width: 0;
}
.image-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text);
  font-weight: 500;
}
.image-dimensions { color: var(--muted); font-size: var(--fs-xs); }
.image-body .item-footer { grid-column: 2; margin-top: 0; }
.item-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  min-height: 24px;
  margin-top: 5px;
}
.meta {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: var(--text-2);
  font-size: var(--fs-sm);
  white-space: nowrap;
}
.meta-time,
.meta-dot,
.meta-type,
.pin-flag { flex: none; }
.meta-dot { color: var(--muted); }
.meta-type,
.meta-flag {
  display: inline-flex;
  align-items: center;
  gap: 3px;
}
.pin-flag { margin-left: 5px; color: var(--pin); }
.group-flag { min-width: 0; margin-left: 5px; color: var(--muted); }
.group-label { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tiny { width: 12px; height: 12px; flex: none; }

.ops {
  display: flex;
  gap: 2px;
  flex-shrink: 0;
}
/* Give source names the unused button space until the row is active. */
.item:not(:hover):not(:focus-within) .ops { position: absolute; right: 10px; pointer-events: none; }
.ops .icon-btn { opacity: 0; pointer-events: none; }
.item:hover .ops .icon-btn,
.item:focus-within .ops .icon-btn {
  opacity: 1;
  pointer-events: auto;
}
.icon-btn.sm {
  width: 24px;
  height: 24px;
}
.icon-btn.sm svg { width: 14px; height: 14px; }
.star-op.active {
  color: var(--star);
}
.more-op { color: var(--text-2); }

.menu {
  position: fixed;
  z-index: 20;
  width: 188px;
  max-height: calc(100vh - 16px);
  overflow-y: auto;
}
.pause-menu { width: 158px; }
.clip-menu { width: 212px; }
.app-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.masked { display: flex; align-items: center; gap: 6px; color: var(--muted); }
.batch-menu .menu-row,
.clip-menu .menu-row { min-height: 26px; padding: 3px 7px; }
.clip-menu .menu-divider { margin: 2px 6px; }
.move-menu { width: 224px; }
.send-menu { width: 184px; }
.send-menu-message { padding: 7px 9px; color: var(--muted); font-size: var(--fs-xs); line-height: 1.45; overflow-wrap: anywhere; }
.send-menu-error { color: var(--danger); }
.group-menu { width: 184px; }
.group-picker { width: 248px; overflow: hidden; }
.group-picker-head { justify-content: space-between; }
.group-picker-head span { font-variant-numeric: tabular-nums; font-weight: 500; }
.group-picker-scroll,
.move-menu-scroll { max-height: min(240px, calc(100vh - 210px)); overflow-y: auto; }
.menu-search { display: flex; align-items: center; gap: 6px; height: 30px; margin: 3px 4px 6px; padding: 0 7px; border: 1px solid var(--border-strong); border-radius: var(--r-sm); background: var(--surface); color: var(--muted); }
.menu-search:focus-within { border-color: var(--accent); }
.menu-search svg { width: 13px; height: 13px; }
.menu-search input { min-width: 0; width: 100%; border: 0; outline: 0; background: transparent; color: var(--text); font-size: var(--fs-sm); }
.group-picker-row { display: flex; align-items: center; min-width: 0; gap: 2px; border-radius: var(--r-sm); }
.group-picker-row:hover,
.group-picker-row.active { background: var(--accent-soft); }
.group-picker-name { display: flex; align-items: center; min-width: 0; flex: 1; gap: 8px; padding: 6px 8px; color: var(--text); text-align: left; }
.group-picker-row.active .group-picker-name { color: var(--accent); font-weight: 600; }
.group-picker-name svg { width: 14px; height: 14px; flex: none; color: var(--text-2); }
.group-picker-row.active .group-picker-name svg { color: var(--accent); }
.group-picker-name span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.group-picker-more { display: grid; place-items: center; width: 26px; height: 26px; margin-right: 3px; border-radius: var(--r-sm); color: var(--muted); flex: none; }
.group-picker-more svg { width: 14px; height: 14px; }
.group-picker-more:hover { color: var(--accent); background: var(--surface); }
.group-picker-empty { margin: 0; padding: 13px 8px; color: var(--muted); font-size: var(--fs-sm); }
.group-picker-add { color: var(--accent); }
.group-picker-add > svg { color: var(--accent); }
.group-menu-title { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.group-confirm { padding: 3px 7px 7px; }
.group-confirm p { margin: 2px 0 10px; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.5; }
.group-confirm-actions, .group-editor-actions { display: flex; justify-content: flex-end; gap: 6px; }
.group-cancel, .group-submit, .group-delete-confirm {
  min-height: 28px;
  padding: 5px 10px;
  border: 1px solid var(--border-strong);
  border-radius: var(--r-sm);
  background: var(--surface-2);
  color: var(--text-2);
  font-size: var(--fs-sm);
  font-weight: 600;
}
.group-cancel:hover { background: var(--hover); color: var(--text); }
.group-submit { border-color: var(--accent); background: var(--accent-soft); color: var(--accent); }
.group-submit:hover { background: var(--selected); }
.group-delete-confirm { border-color: var(--danger); background: var(--danger-soft); color: var(--danger-on-soft); }
.group-delete-confirm:hover { filter: brightness(.95); }
.group-editor { width: 228px; padding: 11px; }
.group-editor-label { display: block; margin-bottom: 8px; color: var(--text); font-size: var(--fs-sm); font-weight: 600; }
.group-editor-input {
  display: block;
  width: 100%;
  height: 32px;
  padding: 0 9px;
  border: 1px solid var(--border-strong);
  border-radius: var(--r-sm);
  outline: none;
  background: var(--surface);
  color: var(--text);
}
.group-editor-input:focus { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-soft); }
.group-editor-error {
  margin: 6px 0 0;
  color: var(--danger);
  font-size: var(--fs-xs);
  line-height: 1.45;
  max-height: 5.8em; /* Keep the actions visible after four lines. */
  flex-shrink: 0;
  overflow-y: auto;
  overflow-wrap: anywhere;
}
.group-editor-actions { margin-top: 10px; }
.preview-panel {
  position: absolute;
  outline: none;
  inset: 0;
  z-index: 40;
  display: flex;
  flex-direction: column;
  background: var(--surface);
}
.ocr-view { display: contents; }
.preview-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 10px;
  border-bottom: 1px solid var(--border);
}
.preview-title { display: flex; align-items: center; gap: 7px; flex: 1; min-width: 0; font-weight: 600; font-size: var(--fs-lg); }
.preview-title svg { width: 16px; height: 16px; flex: none; color: var(--accent); }
.preview-title-text { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.preview-size { color: var(--muted); font-size: var(--fs-xs); white-space: nowrap; font-variant-numeric: tabular-nums; }
.preview-image-stage {
  flex: 1;
  min-height: 0;
  margin: 10px;
  padding: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: var(--r-md);
  background: repeating-conic-gradient(var(--hover) 0% 25%, var(--surface-2) 0% 50%) 0 0 / 16px 16px;
}
.preview-image {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  border-radius: var(--r-sm);
  box-shadow: var(--shadow-sm);
}
.color-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin: 10px 10px 0;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--r-md);
  background: var(--surface-2);
}
.color-bar-swatch {
  width: 24px;
  height: 24px;
  flex: none;
  overflow: hidden;
  border-radius: var(--r-sm);
  border: 1px solid var(--border-strong);
  background: repeating-conic-gradient(#ccc 0 25%, #fff 0 50%) 0 0 / 8px 8px;
}
.color-bar-swatch > span { display: block; width: 100%; height: 100%; }
.color-copy-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  border: 1px solid var(--border-strong);
  border-radius: var(--r-sm);
  background: var(--surface);
  color: var(--text);
  font-size: var(--fs-xs);
  font-weight: 500;
}
.color-copy-btn:hover {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}
.color-copy-btn code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: var(--fs-xs);
}
.preview-content,
.preview-editor {
  flex: 1;
  min-height: 0;
  margin: 10px;
  padding: 13px;
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: var(--r-md);
  background: var(--surface-2);
  color: var(--text);
  font: inherit;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  user-select: text;
}
.preview-editor { resize: none; }
.preview-editor:focus { border-color: var(--accent); }
.preview-foot {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 10px 10px;
  color: var(--muted);
  font-size: var(--fs-xs);
}
.preview-foot > span { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.preview-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.preview-action {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  border-radius: var(--r-sm);
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
  white-space: nowrap;
}
.preview-action.split-toggle { padding: 5px 8px; gap: 6px; }
.split-toggle:hover { background: var(--selected); }
@media (max-width: 375px) {
  .preview-size.with-split { display: none; }
}
.preview-action.secondary {
  border: 1px solid var(--border-strong);
  background: var(--surface-2);
  color: var(--text);
  font-weight: 500;
}
.preview-action.secondary:hover:not(:disabled, [aria-disabled="true"]) {
  border-color: var(--accent);
  background: var(--accent-soft);
  color: var(--accent);
}
.preview-action:is(:disabled, [aria-disabled="true"]) { opacity: .5; }
.preview-action kbd { font: inherit; font-size: var(--fs-xs); font-weight: 400; }
.ocr-copied, .ocr-flag { color: var(--accent); }
.ocr-search {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0 10px 10px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border);
  font-size: var(--fs-xs);
  color: var(--muted);
}
.ocr-search > span { flex: 1; line-height: 1.5; }
@media (max-width: 370px) {
  .preview-action { padding-inline: 9px; }
}
.preview-error,
.preview-loading {
  margin: 10px 10px 0;
  color: var(--danger);
  font-size: var(--fs-sm);
}
.preview-error {
  max-height: 25%;
  overflow-y: auto;
  overflow-wrap: anywhere;
}
.preview-loading { color: var(--muted); }

.settings-btn { position: relative; }
.update-dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: #e5484d; }
.settings-btn .update-dot { position: absolute; top: 5px; right: 5px; }
.hex-preview { display: flex; align-items: center; gap: 10px; min-height: 44px; }
.hex-swatch { width: 40px; height: 40px; flex: none; overflow: hidden; border: 1px solid var(--border-strong); border-radius: var(--r-sm); background: repeating-conic-gradient(#ccc 0 25%, #fff 0 50%) 0 0 / 10px 10px; }
.hex-swatch > span { display: block; width: 100%; height: 100%; }
</style>
