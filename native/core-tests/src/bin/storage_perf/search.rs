//! C1 evaluation only. The FTS tables live in disposable attached files.
//! No production migration, query hook or persistent index is installed.
use super::{SAMPLES, body, cold_reader, measure_reads, report};
use clipkeep_core_tests::{
    db::{self, ClipMeta, NewClip, Scope},
    search::parse_query,
};
use rusqlite::{Connection, params_from_iter};
use std::{collections::HashSet, fs, path::Path, time::Instant};

pub(super) fn fixture(i: usize, image: bool, content: &mut String) -> ClipMeta {
    let mut meta = ClipMeta {
        pinned_at: Some(i as i64),
        ..Default::default()
    };
    if image {
        let special = i.is_multiple_of(1000);
        meta.source = Some(
            if special {
                "Camera42.png"
            } else {
                "capture.png"
            }
            .into(),
        );
        if i.is_multiple_of(100) {
            meta.note = Some("Project42".into());
        }
        let ticket = if special { " Ticket42" } else { "" };
        let blocked = if i.is_multiple_of(2000) {
            " blocked"
        } else {
            ""
        };
        meta.ocr_text = Some(format!("票据编号 {}{ticket}{blocked}", i + 1));
    } else {
        // Whole-value, case, diacritic and punctuation counterexamples.
        let sentinel = match i {
            2 => "Alpha",
            3 => "ALPHA",
            4 => "xAlpha",
            5 => "Alpha suffix",
            6 => "Äpfel Kiosk",
            7 => "äpfel Kiosk",
            8 => "café",
            9 => "cafe",
            11 => r"50%_A\B",
            12 => "50-A/B",
            13 => r"50ZZXA\B",
            14 => "季度发票簿",
            _ => return meta,
        };
        *content = sentinel.into();
    }
    meta
}

// Fixed plain terms only. Each row is also checked against the real parser
// and list_page. Offsets count matches, not rowids.
const CASES: &[(&str, &str, usize)] = &[
    ("number", "00000017", 0),
    ("infix", "0000017", 0),
    ("missing", "MissingNeedle", 0),
    ("both", "prefix 00000017", 0),
    ("common", "prefix", 0),
    ("deep", "prefix", 50000),
    ("short", "票据", 0),
    ("rare_short", "发票", 0),
    ("chinese", "票据编", 0),
    ("like", r"50%_a\b", 0),
    ("exact", "=alpha", 0),
    ("accent", "cafe", 0),
    ("case", "äpfel", 0),
    ("exclude", "Kiosk -äpfel", 0),
    ("negative", "-prefix", 0),
    ("note", "/note project42", 0),
    ("ocr", "/ocr Ticket42", 0),
    ("mixed", "camera42 project42 Ticket42 -blocked", 0),
];

const ORDER: &str = "ORDER BY pinned DESC,pinned_at DESC,updated_at DESC,id ASC";
const PROJECT: &str = "INSERT INTO candidate.terms(rowid,main_text,note,ocr)
     SELECT id,CASE WHEN kind='image' THEN source ELSE content END,note,body
     FROM clips LEFT JOIN image_ocr ON kind='image' AND clip_id=id";

#[derive(Copy, Clone, PartialEq)]
enum Engine {
    Scan,
    Unicode,
    Trigram,
}

impl Engine {
    fn name(self) -> &'static str {
        match self {
            Self::Scan => "scan",
            Self::Unicode => "unicode61",
            Self::Trigram => "trigram",
        }
    }
}

// All arms time the same ID-only page. The residual below mirrors the SQL
// for the fixed cases, not a general-purpose parser or a shipping planner.
struct Query {
    index: &'static str,
    predicate: String,
    values: Vec<String>,
    direct: String,
    positive: String,
}

fn quote(text: &str) -> String {
    format!("\"{}\"", text.replace('"', "\"\""))
}

