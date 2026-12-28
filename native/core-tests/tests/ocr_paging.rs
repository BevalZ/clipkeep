//! Compare complete OCR pages against the rowid-and-sort query from 650c4cc.
use clipkeep_core_tests::db::{self, Scope};
use rusqlite::Connection;

fn fixture() -> Connection {
    let conn = db::open(std::path::Path::new(":memory:")).unwrap();
    conn.execute_batch(
        r"WITH RECURSIVE seq(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM seq WHERE i<4096)
         INSERT INTO clips(id,kind,content,hash,size,created_at,updated_at,pinned,pinned_at,
                           delete_at,favorite,group_id,source,note,app_name,use_count)
         SELECT i,CASE WHEN i%4=0 THEN 'text' ELSE 'image' END,
                printf('%08x.png',(i*11939)%65537),'h'||i,100+i%11,
                (i*97)%257,(i*37)%13,i%7=0,CASE WHEN i%7=0 AND i%5<>0 THEN i%3 END,
                CASE WHEN i%29=0 THEN 9999999999999 END,i%11=0,CASE WHEN i%17=0 THEN 4 END,
                '旅行.png','报销','Edge',i%9 FROM seq;
         INSERT INTO image_ocr
         SELECT id,CASE WHEN id%37=0 THEN 'Ticket 50XXAB'
                        WHEN id%3=0 THEN '票据 Ticket 50%_A\B'
                        ELSE '票据 编号 '||id END FROM clips WHERE kind='image';
         -- Corrupt/legacy annotations must not count as visible images.
         INSERT INTO image_ocr VALUES(4,'票据'),(4100,'票据');",
    )
    .unwrap();
    conn
}

fn reference(conn: &Connection, condition: &str, extra: &str, order: &str) -> Vec<i64> {
    conn.prepare(&format!(
        "SELECT id FROM clips NOT INDEXED WHERE delete_at IS NULL AND kind='image'
         AND id IN (SELECT clip_id FROM image_ocr WHERE {condition}) AND {extra}
         ORDER BY {order}"
    ))
    .unwrap()
    .query_map([], |row| row.get(0))
    .unwrap()
    .collect::<rusqlite::Result<_>>()
    .unwrap()
}

const RECENT: &str = "pinned DESC, pinned_at DESC, updated_at DESC, id ASC";
const TICKET: &str = "body LIKE '%票据%'";

fn check_page(
    conn: &Connection,
    scope: Scope,
    query: &str,
    expected: &[i64],
    offset: usize,
    limit: usize,
) {
    let rows = db::list_page(conn, scope, query, offset, limit).unwrap();
    assert_eq!(
        rows.iter().map(|row| row.id).collect::<Vec<_>>(),
        expected
            .iter()
            .copied()
            .skip(offset)
            .take(limit.min(1000))
            .collect::<Vec<_>>(),
        "{query}, offset={offset}, limit={limit}"
    );
    for row in rows {
        assert!(row.has_ocr && row.preview.is_empty() && row.kind == "image");
        assert_eq!(
            row.file.unwrap(),
            format!("{:08x}.png", (row.id * 11939) % 65537)
        );
        assert_eq!(row.updated_at, (row.id * 37) % 13);
        assert_eq!(row.pinned, row.id % 7 == 0);
        assert_eq!(row.note.as_deref(), Some("报销"));
        assert_eq!(row.source.as_deref(), Some("旅行.png"));
    }
}

fn check_pages(conn: &Connection, query: &str, condition: &str) {
    let ids = reference(conn, condition, "1", RECENT);
    let n = ids.len();
    for (offset, limit) in [
        (0, 0),
        (0, 81),
        (1, 5),
        (511, 1),
        (512, 81),
        (n / 2, 81),
        (n / 2 + 1, 1500),
        (n.saturating_sub(81), 81),
        (n.saturating_sub(3), 81),
        (n, 81),
        (n + 1, 81),
    ] {
        check_page(conn, Scope::All, query, &ids, offset, limit);
    }
}

