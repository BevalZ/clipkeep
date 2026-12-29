// Only compiled in the temporary workspace on the QA runner.
#[tauri::command]
fn n3_report(
    app: AppHandle,
    core: State<Core>,
    stage: String,
    result: serde_json::Value,
) -> Result<(), String> {
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(to_err)?
        .as_micros() as u64;
    if !core.portable_data || std::env::var("N3_DESKTOP_QA").as_deref() != Ok("1") {
        return Err("QA workspace required".to_string());
    }
    if !matches!(stage.as_str(), "ready" | "done" | "failed") {
        return Err("Unexpected stage".to_string());
    }
    let path = core.data_dir.join(format!("n3-{stage}.json"));
    let row = serde_json::json!({
        "time_us": stamp, "pid": std::process::id(), "result": result,
    });
    crate::atomic_file::save(&path, &serde_json::to_vec(&row).map_err(to_err)?).map_err(to_err)?;
    if stage == "done" {
        std::thread::spawn(move || {
            std::thread::sleep(std::time::Duration::from_secs(11));
            #[cfg(windows)]
            recover::quitting();
            app.exit(0);
        });
    }
    Ok(())
}
