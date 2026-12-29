// Installed before Vue mounts in the two QA builds. No mock IPC or debug port.
import { invoke } from "@tauri-apps/api/core";
import { api } from "./api";

const now = () => performance.now();
const frame = () => new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
const delay = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
const report = (stage: string, result: unknown) => invoke("n3_report", { stage, result });
const search = () => document.querySelector<HTMLInputElement>(".search input");
const list = () => document.querySelector<HTMLElement>(".list");
const card = (id: number) => document.querySelector<HTMLElement>('.list .item[data-id="' + id + '"]');
const metrics: Record<string, number> = {};
const calls: { query: string; offset: number; first?: number; rows: number; start: number; end: number }[] = [];
const read = api.listClips;
api.listClips = async (...args) => {
  const start = now();
  const rows = await read(...args);
  const end = now();
  calls.push({ query: args[2], offset: args[3], first: rows[0]?.id, rows: rows.length, start, end });
  return rows;
};

function check(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}

async function until(test: () => unknown, where: string) {
  const start = now();
  while (!test()) {
    if (now() - start > 12000) throw new Error("Timed out at " + where);
    await frame();
  }
}

function visible(id: number, image = false) {
  const el = card(id);
  const panel = list();
  if (!el || !panel) return false;
  const rect = el.getBoundingClientRect();
  const parent = panel.getBoundingClientRect();
  if (!rect.width || rect.bottom <= parent.top || rect.top >= parent.bottom) return false;
  if (!image) return true;
  const thumb = el.querySelector("img.thumb");
  return thumb instanceof HTMLImageElement && thumb.complete && thumb.naturalWidth > 0;
}

// Track callback intervals in this WebView. A long interval is a stall signal,
// not proof of an individual frame being presented by the compositor.
let previous = 0;
let maxGap = 0;
let slow = 0;
let tracking = false;
function track() {
  if (!tracking) return;
  const tick = now();
  maxGap = Math.max(maxGap, tick - previous);
  if (tick - previous > 50) slow++;
  previous = tick;
  requestAnimationFrame(track);
}

async function ui(name: string, query: string, id: number, offset = 0) {
  const input = search()!;
  const panel = list()!;
  const next = calls.length;
  const height = panel.scrollHeight;
  check(document.hasFocus() && document.activeElement === input, name + " lost focus");
  await frame();
  maxGap = slow = 0;
  const start = previous = now();
  if (offset) {
    panel.scrollTop = height;
  } else {
    input.value = query;
    input.dispatchEvent(new Event("input", { bubbles: true }));
  }
  await until(() => calls.length > next, name + " IPC");
  const result = calls[next];
  check(result.query === query && result.offset === offset, name + " unexpected page");
  check((result.first ?? 0) === id && result.rows === (id === 18 ? 1 : id ? 81 : 0), name + " incorrect result");
  if (offset) {
    await until(() => panel.scrollHeight > height, name + " did not append");
    // Move the first new card into view. No direct access to Vue state.
    panel.scrollTop += 160;
  }
  await until(() => id ? visible(id, query.startsWith("/")) :
      document.querySelector(".list .empty[aria-busy=false] strong")?.textContent === "没有匹配的记录",
    name + " visible");
  await frame();
  check(calls.length === next + 1, name + " unexpected background read");
  const end = now();
  metrics[name + "_total_ms"] = end - start;
  metrics[name + "_wait_ms"] = result.start - start;
  metrics[name + "_ipc_ms"] = result.end - result.start;
  metrics[name + "_view_ms"] = end - result.end;
  metrics[name + "_gap_ms"] = maxGap;
  metrics[name + "_over50"] = slow;
}

async function run() {
  await until(() => document.visibilityState === "visible" && document.hasFocus() &&
    search() && !search()!.disabled && document.activeElement === search() && visible(99002), "ready");
  await frame();
  const first = calls[calls.length - 1];
  check(first && first.query === "" && first.first === 99002 && first.rows === 81, "first page mismatch");
  metrics.first_ipc_ms = first.end - first.start;
  metrics.first_view_ms = now() - first.end;
  await report("ready", { userAgent: navigator.userAgent, width: innerWidth, height: innerHeight });
  await delay(350);
  previous = now();
  tracking = true;
  requestAnimationFrame(track);
  await ui("search", "00000017", 18);
  await ui("missing", "/img MissingNeedle", 0);
  await ui("images", "/img ", 99991);
  for (let offset = 80; offset <= 640; offset += 80) {
    await ui("scroll" + offset, "/img ", 99991 - 10 * offset, offset);
  }
  await ui("ocr", "/ocr 票据", 99991);
  tracking = false;
  for (const [name, query] of [["img", "/img"], ["ocr", "/ocr 票据"]]) {
    const start = now();
    const rows = await read("all", null, query, 9997, 81);
    metrics[name + "_tail_ipc_ms"] = now() - start;
    check(rows.map(r => r.id).join(",") === "21,11,1" &&
      rows.every(r => r.hasOcr && r.thumb && r.kind === "image"), name + " tail mismatch");
  }
  // A fresh desktop may have no previous editor. Check the window state
  // independently of whether the focus of a previous target was restored.
  let dismissed = true;
  let dismissError = "";
  try { await api.hideWindow(); } catch (error) { dismissed = false; dismissError = String(error); }
  check(!await api.isMainVisible(), "still visible after hide");
  await report("done", { metrics, dismissed, dismissError, calls: calls.map(c => [c.query, c.offset, c.first, c.rows]) });
}

if (!location.search.includes("tray")) {
  void run().catch(error => report("failed", {
    message: String(error), calls, focused: document.hasFocus(), visible: document.visibilityState,
    input: document.activeElement === search(), items: Array.from(document.querySelectorAll(".item"), el => el.getAttribute("data-id")),
    thumb: document.querySelector<HTMLImageElement>(".thumb")?.naturalWidth,
  }));
}
