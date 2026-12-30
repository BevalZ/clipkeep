//! The desktop uses ordinary substring scans. FTS experiments belong only
//! to storage_perf and must not create a second searchable text corpus.
use clipkeep_core_tests::db::{self, Scope};
use rusqlite::Connection;

fn schema_version(conn: &Connection) -> i64 {
    conn.query_row("PRAGMA schema_version", [], |row| row.get(0))
        .unwrap()
}

#[test]
fn searches_are_read_only_and_keep_schema_six_matching_rules() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("history.db");
    let conn = db::open(&file).unwrap();
    conn.execute_batch(
        r"INSERT INTO clips(id,kind,content,hash,source,note,created_at,updated_at) VALUES
          (1,'text','Été Ticket 50%_A\B','h1',NULL,'报销',1,4),
          (2,'text','été Ticket 50XXA\B','h2',NULL,'退票',1,3),
          (3,'image','private.png','h3','列车.png','报销',1,2),
          (4,'image','other.png','h4','飞机.png','退票',1,1);
          INSERT INTO image_ocr VALUES (3,'Ticket 50%_A\B'),(4,'Ticket 50XXA\B');",
    )
    .unwrap();
    let schema = schema_version(&conn);
    drop(conn);
    let conn = db::open(&file).unwrap();
    assert_eq!(schema_version(&conn), schema);
    assert_eq!(
        conn.query_row("PRAGMA user_version", [], |row| row.get::<_, i64>(0))
            .unwrap(),
        6
    );
    let tables: Vec<String> = conn
        .prepare("SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
        .unwrap()
        .query_map([], |row| row.get(0))
        .unwrap()
        .collect::<Result<_, _>>()
        .unwrap();
    assert_eq!(
        tables,
        [
            "clip_extra_groups",
            "clipboard_groups",
            "clips",
            "image_ocr",
            "storage_totals"
        ]
    );
    // Merged clips can belong to multiple groups. This relation holds IDs
    // only, never normalized content or a second searchable text corpus.
    let memberships: Vec<(String, String)> = conn
        .prepare("SELECT name,type FROM pragma_table_info('clip_extra_groups') ORDER BY cid")
        .unwrap()
        .query_map([], |row| Ok((row.get(0)?, row.get(1)?)))
        .unwrap()
        .collect::<Result<_, _>>()
        .unwrap();
    assert_eq!(
        memberships,
        [
            ("clip_id".into(), "INTEGER".into()),
            ("group_id".into(), "INTEGER".into())
        ]
    );
    // The existing content index covers image filenames only. Partial
    // indexes may test whether a note exists without indexing its text.
    let indexed_text: i64 = conn
        .query_row(
            "SELECT count(*) FROM sqlite_schema s, pragma_index_info(s.name) i
         WHERE s.type='index' AND s.tbl_name IN ('clips','image_ocr')
         AND (i.name IN ('note','preview','source','body') OR
              (i.name='content' AND s.sql NOT LIKE '%WHERE kind=''image''%'))",
            [],
            |row| row.get(0),
        )
        .unwrap();
    assert_eq!(indexed_text, 0);
    conn.pragma_update(None, "query_only", true).unwrap();
    assert!(
        db::duplicates::preview(&conn, true)
            .unwrap()
            .groups
            .is_empty()
    );
    for (query, expected) in [
        ("ickET", &[1, 2, 3, 4][..]),
        ("Été", &[1]),
        ("été", &[2]),
        (r"50%_a\b", &[1, 3]),
        ("50% -退票", &[1, 3]),
        ("=Ticket", &[]),
        (r#"="Ticket 50%_A\B""#, &[3]),
        (r#"-="Ticket 50%_A\B" 报销"#, &[1]),
        ("列车 报销 ticket", &[3]),
        ("/note ticket", &[]),
        ("/note 报销", &[1, 3]),
        ("/ocr ticket -50%", &[4]),
        ("/ocr 列车", &[]),
        ("private.png", &[]),
    ] {
        let page = db::list_page(&conn, Scope::All, query, 0, 80).unwrap();
        let ids: Vec<_> = page.iter().map(|clip| clip.id).collect();
        assert_eq!(ids, expected, "{query}");
    }
    assert_eq!(schema_version(&conn), schema);
}
