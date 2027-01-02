//! Exercise the desktop commit paths without app handles or global hotkeys.
use super::*;
use std::sync::{Barrier, TryLockError, mpsc};
use std::thread;

impl Core {
    pub(crate) fn for_test(path: &Path) -> Self {
        Self {
            db: Mutex::new(db::open(Path::new(":memory:")).unwrap()),
            history: None,
            images: ImageStore::new(path).unwrap(),
            lan: lan::LanService::new(path),
            mcp: Mutex::new(mcp::Broker::default()),
            #[cfg(any(unix, windows))]
            mcp_listener: Mutex::new(None),
            settings: Default::default(),
            settings_file: SettingsFile::new(path),
            position_dirty: Default::default(),
            data_dir: path.to_owned(),
            portable_data: false,
            next_expiry_check: Default::default(),
            pending_import: Default::default(),
            pending_import_revision: Default::default(),
        }
    }
}

fn patch(core: &Core, json: &str) {
    commit_settings(
        core,
        serde_json::from_str(json).unwrap(),
        |_, _| true,
        |_| {
            // A second writer cannot overtake the first runtime update.
            assert!(matches!(
                core.settings.try_read(),
                Err(TryLockError::WouldBlock)
            ));
        },
        || panic!("unrelated patch started MCP"),
    )
    .unwrap();
}

#[test]
fn simultaneous_patches_preserve_position_and_each_other_on_disk() {
    let dir = tempfile::tempdir().unwrap();
    let core = Core::for_test(dir.path());
    let start = Barrier::new(3);
    thread::scope(|scope| {
        for json in [r#"{"captureImages":false}"#, r#"{"maskSensitive":true}"#] {
            let start = &start;
            let core = &core;
            scope.spawn(move || {
                start.wait();
                patch(core, json);
            });
        }
        start.wait();
        {
            let mut settings = core.settings.write().unwrap();
            settings.window_x = Some(123);
            settings.window_y = Some(-98);
            core.position_dirty.store(true, Ordering::Relaxed);
        }
        core.persist_position();
    });
    let saved = core.settings_file.load();
    assert!(!saved.capture_images && saved.mask_sensitive);
    assert_eq!((saved.window_x, saved.window_y), (Some(123), Some(-98)));
    assert!(saved == core.settings());
}

#[test]
fn failed_settings_replacement_restores_the_hotkey_and_skips_runtime_changes() {
    let dir = tempfile::tempdir().unwrap();
    let core = Core::for_test(dir.path());
    let old = core.settings();
    let file = dir.path().join("settings.json");
    std::fs::create_dir(&file).unwrap();
    let mut attempts = Vec::new();
    let change = r#"{"hotkeyEnabled":false,"captureImages":false}"#;
    let result = commit_settings(
        &core,
        serde_json::from_str(change).unwrap(),
        |enabled, _| {
            attempts.push(enabled);
            true
        },
        |_| panic!("capture flag changed after failed save"),
        || panic!("MCP started after failed save"),
    );
    assert!(result.is_err());
    assert_eq!(attempts, [false, true]);
    assert!(old == core.settings());
    std::fs::remove_dir(file).unwrap();
    patch(&core, change);
    let saved = core.settings_file.load();
    assert!(!saved.hotkey_enabled && !saved.capture_images);
}

#[cfg(any(windows, target_os = "linux", target_os = "macos"))]
#[test]
fn mcp_transitions_are_serialized_with_settings_and_failed_bind_stays_off() {
    let dir = tempfile::tempdir().unwrap();
    let mut core = Core::for_test(dir.path());
    let enable = |core: &Core| {
        commit_settings(
            core,
            serde_json::from_str(r#"{"mcpEnabled":true}"#).unwrap(),
            |_, _| true,
            |_| {},
            || {
                assert!(matches!(
                    core.settings.try_write(),
                    Err(TryLockError::WouldBlock)
                ));
                mcp_session::start_mcp_worker(core, |_, _| {})
            },
        )
    };
    let path = dir.path().join("history.db");
    core.db = Mutex::new(db::open(&path).unwrap());
    core.history = Some(history::HistoryReader::open(&path).unwrap());
    core.data_dir = dir.path().join("unavailable");
    assert!(enable(&core).is_err());
    assert!(!core.settings().mcp_enabled && !core.settings_file.load().mcp_enabled);
    assert!(!core.mcp.lock().unwrap().enabled());

    core.data_dir = dir.path().to_owned();
    enable(&core).unwrap();
    assert!(core.mcp.lock().unwrap().enabled());
    assert!(core.settings_file.load().mcp_enabled);
    patch(&core, r#"{"mcpEnabled":false}"#);
    assert!(!core.mcp.lock().unwrap().enabled());
    assert!(core.mcp_listener.lock().unwrap().is_none());
    assert!(!core.settings().mcp_enabled && !core.settings_file.load().mcp_enabled);
}

#[test]
fn delayed_quota_cleanup_does_not_apply_a_superseded_limit() {
    let dir = tempfile::tempdir().unwrap();
    let core = Core::for_test(dir.path());
    core.save_text(&"x".repeat(1_100_000), None, None).unwrap();
    let id = db::last_clip_id(&core.conn().unwrap()).unwrap();
    patch(&core, r#"{"maxStorageMb":1}"#);
    // Commit a newer preference before the first cleanup gets the DB.
    patch(&core, r#"{"maxStorageMb":0}"#);
    core.enforce_current_limit().unwrap();
    assert!(db::get(&core.conn().unwrap(), id).unwrap().is_some());
    patch(&core, r#"{"maxStorageMb":1}"#);
    core.enforce_current_limit().unwrap();
    assert!(db::get(&core.conn().unwrap(), id).unwrap().is_none());
}

#[test]
fn concurrent_save_survives_image_cleanup_before_and_after_commit() {
    let dir = tempfile::tempdir().unwrap();
    let core = Core::for_test(dir.path());
    let image = images::Rgba {
        width: 1,
        height: 1,
        pixels: vec![1, 2, 3, 255],
    };
    let hash = images::hash(&image);
    let file = ImageStore::file_name(&hash);
    let save = || {
        let saved = core.images.write(&image, &hash).unwrap();
        core.save_image(&saved, None, None).unwrap();
    };
    let delete = || {
        let conn = core.conn().unwrap();
        let id = db::last_clip_id(&conn).unwrap();
        db::delete(&conn, id).unwrap()
    };
    save();
    // Pause the writer after the files exist but before the SQL commit.
    let (ready, pending) = mpsc::channel();
    let (resume, wait) = mpsc::channel();
    thread::scope(|scope| {
        scope.spawn(|| {
            let saved = core.images.write(&image, &hash).unwrap();
            ready.send(()).unwrap();
            let wait = wait;
            wait.recv().unwrap();
            core.save_image(&saved, None, None).unwrap();
        });
        pending.recv().unwrap();
        core.drop_files(&delete());
        resume.send(()).unwrap();
    });
    assert_eq!(core.images.load(&file).unwrap().pixels, image.pixels);
    // Now defer deletion of the files until the replacement has committed.
    let stale = delete();
    thread::scope(|scope| scope.spawn(save).join().unwrap());
    core.drop_files(&stale);
    assert!(db::is_file_referenced(&core.conn().unwrap(), &file).unwrap());
    assert_eq!(core.images.load(&file).unwrap().pixels, image.pixels);
    assert!(core.images.thumb_path(&file).unwrap().exists());
    core.drop_files(&delete());
    assert!(core.images.load(&file).is_err());
    assert!(!core.images.thumb_path(&file).unwrap().exists());
}
