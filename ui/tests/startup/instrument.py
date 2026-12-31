"""Inject timing hooks only into an exported copy of the desktop app."""
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def replace(src, anchor, new):
    if src.count(anchor) != 1:
        raise ValueError(f"Expected exactly one {anchor!r}")
    return src.replace(anchor, new)


def instrument(src):
    lib = src / "native/src/lib.rs"
    code = lib.read_text()
    code = code.replace(".setup(|app| {", ".setup(move |app| {")
    recovery = "recovery::open(&path)" if "recovery::open(&path)" in code else "recovery::open(&data_dir)"
    code = replace(code, recovery, """{
          let t = std::time::Instant::now();
          let db = """ + recovery + """;
          println!("P2 recovery {}", t.elapsed().as_secs_f64()*1000.);
          db
        }""")
    # Use independent timers so work on different threads can overlap.
    for name, first, last in [
        ("pre_setup", "pub fn run() {", ".setup(move |app| {"),
        ("settings", "let settings_file = SettingsFile::new(&data_dir);", "clipboard::set_capture_images(settings.capture_images);"),
        ("tray", "build_tray(&handle)?;", "build_tray(&handle)?;"),
        ("await_db", "let (db, recovered) =", "let images = ImageStore::new(&data_dir)?;"),
        ("references", "if let Ok(referenced) = db::referenced_files(&db) {", "if let Ok(referenced) = db::referenced_files(&db) {"),
        ("gc", "images.collect_garbage(&referenced);", "images.collect_garbage(&referenced);"),
        ("history", 'let history = history::HistoryReader::open', 'let core = Core {'),
        ("expiry", "let expired = {", "app.manage(core);"),
        ("show", "if !to_tray {", "show_main(&handle);"),
    ]:
        start = first if name == "pre_setup" else ""
        start += f"\nlet qa_{name} = std::time::Instant::now();\n"
        if name != "pre_setup":
            start += first
        code = replace(code, first, start)
        stop = f'println!("P2 {name} {{}}", qa_{name}.elapsed().as_secs_f64()*1000.);'
        end = stop + last if name in ("history", "await_db") else last + "\n" + stop
        code = replace(code, last, end)
    code = replace(code, 'println!("P2 show ', 'println!("P2 native_total {}", qa_pre_setup.elapsed().as_secs_f64()*1000.);\nprintln!("P2 show ')
    code = replace(code, "let mut clips = core.read_history(request,", """
        let qa_read = std::time::Instant::now();
        let mut clips = core.read_history(request,""")
    code = replace(code, "prepare_clip_previews(&core, &mut clips)?;", """
        let qa_db = qa_read.elapsed().as_secs_f64()*1000.;
        prepare_clip_previews(&core, &mut clips)?;
        println!("P2 read {}\\nP2 db {}", qa_read.elapsed().as_secs_f64()*1000., qa_db);""")
    code = replace(code, ".invoke_handler(tauri::generate_handler![",
                   ".invoke_handler(tauri::generate_handler![\n            qa_report,")
    code = replace(code, "let to_tray = std::env::args()", """
            let qa_handle = handle.clone();
            std::thread::spawn(move || {
                for line in std::io::stdin().lines().map_while(Result::ok) {
                    match line.as_str() {
                        "tray" => {
                            let h = qa_handle.clone();
                            qa_handle.run_on_main_thread(move || show_tray_menu(&h, PhysicalPosition::new(20., 20.))).unwrap();
                        }
                        "windows" => println!("P2 windows {}", qa_handle.webview_windows().len()),
                        "exit" => { qa_handle.exit(0); break; }
                        _ => unreachable!(),
                    }
                }
            });
            let to_tray = std::env::args()""")
    code = replace(code, 'let _ = window.emit("tray-menu-shown", ());',
                   'let _ = window.emit("tray-menu-shown", ());\n    println!("P2 menu 1");')
    code += """
#[tauri::command]
fn qa_report(app: AppHandle, stage: String, data: serde_json::Value) -> String {
    let stamp = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_micros();
    let report = serde_json::json!({"stamp":stamp, "windows":app.webview_windows().len(), "data":data});
    println!("P2 {stage} {report}");
    std::env::var("P2_SCENE").unwrap()
}
"""
    lib.write_text(code)
    ui = src / "ui/src"
    shutil.copyfile(HERE / "probe.js", ui / "probe.js")
    for path in [ui / "App.vue", ui / "update.ts", ui / "components/SettingsView.vue", ui / "components/TrayMenu.vue"]:
        prefix = ".." if path.parent != ui else "."
        code = replace(path.read_text(), '"@tauri-apps/api/event"', f'"{prefix}/probe.js"')
        path.write_text(code)
    tray = ui / "components/TrayMenu.vue"
    tray.write_text(replace(tray.read_text(), 'await invoke("tray_menu_ready");',
                            'await window.qa.tray(); await invoke("tray_menu_ready");'))
    app = ui / "App.vue"
    code = app.read_text()
    for anchor, before in [
        ("const initialGeneration = visibilityGeneration;", "window.qa.begin();"),
        ("const [visible, rename] =", "window.qa.registered();"),
        ("// Startup is a fallback", "window.qa.visibility();"),
        ("refreshUndo();\n  const generation = ++visibilityGeneration;", "window.qa.shown(openImageText, () => clips.value);"),
    ]:
        code = replace(code, anchor, before + "\n  " + anchor)
    code = replace(code, "\n}\n\nasync function hideWindow() {", """
  nextTick(() => window.qa.hidden(clips.value.length, Boolean(previewClip.value || ocrDraft.value ||
    previewImageSrc.value || savedOcrText.value || fullText.value || draftText.value || previewPanel.value)));
}

async function hideWindow() {""")
    app.write_text(code)


def build(work, revision, name):
    out = work / name
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        src = Path(tmp)
        sha = subprocess.check_output(["git", "rev-parse", "--verify", revision+"^{commit}"], cwd=ROOT, text=True).strip()
        (out / "revision").write_text(sha + "\n")
        with subprocess.Popen(["git", "archive", sha, "native", "ui"], cwd=ROOT, stdout=subprocess.PIPE) as git:
            with tarfile.open(fileobj=git.stdout, mode="r|") as tar:
                tar.extractall(src, filter="data")
            assert git.wait() == 0
        instrument(src)
        ui = src / "ui"
        (ui / "node_modules").symlink_to(ROOT / "ui/node_modules", target_is_directory=True)
        subprocess.run(["node", "node_modules/vite/bin/vite.js", "build"], cwd=ui, check=True)
        subprocess.run(["cargo", "build", "--locked", "--release", "--features", "tauri/custom-protocol",
                        "--target-dir", str(work / "target")], cwd=src / "native", check=True)
        shutil.copy2(work / "target/release/clipkeep", out / "clipkeep")
        (out / "portable.flag").touch()
        shutil.copytree(work / "seed", out / "data")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3])
