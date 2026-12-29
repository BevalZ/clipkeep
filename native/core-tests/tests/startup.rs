//! Startup maintenance runs on a closed, disposable database in every test.
use clipkeep_core_tests::db::{self, Scope};
use rusqlite::{Connection, ErrorCode};
use std::{collections::HashSet, fs};

fn pragma(conn: &Connection, name: &str) -> i64 {
    conn.pragma_query_value(None, name, |row| row.get(0))
        .unwrap()
}

#[test]
fn reopen_expires_only_due_rows_and_retains_undo_files() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("history.db");
    let conn = db::open(&path).unwrap();
    let schema = pragma(&conn, "schema_version");
    conn.execute_batch(
        "INSERT INTO clips(id,kind,content,hash,size,created_at,updated_at,delete_at) VALUES
            (1,'image','keep.png','a',10,1,1,NULL),
            (2,'image','undo.png','b',20,2,2,9999999999999),
            (3,'image','expired.png','c',30,3,3,1),
            (4,'text','ignored.png','d',40,4,4,1),
            (5,'text','text.png','e',50,5,5,NULL);
         INSERT INTO image_ocr VALUES(1,'keep'),(2,'undo'),(3,'gone');",
    )
    .unwrap();
    drop(conn);

    let conn = db::open(&path).unwrap();
    assert_eq!(pragma(&conn, "user_version"), 6);
    assert_eq!(pragma(&conn, "schema_version"), schema);
    assert_eq!(pragma(&conn, "cache_size"), -2048);
    assert_eq!(
        db::referenced_files(&conn).unwrap(),
        HashSet::from(["keep.png".into(), "undo.png".into()])
    );
    assert_eq!(pragma(&conn, "cache_size"), -2048);
    assert_eq!(db::storage_usage(&conn).unwrap().ordinary_bytes, 64);
    assert_eq!(
        db::list_page(&conn, Scope::All, "/img", 0, 81)
            .unwrap()
            .len(),
        1
    );
    assert_eq!(db::next_delete(&conn).unwrap(), Some(9999999999999));
    assert_eq!(
        conn.query_row("SELECT count(*) FROM image_ocr", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        2
    );
    assert_eq!(db::undo_delete(&conn, 9999999999999).unwrap(), 1);
    assert_eq!(
        db::list_page(&conn, Scope::All, "/img undo", 0, 81).unwrap()[0].id,
        2
    );
    conn.execute("UPDATE clips SET delete_at=12 WHERE id IN (2,5)", [])
        .unwrap();
    assert!(db::finish_deletes(&conn, 11).unwrap().is_empty());
    assert_eq!(db::finish_deletes(&conn, 12).unwrap(), ["undo.png"]);
    assert!(db::finish_deletes(&conn, 12).unwrap().is_empty());
    assert_eq!(db::storage_usage(&conn).unwrap().ordinary_bytes, 14);
    assert_eq!(
        db::referenced_files(&conn).unwrap(),
        HashSet::from(["keep.png".into()])
    );
}

#[test]
fn invalid_filename_rolls_back_delete_and_restores_the_cache_budget() {
    let dir = tempfile::tempdir().unwrap();
    let conn = db::open(&dir.path().join("history.db")).unwrap();
    conn.execute_batch(
        "PRAGMA cache_size=-777;
         INSERT INTO clips(id,kind,content,hash,created_at,updated_at,delete_at) VALUES
            (1,'image','valid.png','a',1,1,5),
            (2,'text','hidden','b',2,2,5),
            (3,'image',x'ff','c',3,3,5);
         INSERT INTO image_ocr VALUES(1,'saved');",
    )
    .unwrap();
    assert!(db::referenced_files(&conn).is_err());
    assert_eq!(pragma(&conn, "cache_size"), -777);
    assert!(db::finish_deletes(&conn, 5).is_err());
    assert!(conn.is_autocommit());
    assert_eq!(
        conn.query_row("SELECT count(*) FROM clips", [], |r| r.get::<_, i64>(0))
            .unwrap(),
        3
    );
    assert_eq!(
        conn.query_row("SELECT body FROM image_ocr", [], |r| r.get::<_, String>(0))
            .unwrap(),
        "saved"
    );
    conn.execute("UPDATE clips SET content='fixed.png' WHERE id=3", [])
        .unwrap();
    let mut files = db::finish_deletes(&conn, 5).unwrap();
    files.sort();
    assert_eq!(files, ["fixed.png", "valid.png"]);
}

#[test]
fn quick_check_rejects_damage_outside_the_clip_and_startup_indexes() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("history.db");
    let conn = db::open(&path).unwrap();
    db::create_group(&conn, "group").unwrap();
    let root: i64 = conn
        .query_row(
            "SELECT rootpage FROM sqlite_schema WHERE name='clipboard_groups'",
            [],
            |r| r.get(0),
        )
        .unwrap();
    let offset = ((root - 1) * pragma(&conn, "page_size")) as usize;
    drop(conn);
    // Preserve the SQLite header and readable clips table, but invalidate
    // an unrelated B-tree page that a shortened startup check could miss.
    let mut bytes = fs::read(&path).unwrap();
    assert_eq!(bytes[offset], 0x0d);
    bytes[offset] = 0;
    fs::write(&path, bytes).unwrap();
    let conn = Connection::open(&path).unwrap();
    assert_eq!(db::last_clip_id(&conn).unwrap(), 0);
    drop(conn);
    assert_eq!(
        db::open(&path).unwrap_err().sqlite_error_code(),
        Some(ErrorCode::DatabaseCorrupt)
    );
}
