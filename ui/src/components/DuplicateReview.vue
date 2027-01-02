<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";
import { api, type DuplicateItem, type DuplicatePreview, type Group } from "../api";
import ClipIcon from "./ClipIcon.vue";

const props = defineProps<{ groups: Group[] }>();
const emit = defineEmits<{ close: [] }>();
const dialog = ref<HTMLDialogElement>();
const reviewList = ref<HTMLDivElement>();
const review = shallowRef<DuplicatePreview>();
const deleting = ref(false);
const deleted = ref<number>();
const stale = ref(false);
const error = ref("");
const names = computed(() => new Map(props.groups.map(group => [group.id, group.name])));
const multipleGroups = computed(() => review.value?.groups.some(group => group.groupIds.length > 1));
let request: string | undefined;
let disposed = false;

const date = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit",
});

function describe(item: DuplicateItem) {
  return [
    item.favorite && "收藏",
    item.hasNote && "有备注",
    ...item.groupIds.map(id => names.value.get(id) ?? "分组 #" + id),
    item.bytes + " 字节",
    date.format(item.updatedAt),
  ].filter(Boolean).join(" · ");
}

async function scan() {
  reviewList.value?.focus({ preventScroll: true });
  review.value = undefined;
  error.value = "";
  request = "dedup-" + crypto.getRandomValues(new Uint32Array(3)).join("-");
  try {
    const result = await api.previewDuplicates(request);
    if (!disposed) review.value = result;
  } catch (e) {
    if (!disposed) error.value = "读取重复记录失败：" + String(e);
  } finally {
    request = undefined;
  }
}

async function confirm(event: MouseEvent) {
  const current = review.value;
  if (event.detail > 1 || !current?.deleteCount || !current.revision || deleting.value) return;
  reviewList.value?.focus({ preventScroll: true });
  deleting.value = true;
  try {
    const result = await api.clearDuplicates(current.revision);
    if (disposed) return;
    review.value = undefined;
    if (result === null) {
      stale.value = true;
      void scan();
    } else {
      stale.value = false;
      deleted.value = result;
    }
  } catch (e) {
    review.value = undefined;
    stale.value = false;
    error.value = "清理失败，请重新检查：" + String(e);
  } finally {
    // A changed revision can replace the list before the browser clamps its old scroll offset.
    if (reviewList.value) reviewList.value.scrollTop = 0;
    deleting.value = false;
  }
}

function close() {
  if (!deleting.value) emit("close");
}

onMounted(() => {
  dialog.value?.showModal();
  void scan();
});

onBeforeUnmount(() => {
  disposed = true;
  if (request) void api.cancelHistoryRead(request).catch(() => {});
  dialog.value?.close();
});
</script>

<template>
  <dialog ref="dialog" class="dedup" aria-labelledby="dedup-title" @cancel.prevent="close">
    <header>
      <h2 id="dedup-title"><ClipIcon name="copy" />一键清除重复</h2>
      <strong v-if="review?.deleteCount" role="status">
        全部历史 · {{ review.groups.length }} 组重复，将永久删除 {{ review.deleteCount }} 条
      </strong>
    </header>
    <div ref="reviewList" class="review" tabindex="0" autofocus>
      <p v-if="stale" role="alert" class="warning">记录已变化，未删除。请核对新预览后再确认。</p>
      <p v-if="error" role="alert" class="warning">{{ error }}</p>
      <p v-else-if="deleted !== undefined" class="result" role="status">已删除 {{ deleted }} 条重复记录</p>
      <p v-else-if="!review" class="result" role="status">正在检查全部历史…</p>
      <p v-else-if="!review.deleteCount" class="result" role="status">没有可清理的重复记录</p>
      <template v-else>
        <p class="rules">忽略首尾空白、行尾空白和换行格式。每组保留收藏、备注、分组信息最全的一条，同分保留最近更新的原文。合并收藏、备注、分组、置顶和模板，累计使用次数。</p>
        <p v-if="multipleGroups" class="warning">跨分组记录在本机保留所有分组，导出备份仅含主分组。</p>
        <article v-for="group in review.groups" :key="group.keep.id">
          <div class="summary">
            <b>保留 #{{ group.keep.id }}</b>
            <span>删除 {{ group.remove.length }} 条</span>
          </div>
          <div class="preview">{{ group.keep.preview }}</div>
          <div class="metadata">{{ describe(group.keep) }}</div>
          <div v-for="item in group.remove" :key="item.id" class="removed">
            <div class="metadata">删除 #{{ item.id }} · {{ describe(item) }}</div>
            <div class="preview">{{ item.preview }}</div>
          </div>
        </article>
      </template>
    </div>
    <footer>
      <button type="button" :disabled="deleting" @click="close">{{ deleted !== undefined || review?.deleteCount === 0 ? "关闭" : "取消" }}</button>
      <button v-if="error" type="button" @click="scan">重新预览</button>
      <button v-if="review?.deleteCount" type="button" class="danger" :disabled="deleting || !review.revision" @click="confirm">
        {{ deleting ? "清理中…" : "确认清理全部" }}
      </button>
    </footer>
  </dialog>
</template>

<style scoped>
.dedup {
  width: min(460px, calc(100% - 20px));
  max-width: none;
  max-height: calc(100% - 20px);
  margin: auto;
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: var(--r-lg);
  background: var(--elevated);
  color: var(--text);
  box-shadow: var(--shadow-pop);
  overflow: hidden;
  font-size: var(--fs-md);
}
.dedup[open] { display: flex; flex-direction: column; }
.dedup::backdrop { background: rgb(0 0 0 / 35%); }
header { padding: 14px 14px 10px; border-bottom: 1px solid var(--divider); }
h2 { margin: 0; display: flex; align-items: center; gap: 6px; font-size: var(--fs-lg); }
strong { display: block; margin-top: 6px; }
.review { overflow: auto; padding: 12px 14px; overflow-wrap: anywhere; line-height: 1.55; }
.review:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
p { margin: 0; }
.rules, .metadata { font-size: var(--fs-sm); color: var(--text-2); }
.warning { padding: 6px 8px; background: var(--danger-soft); border-radius: var(--r-sm); margin: 6px 0; }
.result { text-align: center; padding: 16px 0; }
article {
  margin-top: 10px;
  padding: 9px 10px;
  border: 1px solid var(--divider);
  border-radius: var(--r-md);
  background: var(--surface-2);
  content-visibility: auto;
  contain-intrinsic-size: auto 138px;
}
.summary { display: flex; justify-content: space-between; gap: 6px; font-size: var(--fs-sm); }
.summary b { color: var(--accent); }
.preview { white-space: pre-wrap; user-select: text; }
.removed { margin-top: 6px; padding-top: 6px; border-top: 1px solid var(--divider); color: var(--text-2); }
footer { display: flex; justify-content: flex-end; gap: 8px; padding: 10px 14px; border-top: 1px solid var(--divider); }
button { padding: 6px 12px; border: 1px solid var(--border-strong); border-radius: var(--r-sm); }
button:not(.danger):hover:not(:disabled) { background: var(--hover); }
button.danger {
  color: var(--surface);
  background: var(--danger-fill);
  border-color: var(--danger-fill);
  font-weight: 600;
}
button.danger:hover:not(:disabled) { filter: brightness(0.93); }
button:disabled { opacity: 0.55; cursor: default; }
</style>
