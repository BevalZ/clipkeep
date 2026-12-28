"""Check public branding separately from the identity of existing installations."""
import json
from pathlib import Path
import re
import tomllib
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
BRAND = "拾贴 ClipFerry"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def check(condition, reason):
    if not condition:
        raise SystemExit(reason)


def check_desktop():
    app = json.loads(read("native/tauri.conf.json"))
    installer = json.loads(read("native/tauri.windows.conf.json"))
    package = tomllib.loads(read("native/Cargo.toml"))["package"]
    check(app["productName"] == BRAND and all(
        w["title"].startswith(BRAND) for w in app["app"]["windows"]
    ), "Check the app and tray window titles")
    check(f"<title>{BRAND}</title>" in read("ui/index.html"), "Check the WebView title")
    check(f'!define /redef PRODUCTNAME "{BRAND}"' in read("native/installer-hooks.nsh"),
          "Check the display name used for Windows shortcuts")
    check(app["identifier"] == "com.clipkeep.clipboard", "Changing the data root requires migration")
    check(installer["productName"] == package["name"] == "clipkeep",
          "Keep the NSIS installation and executable names compatible")
    for component in (ROOT / "ui/src").rglob("*.vue"):
        source = component.read_text(encoding="utf-8")
        for repo in ("Fomovet/clipkeep", "BevalZ/clipkeep"):
            source = source.replace(repo, "")
        check("clipkeep" not in source.lower(), f"Review legacy branding in {component.name}")


def check_mobile_and_transfer():
    resources = ElementTree.fromstring(read("android/app/src/main/res/values/strings.xml"))
    check(resources.findtext("./string[@name='app_name']") == BRAND, "Check the Android name")
    gradle = read("android/app/build.gradle")
    check("applicationId 'com.clipkeep.android'" in gradle, "Check Android upgrade identity")
    manifest = ElementTree.fromstring(read("android/app/src/main/AndroidManifest.xml"))
    ns = "{http://schemas.android.com/apk/res/android}"
    check(manifest.find("application").get(ns+"label") == "@string/app_name", "Check Android label")
    check(any(node.get(ns+"authorities") == "com.clipkeep.android.images"
              for node in manifest.findall("application/provider")), "Check Android image URIs")
    # These are wire constants shared by the two implementations, not UI strings.
    domains = {f"clipkeep-lan-{kind}-v1" for kind in (
        "text", "image", "ack", "pair", "probe", "probe-reply", "capability",
        "capability-reply", "chunk", "chunk-receipt",
    )}
    for name in ("native/src/lan_wire.rs",
                 "android/app/src/main/java/com/clipkeep/android/LanProtocol.java"):
        labels = set(re.findall(r'"([a-z-]+-lan-[a-z-]+-v1)"', read(name)))
        check(domains <= labels, f"Missing LAN compatibility labels in {name}: {domains - labels}")


if __name__ == "__main__":
    check_desktop()
    check_mobile_and_transfer()
    print("ClipFerry branding, install identities, image URI authority and LAN labels OK")
