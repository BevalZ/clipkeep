//! N3 startup and history paging on a closed, deterministic seed database.
use super::{SAMPLES, cold_reader, measure_reads, report_unit};
use clipkeep_core_tests::{
    db::{self, Scope},
    history::HistoryReader,
};
use rusqlite::Connection;
use std::{collections::BTreeMap, path::Path, process::Command, time::Instant};

type Metrics = BTreeMap<String, f64>;

// Read Linux counters while both SQLite connections are still alive. The
// process high-water mark includes the executable, but not the parent loader.
#[cfg(target_os = "linux")]
fn memory(metrics: &mut Metrics, phase: &str) {
    let status = std::fs::read_to_string("/proc/self/status").unwrap();
    for (field, label) in [("VmRSS:", "resident"), ("VmHWM:", "peak")] {
        let line = status.lines().find(|l| l.starts_with(field)).unwrap();
        let kib = line.split_whitespace().nth(1).unwrap().parse().unwrap();
        metrics.insert(format!("{phase}_{label}_kib"), kib);
    }
}

#[cfg(not(target_os = "linux"))]
fn memory(_: &mut Metrics, _: &str) {}

pub(super) fn sample(path: &Path, count: usize) {
    let mut metrics = Metrics::new();
    let start = Instant::now();
    let writer = db::open(path).unwrap();
    let opened = start.elapsed();
    let files = db::referenced_files(&writer).unwrap();
    let referenced = start.elapsed();
    assert_eq!(files.len(), count.div_ceil(10));
    drop(files);
    let reader = HistoryReader::open(path).unwrap();
    let page = reader
        .read(None, |conn| db::list_page(conn, Scope::All, "", 0, 81))
        .unwrap();
    let ready = start.elapsed();
    assert_eq!(page.len(), 81);
    drop(page);
    memory(&mut metrics, "ready");
    for (key, duration) in [
        ("open", opened),
        ("references", referenced - opened),
        ("ready", ready),
    ] {
        metrics.insert(key.into(), duration.as_secs_f64() * 1000.0);
    }

    // Keep a real panel reader idle after a long scan. The writer stays open.
    let found = reader
        .read(None, |conn| {
            db::list_page(conn, Scope::All, "00000017", 0, 81)
        })
        .unwrap();
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].id, 18);
    drop(found);
    memory(&mut metrics, "after_scan");
    assert_eq!(db::last_clip_id(&writer).unwrap(), count as i64);
    println!("{}", serde_json::to_string(&metrics).unwrap());
}

fn startup(seed: &Path, count: usize) {
    let mut samples: BTreeMap<String, Vec<f64>> = BTreeMap::new();
    for _ in 0..SAMPLES {
        let output = Command::new(std::env::current_exe().unwrap())
            .arg(seed.parent().unwrap())
            .arg(count.to_string())
            .arg("--panel-sample")
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        let row: Metrics = serde_json::from_slice(&output.stdout).unwrap();
        for (key, value) in row {
            samples.entry(key).or_default().push(value);
        }
    }
    for (key, mut values) in samples {
        assert_eq!(values.len(), SAMPLES);
        let unit = if key.ends_with("_kib") { "KiB" } else { "ms" };
        report_unit(&key, &mut values, unit);
    }
}

// Break the correlation between filename order and display order. Include
// ties, null pin times and invisible images whose files must still be kept.
pub(super) fn shuffle(conn: &Connection, count: usize) {
    conn.execute(
        "UPDATE clips SET updated_at=((id*37)%257)*?1/257,
             pinned=(id%7=0), pinned_at=CASE WHEN id%7=0 AND id%11<>0 THEN id%3 END,
             delete_at=CASE WHEN id%29=0 THEN 9999999999999 END
         WHERE kind='image'",
        [count as i64],
    )
    .unwrap();
}

