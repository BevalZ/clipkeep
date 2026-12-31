<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "../api";
import notes from "../releaseNotes.json";
import ClipIcon from "./ClipIcon.vue";

const emit = defineEmits<{ shown: []; close: [] }>();
const dialog = ref<HTMLDialogElement>();
const failed = ref(false);

async function openRelease() {
  try {
    await api.openExternalUrl(`https://github.com/BevalZ/clipkeep/releases/tag/v${notes.version}`);
    failed.value = false;
  } catch {
    failed.value = true;
  }
}

onMounted(() => {
  dialog.value!.showModal();
  emit("shown");
});
onBeforeUnmount(() => dialog.value?.close());
</script>

<template>
  <dialog ref="dialog" class="release-notes" aria-labelledby="notes-title" @cancel.prevent="emit('close')">
    <header>
      <img src="/brand/clipferry.svg" alt="" width="28" height="28" draggable="false" />
      <h2 id="notes-title">更新说明</h2>
      <span>v{{ notes.version }}</span>
      <button type="button" class="icon-btn" aria-label="关闭更新说明" @click="emit('close')">
        <ClipIcon name="close" />
      </button>
    </header>
    <div class="highlights">
      <section v-for="item in notes.highlights" :key="item.title">
        <h3>{{ item.title }}</h3>
        <p>{{ item.body }}</p>
      </section>
      <p v-if="failed" role="alert">无法打开浏览器，请稍后重试。</p>
    </div>
    <footer>
      <button type="button" class="link" @click="openRelease">完整说明 <ClipIcon name="external-link" /></button>
      <button type="button" class="done" autofocus @click="emit('close')">知道了</button>
    </footer>
  </dialog>
</template>

<style scoped>
dialog {
  width: min(352px, calc(100% - 28px));
  max-width: none;
  max-height: calc(100% - 28px);
  margin: auto;
  padding: 0;
  overflow: hidden;
  color: var(--text);
  background: var(--elevated);
  border: 1px solid var(--border-strong);
  border-radius: var(--r-lg);
  box-shadow: var(--shadow-pop);
  font-size: var(--fs-md);
}
dialog[open] { display: flex; flex-direction: column; }
dialog::backdrop { background: rgb(0 0 0 / 32%); }
header, footer { flex: none; display: flex; align-items: center; gap: 8px; }
header { padding: 14px 12px 0 18px; }
header span { color: var(--muted); font-size: var(--fs-sm); }
header button { margin-left: auto; }
h2, h3, p { margin: 0; }
h2 { font-size: 16px; }
h3 { font-size: var(--fs-md); font-weight: 600; }
.highlights { padding: 16px 20px; overflow: auto; overflow-wrap: anywhere; }
section + section { margin-top: 14px; }
p { margin-top: 4px; line-height: 1.55; color: var(--text-2); }
[role="alert"] { color: var(--danger); }
footer { padding: 12px 18px; border-top: 1px solid var(--border); justify-content: space-between; }
.link { display: flex; align-items: center; gap: 4px; color: var(--accent); }
.link:hover { text-decoration: underline; }
.link svg { width: 13px; height: 13px; }
.done { padding: 7px 20px; border-radius: var(--r-sm); color: var(--surface); background: var(--accent); font-weight: 600; }
.done:hover { filter: brightness(.94); }
</style>
