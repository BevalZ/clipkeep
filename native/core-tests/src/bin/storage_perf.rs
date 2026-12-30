//! Release-mode storage benchmark. Uses the production implementation and a disposable database.
use clipkeep_core_tests::db::{self, NewClip, RawClip, Scope};
use rusqlite::{Connection, OpenFlags};
use std::{hint::black_box, path::Path, time::Instant};

#[path = "storage_perf/panel.rs"]
mod panel;
#[path = "storage_perf/search.rs"]
mod search;

fn measure(name: &str, repeats: usize, mut run: impl FnMut()) {
    run(); // Warm statement/page caches; report steady-state operation latency.
    let mut samples = Vec::with_capacity(repeats);
    for _ in 0..repeats {
        let start = Instant::now();
        run();
        samples.push(start.elapsed().as_secs_f64() * 1000.0);
    }
    report(name, samples);
}

fn report(name: &str, mut samples: Vec<f64>) {
    report_unit(name, &mut samples, "ms");
}

fn report_unit(name: &str, samples: &mut [f64], unit: &str) {
    let repeats = samples.len();
    samples.sort_by(f64::total_cmp);
    println!(
        "{name}: p50={:.3} {unit} p95={:.3} {unit}",
        samples[repeats / 2],
        samples[(repeats * 95 / 100).min(repeats - 1)]
    );
}

fn body(index: usize) -> String {
    // Shared prefixes/suffixes ensure preview-only lookup cannot stand in for exact equality.
    format!(
        "{}{:08}{}",
        "prefix 中😀 ".repeat(96),
        index,
        " suffix 中😀".repeat(96)
    )
}

fn main() {
    let root = std::env::args().nth(1).unwrap_or_else(|| ".".into());
    let count = std::env::args()
        .nth(2)
        .map(|v| v.parse().unwrap())
        .unwrap_or(10_000);
    let mode = std::env::args().nth(3);
    if mode.as_deref() == Some("--desktop-seed") {
        return panel::desktop_seed(Path::new(&root), count);
    }
    let mixed = mode.as_deref() == Some("--panel-mixed");
    let panel = mixed || mode.as_deref() == Some("--panel");
    let stride = if panel {
        std::env::args()
            .nth(4)
            .map(|v| v.parse().unwrap())
            .unwrap_or(10)
    } else {
        10
    };
    let writes_only = mode.as_deref() == Some("--search-writes");
    let evaluate_search = mode.as_deref() == Some("--search") || writes_only;
    if evaluate_search || panel {
        assert!(
            count >= 100,
            "search and panel benchmarks require at least 100 rows"
        );
    }
    let directory = tempfile::Builder::new()
        .prefix("clipkeep-perf-")
        .tempdir_in(&root)
        .unwrap();
    let path = directory.path().join("history.db");
    if mode.as_deref() == Some("--panel-sample") {
        // A new process isolates the memory measurement from fixture generation.
        std::fs::copy(Path::new(&root).join("history.db"), &path).unwrap();
        return panel::sample(&path, count);
    }
    let mut conn = db::open(&path).unwrap();
    let group = db::create_group(&conn, "benchmark").unwrap();
    let start = Instant::now();
    {
        let tx = conn.transaction().unwrap();
        for index in 0..count {
            let image = stride != 0 && index.is_multiple_of(stride);
            let mut content = if image {
                format!("{:064x}.png", index)
            } else {
                body(index)
            };
            let meta = if evaluate_search || panel {
                search::fixture(index, image, &mut content)
            } else {
                Default::default()
            };
            let hash = db::text_hash(&content);
            db::import_clip(
                &tx,
                &RawClip {
                    meta,
                    kind: if image { "image" } else { "text" }.into(),
                    size: content.len() as i64,
                    content,
                    hash,
                    width: None,
                    height: None,
                    favorite: index % 100 == 1,
                    pinned: index % 1000 == 1,
                    group_id: (index % 200 == 1).then_some(group.id),
                    created_at: index as i64,
                    updated_at: index as i64,
                },
            )
            .unwrap();
        }
        if mixed {
            panel::shuffle(&tx, count);
        }
        tx.commit().unwrap();
    }
    println!(
        "rows={count}, seed=0..{count}, sqlite={}, load={:.3} s",
        rusqlite::version(),
        start.elapsed().as_secs_f64()
    );
    if panel {
        drop(conn);
        return panel::run(&path, count, stride, mixed);
    }
    if evaluate_search {
        // No timestamp-changing duplicate saves before the fixed search corpus.
        drop(conn);
        return search::run(&path, count, writes_only);
    }
    let deep = db::list_page(&conn, Scope::All, "", count.saturating_sub(3), 1).unwrap()[0].id;
    measure("locate_near_end", 21, || {
        let page = db::locate_clip(&conn, deep, 161).unwrap().unwrap();
        assert!(page.rows.iter().any(|c| c.id == deep));
    });
    for filter in ["/note", "/template"] {
        measure(filter, 21, || {
            assert!(
                db::list_page(&conn, Scope::All, filter, 0, 81)
                    .unwrap()
                    .is_empty()
            );
        });
    }
    let text = body(17);
    let hash = db::text_hash(&text);
    let clip = NewClip {
        kind: "text",
        content: &text,
        hash: &hash,
        width: None,
        height: None,
        size: text.len() as i64,
        source: None,
        app_name: None,
    };
    measure("save_duplicate_with_quota", 50, || {
        db::upsert(&conn, &clip, 500 * 1024 * 1024).unwrap();
    });
    {
        let tx = conn.unchecked_transaction().unwrap();
        measure("save_duplicate_inside_transaction", 100, || {
            db::upsert(&tx, &clip, 500 * 1024 * 1024).unwrap();
        });
        // Isolate SQL work from durable commit latency without changing production durability.
    }
    measure("storage_usage", 100, || {
        black_box(db::storage_usage(&conn).unwrap());
    });
    measure("missing_image_reference", 100, || {
        assert!(!db::is_file_referenced(&conn, "missing.png").unwrap());
    });
    measure("list_all", 30, || {
        assert_eq!(
            db::list(&conn, Scope::All, "").unwrap().len(),
            1000.min(count)
        );
    });
    measure("list_favorites", 30, || {
        black_box(db::list(&conn, Scope::Favorites, "").unwrap());
    });
    measure("list_group", 30, || {
        black_box(db::list(&conn, Scope::Group(group.id), "").unwrap());
    });
    measure("search_exact_substring", 10, || {
        assert_eq!(db::list(&conn, Scope::All, "00000017").unwrap().len(), 1);
    });
    measure("deduplicate_clean_history", 3, || {
        db::deduplicate(&conn).unwrap();
    });
    conn.execute_batch("PRAGMA wal_checkpoint(TRUNCATE)")
        .unwrap();
    println!("database_bytes={}", std::fs::metadata(&path).unwrap().len());
    if mode.as_deref() == Some("--overlap") {
        assert!(count >= 100, "overlap requires at least 100 rows");
        measure_overlap(&path, &conn);
    }
    if mode.as_deref() == Some("--ocr") {
        measure_ocr(&path, &conn);
    }
    drop(conn);
    measure("open_existing", 3, || {
        black_box(db::open(&path).unwrap());
    });
}

