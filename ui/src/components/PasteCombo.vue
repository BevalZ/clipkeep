<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { api, type Clip } from "../api";
import ClipIcon from "./ClipIcon.vue";

const emit = defineEmits<{ back: [] }>();
const search = ref<HTMLInputElement>();
const query = ref("");
const candidates = shallowRef<Clip[]>([]);
const picks = ref<Clip[]>([]);
const separator = ref<"tab" | "space" | "none">("tab");
const busy = ref(false);
const loading = ref(false);
const more = ref(false);
const error = ref("");
const drag = ref<number | null>(null);
const over = ref<number | null>(null);
const pageSize = 40;
const max = 32;
let timer = 0;
let pending = "";

function cancelRead() {
  clearTimeout(timer);
  if (pending) void api.cancelHistoryRead(pending).catch(() => {});
  pending = "";
}

async function load() {
  const id = pending = crypto.randomUUID();
  const offset = candidates.value.length;
  loading.value = true;
  error.value = "";
  try {
    const rows = await api.listClips("all", null, query.value, offset, pageSize + 1, id);
    if (pending !== id) return;
    more.value = rows.length > pageSize;
    const seen = new Set(candidates.value.map(clip => clip.id));
    candidates.value = [...candidates.value, ...rows.slice(0, pageSize).filter(row => !seen.has(row.id))];
  } catch (e) {
    if (pending === id) error.value = "读取候选失败：" + String(e);
  } finally {
    if (pending === id) {
      pending = "";
      loading.value = false;
    }
  }
}

watch(query, () => {
  cancelRead();
  candidates.value = [];
  more.value = false;
  loading.value = true;
  timer = window.setTimeout(load, 120);
});
onMounted(() => {
  search.value?.focus();
  void load();
});
onBeforeUnmount(cancelRead);

function label(clip: Clip) {
  if (clip.kind === "image") return clip.note || "图片 " + clip.width + " × " + clip.height;
  return clip.preview;
}
function indexOf(clip: Clip) {
  return picks.value.findIndex(pick => pick.id === clip.id);
}
function toggle(clip: Clip) {
  if (busy.value) return;
  error.value = "";
  const index = indexOf(clip);
  if (index >= 0) picks.value.splice(index, 1);
  else if (picks.value.length < max) picks.value.push(clip);
  else error.value = "每组最多 32 条，请先移除一条";
}
function move(from: number, to: number) {
  if (busy.value || from === to || to < 0 || to >= picks.value.length) return;
  const [clip] = picks.value.splice(from, 1);
  picks.value.splice(to, 0, clip);
}
function start(e: DragEvent, index: number) {
  if (!e.dataTransfer || busy.value) return;
  drag.value = index;
  e.dataTransfer.effectAllowed = "move";
  e.dataTransfer.setData("text/plain", String(index + 1));
}
function end() {
  drag.value = over.value = null;
}
function drop(to: number) {
  if (drag.value !== null) move(drag.value, to);
  end();
}
async function confirm() {
  if (busy.value || picks.value.length < 2) return;
  busy.value = true;
  error.value = "";
  try {
    await api.armPasteCombo(picks.value.map(({ id, updatedAt }) => ({ id, updatedAt })), separator.value);
  } catch (e) {
    error.value = String(e);
    busy.value = false;
  }
}
</script>

