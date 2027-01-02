// Injected only into disposable Windows builds. Both variants read the same seed.
fn p4_seed(path: &Path) {
    assert!(!path.exists());
    let db = db::open(path).unwrap();
    db.execute_batch("BEGIN").unwrap();
    for id in 1..=240 {
        let content = format!("拾贴 P4 · 合成文本 {id:03} · {}", "abcd".repeat(32));
        db::upsert(
            &db,
            &NewClip {
                kind: db::KIND_TEXT,
                content: &content,
                hash: &db::text_hash(&content),
                width: None,
                height: None,
                size: content.len() as i64,
                source: None,
                app_name: None,
            },
            0,
        )
        .unwrap();
    }
    db.execute_batch(
        "UPDATE clips SET created_at=1798000000000+id, updated_at=1798000000000+id; COMMIT;",
    )
    .unwrap();
    db.close().unwrap();
}

#[tauri::command]
fn p4_report(
    app: AppHandle,
    core: State<Core>,
    stage: String,
    result: serde_json::Value,
) -> Result<(), String> {
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(to_err)?
        .as_micros() as u64;
    if !core.portable_data || std::env::var("P4_DESKTOP_QA").as_deref() != Ok("1") {
        return Err("Requires disposable QA profile".into());
    }
    if !matches!(
        stage.as_str(),
        "ready" | "settings" | "hidden" | "awake" | "done" | "failed"
    ) {
        return Err("Unexpected stage".into());
    }
    let window = main_window(&app).ok_or("Missing main window")?;
    let row = serde_json::json!({
        "time_us": stamp, "pid": std::process::id(), "result": result,
        "visible": WINDOW_VISIBLE.load(Ordering::Relaxed),
        "hwnd": window.hwnd().map_err(to_err)?.0 as usize,
    });
    let path = core.data_dir.join(format!("p4-{stage}.json"));
    crate::atomic_file::save(&path, &serde_json::to_vec(&row).map_err(to_err)?).map_err(to_err)?;
    if stage == "done" {
        std::thread::spawn(move || {
            std::thread::sleep(std::time::Duration::from_secs(1));
            recover::quitting();
            app.exit(0);
        });
    }
    Ok(())
}
