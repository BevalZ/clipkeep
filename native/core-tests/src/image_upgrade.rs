use crate::{
    db::{self, Scope},
    history::HistoryReader,
    images::{self, ImageStore, Rgba},
    ocr, recovery,
};
use rusqlite::Connection;
use std::path::Path;

const ORIGINAL: &str = "  原稿 50%_A\n票据 17  ";
const CORRECTED: &str = "  校正 50%_A\n票据 1708  ";
const SECOND: &str = "回退后补录的文字";

#[derive(Debug)]
pub enum Step {
    Seed,
    Upgrade,
    Rollback,
    Reopen,
}

fn sample(id: u8) -> Rgba {
    Rgba {
        width: 800,
        height: 300,
        pixels: [id, 120, 210, 255].repeat(800 * 300),
    }
}

fn capture(conn: &Connection, store: &ImageStore, id: u8) {
    let image = sample(id);
    let saved = store.write(&image, &images::hash(&image)).unwrap();
    let clip = db::NewClip {
        kind: db::KIND_IMAGE,
        content: &saved.file,
        hash: &saved.hash,
        width: Some(saved.width),
        height: Some(saved.height),
        size: saved.bytes as i64,
        source: Some("receipt.png"),
        app_name: None,
    };
    assert!(db::upsert(conn, &clip, 0).unwrap().is_empty());
}

fn verify_image(conn: &Connection, store: &ImageStore, row: &db::Clip, text: Option<&str>) -> i64 {
    let id = row.id;
    let image = sample(id as u8);
    let hash = images::hash(&image);
    let file = ImageStore::file_name(&hash);
    assert_eq!(row.file.as_ref(), Some(&file));
    assert_eq!((row.width, row.height), (Some(800), Some(300)));
    assert_eq!(row.source.as_deref(), Some("receipt.png"));
    assert_eq!(row.favorite, id == 1);
    assert_eq!(row.has_ocr, text.is_some());

    let original = store.load(&file).expect("missing or unreadable original");
    assert_eq!((original.width, original.height), (800, 300));
    assert!(original.pixels == image.pixels, "wrong original for {id}");
    let thumb = images::decode_file(&store.thumb_path(&file).unwrap())
        .expect("missing or unreadable thumbnail");
    assert_eq!((thumb.width, thumb.height), (640, 240));
    assert!(
        thumb.pixels == [id as u8, 120, 210, 255].repeat(640 * 240),
        "wrong thumbnail for {id}"
    );

    let png_len = store.png_bytes(&file).unwrap().len();
    let raw = db::export_one(conn, id).unwrap().unwrap();
    assert_eq!(raw.hash, hash);
    assert_eq!(raw.size, png_len as i64);
    assert_eq!(raw.meta.ocr_text.as_deref(), text);
    if let Some(text) = text {
        assert_eq!(ocr::load_saved(conn, id, 0).unwrap().text, text);
    }
    let size = (png_len + text.map_or(0, str::len)) as i64;
    assert_eq!(row.size, size);
    size
}

fn verify(data: &Path, conn: &Connection, store: &ImageStore, expected: &[Option<&str>]) {
    let reader = HistoryReader::open(&data.join("clipkeep.db")).unwrap();
    let list = |query: &str| {
        reader
            .read(None, |db| db::list_page(db, Scope::All, query, 0, 81))
            .unwrap()
    };
    let rows = list("/img");
    assert_eq!(rows.len(), expected.len());
    let mut bytes = db::StorageUsage {
        ordinary_bytes: 0,
        protected_bytes: 0,
    };
    for (i, text) in expected.iter().copied().enumerate() {
        let id = i as i64 + 1;
        let row = rows.iter().find(|row| row.id == id).unwrap();
        let size = verify_image(conn, store, row, text);
        if id == 1 {
            bytes.protected_bytes += size;
        } else {
            bytes.ordinary_bytes += size;
        }
    }
    assert_eq!(db::storage_usage(conn).unwrap(), bytes);
    for term in ["原稿", "校正", "补录"] {
        let ids: Vec<_> = expected
            .iter()
            .enumerate()
            .filter(|(_, text)| text.is_some_and(|t| t.contains(term)))
            .map(|(i, _)| i as i64 + 1)
            .collect();
        for prefix in ["/ocr ", "/img ", ""] {
            let hits = list(&[prefix, term].concat());
            let actual: Vec<_> = hits.iter().map(|r| r.id).collect();
            assert_eq!(actual, ids, "{prefix}{term}");
        }
    }
    let schema: i64 = conn
        .pragma_query_value(None, "user_version", |r| r.get(0))
        .unwrap();
    assert_eq!(schema, 6);
    let integrity: String = conn
        .query_row("PRAGMA integrity_check", [], |r| r.get(0))
        .unwrap();
    assert_eq!(integrity, "ok");
    assert!(
        !conn
            .prepare("PRAGMA foreign_key_check")
            .unwrap()
            .exists([])
            .unwrap()
    );
}

pub fn run(data: &Path, step: Step) {
    let (mut conn, archive) = recovery::open(data).unwrap();
    assert!(archive.is_none());
    let store = ImageStore::new(data).unwrap();
    let orphan_files = if matches!(step, Step::Upgrade) {
        let file = ImageStore::file_name(&images::hash(&sample(3)));
        vec![
            store.original_file_path(&file).unwrap(),
            store.thumb_path(&file).unwrap(),
        ]
    } else {
        Vec::new()
    };
    assert!(orphan_files.iter().all(|path| path.is_file()));
    let removed = store.collect_garbage(&db::referenced_files(&conn).unwrap());
    assert_eq!(removed, orphan_files.len());
    assert!(orphan_files.iter().all(|path| !path.exists()));

    let seeded = [Some(ORIGINAL)];
    let upgraded = [Some(CORRECTED), None];
    let rolled_back = [Some(CORRECTED), Some(SECOND)];
    let expected: &[_] = match step {
        Step::Seed => {
            capture(&conn, &store, 1);
            assert!(db::toggle_favorite(&conn, 1).unwrap());
            let file = ocr::image_key(&conn, 1).unwrap();
            ocr::set_saved(&mut conn, &store, 1, &file, None, Some(ORIGINAL), 0).unwrap();
            let orphan = sample(3);
            store.write(&orphan, &images::hash(&orphan)).unwrap();
            &seeded
        }
        Step::Upgrade => {
            verify(data, &conn, &store, &seeded);
            let draft = ocr::load_saved(&conn, 1, 0).unwrap();
            ocr::set_saved(
                &mut conn,
                &store,
                1,
                &draft.image_key,
                draft.revision.as_deref(),
                Some(CORRECTED),
                0,
            )
            .unwrap();
            capture(&conn, &store, 2);
            &upgraded
        }
        Step::Rollback => {
            verify(data, &conn, &store, &upgraded);
            let file = ocr::image_key(&conn, 2).unwrap();
            ocr::set_saved(&mut conn, &store, 2, &file, None, Some(SECOND), 0).unwrap();
            &rolled_back
        }
        Step::Reopen => &rolled_back,
    };
    verify(data, &conn, &store, expected);
    println!(
        "PASS {step:?} images={} saved_ocr={} orphan_files_removed={removed} schema=6 integrity=ok",
        expected.len(),
        expected.iter().flatten().count()
    );
}

#[test]
fn image_and_saved_text_survive_restarts() {
    let data = tempfile::tempdir().unwrap();
    for step in [Step::Seed, Step::Upgrade, Step::Rollback, Step::Reopen] {
        run(data.path(), step);
    }
}
