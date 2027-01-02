import json, os, shutil, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from focus_regression import Probe

assert sys.platform == "win32" and os.environ["RUNNER_ENVIRONMENT"] == "github-hosted"
assert os.environ["GITHUB_REF"] == "refs/heads/qa/combo-windows-0zyugr0s"
root = Path(os.environ["RUNNER_TEMP"])/"combo"
data = root/"data"
data.mkdir(parents=True)
(root/"portable.flag").touch()
(data/"hotkey-diagnostics.enabled").write_text("enabled")
(data/"settings.json").write_text(json.dumps({"hotkeyEnabled":True,"hotkey":"ctrl"+"+alt+v","captureImages":False,"checkUpdateOnStart":False}))
exe = shutil.copyfile("native/target/debug/clipkeep.exe", root/"clipkeep.exe")
probe = Path("native/target/debug/examples/focus_probe.exe").resolve()
target = Probe(probe,"--target")
target.call("focus",index=0)
proc = subprocess.Popen([str(exe)],cwd=root,env={**os.environ,"WEBVIEW2_USER_DATA_FOLDER":str(root/"profile"),
                        "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS":"--remote-debugging-port=9224"})
try:
    with sync_playwright() as p:
        for _ in range(160):
            try:
                items=json.load(urllib.request.urlopen("http://127.0.0.1:9224/json/list",timeout=.5))
                if any('tauri.localhost' in x['url'] for x in items):break
            except OSError:pass
            assert proc.poll() is None,proc.returncode
            time.sleep(.1)
        browser=p.chromium.connect_over_cdp("http://127.0.0.1:9224")
        print("pages", [page.url for c in browser.contexts for page in c.pages])
        page=next(page for c in browser.contexts for page in c.pages if "tauri.localhost" in page.url)
        page.set_default_timeout(5500)
        page.on("pageerror",lambda e:print("WebView error",e))
        combo=page.locator(".combo-trigger")
        expect(combo).to_be_visible()
        for text in ["QA-alpha","QA-beta","QA-gamma","ORIGINAL"]:
            target.call("clipboard",text=text)
            expect(page.locator(".item").filter(has_text=text).first).to_be_visible()
        print("PASS real synthetic history")
        for case in ("tab","space","none"):
            if case!="tab":
                assert target.call("hotkey")
                expect(combo).to_be_visible()
            combo.click()
            candidate=page.locator(".candidate")
            for text in ["QA-gamma","QA-alpha","QA-beta"]:
                page.locator(".find input").fill(text)
                expect(candidate).to_have_count(1)
                expect(candidate.first).to_contain_text(text)
                candidate.first.click()
            order=page.locator(".combo ol li")
            order.first.drag_to(order.last)
            expect(page.locator(".combo ol .name")).to_have_text(["QA-alpha","QA-beta","QA-gamma"])
            page.locator(".combo select").select_option(case)
            page.locator(".combo .confirm").click()
            expect(page.locator(".combo")).to_have_count(0)
            time.sleep(.35)
            target.call("focus",index=1)
            target.call("focus",index=0)
            if case=="tab":
                for command in ["single_v","repeat_v"]:
                    assert target.call(command)
                    time.sleep(.55)
                    assert target.call("text")==["左ORIGINAL右","左右"], (command,target.call("text"))
                    print("PASS",command)
                    target.call("focus",index=0)
            assert target.call("double_v")
            time.sleep(1.4)
            expected={"tab":["左QA-gammaQA-alpha右","左QA-beta右"],
                      "space":["左QA-alpha QA-beta QA-gamma右","左右"],
                      "none":["左QA-alphaQA-betaQA-gamma右","左右"]}[case]
            print(case,target.call("text"),target.call("status"))
            assert target.call("text")==expected,(case,expected)
            assert target.call("status")=={"foreground":True,"field":0}
            target.call("focus",index=0)
            assert target.call("single_v")
            time.sleep(.4)
            assert target.call("text")[0]=="左QA-gamma右",target.call("text")
            print("PASS",case,"one shot, no trailing key and ordinary paste")
        assert target.call("hotkey")
        expect(combo).to_be_visible()
        combo.click()
        candidate.nth(0).click()
        candidate.nth(1).click()
        page.locator(".combo .confirm").click()
        expect(page.locator(".combo")).to_have_count(0)
        time.sleep(.35)
        target.call("focus",index=0)
        assert target.call("hotkey")
        expect(combo).to_be_visible()
        page.keyboard.press("Escape")
        time.sleep(.55)
        target.call("focus",index=0)
        assert target.call("double_v")
        time.sleep(.6)
        assert target.call("text")[0]=="左QA-gammaQA-gamma右",target.call("text")
        print("PASS reopen cancels")
except Exception:
    diag=data/"hotkey-diagnostics.log"
    if diag.exists():print(diag.read_text(encoding="utf-8")[-1250:])
    raise
finally:
    proc.terminate()
    proc.wait(timeout=8)
    target.close()
