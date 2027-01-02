<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import type { Group } from "../api";
import ClipIcon from "./ClipIcon.vue";

const props = defineProps<{
  enabled: boolean;
  groups: Group[];
  active: number | null;
  filter: string;
}>();
const emit = defineEmits<{
  toggle: [id: number];
  create: [event: MouseEvent];
  manage: [group: Group, event: MouseEvent];
  reorder: [from: number, to: number];
}>();
const tree = ref<HTMLElement>();
const moving = ref<number | null>(null);
const needle = computed(() => props.active === null ? props.filter.trim().toLocaleLowerCase() : "");
const rows = computed(() => needle.value
  ? props.groups.filter(g => g.name.toLocaleLowerCase().includes(needle.value))
  : props.groups);

watch(() => [props.active, props.groups], async () => {
  if (props.active === null) return;
  await nextTick();
  tree.value?.querySelector(".folder.expanded")?.scrollIntoView({ block: "start" });
}, { immediate: true });

function begin(id: number, event: DragEvent) {
  if (!event.dataTransfer || needle.value) return;
  moving.value = id;
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("application/x-clipferry-folder", String(id));
}
function drop(id: number) {
  const from = moving.value;
  moving.value = null;
  if (from !== null && from !== id) emit("reorder", from, id);
}
</script>

<template>
  <slot v-if="!enabled" />
  <section v-else class="directory" aria-label="分组目录">
    <header>
      <strong>分组</strong><span>{{ rows.length }}</span>
      <button type="button" @click.stop="emit('create', $event)"><ClipIcon name="folder-plus" />新建分组</button>
    </header>
    <div ref="tree" class="folders">
      <div v-for="group in rows" :key="group.id" class="folder" :class="{ expanded: active === group.id }">
        <div class="folder-row" :draggable="!needle" @dragstart="begin(group.id, $event)"
          @dragend="moving = null" @dragover="moving !== null && $event.preventDefault()"
          @drop.prevent="drop(group.id)" @contextmenu.prevent.stop="emit('manage', group, $event)">
          <button class="folder-name" type="button" :aria-expanded="active === group.id"
            :aria-label="(active === group.id ? '收起分组 ' : '打开分组 ') + group.name"
            :title="group.name" @click.stop="emit('toggle', group.id)">
            <ClipIcon name="chevron-down" class="arrow" />
            <ClipIcon :name="active === group.id ? 'folder-open' : 'folder'" />
            <span>{{ group.name }}</span>
          </button>
          <button type="button" class="icon-btn" :aria-label="'管理分组 ' + group.name"
            :title="'管理 ' + group.name" @click.stop="emit('manage', group, $event)"><ClipIcon name="more" /></button>
        </div>
        <div v-if="active === group.id" class="folder-cards" role="region" :aria-label="group.name + '的记录'">
          <slot />
        </div>
      </div>
      <p v-if="!groups.length">还没有分组，点「新建分组」开始整理。</p>
      <p v-else-if="!rows.length">没有匹配的分组</p>
    </div>
  </section>
</template>

<style scoped>
.directory { display: flex; flex: 1; min-height: 0; flex-direction: column; padding: 0 8px 7px; }
header, button, .folder-row { display: flex; align-items: center; gap: 6px; min-width: 0; }
header { padding: 3px 7px 6px; color: var(--muted); font-size: var(--fs-sm); }
header button { margin-left: auto; padding: 4px 7px; color: var(--accent); border-radius: var(--r-sm); }
header button:hover, .folder-row:hover { background: var(--hover); }
.folders { overflow-y: auto; flex: 1; min-height: 0; container-type: size; }
.folder-row { padding: 0 4px; border-radius: var(--r-md); }
.folder + .folder { margin-top: 2px; }
.folder-name { flex: 1; gap: 8px; padding: 7px 4px; text-align: left; color: var(--text); font-size: var(--fs-md); }
.folder-name span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
svg { width: 15px; height: 15px; flex: none; }
.arrow { width: 12px; height: 12px; color: var(--muted); transform: rotate(-90deg); }
.expanded .arrow { transform: none; }
.expanded > .folder-row { background: var(--accent-soft); }
.expanded .folder-name { color: var(--accent); font-weight: 600; }
.folder-cards { display: flex; flex-direction: column; margin: 4px 0 7px 14px; border-left: 2px solid var(--border-strong); height: max(110px, calc(100cqh - 46px)); }
button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
p { text-align: center; padding: 10px 5px; font-size: var(--fs-sm); color: var(--muted); }
</style>
