<script setup lang="ts">
import { computed } from "vue";
import type { Scope } from "../api";
import ClipIcon from "./ClipIcon.vue";

const props = defineProps<{
  scope: Scope;
  captureHint?: string;
  searching: boolean;
  loading: boolean;
  choosing: boolean;
  error: string;
  cleaning: boolean;
  paused: number;
  filtered: boolean;
}>();
defineEmits<{ retry: []; all: []; clear: [] }>();

const failed = computed(() => !!props.error && !props.loading && !props.choosing);
const message = computed(() => {
  if (props.choosing) return { icon: "search", title: "选择筛选指令" } as const;
  if (props.loading) return { icon: "search", title: props.searching ? "正在查找…" : "正在读取历史…" } as const;
  if (props.error) return { icon: "refresh", title: "读取历史失败", hint: props.error } as const;
  if (props.cleaning) return {
    icon: "trash", title: "没有需要清理的记录", hint: "按 Esc 返回筛选结果。收藏、置顶和分组记录受保护。",
  } as const;
  if (props.searching) return {
    icon: "search",
    title: props.scope === "fav" ? "收藏里没有匹配的记录" :
      props.scope === "group" ? "当前分组没有匹配的记录" : "没有匹配的记录",
    hint: props.scope !== "all" ? "可以保留搜索条件，换到全部记录中查找。" :
      props.filtered ? "试试移除上方的筛选条件，或换个关键词。" : "试试更短的关键词，或输入 / 查看筛选指令。",
  } as const;
  if (props.scope === "fav") return {
    icon: "star", title: "还没有收藏", hint: "点击记录上的星标，或选中记录后按 Ctrl+S 收藏。",
  } as const;
  if (props.scope === "group") return {
    icon: "folder", title: "这个分组是空的", hint: "在剪贴板中右键点击记录，选择要移入的分组。",
  } as const;
  if (props.paused) return {
    icon: "pause", title: props.paused === -2 ? "将忽略下一次复制" : "记录已暂停",
    hint: "点击上方提示条可恢复记录。",
  } as const;
  if (props.captureHint) return {
    icon: "pause", title: "本机记录未开启", hint: props.captureHint,
  } as const;
  return {
    icon: "clipboard", title: "还没有记录", hint: "复制一段文字或一张图片，它就会出现在这里。",
  } as const;
});
</script>

<template>
  <li class="empty" :class="{ failed }" :aria-busy="loading">
    <span class="empty-icon" :class="{ loading: loading && !choosing }">
      <ClipIcon :name="message.icon" />
    </span>
    <div :role="failed ? 'status' : undefined">
      <strong>{{ message.title }}</strong>
      <p v-if="message.hint" :tabindex="failed ? 0 : undefined">{{ message.hint }}</p>
    </div>
    <div v-if="!loading && !choosing" class="empty-actions">
      <button v-if="error" type="button" @click="$emit('retry')">重试读取</button>
      <template v-else-if="!cleaning">
        <button v-if="scope !== 'all'" type="button" @click="$emit('all')">
          {{ searching ? "在全部记录中查找" : "查看全部记录" }}
        </button>
        <button v-if="searching" type="button" @click="$emit('clear')">清空搜索</button>
      </template>
    </div>
  </li>
</template>

<style scoped>
.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: clamp(16px, 8vh, 52px) 14px 12px;
  text-align: center;
  color: var(--muted);
  overflow-wrap: anywhere;
}
.empty-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  color: var(--accent);
  background: var(--accent-soft);
  border-radius: var(--r-lg);
}
.failed { max-height: 100%; gap: 9px; padding-top: clamp(12px, 4vh, 32px); }
.failed .empty-icon {
  flex: none;
  width: 34px;
  height: 34px;
  color: var(--danger);
  background: var(--danger-soft);
}
.failed [role="status"] {
  display: flex;
  flex-direction: column;
  min-height: 0;
  max-width: 100%;
}
.failed p {
  overflow: auto;
  overscroll-behavior: contain;
  padding: 6px 9px;
  text-align: left;
  user-select: text;
  color: var(--text-2);
  background: var(--surface-2);
  border: 1px solid var(--border);
  border-radius: var(--r-sm);
}
.failed .empty-actions { flex: none; }
.empty-icon.loading svg { animation: empty-spin 0.9s linear infinite; }
@keyframes empty-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) {
  .empty-icon.loading svg { animation: none; }
}
.empty-icon svg { width: 21px; height: 21px; }
strong { font-size: var(--fs-lg); font-weight: 600; color: var(--text); }
p { margin: 5px 0 0; max-width: 22em; line-height: 1.6; }
.empty-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 8px; }
.empty-actions:empty { display: none; }
.empty-actions button {
  padding: 6px 11px;
  font-weight: 500;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  color: var(--text-2);
  border-radius: var(--r-md);
}
.empty-actions button:first-child { background: var(--accent-soft); color: var(--accent); border-color: transparent; }
.empty-actions button:hover { border-color: var(--accent); }
</style>
