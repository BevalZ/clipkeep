<script setup lang="ts">
import { computed } from "vue";
import { splitHighlight } from "../utils";

const props = defineProps<{ text: string; pattern: RegExp | null; tags?: boolean }>();
const emit = defineEmits<{ tag: [value: string] }>();
// Only user-written notes expose interactive tags. Leave clipboard contents as plain text.
const parts = computed(() => props.tags
  ? props.text.split(/((?:^|(?<=\s))#[^\s"]+)/u)
  : [props.text]);
</script>

<template>
  <template v-for="(part, index) in parts" :key="index">
    <button v-if="index % 2" class="note-tag" :title="`搜索备注 ${part}`" @click.stop="emit('tag', part)">{{ part }}</button>
    <template v-else-if="pattern">
      <template v-for="(seg, i) in splitHighlight(part, pattern)" :key="i">
        <mark v-if="seg.hit" class="hl">{{ seg.text }}</mark><template v-else>{{ seg.text }}</template>
      </template>
    </template>
    <template v-else>{{ part }}</template>
  </template>
</template>

<style scoped>
.note-tag {
  color: var(--accent);
  background: var(--accent-soft);
  border-radius: 4px;
  padding: 0 4px;
  font: inherit;
  line-height: 18px;
  cursor: pointer;
}
.note-tag:hover { text-decoration: underline; }
.hl {
  background: var(--accent-soft);
  color: var(--accent);
  border-radius: 3px;
  padding: 0 1px;
  font-weight: 600;
}
</style>
