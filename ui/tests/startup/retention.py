"""Inspect the lifetime of specific UI objects under GC, independently of RSS."""
import argparse
import os
import subprocess
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path
from playwright.sync_api import sync_playwright

MOCK = r"""
import { mockIPC, mockWindows } from '@tauri-apps/api/mocks';
import { emit } from '@tauri-apps/api/event';
const tray = location.search.includes("tray");
mockWindows(tray ? "tray_menu" : "main");
window.__TAURI_INTERNALS__.convertFileSrc = path => path;
const refs = {};
const find = selector => document.querySelector(selector);
const listeners = () => window.__TAURI_INTERNALS__.callbacks.size;
const track = (key, obj) => {
  (refs[key] ||= []).push(new WeakRef(obj));
  return obj;
};
const parse = JSON.parse;
JSON.parse = (...args) => {
  const value = parse(...args);
  return value?.p2Records ? track("json", value) : value;
};
let scene, seq = 0, trayReady = 0, reorders = 0;
const settings = {theme:'light', density:'standard', confirmDelete:true, captureImages:true,
  pasteImageAsFile:false, checkUpdateOnStart:false, hotkeyEnabled:true, hotkey:'win+v',
  maxStorageMb:500, retentionDays:0, ignoredApps:[], maskSensitive:false, ignoreSensitive:false};
mockIPC(async (cmd, args) => {
  if (cmd === "reorder_groups") {
    if (args.ids.join(",") !== "2,1,3,4,5,6,7,8") throw Error("wrong group order");
    reorders++;
    return;
  }
  if (cmd === 'plugin:window|is_visible') return false;
  if (cmd === 'list_groups') return scene === 'menu'
    ? Array.from({length:8}, (_, i)=>track('group', {id:i+1, name:'group'+i, count:1})) : [];
  if (cmd === 'get_capture_paused') return 0;
  if (cmd === 'get_update_state') return {kind:'idle'};
  if (cmd === 'plugin:app|version') return '0.19.2';
  if (cmd === 'get_settings') {
    const view = {settings:structuredClone(settings),hotkeys:[],dataDir:'mock'};
    return tray ? track("traySettings", view) : view;
  }
  if (cmd === 'tray_menu_ready') { trayReady++; return; }
  if (cmd === 'get_storage_usage') return {ordinaryBytes:0,protectedBytes:0,databaseBytes:0};
  if (cmd === 'get_lan_state') return {receiveEnabled:false,peers:[],localCodes:[]};
  if (cmd === 'get_clip_text') return JSON.stringify({
    p2Records: Array.from({length:4000}, (_,n)=>({key:"clip"+seq+"_"+n, large:"x".repeat(60)}))
  });
  if (cmd === 'get_clip_image_path') return '/test.svg';
  if (cmd === 'get_image_ocr') return track('draft', {text:"OCR " + seq,imageKey:'test.png',revision:'1',session:1});
  if (cmd === 'list_clips') {
    const image = scene === 'image' || scene === 'ocr';
    return Array.from({length:81},()=>track('clip', {id:++seq, kind:image ? 'image' : 'text', preview:'sample', size:10, hasOcr:image,
      width:64,height:32, favorite:false, pinned:false, updatedAt:Date.now(), groupId:null, thumb:null}));
  }
  return false;
},{shouldMockEvents:true});
const frame = () => new Promise(resolve=>requestAnimationFrame(resolve));
async function until(ready, what) {
  for (let i=0;i<120;i++) {
    if (ready()) return;
    await frame();
  }
  throw Error(what + ' ' + listeners() + ' ' + document.body.innerText.slice(0,100));
}
window.batch = async name => {
  scene = name;
  for (let i=0;i<10;i++) {
    if (tray) {
      await until(()=>trayReady && find(".tray-shell"), "initial menu");
      // Linux deliberately keeps the current popup. Track the previous one.
      const old = track("tray", find(".tray-shell"));
      const count = trayReady;
      await emit("tray-menu-shown", true);
      await until(()=>trayReady === count + 1 && find(".tray-shell") && !old.isConnected, "refreshed menu");
      if (listeners() !== 5) throw Error("tray listeners");
      continue;
    }
    await emit("window-shown", false);
    await until(()=>find(".item"), "show");
    track("item", find(".item"));
    if (scene === "menu") {
      find(".item").dispatchEvent(new MouseEvent("contextmenu",{bubbles:true,button:2}));
      await until(()=>find(".clip-menu"), "context menu");
      track("context", find(".clip-menu"));
      Array.from(document.querySelectorAll(".clip-menu .menu-row"))
        .find(el=>el.textContent.includes("移动到分组")).click();
      await until(()=>find(".move-menu .menu-row"), "move menu");
      track("move", find(".move-menu"));
      find(".group-trigger").click();
      await until(()=>find(".group-picker-more"), "groups");
      const [a,b] = document.querySelectorAll(".group-picker-row");
      const drag = (el, type) => el.dispatchEvent(new DragEvent(type, {bubbles:true, dataTransfer:new DataTransfer()}));
      const count = reorders;
      drag(a, "dragstart");
      drag(a, "dragend");
      drag(b, "drop");
      await frame();
      if (reorders !== count) throw Error("cancelled group drag");
      drag(a, "dragstart");
      drag(b, "drop");
      drag(a, "dragend");
      await until(()=>reorders === count + 1, "group reorder");
      find(".group-picker-more").click();
      await until(()=>find(".group-menu"), "group menu");
      track("groupMenu", find(".group-menu"));
    } else if (scene === "settings") {
      find(".settings-btn").click();
      await until(()=>find(".settings .scroll") && listeners()===16, "settings");
      track("settings", find(".settings"));
      find(".settings .topbar button").click();
      await until(()=>find(".item"), "back");
    } else {
      find('.item button[title^="查看"]').click();
      if (scene==="text") {
        await until(()=>find(".preview-content"), "text");
        track("preview", find(".preview-content"));
      } else {
        await until(()=>find(".preview-image")?.naturalWidth===64, "image");
        track("image", find(".preview-image"));
        if (scene==="ocr") {
          find(".preview-image").dispatchEvent(new MouseEvent('dblclick',{bubbles:true,button:0}));
          await until(()=>find(".preview-editor"), "OCR");
          track("editor", find(".preview-editor"));
        }
      }
    }
    await emit("window-hidden");
    await frame();
    if (listeners()!==12 || find(".item,.settings,.preview-panel,img,.clip-menu,.move-menu,.group-menu")) throw Error("hidden");
  }
};
window.retained = () => Object.fromEntries(Object.entries(refs).map(([k,arr])=>
  [k, arr.filter(r=>r.deref()).length]));
"""

