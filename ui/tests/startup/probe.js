// Included by instrument.py in a disposable build only.
import { listen as subscribe } from "@tauri-apps/api/event";
import { invoke } from "@tauri-apps/api/core";
import { api } from "./api";

const now = () => performance.now();
const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const find = selector => document.querySelector(selector);
const input = () => find(".search input");
const focused = () => document.hasFocus() && input() && !input().disabled && document.activeElement === input();
let listeners = 0;

export async function listen(...args) {
  const off = await subscribe(...args);
  listeners++;
  return () => { listeners--; return off(); };
}

const report = (stage, data) => invoke("qa_report", { stage, data: { ...data, listeners } });
const calls = [];
let currentRows;
const read = api.listClips;
api.listClips = async (...args) => {
  const start = now();
  const rows = await read(...args);
  const end = now();
  calls.push({ query: args[2], offset: args[3], first: rows[0]?.id, rows: rows.length, start, end,
    ids: rows.map(row => row.id) });
  return rows;
};

function check(ok, message) {
  if (!ok) throw Error(message);
}

async function until(test, where) {
  const start = now();
  while (!test()) {
    check(now() - start < 10000, "Timeout at " + where);
    await frame();
  }
}

function visible(id, image = false) {
  const el = find('.list .item[data-id="' + id + '"]');
  if (!el) return false;
  const rect = el.getBoundingClientRect();
  const parent = find(".list").getBoundingClientRect();
  if (!rect.width || rect.bottom <= parent.top || rect.top >= parent.bottom) return false;
  return !image || el.querySelector("img.thumb")?.naturalWidth > 0;
}

async function queryPage(name, query, id, offset = 0) {
  const panel = find(".list");
  const height = panel.scrollHeight;
  const index = calls.length;
  check(focused(), "Lost focus before " + name);
  await frame();
  const start = now();
  if (offset) {
    panel.scrollTop = height;
  } else {
    input().value = query;
    input().dispatchEvent(new Event("input", { bubbles: true }));
  }
  await until(() => calls.length > index, name);
  const call = calls[index];
  check(call.query === query && call.offset === offset && call.first === id &&
    call.rows === (id === 18 ? 1 : 81), "Wrong page " + name);
  if (offset) {
    await until(() => panel.scrollHeight > height, "append");
    panel.scrollTop += 160;
  }
  await until(() => visible(id, id !== 18), name + " visible");
  await frame();
  const end = now();
  check(calls.length === index + 1 && focused(), name + " duplicate read or lost focus");
  // Check the lookahead row too, then the complete ordered list after deduplication.
  const model = currentRows();
  const count = id === 18 ? 1 : offset + 80;
  check(call.ids.every((value, i) => value === id - i * 10), name + " response order");
  check(model.length === count && model.every((row, i) => row.id === id + (offset - i) * 10),
    name + " list order");
  return { total: end - start, ipc: call.end - call.start, render: end - call.end };
}

async function scroll() {
  const panel = find(".list");
  const gaps = [];
  const start = await frame();
  let previous = start;
  for (;;) {
    const tick = await frame();
    gaps.push(tick - previous);
    previous = tick;
    const t = Math.min((tick - start) / 10000, 1);
    panel.scrollTop = 30000 * (1 - Math.abs(2 * t - 1));
    if (t === 1) break;
  }
  await frame();
  await until(() => visible(99991, true), "return to top");
  gaps.sort((a, b) => a - b);
  return { frames: gaps.length, gap95: gaps[Math.ceil(gaps.length * .95) - 1],
    over50: gaps.filter(x => x > 50).length };
}

let start, registered, visibility;
let shows = 0;
async function run(openImageText) {
  shows++;
  await until(() => focused() && visible(99002), "first screen");
  await frame();
  const first = calls[0];
  check(calls.length === 1 && first.query === "" && first.first === 99002 && first.rows === 81,
    "Wrong or duplicate first page");
  const scene = await report("ready", { shows, subscribe: registered - start, visibility: visibility - registered,
    ipc: first.end - first.start, render: now() - first.end, mounted: now() - start,
    width: innerWidth, height: innerHeight, dpr: devicePixelRatio, material: document.documentElement.dataset.material });
  if (scene === "full" && shows > 1) {
    await wait(350);
    const result = { search: await queryPage("search", "00000017", 18),
      images: await queryPage("images", "/img ", 99991) };
    for (let offset = 80; offset <= 640; offset += 80) {
      result["page" + offset] = await queryPage("page" + offset, "/img ", 99991 - offset * 10, offset);
    }
    result.ocr = await queryPage("ocr", "/ocr 票据", 99991);
    result.scroll = await scroll();
    await report("results", result);
  } else if (scene === "image" || scene === "ocr") {
    await queryPage("images", "/img ", 99991);
    find('.item[data-id="99991"] button[title^="查看大图"]').click();
    await until(() => find(".preview-image")?.naturalWidth === 3840 &&
      find(".preview-image").naturalHeight === 2160, "large image");
    await frame();
    if (scene === "ocr") {
      // The Linux template hides the Windows-only button. Exercise the same
      // saved-text action and editor without invoking system OCR.
      await openImageText();
      await until(() => find(".preview-editor")?.value.includes("99991"), "saved OCR");
    }
  } else if (scene === "settings") {
    find(".settings-btn").click();
    await until(() => find(".settings .scroll") && listeners === 16, "settings listeners");
    find(".settings .topbar button").click();
    await until(() => focused() && visible(99002), "back");
  } else if (scene === "text") {
    find('.item[data-id="99002"] button[title^="查看全文"]').click();
    await until(() => find(".preview-content")?.textContent.includes("00099001") ||
      find(".preview-editor")?.value.includes("00099001"), "full text");
  }
  await frame();
  await api.hideWindow();
}

window.qa = {
  tray() { return report("trayReady", {}); },
  begin() { start = now(); },
  registered() { registered = now(); },
  visibility() { visibility = now(); },
  shown(openImageText, rows) {
    currentRows = rows;
    run(openImageText).catch(error => report("failed", { error: String(error), calls,
      focus: !!focused(), text: document.body.innerText.slice(0, 150) }));
  },
  hidden(rows, preview) {
    const reads = calls.length;
    calls.length = 0;
    report("hidden", { rows, preview, reads, nodes: document.querySelectorAll(".item,.preview-panel,.settings,img").length });
  },
};
