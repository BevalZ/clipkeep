// Built with the existing storage_perf body() and search::fixture() helpers.
use clipkeep_core_tests::{
    db::{self, ClipMeta, RawClip},
    images::{self, ImageStore, Rgba},
};
use std::path::PathBuf;

fn main() {
    let root = PathBuf::from(std::env::args_os().nth(1).unwrap());
    std::fs::create_dir(&root).unwrap();
    let store = ImageStore::new(&root).unwrap();
    let mut db = db::open(&root.join("seed.db")).unwrap();
    let group = db::create_group(&db, "benchmark").unwrap();
    let tx = db.transaction().unwrap();
    for i in 0..100_000usize {
        let image = i.is_multiple_of(10);
        let (mut content, hash, size) = if image {
            let pixel = [i as u8, (i >> 8) as u8, (i >> 16) as u8, 255];
            let img = Rgba {
                width: 96,
                height: 64,
                pixels: pixel.repeat(96 * 64),
            };
            let hash = images::hash(&img);
            let saved = store.write(&img, &hash).unwrap();
            (saved.file, hash, saved.bytes as i64)
        } else {
            (body(i), String::new(), 0)
        };
        let meta = fixture(i, image, &mut content);
        let (hash, size) = if image {
            (hash, size)
        } else {
            (db::text_hash(&content), content.len() as i64)
        };
        db::import_clip(
            &tx,
            &RawClip {
                meta,
                kind: if image { "image" } else { "text" }.into(),
                size,
                content,
                hash,
                width: image.then_some(96),
                height: image.then_some(64),
                favorite: i % 100 == 1,
                pinned: i % 1000 == 1,
                group_id: (i % 200 == 1).then_some(group.id),
                created_at: i as i64,
                updated_at: i as i64,
            },
        )
        .unwrap();
    }
    tx.commit().unwrap();
    db.execute_batch("PRAGMA wal_checkpoint(TRUNCATE)").unwrap();
    assert_eq!(db::last_clip_id(&db).unwrap(), 100_000);
    assert_eq!(db::referenced_files(&db).unwrap().len(), 10_000);
    for (q, offset, id, n) in [
        ("", 0, 99002, 81),
        ("00000017", 0, 18, 1),
        ("/img ", 0, 99991, 81),
        ("/img ", 640, 93591, 81),
        ("/img ", 9997, 21, 3),
        ("/ocr 票据", 9997, 21, 3),
    ] {
        let rows = db::list_page(&db, db::Scope::All, q, offset, 81).unwrap();
        assert_eq!((rows[0].id, rows.len()), (id, n));
    }
    println!(
        "Verified seed, {} bytes",
        root.join("seed.db").metadata().unwrap().len()
    );
}
