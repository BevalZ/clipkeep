//! Compare /img with the original visible-row scan, independently of its plan.
use clipkeep_core_tests::db::{self, Scope};
use rusqlite::Connection;

const ROWS: usize = 5003;

fn fixture(images: usize) -> Connection {
    let conn = db::open(std::path::Path::new(":memory:")).unwrap();
    // A permutation of 0..5003 decouples kind from ID. Filenames, dates,
    // pin times and ID all sort differently, with ties and nulls.
    conn.execute(
        r"WITH RECURSIVE seq(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM seq WHERE i<?1)
          INSERT INTO clips(id,kind,content,hash,size,created_at,updated_at,pinned,pinned_at,
                            delete_at,favorite,group_id,source,note)
          SELECT i, CASE WHEN i*2137%?1 < ?2 THEN 'image' ELSE 'text' END,
                 printf('%08x.png',i*11939%65537),'h'||i,100,i,i*37%13,i%7=0,
                 CASE WHEN i%7=0 AND i%5<>0 THEN i%3 END,
                 CASE WHEN i%29=0 THEN 9999999999999 END,i%11=0,CASE WHEN i%17=0 THEN 4 END,
                 CASE WHEN i%3=0 THEN 'Camera.png' WHEN i%3=1 THEN 'Camera.png.bak' END,
                 CASE WHEN i%4=0 THEN 'Äpfel 50%_A\B' WHEN i%4=1 THEN 'äpfel 50ZZXA\B' END
          FROM seq",
        [ROWS as i64, images as i64],
    )
    .unwrap();
    conn.execute_batch(
        "INSERT INTO image_ocr
         SELECT id, CASE WHEN id%5=0 THEN '票据 Blocked' ELSE '票据' END
         FROM clips WHERE kind='image' AND id%13<>0",
    )
    .unwrap();
    conn
}

fn reference(conn: &Connection, condition: &str, order: &str) -> Vec<i64> {
    conn.prepare(&format!(
        "SELECT id FROM clips NOT INDEXED
         WHERE delete_at IS NULL AND kind='image' AND ({condition}) ORDER BY {order}"
    ))
    .unwrap()
    .query_map([], |r| r.get(0))
    .unwrap()
    .collect::<rusqlite::Result<_>>()
    .unwrap()
}

const RECENT: &str = "pinned DESC,pinned_at DESC,updated_at DESC,id ASC";

fn check(conn: &Connection, scope: Scope, query: &str, ids: &[i64], offset: usize, limit: usize) {
    let page = db::list_page(conn, scope, query, offset, limit).unwrap();
    assert!(
        page.iter()
            .map(|r| &r.id)
            .eq(ids.iter().skip(offset).take(limit.min(1000))),
        "{query} offset={offset} limit={limit}"
    );
    for row in page {
        assert!(row.preview.is_empty() && row.kind == "image" && !row.truncated);
        assert_eq!(
            row.file.unwrap(),
            format!("{:08x}.png", row.id * 11939 % 65537)
        );
        assert_eq!(row.updated_at, row.id * 37 % 13);
        assert_eq!(row.pinned, row.id % 7 == 0);
        assert_eq!(row.has_ocr, row.id % 13 != 0);
        assert_eq!(row.favorite, row.id % 11 == 0);
        assert_eq!(row.group_id, (row.id % 17 == 0).then_some(4));
    }
}

#[test]
fn sparse_mixed_and_dense_pages_match_the_order_scan() {
    for n in [0, 1, 100, 1000, 1024, 1025, 1800, ROWS - 1, ROWS] {
        let conn = fixture(n);
        let ids = reference(&conn, "1", RECENT);
        assert_eq!(db::referenced_files(&conn).unwrap().len(), n);
        for skip in (0..=ids.len()).step_by(81) {
            check(&conn, Scope::All, "/img", &ids, skip, 81);
        }
        for (skip, take) in [
            (0, 0),
            (1, 5),
            (511, 1),
            (512, 1500),
            (ids.len().saturating_sub(3), 81),
            (ids.len(), 81),
            (ids.len() + 1, 81),
        ] {
            check(&conn, Scope::All, "/image", &ids, skip, take);
        }
    }
}

