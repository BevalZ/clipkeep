<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { splitPreview, type PreviewPart } from "../previewParts";
import ClipIcon from "./ClipIcon.vue";

const props = defineProps<{ copyOnly?: boolean; text: string; busy: boolean; message: string; error: string }>();
const emit = defineEmits<{ transfer: [part: PreviewPart, paste: boolean] }>();
// The picker lives for one read-only snapshot and is discarded on return.
const { parts, limited } = splitPreview(props.text);
const list = ref<HTMLElement>();
const active = ref(0);

function display(part: PreviewPart) {
  if (part.label === "密钥" || part.label === "验证码") {
    return part.value.length > 8 ? "•••••• " + part.value.slice(-4) : "••••••";
  }
  return part.value.length > 240 ? part.value.slice(0, 237) + "…" : part.value;
}

function select(index: number) {
  const row = list.value?.children[index];
  const button = row?.querySelector("button");
  if (!button) return;
  button.focus({ preventScroll: true });
  row?.scrollIntoView({ block: "nearest" });
}

onMounted(() => select(0));

// A wrapped error shrinks the list. Keep the focused row above the footer.
watch(() => props.error, () => {
  const row = list.value?.children[active.value];
  if (row?.contains(document.activeElement)) row.scrollIntoView({ block: "nearest" });
}, { flush: "post" });

function transfer(index: number, paste: boolean) {
  if (!props.busy && parts[index]) emit("transfer", parts[index], paste && !props.copyOnly);
}

function onKey(event: KeyboardEvent) {
  const { key, shiftKey, repeat } = event;
  const ctrl = event.ctrlKey || event.metaKey;
  if ((ctrl && !shiftKey && key.toLowerCase() === "c") || (shiftKey && !ctrl && key === "Enter")) {
    if (!repeat) transfer(active.value, false);
  } else if (ctrl || shiftKey) {
    if (key === "Enter" || key === " ") event.preventDefault();
    return;
  } else if (/^[1-9]$/.test(key)) {
    if (!repeat) transfer(Number(key) - 1, true);
  } else if (key === "ArrowUp") select(Math.max(0, active.value - 1));
  else if (key === "ArrowDown") select(Math.min(parts.length - 1, active.value + 1));
  else if (key === "Home") select(0);
  else if (key === "End") select(parts.length - 1);
  else if (key === "Enter" || key === " ") {
    // Honor keyboard focus on the header and each row's copy button.
    if (!repeat && event.target instanceof HTMLButtonElement) return;
    if (!repeat && key === "Enter") transfer(active.value, true);
  } else return;
  event.preventDefault();
}
defineExpose({ onKey });
</script>

<template>
  <ol v-if="parts.length" class="parts" ref="list" :aria-label="copyOnly ? '可复制的片段' : '可粘贴的片段'" :aria-busy="busy">
    <li v-for="(part, i) in parts" :key="i" :class="{ active: active === i }" @focusin="active = i">
      <button class="pick" :tabindex="active === i ? 0 : -1" :aria-disabled="busy"
              :title="copyOnly ? '复制' : i < 9 ? '粘贴 (' + (i + 1) + ')' : '粘贴 (Enter)'" @click="transfer(i, true)">
        <kbd v-if="i < 9">{{ i + 1 }}</kbd>
        <span v-else class="ordinal">{{ i + 1 }}</span>
        <span class="label">{{ part.label }}</span>
        <bdi>{{ display(part) }}</bdi>
      </button>
      <button class="icon-btn" :tabindex="active === i ? 0 : -1" :aria-disabled="busy"
              :aria-label="'仅复制第 ' + (i + 1) + ' 项' + part.label" title="仅复制 (Ctrl+C / Shift+Enter)"
              @click="transfer(i, false)"><ClipIcon name="copy" /></button>
    </li>
  </ol>
  <div v-else class="empty-parts" role="status">
    <strong>未找到可拆分的片段</strong>
    <span>按 Alt 返回原文，可选中文字复制。</span>
  </div>
  <footer class="parts-foot">
    <span v-if="error" role="alert" tabindex="0">{{ error }}</span>
    <span v-else-if="message || busy" role="status">{{ busy ? '正在准备内容…' : message }}</span>
    <span v-else-if="parts.length && copyOnly">点击或按 1–9 复制 · ↑↓ 选择 · Enter 复制</span>
    <span v-else-if="parts.length">点击或按 1–9 粘贴 · ↑↓ 选择 · Enter 粘贴 · Ctrl+C 复制</span>
    <span v-if="limited">仅显示前 {{ parts.length }} 项</span>
  </footer>
</template>

<style scoped>
.parts {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: none;
  margin: 10px 0;
  padding: 0 10px;
  list-style: none;
}
li {
  display: flex;
  align-items: center;
  gap: 4px;
  border: 1px solid var(--border);
  border-radius: var(--r-md);
  background: var(--surface-2);
  padding-right: 6px;
}
li + li { margin-top: 6px; }
li:hover { background: var(--hover); }
li.active { border-color: var(--accent); background: var(--selected); }
.pick {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 11px 4px 11px 10px;
  min-width: 0;
  flex: 1;
  text-align: left;
  line-height: 1.55;
}
button:focus-visible { outline: 2px solid var(--accent); outline-offset: -3px; border-radius: var(--r-sm); }
kbd, .ordinal {
  width: 20px;
  flex: none;
  text-align: center;
  font: inherit;
  font-size: var(--fs-xs);
  font-variant-numeric: tabular-nums;
  color: var(--muted);
}
kbd { background: var(--surface); border: 1px solid var(--border-strong); border-radius: 5px; }
.active kbd { color: var(--accent); border-color: currentColor; }
.label { flex: none; color: var(--accent); font-size: var(--fs-sm); font-weight: 600; }
bdi { overflow-wrap: anywhere; white-space: pre-wrap; }
.empty-parts { display: grid; flex: 1; align-content: center; justify-items: center; gap: 8px; }
.empty-parts span, .parts-foot { color: var(--muted); font-size: var(--fs-xs); }
.parts-foot { padding: 0 12px 10px; line-height: 1.6; overflow-wrap: anywhere; }
.parts-foot span { display: block; }
[role="alert"] {
  max-height: 6.4em; /* Four lines at the footer's line height. */
  overflow-y: auto;
  color: var(--danger);
}
[role="status"]:not(.empty-parts) { color: var(--accent); }
</style>