#[test]
fn mixed_dates_ties_pins_and_hidden_rows_match_the_rowid_sort_on_every_page() {
    let conn = fixture();
    let ids = reference(&conn, TICKET, "1", RECENT);
    assert!(ids.len() > 2500);
    for offset in (0..=ids.len()).step_by(81) {
        check_page(&conn, Scope::All, "/ocr 票据", &ids, offset, 81);
    }
    check_pages(&conn, "/ocr", "1");
    check_pages(&conn, "/ocr 票据", TICKET);
    // Only a small fraction of hits is visible. Counts before filtering
    // would return the wrong end page, or a non-empty page past the end.
    conn.execute("UPDATE clips SET delete_at=9999999999999 WHERE id%5<>0", [])
        .unwrap();
    check_pages(&conn, "/ocr 票据", TICKET);
}

#[test]
fn ocr_matches_keep_literal_like_exact_and_exclusion_semantics() {
    let conn = fixture();
    for (query, condition) in [
        (r"/OCR 50%_a\b", r"body LIKE '%50\%\_a\\b%' ESCAPE '\'"),
        (
            r#"/ocr ="票据 ticket 50%_a\b""#,
            r"body='票据 ticket 50%_a\b' COLLATE NOCASE",
        ),
        (
            "/img /ocr 票据 -TICKET",
            "body LIKE '%票据%' AND body NOT LIKE '%TICKET%'",
        ),
        ("/ocr -票据", "body NOT LIKE '%票据%'"),
        ("/ocr 票据 999", "body LIKE '%票据%' AND body LIKE '%999%'"),
        ("/ocr 报销", "0"),
        ("/ocr 旅行", "0"),
        ("/ocr 无此词", "0"),
        ("/ocr /note", "0"),
        ("/text /ocr", "0"),
    ] {
        check_pages(&conn, query, condition);
    }
    assert!(db::list_page(&conn, Scope::All, "/ocr a\0b", 0, 81).is_err());
}

#[test]
fn sparse_ocr_and_scoped_queries_still_use_all_filters() {
    let conn = fixture();
    for (scope, query, extra, order) in [
        (Scope::Favorites, "/ocr 票据", "favorite=1", RECENT),
        (Scope::Group(4), "/ocr 票据", "group_id=4", RECENT),
        (
            Scope::All,
            "/ocr /fav /pin 票据",
            "favorite=1 AND pinned=1",
            RECENT,
        ),
        (
            Scope::All,
            "/ocr /app:edGE /size>120 票据",
            "app_name='Edge' AND size>120",
            RECENT,
        ),
        (
            Scope::All,
            "/ocr 票据 clean",
            "favorite=0 AND pinned=0 AND group_id IS NULL",
            RECENT,
        ),
        (Scope::All, "/ocr /old 票据", "1", "updated_at ASC,id ASC"),
        (
            Scope::All,
            "/ocr /freq 票据",
            "1",
            "use_count DESC,updated_at DESC,id DESC",
        ),
        (
            Scope::All,
            "/ocr /large 票据",
            "1",
            "size DESC,updated_at DESC,id DESC",
        ),
    ] {
        let ids = reference(&conn, TICKET, extra, order);
        for offset in [0, ids.len() / 2, ids.len().saturating_sub(3), ids.len()] {
            check_page(&conn, scope, query, &ids, offset, 81);
        }
    }
    conn.execute("DELETE FROM image_ocr WHERE clip_id%31<>0", [])
        .unwrap();
    check_pages(&conn, "/ocr 票据", TICKET);
    conn.execute("DELETE FROM image_ocr", []).unwrap();
    check_pages(&conn, "/ocr", "1");
}

#[test]
fn plan_hints_cannot_hide_late_hits_or_change_results_at_the_threshold() {
    let conn = fixture();
    conn.execute("UPDATE image_ocr SET body='late' WHERE clip_id>1000", [])
        .unwrap();
    check_pages(&conn, "/ocr late", "body='late'");
    conn.execute(
        "DELETE FROM image_ocr WHERE clip_id NOT IN
                  (SELECT clip_id FROM image_ocr ORDER BY clip_id LIMIT 512)",
        [],
    )
    .unwrap();
    check_pages(&conn, "/ocr", "1");
    conn.execute("DELETE FROM image_ocr WHERE clip_id=1", [])
        .unwrap();
    check_pages(&conn, "/ocr", "1");
}
