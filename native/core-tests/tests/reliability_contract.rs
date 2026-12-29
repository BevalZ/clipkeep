//! Public storage contracts for damage detection and interrupted recovery.
use clipkeep_core_tests::{db, images, recovery};
use rusqlite::ErrorCode;
use std::fs;

#[test]
fn damaged_history_is_archived_before_new_database_gc_runs() {
    let dir = tempfile::tempdir().unwrap();
    let store = images::ImageStore::new(dir.path()).unwrap();
    let image = images::Rgba {
        width: 1,
        height: 1,
        pixels: vec![7, 11, 19, 255],
    };
    let saved = store.write(&image, &images::hash(&image)).unwrap();
    let file = saved.file.clone();
    drop(saved);
    fs::write(dir.path().join("clipkeep.db"), b"damaged history").unwrap();

    let (conn, archive) = recovery::open(dir.path()).unwrap();
    let archive = archive.expect("a damaged database must be archived");
    assert_eq!(
        fs::read(archive.join("clipkeep.db")).unwrap(),
        b"damaged history"
    );
    images::ImageStore::new(dir.path())
        .unwrap()
        .collect_garbage(&db::referenced_files(&conn).unwrap());
    assert_eq!(
        images::ImageStore::new(&archive)
            .unwrap()
            .load(&file)
            .unwrap()
            .pixels,
        image.pixels
    );
    assert_eq!(
        db::open(&dir.path().join("clipkeep.db"))
            .unwrap()
            .query_row("PRAGMA quick_check", [], |row| row.get::<_, String>(0))
            .unwrap(),
        "ok"
    );
}

#[test]
fn interrupted_recovery_keeps_journal_until_the_conflict_is_resolved() {
    let dir = tempfile::tempdir().unwrap();
    let archive = dir.path().join("recovery-contract");
    fs::create_dir(&archive).unwrap();
    fs::write(archive.join("clipkeep.db"), b"already moved").unwrap();
    fs::create_dir(archive.join("images")).unwrap();
    fs::create_dir(dir.path().join("images")).unwrap();
    fs::write(dir.path().join("images/original"), b"keep").unwrap();
    fs::write(
        dir.path().join("recovery-pending.json"),
        br#""recovery-contract""#,
    )
    .unwrap();

    let first = recovery::open(dir.path());
    assert!(first.is_err());
    assert!(!dir.path().join("clipkeep.db").exists());
    assert!(dir.path().join("recovery-pending.json").exists());
    assert_eq!(
        fs::read(dir.path().join("images/original")).unwrap(),
        b"keep"
    );

    fs::remove_dir(archive.join("images")).unwrap();
    let (_, archived) = recovery::open(dir.path()).unwrap();
    assert_eq!(archived, Some(archive.clone()));
    assert!(!dir.path().join("recovery-pending.json").exists());
    assert_eq!(fs::read(archive.join("images/original")).unwrap(), b"keep");
}

#[test]
fn quick_check_reports_damage_in_an_unrelated_table() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("history.db");
    let conn = db::open(&path).unwrap();
    db::create_group(&conn, "sentinel").unwrap();
    let root: i64 = conn
        .query_row(
            "SELECT rootpage FROM sqlite_schema WHERE name='clipboard_groups'",
            [],
            |row| row.get(0),
        )
        .unwrap();
    let page_size: i64 = conn
        .pragma_query_value(None, "page_size", |row| row.get(0))
        .unwrap();
    drop(conn);
    let mut bytes = fs::read(&path).unwrap();
    bytes[((root - 1) * page_size) as usize] = 0;
    fs::write(&path, bytes).unwrap();
    let error = db::open(&path).unwrap_err();
    assert_eq!(error.sqlite_error_code(), Some(ErrorCode::DatabaseCorrupt));
}
