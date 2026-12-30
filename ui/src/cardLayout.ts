import { computed, shallowRef, triggerRef, watch, type Ref } from "vue";
import type { Clip, Density } from "./api";

// Each slot includes the gap below the card. Keep the original sizes as
// upper bounds and as the units for positions saved by previous releases.
export const slotLimits = { compact: 74, standard: 118, comfortable: 158 };
export const cardGap = 6;

export function isTextCard(clip: Clip) {
  return clip.kind === "text" && !clip.color;
}

// Binary search the cumulative offsets. The final entry is the list end.
export function rowAt(offsets: number[], top: number) {
  let low = 0;
  let high = offsets.length - 1;
  while (low + 1 < high) {
    const mid = (low + high) >>> 1;
    if (offsets[mid] <= top) low = mid;
    else high = mid;
  }
  return low;
}

export function useCardLayout(
  clips: Ref<Clip[]>, density: Ref<Density>, width: Ref<number>, keyword: Ref<RegExp | null>,
) {
  const limit = computed(() => slotLimits[density.value]);
  const measured = shallowRef(new Map<number, number>());
  // A second pass or scrolling back can mount the same card again. Keep its
  // height as an estimate across reflows, but recheck it in the new layout.
  const checked = new Set<number>();
  watch([clips, density, width, keyword], () => checked.clear(), { flush: "sync" });

  // Only retain dimensions for the current window. A new density also
  // changes the line height, padding and maximum number of preview lines.
  watch(density, () => { measured.value = new Map(); }, { flush: "sync" });
  watch(clips, (rows) => {
    if (!measured.value.size) return;
    const ids = new Set(rows.map(c => c.id));
    for (const id of measured.value.keys()) if (!ids.has(id)) measured.value.delete(id);
  });

  const offsets = computed(() => {
    const sizes = measured.value;
    const positions = [0];
    for (const c of clips.value) {
      const height = isTextCard(c) ? (sizes.get(c.id) ?? limit.value) : limit.value;
      positions.push(positions[positions.length - 1] + height);
    }
    return positions;
  });

  // Read the clamped WebView layout in a single batch after Vue patches the
  // visible window. This includes line wrapping, highlighting and notes.
  function measure(list: HTMLElement) {
    if (density.value === "compact") return;
    let changed = false;
    for (const card of list.querySelectorAll<HTMLElement>(".text-card")) {
      const id = Number(card.dataset.id);
      if (checked.has(id)) continue;
      const height = card.getBoundingClientRect().height;
      if (!height) continue;
      checked.add(id);
      const slot = height + cardGap;
      if ((measured.value.get(id) ?? limit.value) !== slot) {
        measured.value.set(id, slot);
        changed = true;
      }
    }
    if (changed) triggerRef(measured);
    return changed;
  }
  return { limit, offsets, measure };
}