#[test]
fn keywords_match_across_note_source_and_ocr_but_never_the_file_key() {
    for n in [1000, 1800, ROWS] {
        let conn = fixture(n);
        for (query, condition) in [
            (r"/IMG 50%_a\b", r"note LIKE '%50\%\_a\\b%' ESCAPE '\'"),
            ("/img Äpfel", "id%4=0"),
            (r#"/img ="camera.PNG""#, "id%3=0"),
            ("/img camera -blocked", "id%3<>2 AND (id%5<>0 OR id%13=0)"),
            ("/img 票据", "id%13<>0"),
            ("/img -=票据", "id%5=0 OR id%13=0"),
            (
                "/img camera Äpfel 票据 -blocked",
                "id%3<>2 AND id%4=0 AND id%13<>0 AND id%5<>0",
            ),
            ("/img 0000", "0"),
            ("/img MissingNeedle", "0"),
        ] {
            let ids = reference(&conn, condition, RECENT);
            for skip in [
                0,
                511,
                512,
                ids.len() / 2,
                ids.len().saturating_sub(3),
                ids.len(),
            ] {
                check(&conn, Scope::All, query, &ids, skip, 81);
            }
        }
        assert!(db::list_page(&conn, Scope::All, "/img a\0b", 0, 81).is_err());
    }
}

#[test]
fn scopes_cleanup_and_custom_order_keep_their_filters() {
    let conn = fixture(1800);
    // Include both kinds at, below and above the exact 1 MiB boundary.
    conn.execute_batch("UPDATE clips SET size=1048575+id%3")
        .unwrap();
    for (scope, query, condition, order) in [
        (Scope::Favorites, "/img", "favorite=1", RECENT),
        (Scope::Group(4), "/img", "group_id=4", RECENT),
        (Scope::All, "/img /size>1MB", "size>1048576", RECENT),
        (Scope::All, "/size>1MiB /img", "size>1048576", RECENT),
        (
            Scope::All,
            "/img /fav /pin",
            "favorite=1 AND pinned=1",
            RECENT,
        ),
        (Scope::All, "/img /note", "note IS NOT NULL", RECENT),
        (Scope::All, "/img /ocr Camera", "0", RECENT),
        (Scope::All, "/img /old", "1", "updated_at ASC,id ASC"),
        (
            Scope::All,
            "/img clean",
            "favorite=0 AND pinned=0 AND group_id IS NULL",
            RECENT,
        ),
    ] {
        let ids = reference(&conn, condition, order);
        for skip in [0, 512, ids.len().saturating_sub(3)] {
            check(&conn, scope, query, &ids, skip, 81);
        }
    }
}

#[test]
fn skewed_samples_and_pending_deletions_never_set_the_page_boundary() {
    let conn = fixture(1800);
    conn.execute_batch(
        "UPDATE clips SET kind='image' WHERE id>4971;
         INSERT OR IGNORE INTO image_ocr SELECT id,'票据' FROM clips WHERE id>4971 AND id%13<>0;
         UPDATE clips SET source='late' WHERE id IN
             (SELECT id FROM clips WHERE kind='image' ORDER BY content LIMIT 16);
         UPDATE clips SET delete_at=9999999999999 WHERE id%2=0",
    )
    .unwrap();
    for (query, condition) in [
        ("/img", "1"),
        ("/img late", "source='late'"),
        ("/img -late", "coalesce(source,'')<>'late'"),
    ] {
        let ids = reference(&conn, condition, RECENT);
        for offset in [0, 512, ids.len().saturating_sub(3), ids.len()] {
            check(&conn, Scope::All, query, &ids, offset, 81);
        }
    }
}

// Count SQLite VM work, not milliseconds. Both empty operations used to
// visit a whole category even when there was nothing to return.
#[test]
fn no_images_and_no_due_deletes_stop_before_a_full_scan() {
    use std::sync::{
        Arc,
        atomic::{AtomicUsize, Ordering},
    };

    for images in [0, ROWS] {
        let conn = fixture(images);
        let ticks = Arc::new(AtomicUsize::new(0));
        let progress = Arc::clone(&ticks);
        conn.progress_handler(
            100,
            Some(move || {
                progress.fetch_add(1, Ordering::Relaxed);
                false
            }),
        )
        .unwrap();
        conn.query_row(
            "SELECT count(*) FROM clips NOT INDEXED WHERE kind='image'",
            [],
            |row| row.get::<_, i64>(0),
        )
        .unwrap();
        let scan = ticks.swap(0, Ordering::Relaxed);
        if images == 0 {
            assert!(
                db::list_page(&conn, Scope::All, "/img", 0, 81)
                    .unwrap()
                    .is_empty()
            );
        } else {
            assert!(db::finish_deletes(&conn, 1).unwrap().is_empty());
        }
        let work = ticks.load(Ordering::Relaxed);
        assert!(work < scan / 2, "images={images} ticks={work} scan={scan}");
    }
}