pub(super) fn run(seed: &Path, count: usize, stride: usize, mixed: bool) {
    println!(
        "panel samples={SAMPLES} image_stride={stride} mixed={mixed} history_bytes={}",
        std::fs::metadata(seed).unwrap().len()
    );
    if stride == 10 && !mixed {
        startup(seed, count);
    }
    let warm = cold_reader(seed);
    // Independently sort, without the order or partial image indexes.
    let expected: Vec<i64> = warm
        .prepare(
            "SELECT id FROM clips NOT INDEXED WHERE delete_at IS NULL AND kind='image'
                  ORDER BY pinned DESC, pinned_at DESC, updated_at DESC, id ASC",
        )
        .unwrap()
        .query_map([], |row| row.get(0))
        .unwrap()
        .collect::<rusqlite::Result<_>>()
        .unwrap();
    let n = expected.len();
    let images = (0..count).filter(|i| stride != 0 && i.is_multiple_of(stride));
    let total = images.clone().count();
    println!("panel_images={n} pending={}", total - n);
    assert_eq!(n, images.filter(|i| !mixed || (i + 1) % 29 != 0).count());
    let page = |name, query, offset, ids: &[i64]| {
        measure_reads(
            name,
            || cold_reader(seed),
            &warm,
            |reader| db::list_page(reader, Scope::All, query, offset, 81).unwrap(),
            |rows| {
                assert!(
                    rows.iter()
                        .map(|r| &r.id)
                        .eq(ids.iter().skip(offset).take(81)),
                    "{query} offset={offset}"
                );
                assert!(
                    rows.iter()
                        .all(|r| r.kind == "image" && r.has_ocr && r.preview.is_empty())
                );
            },
        );
    };
    page("image_first", "/img", 0, &expected);
    if n > 81 {
        page("image_middle", "/img", n / 2, &expected);
        page("image_last", "/img", n - 3, &expected);
        page("image_missing", "/img MissingNeedle", 0, &[]);
    }
    if mixed {
        page("image_common", "/img 票据", 0, &expected);
        let cross_field: Vec<_> = expected
            .into_iter()
            .filter(|id| (id - 1) % 2000 == 1000)
            .collect();
        page(
            "image_cross",
            "/img camera42 project42 Ticket42 -blocked",
            0,
            &cross_field,
        );
    }
}

/// Build an isolated portable data directory with real originals and thumbnails.
/// Refuse to modify an existing directory, even if it appears to be empty.
pub(super) fn desktop_seed(root: &Path, count: usize) {
    use clipkeep_core_tests::images::{self, ImageStore, Rgba};

    std::fs::create_dir(root).unwrap();
    let store = ImageStore::new(root).unwrap();
    let mut db = db::open(&root.join("clipkeep.db")).unwrap();
    let group = db::create_group(&db, "benchmark").unwrap();
    let tx = db.transaction().unwrap();
    for i in 0..count {
        let image = i.is_multiple_of(10);
        let mut content = if image { String::new() } else { super::body(i) };
        let meta = super::search::fixture(i, image, &mut content);
        let (hash, size, width, height) = if image {
            // The newest image is the large preview used in the hide/reopen test.
            let (w, h) = if count - i <= 10 {
                (3840, 2160)
            } else {
                (96, 64)
            };
            let pixel = [i as u8, (i >> 8) as u8, (i >> 16) as u8, 255];
            let rgba = Rgba {
                width: w,
                height: h,
                pixels: pixel.repeat((w * h) as usize),
            };
            let hash = images::hash(&rgba);
            let saved = store.write(&rgba, &hash).unwrap();
            content = saved.file;
            (
                hash,
                saved.bytes as i64,
                Some(i64::from(w)),
                Some(i64::from(h)),
            )
        } else {
            (db::text_hash(&content), content.len() as i64, None, None)
        };
        db::import_clip(
            &tx,
            &db::RawClip {
                meta,
                kind: if image { "image" } else { "text" }.into(),
                size,
                content,
                hash,
                width,
                height,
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
    assert_eq!(db::last_clip_id(&db).unwrap(), count as i64);
    assert_eq!(db::referenced_files(&db).unwrap().len(), count.div_ceil(10));
}
