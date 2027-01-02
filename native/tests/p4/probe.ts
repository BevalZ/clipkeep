// Observe the actual Vue app and its IPC. Never read clipboard contents.
import { invoke } from "@tauri-apps/api/core";
import { once } from "@tauri-apps/api/event";
import { api } from "./api";

const frame = () => new Promise<void>(resolve => requestAnimationFrame(() => resolve()));
const delay = (ms: number) => new Promise<void>(resolve => setTimeout(resolve, ms));
const get = (selector: string) => document.querySelector<HTMLElement>(selector);
const report = (stage: string, result: unknown) => invoke("p4_report", { stage, result });
const search = () => document.querySelector<HTMLInputElement>(".search input");
const ready = () => {
  const input = search();
  const list = get(".list")?.getBoundingClientRect();
  const card = get('.list .item[data-id="240"]')?.getBoundingClientRect();
  return document.visibilityState === "visible" && document.hasFocus() &&
    input && !input.disabled && document.activeElement === input && !get(".settings") &&
    list && card && card.width > 0 && card.bottom > list.top && card.top < list.bottom;
};

async function waitFor(check: () => unknown, where: string) {
  const start = performance.now();
  while (!check()) {
    if (performance.now() - start > 8000) throw Error("Timeout at " + where);
    await frame();
  }
  await frame();
  if (!check()) throw Error("Unstable at " + where);
}

async function hide() {
  const unmounted = () => !get(".settings") && !get(".list .item");
  let hidden = false;
  await once("window-hidden", () => { hidden = true; });
  await api.hideWindow();
  // Animation frames may be suspended when hidden.
  for (let i = 0; i < 6 && !(hidden && unmounted()); ++i) await delay(15);
  if (!hidden || !unmounted() || await api.isMainVisible()) throw Error("Incomplete hide");
  return { hidden, unmounted: unmounted() };
}

async function run() {
  await waitFor(ready, "startup");
  await report("ready", { userAgent: navigator.userAgent, width: innerWidth, height: innerHeight });
  await delay(250);
  for (let n = 1; n <= 3; ++n) {
    get(".settings-btn")!.click();
    await waitFor(() => get(".settings .scroll .storage-value"), "settings " + n);
    await delay(200);
    if (get(".settings .error")) throw Error("Settings failed");
    if (n < 3) {
      get(".settings .topbar button")!.click();
      await waitFor(ready, "return " + n);
    }
  }
  await report("settings", { opened: 3, returned: 2 });
  await delay(300);
  let shown!: () => void;
  const wake = new Promise<void>(resolve => { shown = resolve; });
  await once("window-shown", () => shown());
  await report("hidden", await hide());
  await wake;
  await waitFor(ready, "wake");
  await report("awake", { focused: document.hasFocus(), first: get(".list .item")?.dataset.id });
  await delay(400);
  await report("done", await hide());
}

if (!location.search.includes("tray")) {
  void run().catch(error => report("failed", {
    message: String(error), visible: document.visibilityState, focus: document.hasFocus(),
    search: document.activeElement === search(), settings: !!get(".settings"),
    cards: document.querySelectorAll(".item").length,
  }));
}
