<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { api, type Clip, type ComboSeparator } from "../api";
import ClipIcon from "./ClipIcon.vue";

const emit = defineEmits<{ back: [] }>();
const search = ref<HTMLInputElement>();
const query = ref("");
const candidates = shallowRef<Clip[]>([]);
const picks = ref<Clip[]>([]);
const choices = {
  tab: "Tab · 下一格",
  space: "Space · 空格",
  enter: "Enter · 回车",
  none: "不插入",
  text: "自定义文字",
} as const;
type Choice = keyof typeof choices;
const separator = ref<ComboSeparator>("tab");
// Overrides belong to gaps, so rearranging the clips leaves the separators in place.
const gaps = ref<(ComboSeparator | null)[]>([]);
const separators = computed(() => gaps.value.map(gap => gap ?? separator.value));
const editor = ref<HTMLDialogElement>();
const editing = ref<number | null>(null);
const draft = ref<Choice | "inherit">("text");
const text = ref("");
const textInput = ref<HTMLInputElement>();
const validText = computed(() => text.value.length > 0 && [...text.value].length <= 128 &&
  !/[\p{Cc}\p{Zl}\p{Zp}]/u.test(text.value));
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

watch(draft, async mode => {
  if (mode === "text" && editor.value?.open) {
    await nextTick();
    textInput.value?.focus();
  }
});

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
  if (clip.kind === "image") return clip.note || (clip.width && clip.height ? "图片 " + clip.width + " × " + clip.height : "图片");
  return clip.preview;
}
function indexOf(clip: Clip) {
  return picks.value.findIndex(pick => pick.id === clip.id);
}
function toggle(clip: Clip) {
  if (busy.value) return;
  error.value = "";
  const index = indexOf(clip);
  if (index >= 0) {
    picks.value.splice(index, 1);
    if (gaps.value.length) gaps.value.splice(Math.min(index, gaps.value.length - 1), 1);
  } else if (picks.value.length < max) {
    if (picks.value.length) gaps.value.push(null);
    picks.value.push(clip);
  } else error.value = "每组最多 32 条，请先移除一条";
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
function describe(value: ComboSeparator) {
  return typeof value === "string" ? choices[value] : "「" + value.text + "」";
}
function chooseDefault(event: Event) {
  const select = event.target as HTMLSelectElement;
  const choice = select.value as Choice;
  if (choice === "text") {
    select.value = typeof separator.value === "string" ? separator.value : "text";
    edit(null);
  } else {
    separator.value = choice;
  }
}
async function edit(index: number | null) {
  if (busy.value) return;
  editing.value = index;
  const value = index === null ? separator.value : gaps.value[index];
  draft.value = index === null ? "text" : value === null ? "inherit" : typeof value === "string" ? value : "text";
  text.value = value && typeof value === "object" ? value.text : "";
  await nextTick();
  editor.value?.showModal();
  textInput.value?.select();
}
function apply() {
  if (busy.value || (draft.value === "text" && !validText.value)) return;
  const value = draft.value === "text" ? { text: text.value } : draft.value;
  if (editing.value === null) {
    if (value !== "inherit") separator.value = value;
  } else {
    gaps.value[editing.value] = value === "inherit" ? null : value;
  }
  editor.value?.close();
}
async function confirm() {
  if (busy.value || picks.value.length < 2) return;
  busy.value = true;
  error.value = "";
  try {
    await api.armPasteCombo(picks.value.map(({ id, updatedAt }) => ({ id, updatedAt })), separators.value);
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
    <div class="order"><strong>粘贴顺序</strong><span>拖动排序 · 点 ＋ 单独设置</span></div>
    <ol aria-label="粘贴顺序">
      <li v-for="(clip, i) in picks" :key="clip.id" :draggable="!busy" :class="{ over: over === i }"
        @dragstart="start($event, i)" @dragend="end" @dragover.prevent="over = i" @drop.prevent="drop(i)">
        <div class="step">
          <b>{{ i + 1 }}</b><span class="name">{{ label(clip) }}</span>
          <button :aria-label="'上移第 ' + (i + 1) + ' 条'" :disabled="busy || !i" @click="move(i, i - 1)">↑</button>
          <button :aria-label="'下移第 ' + (i + 1) + ' 条'" :disabled="busy || i === picks.length - 1" @click="move(i, i + 1)">↓</button>
          <button :aria-label="'移除第 ' + (i + 1) + ' 条'" :disabled="busy" @click="toggle(clip)"><ClipIcon name="close" /></button>
        </div>
        <div v-if="i < gaps.length" class="gap">
          <button type="button" :class="{ custom: gaps[i] !== null }" :disabled="busy" @click="edit(i)"
            :aria-label="'第 ' + (i + 1) + '、' + (i + 2) + ' 条之间插入：' + describe(separators[i])"
            :title="(gaps[i] === null ? '跟随默认：' : '单独设置：') + describe(separators[i])">
            <ClipIcon name="plus" /><span>{{ describe(separators[i]) }}</span>
          </button>
        </div>
      </li>
      <li v-if="!picks.length" class="empty">至少选择两条，换关键词后保留已选项</li>
    </ol>
    <footer>
      <label>默认
        <select :value="typeof separator === 'string' ? separator : 'text'" :disabled="busy"
          aria-label="切换键" @change="chooseDefault">
          <option v-for="(label, key) in choices" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <button v-if="typeof separator !== 'string'" type="button" class="literal" aria-label="编辑默认文字"
        :title="describe(separator)" :disabled="busy" @click="edit(null)">{{ describe(separator) }}</button>
      <button class="confirm" :disabled="busy || picks.length < 2" @click="confirm">确认组合</button>
    </footer>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else class="hint">确认后定位光标，按住 <kbd>Ctrl</kbd> 连按两次 <kbd>V</kbd> 再松开。
      <strong v-if="separators.includes('enter') || separator === 'enter'">Enter 可能发送消息或提交表单。</strong>
      <template v-else>仅生效一次，重开面板可取消。</template>
    </p>
    <dialog ref="editor" aria-labelledby="gap-title" @keydown.esc.stop>
      <form @submit.prevent="apply">
        <strong id="gap-title">{{ editing === null ? "默认插入文字" : "第 " + (editing + 1) + "、" + (editing + 2) + " 条之间" }}</strong>
        <select v-if="editing !== null" v-model="draft" aria-label="插入方式">
          <option value="inherit">跟随默认 · {{ describe(separator) }}</option>
          <option v-for="(label, key) in choices" :key="key" :value="key">{{ label }}</option>
        </select>
        <template v-if="draft === 'text'">
          <input ref="textInput" v-model="text" aria-label="插入文字" placeholder="输入符号或文字" spellcheck="false" :aria-invalid="!!text && !validText" />
          <div class="symbols">
            <button v-for="symbol in [',', '、', '，', '；', ' / ']" :key="symbol" type="button"
              @click="text = symbol; textInput?.focus()">{{ symbol }}</button>
          </div>
          <p :role="text && !validText ? 'alert' : undefined">{{ text && !validText ? "请输入不含控制符的单行文字，最多 128 个字符。" : "保留前后空格，限单行 128 个字符。" }}</p>
        </template>
        <p v-else-if="draft === 'enter'">Enter 可能发送消息或提交表单。</p>
        <footer>
          <button type="button" class="cancel" @click="editor?.close()">取消</button>
          <button type="submit" class="confirm" :disabled="draft === 'text' && !validText">应用</button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<style scoped>
.combo {
  display: flex; flex-direction: column; gap: 8px; min-height: 0; flex: 1; padding: 10px 12px;
  font-size: var(--fs-md); color: var(--text);
}
header, .order, footer, footer label, .find, .candidate, .step {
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
.candidate, .step { width: 100%; min-height: 30px; padding: 3px 6px; border-radius: var(--r-sm); }
.name { flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; text-align: left; }
li { list-style: none; border-radius: var(--r-sm); }
.step { cursor: grab; gap: 4px; }
.step button { display: grid; place-items: center; width: 24px; height: 24px; border-radius: var(--r-sm); }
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
.gap { display: flex; align-items: center; gap: 6px; margin: 0 9px; }
.gap::before, .gap::after { content: ""; height: 1px; background: var(--border-strong); flex: 1; }
.gap button, .literal { display: flex; align-items: center; gap: 3px; min-width: 0; max-width: 80%;
  height: 23px; padding: 0 8px; border-radius: 12px; color: var(--muted); font-size: var(--fs-sm); }
.gap button.custom, .literal { background: var(--accent-soft); color: var(--accent); }
.gap span, .literal { overflow: hidden; text-overflow: ellipsis; white-space: pre; }
.literal { display: block; flex: 1; height: 30px; }
.gap :deep(svg) { width: 13px; height: 13px; color: var(--accent); flex: none; }
footer label { white-space: nowrap; }
footer .confirm { flex: none; }
dialog { padding: 0; border: 1px solid var(--border-strong); border-radius: var(--r-md); color: var(--text);
  background: var(--surface); width: min(292px, calc(100% - 24px)); margin: auto; }
dialog::backdrop { background: rgb(0 0 0 / .42); }
form { display: grid; gap: 10px; padding: 14px; grid-template-columns: minmax(0, 1fr); }
form input { height: 34px; border: 1px solid var(--border-strong); border-radius: var(--r-sm); padding: 0 8px; }
form input:focus { border-color: var(--accent); outline: 1px solid var(--accent); }
form select { min-width: 0; width: 100%; }
.symbols { display: flex; gap: 6px; }
.symbols button, .cancel { padding: 5px 10px; background: var(--hover); border-radius: var(--r-sm); }
.symbols button { flex: 1; }
.symbols button:hover, .cancel:hover, .literal:hover { background: var(--selected); }
.hint strong { color: var(--danger-on-soft); }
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