// Fresh SQLite connection and page cache. File opening and PRAGMAs are
// outside the timer. This does not evict the operating system's file cache.
fn cold_reader(path: &Path) -> Connection {
    let reader = Connection::open_with_flags(path, OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    reader.execute_batch(
        "PRAGMA query_only=ON; PRAGMA cache_size=-2048; PRAGMA mmap_size=0; PRAGMA temp_store=FILE;",
    ).unwrap();
    reader
}

const SAMPLES: usize = 21;

fn measure_reads<T>(
    name: &str,
    open: impl Fn() -> Connection,
    warm: &Connection,
    read: impl Fn(&Connection) -> T,
    check: impl Fn(T),
) {
    for cache in ["cold", "hot"] {
        let mut samples = Vec::with_capacity(SAMPLES);
        if cache == "hot" {
            check(read(warm));
        }
        for _ in 0..SAMPLES {
            let cold = (cache == "cold").then(&open);
            let reader = cold.as_ref().unwrap_or(warm);
            let start = Instant::now();
            let result = read(reader);
            samples.push(start.elapsed().as_secs_f64() * 1000.0);
            check(result);
        }
        report(&format!("{name}_{cache}"), samples);
    }
}

fn measure_ocr(path: &Path, conn: &Connection) {
    let page = |name: &str, query: &str, offset: usize, expected: &[i64]| {
        measure_reads(
            name,
            || cold_reader(path),
            conn,
            |reader| db::list_page(reader, Scope::All, query, offset, 81).unwrap(),
            |rows| {
                assert!(rows.iter().all(|c| c.has_ocr && c.preview.is_empty()));
                assert!(
                    rows.iter()
                        .map(|c| c.id)
                        .eq(expected.iter().copied().skip(offset).take(81)),
                    "{query} offset={offset}"
                );
            },
        );
    };
    page("ocr_empty", "/ocr", 0, &[]);
    for (stride, density) in [(1000, "sparse"), (10, "dense")] {
        conn.execute(
            "INSERT OR IGNORE INTO image_ocr(clip_id,body)
             SELECT id,'票据编号 '||id FROM clips WHERE kind='image' AND (id-1)%?1=0",
            [stride],
        )
        .unwrap();
        // Image timestamps increase with id in this fixture. The integration
        // tests separately cover ties, shuffled dates, pins and pending deletes.
        let ids = conn
            .prepare("SELECT clip_id FROM image_ocr ORDER BY clip_id DESC")
            .unwrap()
            .query_map([], |row| row.get::<_, i64>(0))
            .unwrap()
            .collect::<rusqlite::Result<Vec<_>>>()
            .unwrap();
        let count = ids.len();
        println!("ocr_{density}_count={count}");
        for (position, offset) in [
            ("first", 0),
            ("middle", count / 2),
            ("near_end", count.saturating_sub(3)),
        ] {
            page(
                &format!("ocr_{density}_{position}"),
                "/ocr 票据",
                offset,
                &ids,
            );
        }
        page(&format!("ocr_{density}_none"), "/ocr 无此词", 0, &[]);
        let few: Vec<_> = ids
            .into_iter()
            .filter(|id| id.to_string().contains("9001"))
            .collect();
        page(&format!("ocr_{density}_few"), "/ocr 9001", 0, &few);
    }
}

// Time the actual panel reader while a new clip is saved on the writer.
// The worker may finish before cancellation with smaller data sets.
fn measure_overlap(path: &std::path::Path, writer: &rusqlite::Connection) {
    use clipkeep_core_tests::history::HistoryReader;
    use std::{sync::mpsc, thread, time::Duration};

    let reader = HistoryReader::open(path).unwrap();
    let mut saves = Vec::new();
    let mut searches = Vec::new();
    let mut cancelled = 0;
    for round in 0..=21 {
        let (tx, rx) = mpsc::channel();
        thread::scope(|scope| {
            let old = scope.spawn(|| {
                reader.read(Some(round.to_string()), |conn| {
                    tx.send(Instant::now()).unwrap();
                    db::list_page(conn, Scope::All, "永远不会出现的测试词", 0, 81)
                })
            });
            let start = rx.recv().unwrap();
            thread::sleep(Duration::from_millis(20));
            let content = format!("incoming-{round}");
            let clip = NewClip {
                kind: "text",
                content: &content,
                hash: &db::text_hash(&content),
                width: None,
                height: None,
                size: content.len() as i64,
                source: None,
                app_name: None,
            };
            let save = Instant::now();
            db::upsert(writer, &clip, 500 * 1024 * 1024).unwrap();
            let latency = save.elapsed().as_secs_f64() * 1000.0;
            thread::sleep(Duration::from_millis(120).saturating_sub(start.elapsed()));
            let ready = Instant::now();
            reader.cancel(round.to_string());
            let fresh = reader
                .read(Some(format!("new-{round}")), |conn| {
                    db::list_page(conn, Scope::All, "prefix", 0, 81)
                })
                .unwrap();
            if round > 0 {
                searches.push(ready.elapsed().as_secs_f64() * 1000.0);
                saves.push(latency);
            }
            assert_eq!(fresh.len(), 81);
            assert!(fresh.iter().all(|c| c.preview.contains("prefix")));
            match old.join().unwrap() {
                Ok(rows) => assert!(rows.is_empty()),
                Err(error) => {
                    assert_eq!(
                        error.sqlite_error_code(),
                        Some(rusqlite::ErrorCode::OperationInterrupted)
                    );
                    if round > 0 {
                        cancelled += 1;
                    }
                }
            }
            let incoming = reader
                .read(None, |conn| {
                    db::list_page(conn, Scope::All, "incoming", 0, 81)
                })
                .unwrap();
            assert!(incoming.iter().any(|row| row.preview == content));
        });
    }
    println!("old search interrupted: {cancelled}/21");
    for (name, mut samples) in [("concurrent_save", saves), ("next_search", searches)] {
        samples.sort_by(f64::total_cmp);
        println!(
            "{name}: p50={:.3} ms p95={:.3} ms",
            samples[10], samples[19]
        );
    }
}
