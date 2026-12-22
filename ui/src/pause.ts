import { onUnmounted, ref } from "vue";
import { api } from "./api";

// Capture itself uses the native deadline. Only the visible status needs a wake-up.
export function useCapturePause() {
  const paused = ref(0);
  let timer: number | undefined;
  let revision = 0;
  async function refreshPause() {
    const request = ++revision;
    const deadline = await api.getCapturePaused();
    if (request === revision) showPause(deadline);
  }
  function showPause(deadline: number) {
    ++revision;
    window.clearTimeout(timer);
    const remaining = deadline - Date.now();
    paused.value = remaining > 0 || deadline === -1 || deadline === -2 ? deadline : 0;
    if (remaining > 0) timer = window.setTimeout(() => showPause(deadline), remaining);
  }
  onUnmounted(() => showPause(0));
  return { paused, showPause, refreshPause };
}
