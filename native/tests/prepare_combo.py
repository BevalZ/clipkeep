from pathlib import Path
import shutil
p=Path("native/src/lib.rs")
s=p.read_text().replace('.invoke_handler(tauri::generate_handler![','.invoke_handler(tauri::generate_handler![\n            p4_report,')
s=s.replace('pub fn run() {','''pub fn run() {
    if let Some(seed) = std::env::var_os("P4_SEED") {
        p4_seed(Path::new(&seed));
        return;
    }''')
probe=Path("native/tests/combo_probe.rs.in").read_text(encoding="utf-8")
probe=probe[:probe.index('    for id in')] + '    for content in ["QA-alpha","QA-beta","QA-gamma"].map(String::from) {\n' + probe[probe.index('        db::upsert('):]
p.write_text(s+'\n'+probe)
shutil.copyfile("native/tests/combo_probe.ts","ui/src/combo_probe.ts")
p=Path("ui/src/main.ts")
p.write_text('import "./combo_probe";\n'+p.read_text())