def build(root, revision=None, probe=MOCK):
    # Vite's development build buffers component events for DevTools during
    # startup. Test a production bundle with a disposable mock instead.
    if revision is None:
        import shutil
        for name in ("index.html", "package.json", "vite.config.ts", "tsconfig.json", "tsconfig.node.json"):
            shutil.copyfile(Path("ui") / name, root / name)
        shutil.copytree("ui/src", root / "src")
        shutil.copytree("ui/public", root / "public")
    else:
        archive = subprocess.check_output(["git", "archive", "--format=tar", revision + ":ui"])
        with tarfile.open(fileobj=BytesIO(archive)) as tar:
            tar.extractall(root, filter="data")
    (root / "node_modules").symlink_to(Path("ui/node_modules").resolve(), target_is_directory=True)
    (root / "src/probe.js").write_text(probe, encoding="utf-8")
    main = root / "src/main.ts"
    main.write_text('import "./probe.js";\n' + main.read_text())
    subprocess.run(["node", "node_modules/vite/bin/vite.js", "build"], cwd=root, check=True)
    return root / "dist"


def open_page(browser, dist, errors, tray=False):
    page = browser.new_page(viewport={"width": 400, "height": 600}, user_agent="Windows NT 10.0")
    page.on("pageerror", lambda error: errors.append(error))

    def serve(route):
        name = route.request.url.removeprefix("http://localhost/").split("?")[0] or "index.html"
        path = (dist / name).resolve()
        if path.is_relative_to(dist) and path.is_file():
            route.fulfill(path=path)
        else:
            route.fulfill(status=404)

    page.route("http://localhost/**", serve)
    page.route("**/test.svg", lambda route: route.fulfill(content_type="image/svg+xml",
               body='<svg xmlns="http://www.w3.org/2000/svg" width="64" height="32"/>'))
    page.goto("http://localhost/" + ("?tray=1" if tray else ""))
    page.wait_for_function("n => window.__TAURI_INTERNALS__.callbacks.size === n", arg=5 if tray else 12)
    return page


def inspect(browser, dist, scene, check):
    errors = []
    page = open_page(browser, dist, errors, tray=scene == "tray")
    for n in range(10, 101, 10):
        page.evaluate("s=>batch(s)", scene)
        page.request_gc()
        page.request_gc()
        counts = page.evaluate("retained()")
        print(scene, n, counts)
        assert counts and (scene != "text" or "json" in counts)
        if scene == "menu":
            assert {"group", "clip", "context", "move", "groupMenu"} <= counts.keys()
        if scene == "tray":
            assert {"tray", "traySettings"} <= counts.keys()
        if check:
            assert not any(counts.values()), counts
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    parser.add_argument("--check", action="store_true", help="Require zero surviving tracked objects")
    parser.add_argument("--menus", action="store_true", help="Also inspect group menus and reusable tray popups")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as scratch, sync_playwright() as p:
        dist = build(Path(scratch), args.revision)
        browser = p.chromium.launch(executable_path=os.environ.get("CLIPKEEP_QA_BROWSER_EXE"))
        scenes = ["text", "image", "ocr", "settings"]
        if args.menus:
            scenes += ["menu", "tray"]
        for scene in scenes:
            inspect(browser, dist, scene, args.check)
        browser.close()
