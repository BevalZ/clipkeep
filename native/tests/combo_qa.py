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
target.call("clipboard",text="ORIGINAL")
subprocess.run([str(exe)],cwd=root,env={**os.environ,"P4_SEED":str(data/"clipkeep.db")},timeout=15,check=True)
proc = subprocess.Popen([str(exe)],cwd=root,env={**os.environ,"WEBVIEW2_USER_DATA_FOLDER":str(root/"profile"),"P4_DESKTOP_QA":"1"})
def wait(mode):
    for i in range(600):
        if (data/"p4-failed.json").exists():
            raise AssertionError((data/"p4-failed.json").read_text(encoding="utf-8"))
        f=data/"p4-ready.json"
        if f.exists() and json.loads(f.read_text(encoding="utf-8"))["result"]==mode:
            print("ready",mode)
            time.sleep(.35)
            return
        assert proc.poll() is None,proc.returncode
        time.sleep(.05)
    raise TimeoutError(mode)
try:
    for case in ("tab","space","none"):
        if case!="tab":assert target.call("hotkey")
        wait(case)
        target.call("focus",index=2)
        target.call("focus",index=1)
        target.call("focus",index=0)
        if case=="tab":
            for command in ["single_v","repeat_v"]:
                assert target.call(command)
                time.sleep(.55)
                assert target.call("all_text")==["左ORIGINAL右","左右","左右"], (command,target.call("all_text"))
                print("PASS",command)
                target.call("focus",index=0)
        assert target.call("double_v")
        time.sleep(1.4)
        expected={"tab":["左QA-alpha右","左QA-beta右","左QA-gamma右"],
                  "space":["左QA-alpha QA-beta QA-gamma右","左右","左右"],
                  "none":["左QA-alphaQA-betaQA-gamma右","左右","左右"]}[case]
        print(case,target.call("all_text"),target.call("status3"))
        assert target.call("all_text")==expected,(case,expected)
        assert target.call("status3")=={"foreground":True,"field":2 if case=="tab" else 0}
        target.call("focus",index=0)
        assert target.call("single_v")
        time.sleep(.4)
        assert target.call("all_text")[0]=="左QA-gamma右",target.call("all_text")
        print("PASS",case,"one shot, no trailing key and ordinary paste")
    assert target.call("hotkey")
    wait("cancel")
    target.call("focus",index=0)
    assert target.call("hotkey")
    wait("reset")
    target.call("focus",index=0)
    assert target.call("double_v")
    time.sleep(.6)
    assert target.call("all_text")[0]=="左QA-gammaQA-gamma右",target.call("all_text")
    print("PASS reopen cancels")
except Exception:
    diag=data/"hotkey-diagnostics.log"
    if diag.exists():print(diag.read_text(encoding="utf-8")[-1250:])
    raise
finally:
    proc.terminate()
    proc.wait(timeout=8)
    target.close()