<template>
  <section class="combo" aria-labelledby="combo-heading" @keydown.esc.stop.prevent="!busy && emit('back')">
    <header>
      <button class="icon-btn" aria-label="返回列表" title="返回列表 (Esc)" :disabled="busy" @click="emit('back')"><ClipIcon name="back" /></button>
      <strong id="combo-heading">粘贴 Combo</strong>
      <span role="status">已选 {{ picks.length }} / {{ max }}</span>
    </header>
    <label class="find">
      <ClipIcon name="search" />
      <input ref="search" v-model="query" aria-label="搜索组合候选" placeholder="搜索记录或备注，点选加入组合" spellcheck="false" />
      <button v-if="query" class="icon-btn" aria-label="清空搜索" @click="query = ''; search?.focus()"><ClipIcon name="close" /></button>
    </label>
    <div class="candidates" aria-label="组合候选" role="group" :aria-busy="loading">
      <button v-for="row in candidates" :key="row.id" class="candidate" :aria-pressed="indexOf(row) >= 0"
        :disabled="busy" @click="toggle(row)">
        <ClipIcon :name="row.kind === 'image' ? 'image' : 'file-text'" />
        <span class="name">{{ label(row) }}</span>
        <b v-if="indexOf(row) >= 0">{{ indexOf(row) + 1 }}</b><ClipIcon v-else name="plus" />
      </button>
      <p v-if="loading">正在查找…</p>
      <button v-else-if="more" class="more" @click="load">加载更多</button>
      <p v-else-if="!candidates.length && !error">没有匹配的记录</p>
    </div>
    <div class="order"><strong>粘贴顺序</strong><span>拖动或用箭头调整</span></div>
    <ol aria-label="粘贴顺序">
      <li v-for="(clip, i) in picks" :key="clip.id" :draggable="!busy" :class="{ over: over === i }"
        @dragstart="start($event, i)" @dragend="end" @dragover.prevent="over = i" @drop.prevent="drop(i)">
        <b>{{ i + 1 }}</b><span class="name">{{ label(clip) }}</span>
        <button :aria-label="'上移第 ' + (i + 1) + ' 条'" :disabled="busy || !i" @click="move(i, i - 1)">↑</button>
        <button :aria-label="'下移第 ' + (i + 1) + ' 条'" :disabled="busy || i === picks.length - 1" @click="move(i, i + 1)">↓</button>
        <button :aria-label="'移除第 ' + (i + 1) + ' 条'" :disabled="busy" @click="toggle(clip)"><ClipIcon name="close" /></button>
      </li>
      <li v-if="!picks.length" class="empty">至少选择两条，换关键词后保留已选项</li>
    </ol>
    <footer>
      <label>切换键
        <select v-model="separator" :disabled="busy" aria-label="切换键">
          <option value="tab">Tab · 下一格</option>
          <option value="space">Space · 空格</option>
          <option value="none">不插入</option>
        </select>
      </label>
      <button class="confirm" :disabled="busy || picks.length < 2" @click="confirm">确认组合</button>
    </footer>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else class="hint">确认后定位光标，按住 <kbd>Ctrl</kbd> 连按两次 <kbd>V</kbd> 后松开，自动粘贴一次。重新打开面板可取消。</p>
  </section>
</template>

<style scoped>
.combo {
  display: flex; flex-direction: column; gap: 8px; min-height: 0; flex: 1; padding: 10px 12px;
  font-size: var(--fs-md); color: var(--text);
}
header, .order, footer, footer label, .find, .candidate, li {
  display: flex; align-items: center; gap: 7px; min-width: 0;
}
header span, .order span, p, .empty { font-size: var(--fs-sm); color: var(--muted); }
header span, .order span, .confirm { margin-left: auto; }
.find, .candidates, ol, select {
  background: var(--surface); border: 1px solid var(--border-strong); border-radius: var(--r-md);
}
.find { height: 34px; padding: 0 8px; flex: none; }
.find:focus-within { border-color: var(--accent); }
input { flex: 1; min-width: 0; background: transparent; color: inherit; border: 0; outline: none; }
.candidates, ol { flex: 1 1 0; min-height: 0; overflow-y: auto; padding: 3px; margin: 0; }
.candidates { flex-grow: 1.2; }
.candidate, li { width: 100%; min-height: 30px; padding: 3px 6px; border-radius: var(--r-sm); }
.name { flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; text-align: left; }
li { cursor: grab; gap: 4px; }
li button { display: grid; place-items: center; width: 24px; height: 24px; border-radius: var(--r-sm); }
li.over { box-shadow: inset 0 0 0 1px var(--accent); }
.candidate:hover, li button:hover:enabled { background: var(--hover); }
.candidate[aria-pressed=true] { background: var(--selected); }
b { flex: none; min-width: 21px; line-height: 21px; text-align: center; font-size: var(--fs-sm); color: var(--accent); background: var(--accent-soft); border-radius: 50%; }
.more, .empty, .candidates p { display: block; width: 100%; padding: 9px 4px; text-align: center; cursor: default; }
.more { cursor: pointer; color: var(--accent); }
select, .confirm { height: 32px; padding: 0 9px; font: inherit; }
select { color: var(--text); }
.confirm { background: #1d4ed8; color: white; border-radius: var(--r-md); font-weight: 600; }
.confirm:hover:enabled { background: #1e40af; }
button:disabled { opacity: .52; cursor: default; }
button:focus-visible, select:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
.confirm:focus-visible { outline-color: white; outline-offset: -4px; }
p { margin: 0; line-height: 1.5; }
p[role=alert] { color: var(--danger-on-soft); }
kbd { font: inherit; font-weight: 600; color: var(--text); }
@media (max-height: 450px) {
  .combo { padding: 6px 9px; gap: 5px; }
}
</style>
