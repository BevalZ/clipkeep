//! The desktop uses ordinary substring scans. FTS experiments belong only
//! to storage_perf and must not create a second searchable text corpus.
use clipkeep_core_tests::db::{self, Scope};
use rusqlite::Connection;

fn schema_version(conn: &Connection) -> i64 {
    conn.query_row("PRAGMA schema_version", [], |row| row.get(0))
        .unwrap()
}

#[test]
fn body_match_after_preview_keeps_the_same_list_fields_and_groups() {
    let conn = db::open(std::path::Path::new(":memory:")).unwrap();
    let preview = "字".repeat(db::PREVIEW_CHARS);
    let body = format!("{preview} https://example.org/tail");
    conn.execute(
        "INSERT INTO clips(id,kind,content,preview,size,hash,created_at,updated_at,source,
                           app_name,use_count,note,template,favorite,pinned,group_id)
         VALUES(41,'text',?1,?2,octet_length(?1),'h41',1,73,'来自手机',
                'Editor',8,'书签',1,0,1,12)",
        [&body, &preview],
    )
    .unwrap();
    conn.execute_batch("INSERT INTO clip_extra_groups VALUES(41,17),(41,23)")
        .unwrap();

    for (scope, query) in [
        (Scope::All, ""),
        (Scope::All, "/link"),
        (Scope::Group(12), "/note 书签"),
        (Scope::Group(17), "/old /link /note 书签"),
    ] {
        let page = db::list_page(&conn, scope, query, 0, 1).unwrap();
        assert_eq!(page.len(), 1, "{query}");
        let clip = &page[0];
        assert_eq!(clip.id, 41);
        assert_eq!(clip.kind, "text");
        assert_eq!(clip.preview, preview);
        assert_eq!(clip.size, body.len() as i64);
        assert!(clip.truncated && clip.file.is_none() && clip.color.is_none());
        assert!(clip.width.is_none() && clip.height.is_none());
        assert!(!clip.favorite && clip.pinned);
        assert_eq!(clip.updated_at, 73);
        assert_eq!(clip.source.as_deref(), Some("来自手机"));
        assert_eq!(clip.app_name.as_deref(), Some("Editor"));
        assert_eq!(clip.use_count, 8);
        assert_eq!(clip.note.as_deref(), Some("书签"));
        assert!(clip.template && !clip.has_ocr);
        assert_eq!(clip.group_id, Some(12));
        assert_eq!(clip.extra_group_ids, [17, 23]);
        assert!(!serde_json::to_string(clip).unwrap().contains("example.org"));
    }
}

#[test]
fn image_note_and_ocr_terms_return_only_list_metadata() {
    let conn = db::open(std::path::Path::new(":memory:")).unwrap();
    conn.execute_batch(
        "INSERT INTO clips(id,kind,content,hash,width,height,size,created_at,updated_at,
                           source,note,favorite,group_id) VALUES
         (52,'image','private.png','h52',640,480,900,1,2,'旅行.png','报销',1,31),
         (53,'image','other.png','h53',300,200,500,1,3,'旅行.png','报销',0,NULL);
         INSERT INTO image_ocr VALUES(52,'Ticket 123');
         INSERT INTO clip_extra_groups VALUES(52,37);",
    )
    .unwrap();
    let first = db::list_page(&conn, Scope::All, "/note 报销", 0, 1).unwrap();
    assert_eq!(first[0].id, 53);
    assert!(!first[0].has_ocr && first[0].extra_group_ids.is_empty());
    for (query, offset) in [
        ("/img 旅行 报销 ticket", 0),
        ("/ocr ticket", 0),
        ("/note 报销", 1),
    ] {
        let page = db::list_page(&conn, Scope::All, query, offset, 2).unwrap();
        assert_eq!(page.len(), 1, "{query}");
        let clip = &page[0];
        assert_eq!(clip.id, 52);
        assert_eq!(clip.kind, "image");
        assert_eq!(clip.file.as_deref(), Some("private.png"));
        assert!(clip.preview.is_empty() && !clip.truncated);
        assert_eq!((clip.width, clip.height), (Some(640), Some(480)));
        assert_eq!(clip.size, 900 + "Ticket 123".len() as i64);
        assert!(clip.favorite && !clip.pinned && !clip.template && clip.has_ocr);
        assert_eq!(clip.source.as_deref(), Some("旅行.png"));
        assert_eq!(clip.note.as_deref(), Some("报销"));
        assert_eq!(clip.group_id, Some(31));
        assert_eq!(clip.extra_group_ids, [37]);
        let json = serde_json::to_string(clip).unwrap();
        assert!(!json.contains("Ticket") && !json.contains("private.png"));
    }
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