fn query(input: &str, engine: Engine) -> Query {
    let parsed = parse_query(input);
    let (index, column) = if parsed.note_only {
        ("INDEXED BY idx_clips_note_order", "note:")
    } else if parsed.ocr_only {
        ("NOT INDEXED", "ocr:")
    } else {
        ("INDEXED BY idx_clips_order", "")
    };
    let mut filters = Vec::new();
    let mut values = Vec::new();
    let mut direct = String::new();
    let mut positive = Vec::new();
    for word in parsed.keyword.split_whitespace() {
        let exclude = word.starts_with('-');
        let word = word.strip_prefix('-').unwrap_or(word);
        let exact = word.starts_with('=');
        let text = word.strip_prefix('=').unwrap_or(word);
        let n = values.len() + 1;
        let compare = if exact {
            values.push(text.to_string());
            format!("= ?{n} COLLATE NOCASE")
        } else {
            let escaped = text
                .replace('\\', "\\\\")
                .replace('%', "\\%")
                .replace('_', "\\_");
            values.push(format!("%{escaped}%"));
            format!("LIKE ?{n} ESCAPE '\\'")
        };
        let test = if parsed.ocr_only {
            format!("body {compare}")
        } else if parsed.note_only {
            format!("note {compare}")
        } else {
            format!("COALESCE(note,'') {compare} OR
              (CASE WHEN kind='image' THEN COALESCE(source,'') ELSE content END) {compare} OR
              (kind='image' AND EXISTS(SELECT 1 FROM image_ocr WHERE clip_id=clips.id AND body {compare}))")
        };
        let negate = if exclude { "NOT " } else { "" };
        filters.push(format!("{negate}({test})"));
        let token = format!("{column}{}", quote(text));
        if exclude {
            if !direct.is_empty() {
                direct.push_str(&format!(" NOT {token}"));
            }
        } else {
            if !direct.is_empty() {
                direct.push_str(" AND ");
            }
            direct.push_str(&token);
            if engine != Engine::Trigram || text.chars().count() >= 3 {
                positive.push(token);
            }
        }
    }
    let terms = filters.join(" AND ");
    let predicate = if parsed.ocr_only {
        format!("kind='image' AND id IN (SELECT clip_id FROM image_ocr WHERE {terms})")
    } else if parsed.note_only {
        format!("note IS NOT NULL AND note<>'' AND {terms}")
    } else {
        terms
    };
    Query {
        index,
        predicate,
        values,
        direct,
        positive: positive.join(" AND "),
    }
}

fn ids(conn: &Connection, sql: &str, params: &[String]) -> Vec<i64> {
    conn.prepare(sql)
        .unwrap()
        .query_map(params_from_iter(params), |r| r.get(0))
        .unwrap()
        .collect::<rusqlite::Result<_>>()
        .unwrap()
}

fn check_queries(conn: &Connection, path: &Path, engine: Engine, index: &Path) {
    for &(name, input, offset) in CASES {
        let q = query(input, engine);
        let scan = format!(
            "SELECT id FROM clips {} WHERE delete_at IS NULL AND {} {ORDER}",
            q.index, q.predicate
        );
        let expected = ids(conn, &scan, &q.values);
        let page: Vec<_> = expected.iter().skip(offset).take(81).copied().collect();
        let production = db::list_page(conn, Scope::All, input, offset, 81).unwrap();
        assert!(
            production.iter().map(|row| row.id).eq(page.iter().copied()),
            "{input}"
        );
        if engine == Engine::Scan && matches!(name, "number" | "common" | "deep" | "ocr" | "mixed")
        {
            measure_reads(
                &format!("production_{name}"),
                || cold_reader(path),
                conn,
                |reader| db::list_page(reader, Scope::All, input, offset, 81).unwrap(),
                |rows| assert!(rows.iter().map(|r| r.id).eq(page.iter().copied())),
            );
        }
        let mut values = q.values;
        let sql = if engine == Engine::Scan {
            println!(
                "case={name} query={input:?} offset={offset} matches={} page={}",
                expected.len(),
                page.len()
            );
            scan
        } else {
            if !q.direct.is_empty() {
                let direct: HashSet<_> = ids(
                    conn,
                    "SELECT rowid FROM candidate.terms WHERE terms MATCH ?",
                    &[q.direct],
                )
                .into_iter()
                .collect();
                let missing = expected.iter().filter(|id| !direct.contains(id)).count();
                let extra = direct.len() + missing - expected.len();
                println!(
                    "{}_{} direct_missing={missing} direct_extra={extra}",
                    engine.name(),
                    name
                );
            }
            if q.positive.is_empty() {
                println!("{}_{name} fallback=no_positive_token", engine.name());
                continue;
            }
            // No negative MATCH filter. Only the original comparisons decide
            // exclusions and equality. Check the entire ordered result first.
            let sql = format!(
                "SELECT id FROM clips NOT INDEXED WHERE delete_at IS NULL AND {}
               AND id IN (SELECT rowid FROM candidate.terms WHERE terms MATCH ?) {ORDER}",
                q.predicate
            );
            values.push(q.positive);
            let verified = ids(conn, &sql, &values);
            if verified != expected {
                assert!(engine == Engine::Unicode, "trigram mismatch for {input}");
                println!(
                    "{}_{name} fallback=lost_matches count={}",
                    engine.name(),
                    expected.len() - verified.len()
                );
                continue;
            }
            sql
        };
        let sql = format!("{sql} LIMIT 81 OFFSET {offset}");
        measure_reads(
            &format!("{}_{name}", engine.name()),
            || {
                let reader = cold_reader(path);
                if engine != Engine::Scan {
                    attach(&reader, index);
                }
                reader
            },
            conn,
            |reader| ids(reader, &sql, &values),
            |rows| assert_eq!(rows, page, "{input}"),
        );
    }
}

fn attach(conn: &Connection, path: &Path) {
    conn.execute("ATTACH DATABASE ? AS candidate", [path.to_str().unwrap()])
        .unwrap();
    conn.execute_batch("PRAGMA candidate.cache_size=-2048; PRAGMA candidate.mmap_size=0;")
        .unwrap();
}

fn build(conn: &Connection, index: &Path, engine: Engine, rounds: usize) {
    let mut times = Vec::new();
    for round in 0..rounds {
        attach(conn, index);
        conn.execute_batch("PRAGMA candidate.journal_mode=WAL; PRAGMA shrink_memory;")
            .unwrap();
        let start = Instant::now();
        conn.execute_batch(&format!(
            "BEGIN;
             CREATE VIRTUAL TABLE candidate.terms USING fts5(
                 main_text,note,ocr,tokenize='{}',content='',contentless_delete=1);
             {PROJECT};
             COMMIT;",
            engine.name()
        ))
        .unwrap();
        let wal = fs::metadata(index.with_extension("db-wal")).unwrap().len();
        let at_commit = fs::metadata(index).unwrap().len() + wal;
        conn.execute_batch("PRAGMA candidate.wal_checkpoint(TRUNCATE)")
            .unwrap();
        let ms = start.elapsed().as_secs_f64() * 1000.0;
        times.push(ms);
        println!(
            "{} build={} ms={ms:.3} bytes={} wal_at_commit={wal} db_plus_wal={at_commit}",
            engine.name(),
            round + 1,
            fs::metadata(index).unwrap().len()
        );
        if round + 1 < rounds {
            conn.execute_batch("DETACH DATABASE candidate").unwrap();
            fs::remove_file(index).unwrap();
        }
    }
    if rounds > 1 {
        report(&format!("{}_build", engine.name()), times);
    }
}

fn writes(conn: &Connection, count: usize, engine: Engine, rounds: usize) {
    let indexed = engine != Engine::Scan;
    let mut times: [Vec<f64>; 4] = Default::default();
    for i in 0..=rounds {
        let text = body(count + i);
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
        let mut new_id = 0;
        for (action, samples) in times.iter_mut().enumerate() {
            let start = Instant::now();
            let tx = conn.unchecked_transaction().unwrap();
            let id = match action {
                0 => {
                    db::upsert(&tx, &clip, 500 * 1024 * 1024).unwrap();
                    new_id = tx.last_insert_rowid();
                    new_id
                }
                1 => {
                    db::set_details(&tx, new_id, "NewNote42", false).unwrap();
                    new_id
                }
                2 => {
                    tx.execute(
                        "UPDATE image_ocr SET body=? WHERE clip_id=1",
                        [format!("NewOcr42 {i}")],
                    )
                    .unwrap();
                    1
                }
                _ => {
                    db::delete(&tx, new_id).unwrap();
                    new_id
                }
            };
            if indexed {
                if action != 0 {
                    assert_eq!(
                        tx.execute("DELETE FROM candidate.terms WHERE rowid=?", [id])
                            .unwrap(),
                        1
                    );
                }
                if action != 3 {
                    assert_eq!(
                        tx.execute(&format!("{PROJECT} WHERE id=?"), [id]).unwrap(),
                        1
                    );
                }
            }
            tx.commit().unwrap();
            if i > 0 {
                samples.push(start.elapsed().as_secs_f64() * 1000.0);
            }
        }
    }
    for (name, samples) in ["insert", "note_update", "ocr_update", "delete"]
        .into_iter()
        .zip(times)
    {
        let label = format!("{}_write_{name}", engine.name());
        if rounds > SAMPLES {
            let slow = samples.iter().filter(|&&ms| ms > 1.0).count();
            let worst = samples.iter().copied().fold(0.0, f64::max);
            println!("{label} over_1ms={slow}/{rounds} max={worst:.3} ms");
        }
        report(&label, samples);
    }
    if indexed {
        assert_eq!(
            ids(
                conn,
                "SELECT rowid FROM candidate.terms WHERE terms MATCH 'NewOcr42'",
                &[]
            ),
            [1]
        );
        assert!(
            ids(
                conn,
                "SELECT rowid FROM candidate.terms WHERE terms MATCH 'NewNote42'",
                &[]
            )
            .is_empty()
        );
        assert!(
            ids(
                conn,
                "SELECT rowid FROM candidate.terms WHERE terms MATCH 'Ticket42' AND rowid=1",
                &[]
            )
            .is_empty()
        );
    }
}

pub(super) fn run(seed: &Path, count: usize, writes_only: bool) {
    // A longer write series checks tail latency without repeating 42 builds.
    let (builds, mutations) = if writes_only {
        (1, 201)
    } else {
        (SAMPLES, SAMPLES)
    };
    println!(
        "search builds={builds} writes={mutations} history_bytes={}",
        fs::metadata(seed).unwrap().len()
    );
    for engine in [Engine::Scan, Engine::Unicode, Engine::Trigram] {
        let dir = tempfile::tempdir_in(seed.parent().unwrap()).unwrap();
        let path = dir.path().join("copy.db");
        let index = dir.path().join("index.db");
        fs::copy(seed, &path).unwrap();
        let conn = db::open(&path).unwrap();
        assert_eq!(
            conn.query_row("SELECT count(*) FROM clips", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            count as i64
        );
        let version = conn
            .query_row("PRAGMA main.schema_version", [], |r| r.get::<_, i64>(0))
            .unwrap();
        if engine != Engine::Scan {
            build(&conn, &index, engine, builds);
        }
        if !writes_only {
            check_queries(&conn, &path, engine, &index);
        }
        writes(&conn, count, engine, mutations);
        assert_eq!(
            conn.query_row("PRAGMA main.schema_version", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            version
        );
    }
}
