<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { quickFilterOptions, type SearchState } from "../commands";
import ClipIcon from "./ClipIcon.vue";

const props = defineProps<{ query: string; state: SearchState }>();
const emit = defineEmits<{ apply: [next: string] }>();
const options = computed(() => quickFilterOptions(props.query, props.state));
const panel = ref<HTMLElement>();
const focused = ref(0);
const hovered = ref<number | null>(null);
const hint = computed(() => {
  const { item, active, conflict } = options.value[hovered.value ?? focused.value];
  if (conflict) return `与 ${conflict} 冲突，请先移除该条件`;
  return active ? `再次选择可移除「${item.label}」` : item.description;
});

function focus(index: number) {
  panel.value?.querySelectorAll("button")[index]?.focus({ preventScroll: true });
}

onMounted(() => focus(options.value.findIndex(option => !option.conflict)));

function navigate(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return;
  const { key } = event;
  const count = options.value.length;
  const last = count - 1;
  let index = focused.value;
  switch (key) {
    case "ArrowUp":
      // Wrap within the same column even when the last row has only one button.
      if (index >= 2) index -= 2;
      else index = last % 2 === index ? last : last - 1;
      break;
    case "ArrowDown": index = index + 2 < count ? index + 2 : index % 2; break;
    case "ArrowLeft": index--; break;
    case "ArrowRight": index++; break;
    case "Tab": index += event.shiftKey ? -1 : 1; break;
    case "Home": index = 0; break;
    case "End": index = last; break;
    default: return;
  }
  event.preventDefault();
  hovered.value = null;
  focus((index + count) % count);
}
</script>

<template>
  <div id="quick-filters" ref="panel" class="menu-surface quick-filters" role="dialog"
    aria-label="快速筛选" @keydown="navigate" @mouseleave="hovered = null" @click.stop>
    <div class="menu-label">快速筛选<span>方向键选择 · Esc 返回</span></div>
    <div class="choices">
      <button v-for="({ item, active, conflict, next }, index) in options" :key="item.cmd"
        type="button" class="menu-row" :aria-label="item.label" :aria-pressed="active"
        :aria-disabled="!!conflict" aria-describedby="filter-hint"
        @focus="focused = index" @mousemove="hovered = index"
        @click="!conflict && emit('apply', next)">
        <ClipIcon :name="item.icon" />{{ item.label }}
        <ClipIcon v-if="active" class="check" name="check" />
        <code v-else>{{ item.cmd }}</code>
      </button>
    </div>
    <div id="filter-hint" role="status">{{ hint }}</div>
  </div>
</template>

<style scoped>
.quick-filters {
  position: absolute;
  top: calc(100% + 5px);
  right: -1px;
  width: min(100% + 2px, 360px);
  max-height: calc(100vh - 110px);
  overflow-y: auto;
  z-index: 20;
}
.menu-label { justify-content: space-between; }
.menu-label span { font-weight: 400; }
.choices { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 3px; }
.menu-row { gap: 5px; min-height: 32px; padding: 5px 7px; }
.menu-row:last-child:nth-child(odd) { grid-column: 1 / -1; }
@media (max-height: 410px) {
  .menu-row { min-height: 28px; padding-block: 3px; }
  .choices { row-gap: 2px; }
}
.menu-row[aria-pressed=true] { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
.menu-row[aria-pressed=true] svg { color: inherit; }
.menu-row[aria-disabled=true] { color: var(--muted); background: transparent; cursor: not-allowed; }
.menu-row[aria-disabled=true] svg, .menu-row[aria-disabled=true] code { opacity: .55; }
code, .check { margin-left: auto; }
code { font-size: var(--fs-xs); color: var(--muted); }
#filter-hint {
  margin-top: 4px;
  border-top: 1px solid var(--border);
  padding: 6px 8px 3px;
  color: var(--text-2);
  font-size: var(--fs-sm);
  overflow-wrap: anywhere;
}
</style>
