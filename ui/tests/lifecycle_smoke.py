"""Short production-bundle checks for late IPC replies, detached listeners and retained UI."""
import argparse
import os
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright
from startup.retention import MOCK, build, open_page

PROBE = r"""
const ipc = window.__TAURI_INTERNALS__;
const send = ipc.invoke;
const calls = [], timers = [], pending = new Map(), handlers = new Map();
const timeout = window.setTimeout;
window.setTimeout = (fn, delay, ...args) => {
  if ([120, 6000, 300000].includes(delay)) timers.push(delay);
  return timeout(fn, delay, ...args);
};
const count = key => calls.filter(c => c === key).length;
function hold(key) {
  pending.set(key, null);
}
async function release(key) {
  pending.get(key)();
  pending.delete(key);
  await frame();
}
ipc.invoke = (cmd, args) => {
  const key = cmd === "plugin:event|listen" ? "listen:" + args.event : cmd;
  calls.push(key);
  const reply = send(cmd, args);
  if (cmd === "plugin:event|listen" && scene === "settings") {
    handlers.set(args.event, ipc.callbacks.get(args.handler));
  }
  const response = pending.has(key) ? delayReply(key, reply) : reply;
  if (scene === "settings" && ["get_settings", "get_lan_state", "get_storage_usage"].includes(key)) {
    return response.then(value => track(key, value));
  }
  return response;
};
// Delay the reply only. Keeping the request arguments in this frame would
// make the mock itself hold the Vue draft after the IPC boundary.
async function delayReply(key, reply) {
  const result = await reply;
  if (pending.has(key)) {
    await new Promise(done => pending.set(key, done));
    if (key === "get_settings") result.settings.theme = "dark";
    if (key === "export_data") return "late export";
    if (key === "set_autostart") throw {toString() { calls.push("late error"); return "failed"; }};
    if (key === "preview_import") return {count: 1};
  }
  return result;
}
function check(ok, label) {
  if (!ok) throw Error(label + ": " + JSON.stringify({calls, timers, listeners:listeners()}));
}
async function show(name) {
  scene = name;
  await emit("window-shown", false);
  await until(()=>find(".item"), "list");
  track("row", find(".item"));
}
async function hide() {
  await emit("window-hidden");
  await frame();
  check(!find(".settings,.item,.preview-panel,.preview-editor,img"), "hidden UI");
}
async function settingsPage() {
  await show("settings");
  find(".settings-btn").click();
  await until(()=>find(".settings"), "settings");
  track("settings", find(".settings"));
}
async function preview(name) {
  await show(name);
  find('.item button[title^="查看"]').click();
  await until(()=>find(".preview-panel"), "preview");
  track("preview", find(".preview-panel"));
}
window.cases = {
  async initialRead() {
    hold("get_settings");
    await settingsPage();
    await until(()=>pending.get("get_settings"), "settings read");
    find(".settings .topbar button").click();
    await until(()=>find(".item"), "back");
    handlers.clear();
    await release("get_settings");
    check(document.documentElement.dataset.theme === "light", "stale appearance");
    check(!count("listen:autostart-changed"), "listener after back");
    await hide();
  },
  async registration() {
    hold("listen:autostart-changed");
    hold("listen:update-state");
    await settingsPage();
    await until(()=>pending.get("listen:autostart-changed") && pending.get("listen:update-state"), "unacknowledged");
    await hide();
    const late = {get payload() { throw Error("read stale event"); }};
    handlers.get("autostart-changed")(late);
    handlers.get("update-state")(late);
    handlers.clear();
    await release("listen:update-state");
    await release("listen:autostart-changed");
    check(count("get_update_state")===1, "late update read");
    check(!count("listen:lan-state-changed") && count("listen:clips-changed") === 1, "late registration");
  },
  async callbacks() {
    await settingsPage();
    await until(()=>listeners()===16 && find(".settings .scroll"), "settings ready");
    const commands = ["set_autostart", "export_data", "preview_import"];
    commands.forEach(hold);
    find(".settings .switch").click();
    const button = label => Array.from(document.querySelectorAll(".settings .btn"))
      .find(b=>b.textContent.trim()===label);
    button("选择备份").click();
    button("导出").click();
    await until(()=>commands.every(k=>pending.get(k)), "pending actions");
    await hide();
    check(count("cancel_import")===1, "cancel pending import");
    const reads = count("get_lan_state");
    timers.length = 0;
    for (const name of ["autostart-changed","lan-state-changed","clips-changed","update-state"]) {
      handlers.get(name)({payload:true});
    }
    handlers.clear();
    for (const key of commands) await release(key);
    check(count("get_lan_state")===reads && !timers.length && !count("late error"), "late callback or write");
  },
  async reopen() {
    for (let i = 0; i < 2; i++) {
      await settingsPage();
      await until(()=>listeners()===16 && find(".settings .scroll"), "open settings");
      const reads = count("get_lan_state");
      await emit("autostart-changed", true);
      await emit("lan-state-changed");
      await frame();
      check(find(".settings .switch").checked && count("get_lan_state")===reads+1, "live handlers");
      handlers.clear();
      await hide();
      check(listeners()===12, "stale listeners after hide");
    }
  },
  async list() {
    hold("list_clips");
    await emit("window-shown", false);
    await until(()=>pending.get("list_clips"), "list read");
    await hide();
    check(count("cancel_history_read")===1, "cancel list");
    await release("list_clips");
    check(!find(".item"), "late list");
  },
  async image() {
    hold("get_clip_image_path");
    await preview("image");
    await hide();
    ipc.convertFileSrc = path => { calls.push("convert"); return path; };
    await release("get_clip_image_path");
    check(!count("convert") && !find(".preview-panel,img"), "late image");
  },
  async transfer() {
    await preview("ocr");
    await until(()=>find(".preview-image")?.naturalWidth===64, "image");
    track("image", find(".preview-image")).dispatchEvent(new MouseEvent("dblclick",{bubbles:true}));
    await until(()=>find(".preview-editor"), "editor");
    track("editor", find(".preview-editor"));
    hold("transfer_ocr_text");
    find(".ocr-view .preview-actions .secondary").click();
    await until(()=>pending.get("transfer_ocr_text"), "copy");
    await hide();
  },
  async finishTransfer() {
    await release("transfer_ocr_text");
    check(!find(".preview-editor,.ocr-copied"), "late transfer");
  },
};
window.checkReleased = () => {
  check(listeners()===12, "listener count");
  return window.retained();
};
"""


def main():
    cases = ("initialRead", "registration", "callbacks", "reopen", "list", "image", "transfer")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=cases, action="append")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch, sync_playwright() as p:
        dist = build(Path(scratch), probe=MOCK + PROBE)
        browser = p.chromium.launch(executable_path=os.environ.get("CLIPKEEP_QA_BROWSER_EXE"))
        failures = []
        for case in args.case or cases:
            errors = []
            page = open_page(browser, dist, errors)
            try:
                for step in ([case, "finishTransfer"] if case == "transfer" else [case]):
                    page.evaluate("s => window.cases[s]()", step)
                    page.request_gc()
                    page.request_gc()
                    counts = page.evaluate("checkReleased()")
                    assert counts and not any(counts.values()), counts
                    assert not errors, errors
                    print("PASS", step, counts)
            except Exception as exc:
                failures.append(f"{case}: {exc}")
            finally:
                page.close()
        browser.close()
        assert not failures, "\n".join(failures)


if __name__ == "__main__":
    main()
