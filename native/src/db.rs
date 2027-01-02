use blake3::Hasher;
use rusqlite::{Connection, OptionalExtension, params};
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

#[path = "db/duplicates.rs"]
pub mod duplicates;

pub const PREVIEW_CHARS: usize = 400;
const SCHEMA_VERSION: i64 = 6;
// A negative SQLite cache_size is a budget in KiB, independent of page size.
const STARTUP_CACHE: i64 = -256;
const LIST_LIMIT: i64 = 1000;

/// Favorites, pinned, and grouped items are kept forever and don't count toward the size budget;
/// only loose history is auto-trimmed.
const KEEP_FOREVER: &str = "(favorite = 1 OR pinned = 1 OR group_id IS NOT NULL)";
// Search also sees memberships retained when duplicate clips were merged.
const EXTRA_GROUP: &str = "EXISTS (SELECT 1 FROM clip_extra_groups WHERE clip_id = clips.id)";
/// Make the order indexes' implicit rowid tie-break explicit for pagination and lookup.
const ORDER: &str = "ORDER BY pinned DESC, pinned_at DESC, updated_at DESC, id ASC";

pub const KIND_TEXT: &str = "text";
pub const KIND_IMAGE: &str = "image";

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Clip {
    pub id: i64,
    pub kind: String,
    pub preview: String,
    /// Stored bytes (text UTF-8 length, or PNG plus any saved OCR text).
    pub size: i64,
    /// Text longer than the preview.
    pub truncated: bool,
    pub width: Option<i64>,
    pub height: Option<i64>,
    pub favorite: bool,
    pub pinned: bool,
    pub updated_at: i64,
    pub source: Option<String>,
    pub app_name: Option<String>,
    pub use_count: i64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub note: Option<String>,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub template: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub has_ocr: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub masked: bool,
    pub group_id: Option<i64>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub extra_group_ids: Vec<i64>,
    #[serde(skip)]
    pub file: Option<String>,
    pub thumb: Option<String>,
    pub color: Option<String>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Group {
    pub id: i64,
    pub name: String,
    pub sort_order: i64,
}

#[derive(Debug, PartialEq, Eq)]
pub struct StorageUsage {
    pub ordinary_bytes: i64,
    pub protected_bytes: i64,
}

pub struct NewClip<'a> {
    pub kind: &'a str,
    pub content: &'a str,
    pub hash: &'a str,
    pub width: Option<u32>,
    pub height: Option<u32>,
    pub size: i64,
    pub source: Option<&'a str>,
    pub app_name: Option<&'a str>,
}

/// A full row for export/import; content is the text or the image file name.
#[derive(Serialize, Deserialize)]
pub struct RawClip {
    pub kind: String,
    pub content: String,
    pub hash: String,
    pub width: Option<i64>,
    pub height: Option<i64>,
    pub size: i64,
    pub favorite: bool,
    pub pinned: bool,
    pub group_id: Option<i64>,
    pub created_at: i64,
    pub updated_at: i64,
    pub meta: ClipMeta,
}

#[derive(Serialize, Deserialize, Default)]
#[serde(default, rename_all = "camelCase")]
pub struct ClipMeta {
    pub app_name: Option<String>,
    pub source: Option<String>,
    pub note: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ocr_text: Option<String>,
    pub template: bool,
    pub use_count: i64,
    pub pinned_at: Option<i64>,
}

impl ClipMeta {
    pub fn validate_ocr(&self, kind: &str) -> Result<(), String> {
        if let Some(text) = &self.ocr_text {
            if kind != KIND_IMAGE {
                return Err("只有图片记录可以保存识别文字".into());
            }
            crate::ocr::validate_text(text)?;
        }
        Ok(())
    }
}

#[derive(Clone, Copy)]
pub enum Scope {
    All,
    Favorites,
    Group(i64),
}

pub fn now_ms() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as i64)
        .unwrap_or(0)
}

pub fn text_hash(text: &str) -> String {
    let mut hasher = Hasher::new();
    hasher.update(b"text\0");
    hasher.update(text.as_bytes());
    hasher.finalize().to_hex().to_string()
}

/// The colour a text names when, apart from surrounding whitespace, it is nothing but one hex
/// colour. Text that merely mentions a colour ("背景色是 #fff") is not one.
pub fn hex_color(text: &str) -> Option<String> {
    let color = text.trim();
    let digits = color.strip_prefix('#')?;
    (matches!(digits.len(), 3 | 4 | 6 | 8) && digits.bytes().all(|b| b.is_ascii_hexdigit()))
        .then(|| color.to_owned())
}

fn preview_of(kind: &str, content: &str) -> Option<String> {
    (kind == KIND_TEXT).then(|| content.chars().take(PREVIEW_CHARS).collect())
}

pub fn open(path: &Path) -> rusqlite::Result<Connection> {
    let mut conn = Connection::open(path)?;
    // Integrity checking and the startup repair scan stream the database.
    // Keep their cache small, then restore the normal budget for interactive work.
    conn.execute_batch(
        "PRAGMA journal_mode = WAL; PRAGMA mmap_size = 0; PRAGMA temp_store = FILE;",
    )?;
    conn.pragma_update(None, "cache_size", STARTUP_CACHE)?;
    conn.set_prepared_statement_cache_capacity(8);
    // Fails fast on a damaged file so the caller can move it aside instead of crashing later.
    let check: String = conn.query_row("PRAGMA quick_check", [], |r| r.get(0))?;
    if check != "ok" {
        return Err(rusqlite::Error::SqliteFailure(
            rusqlite::ffi::Error::new(rusqlite::ffi::SQLITE_CORRUPT),
            Some(check),
        ));
    }
    migrate(&mut conn)?;
    // Expired pending deletes survive an interrupted or suspended session.
    finish_deletes(&conn, now_ms())?;
    // Repair legacy/imported rows whose hashes disagree even though their content is equal.
    // Image files are collected by the caller after the database is opened.
    let _ = deduplicate(&conn)?;
    conn.pragma_update(None, "cache_size", -2048)?;
    Ok(conn)
}

fn migrate(conn: &mut Connection) -> rusqlite::Result<()> {
    let mut version: i64 = conn.query_row("PRAGMA user_version", [], |r| r.get(0))?;
    if version > SCHEMA_VERSION {
        return Err(rusqlite::Error::SqliteFailure(
            rusqlite::ffi::Error::new(rusqlite::ffi::SQLITE_SCHEMA),
            Some(format!(
                "database schema {version} is newer than supported {SCHEMA_VERSION}"
            )),
        ));
    }
    while version < SCHEMA_VERSION {
        let tx = conn.transaction()?;
        match version {
            0 => migrate_v1(&tx)?,
            1 => migrate_v2(&tx)?,
            2 => migrate_v3(&tx)?,
            3 => migrate_v4(&tx)?,
            4 => tx.execute_batch("ALTER TABLE clips ADD COLUMN app_name TEXT")?,
            5 => tx.execute_batch(
                "ALTER TABLE clips ADD COLUMN note TEXT;
                 ALTER TABLE clips ADD COLUMN template INTEGER NOT NULL DEFAULT 0;
                 ALTER TABLE clips ADD COLUMN delete_at INTEGER;
                 CREATE INDEX idx_delete_at ON clips(delete_at) WHERE delete_at IS NOT NULL;",
            )?,
            _ => unreachable!(),
        }
        version += 1;
        tx.pragma_update(None, "user_version", version)?;
        tx.commit()?;
    }
    // Schema 6 already has delete_at. Rebuild the original order index once,
    // retaining its name for other schema-6 builds. A partial index lets SQLite
    // skip invisible rows without visiting every clipboard body on deep pages.
    let tx = conn.transaction()?;
    if tx.query_row(
        "SELECT EXISTS(SELECT 1 FROM pragma_index_list('clips')
                   WHERE name='idx_clips_order' AND partial=0)",
        [],
        |row| row.get::<_, bool>(0),
    )? {
        tx.execute_batch("DROP INDEX idx_clips_order;")?;
    }
    tx.execute_batch(
        "CREATE INDEX IF NOT EXISTS idx_clips_order ON clips(pinned DESC,pinned_at DESC,updated_at DESC) WHERE delete_at IS NULL;
         CREATE INDEX IF NOT EXISTS idx_clips_note_order ON clips(pinned DESC,pinned_at DESC,updated_at DESC) WHERE delete_at IS NULL AND note IS NOT NULL AND note<>'';
         CREATE INDEX IF NOT EXISTS idx_clips_template_order ON clips(pinned DESC,pinned_at DESC,updated_at DESC) WHERE delete_at IS NULL AND template=1;"
    )?;
    // Only a merge across different groups needs extra memberships.
    // Keep the primary group for existing quota rules and schema-6 readers.
    tx.execute_batch(
        "CREATE TABLE IF NOT EXISTS clip_extra_groups (
             clip_id INTEGER NOT NULL, group_id INTEGER NOT NULL,
             PRIMARY KEY (clip_id, group_id)
         ) WITHOUT ROWID;
         CREATE INDEX IF NOT EXISTS idx_extra_group ON clip_extra_groups(group_id);
         CREATE TRIGGER IF NOT EXISTS clips_delete_groups AFTER DELETE ON clips
         WHEN OLD.group_id IS NOT NULL BEGIN
             DELETE FROM clip_extra_groups WHERE clip_id=OLD.id;
         END;",
    )?;
    // Sparse, opt-in metadata. Older schema-6 builds can still use clips;
    // triggers also clean up when such a build removes an image. Adjust
    // clips.size so all quota, protection and cleanup paths count UTF-8 bytes.
    tx.execute_batch(
        "CREATE TABLE IF NOT EXISTS image_ocr (
            clip_id INTEGER PRIMARY KEY, body TEXT NOT NULL
         );
         CREATE TRIGGER IF NOT EXISTS clips_delete_ocr AFTER DELETE ON clips
         WHEN OLD.kind='image' BEGIN
             DELETE FROM image_ocr WHERE clip_id=OLD.id;
         END;
         CREATE TRIGGER IF NOT EXISTS clips_change_ocr AFTER UPDATE OF kind,content ON clips
         WHEN OLD.kind='image' AND (OLD.kind IS NOT NEW.kind OR OLD.content IS NOT NEW.content)
         BEGIN DELETE FROM image_ocr WHERE clip_id=OLD.id; END;
         CREATE TRIGGER IF NOT EXISTS ocr_insert_size AFTER INSERT ON image_ocr BEGIN
             UPDATE clips SET size=size+octet_length(NEW.body) WHERE id=NEW.clip_id;
         END;
         CREATE TRIGGER IF NOT EXISTS ocr_update_size AFTER UPDATE OF body ON image_ocr BEGIN
             UPDATE clips SET size=size+octet_length(NEW.body)-octet_length(OLD.body) WHERE id=NEW.clip_id;
         END;
         CREATE TRIGGER IF NOT EXISTS ocr_delete_size AFTER DELETE ON image_ocr BEGIN
             UPDATE clips SET size=size-octet_length(OLD.body) WHERE id=OLD.clip_id;
         END;"
    )?;
    tx.commit()
}

fn migrate_v1(tx: &rusqlite::Transaction) -> rusqlite::Result<()> {
    let had_v0: bool = tx.query_row(
        "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'clips'",
        [],
        |r| r.get::<_, i64>(0),
    )? > 0;
    if had_v0 {
        tx.execute_batch("ALTER TABLE clips RENAME TO clips_v0;")?;
    }
    tx.execute_batch(
        "CREATE TABLE clips (
             id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, content TEXT NOT NULL,
             hash TEXT NOT NULL UNIQUE, width INTEGER, height INTEGER,
             favorite INTEGER NOT NULL DEFAULT 0, fav_at INTEGER,
             pinned INTEGER NOT NULL DEFAULT 0, pinned_at INTEGER,
             source TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, use_count INTEGER NOT NULL DEFAULT 1
         );",
    )?;
    if had_v0 {
        {
            let mut stmt = tx.prepare(
                "SELECT content, favorite, fav_at, created_at, updated_at, use_count FROM clips_v0",
            )?;
            let old = stmt.query_map([], |r| {
                Ok((
                    r.get::<_, String>(0)?,
                    r.get::<_, i64>(1)?,
                    r.get::<_, Option<i64>>(2)?,
                    r.get::<_, i64>(3)?,
                    r.get::<_, i64>(4)?,
                    r.get::<_, i64>(5)?,
                ))
            })?;
            for row in old {
                let (content, favorite, fav_at, created_at, updated_at, use_count) = row?;
                tx.execute(
                "INSERT OR IGNORE INTO clips (kind, content, hash, favorite, fav_at, created_at, updated_at, use_count)
                 VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
                params![KIND_TEXT, content, text_hash(&content), favorite, fav_at, created_at, updated_at, use_count],
            )?;
            }
        }
        tx.execute_batch("DROP TABLE clips_v0;")?;
    }
    tx.execute_batch(
        "CREATE INDEX IF NOT EXISTS idx_clips_order ON clips(pinned DESC, pinned_at DESC, updated_at DESC);",
    )
}

fn migrate_v2(tx: &rusqlite::Transaction) -> rusqlite::Result<()> {
    // Image sizes start as the filename length; the app backfills real file sizes after open.
    tx.execute_batch(
        "CREATE TABLE clipboard_groups (
             id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
             sort_order INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL
         );
         ALTER TABLE clips ADD COLUMN size INTEGER NOT NULL DEFAULT 0;
         ALTER TABLE clips ADD COLUMN group_id INTEGER;
         UPDATE clips SET size = length(CAST(content AS BLOB));",
    )
}

fn migrate_v3(tx: &rusqlite::Transaction) -> rusqlite::Result<()> {
    // A stored preview lets the list skip reading (possibly multi-MB) full texts.
    tx.execute_batch(&format!(
        "ALTER TABLE clips ADD COLUMN preview TEXT;
         UPDATE clips SET preview = substr(content, 1, {PREVIEW_CHARS}) WHERE kind = 'text';
         CREATE INDEX IF NOT EXISTS idx_clips_loose ON clips(updated_at) WHERE NOT {KEEP_FOREVER};"
    ))
}

fn migrate_v4(tx: &rusqlite::Transaction) -> rusqlite::Result<()> {
    // A bounded key narrows exact-content comparisons without indexing multi-MB bodies.
    // NULL also supports legacy/raw inserts; repair them before matching or deduplicating.
    tx.execute_batch(
        "ALTER TABLE clips ADD COLUMN content_key BLOB;
         CREATE INDEX idx_clips_match ON clips(kind, content_key);
         CREATE INDEX idx_clips_missing_key ON clips(id) WHERE content_key IS NULL;
         CREATE TRIGGER clips_content_changed AFTER UPDATE OF content ON clips
         WHEN NEW.content IS NOT OLD.content AND NEW.content_key IS OLD.content_key
         BEGIN UPDATE clips SET content_key=NULL WHERE id=NEW.id; END;
         CREATE INDEX idx_clips_image_file ON clips(content) WHERE kind='image';
         CREATE INDEX idx_clips_favorite_order ON clips(pinned DESC,pinned_at DESC,updated_at DESC) WHERE favorite=1;
         CREATE INDEX idx_clips_group_order ON clips(group_id,pinned DESC,pinned_at DESC,updated_at DESC);",
    )?;
    // Triggers cover edits, flags, grouping, imports, deletes and transaction rollback alike.
    tx.execute_batch(&format!(
        "CREATE TABLE storage_totals (
             id INTEGER PRIMARY KEY CHECK(id=1), ordinary_bytes INTEGER NOT NULL, protected_bytes INTEGER NOT NULL
         );
         INSERT INTO storage_totals SELECT 1,
             COALESCE(SUM(CASE WHEN {KEEP_FOREVER} THEN 0 ELSE size END),0),
             COALESCE(SUM(CASE WHEN {KEEP_FOREVER} THEN size ELSE 0 END),0) FROM clips;"
    ))?;
    let old_kept = "(OLD.favorite=1 OR OLD.pinned=1 OR OLD.group_id IS NOT NULL)";
    let new_kept = "(NEW.favorite=1 OR NEW.pinned=1 OR NEW.group_id IS NOT NULL)";
    tx.execute_batch(&format!(
        "CREATE TRIGGER clips_size_insert AFTER INSERT ON clips BEGIN
             UPDATE storage_totals SET
                 ordinary_bytes=ordinary_bytes+CASE WHEN {new_kept} THEN 0 ELSE NEW.size END,
                 protected_bytes=protected_bytes+CASE WHEN {new_kept} THEN NEW.size ELSE 0 END WHERE id=1;
         END;
         CREATE TRIGGER clips_size_delete AFTER DELETE ON clips BEGIN
             UPDATE storage_totals SET
                 ordinary_bytes=ordinary_bytes-CASE WHEN {old_kept} THEN 0 ELSE OLD.size END,
                 protected_bytes=protected_bytes-CASE WHEN {old_kept} THEN OLD.size ELSE 0 END WHERE id=1;
         END;
         CREATE TRIGGER clips_size_update AFTER UPDATE OF size,favorite,pinned,group_id ON clips
         WHEN OLD.size IS NOT NEW.size OR OLD.favorite IS NOT NEW.favorite OR OLD.pinned IS NOT NEW.pinned OR OLD.group_id IS NOT NEW.group_id
         BEGIN
             UPDATE storage_totals SET
                 ordinary_bytes=ordinary_bytes-CASE WHEN {old_kept} THEN 0 ELSE OLD.size END+CASE WHEN {new_kept} THEN 0 ELSE NEW.size END,
                 protected_bytes=protected_bytes-CASE WHEN {old_kept} THEN OLD.size ELSE 0 END+CASE WHEN {new_kept} THEN NEW.size ELSE 0 END WHERE id=1;
         END;"
    ))?;
    repair_content_keys(tx)
}

fn content_key(content: &str) -> [u8; 32] {
    *blake3::hash(content.as_bytes()).as_bytes()
}

fn repair_content_keys(conn: &Connection) -> rusqlite::Result<()> {
    let mut read = conn.prepare_cached(
        "SELECT id,content FROM clips WHERE content_key IS NULL ORDER BY id LIMIT 1",
    )?;
    let mut write = conn.prepare_cached("UPDATE clips SET content_key=?2 WHERE id=?1")?;
    while let Some((id, key)) = read
        .query_row([], |row| {
            Ok((
                row.get::<_, i64>(0)?,
                content_key(row.get_ref(1)?.as_str()?),
            ))
        })
        .optional()?
    {
        write.execute(params![id, &key[..]])?;
    }
    Ok(())
}

pub fn referenced_files(conn: &Connection) -> rusqlite::Result<HashSet<String>> {
    // Include pending deletions until their undo window closes. The partial
    // image index already contains the filename, so no clip body is needed.
    // This is a one-off startup walk. Don't retain its pages alongside
    // the file set, or leave a modified page budget on a failed read.
    let budget: i64 = conn.pragma_query_value(None, "cache_size", |row| row.get(0))?;
    conn.pragma_update(None, "cache_size", STARTUP_CACHE)?;
    let files = conn
        .prepare("SELECT content FROM clips INDEXED BY idx_clips_image_file WHERE kind = 'image'")
        .and_then(|mut stmt| stmt.query_map([], |r| r.get(0))?.collect());
    conn.pragma_update(None, "cache_size", budget)?;
    files
}

pub fn is_file_referenced(conn: &Connection, file: &str) -> rusqlite::Result<bool> {
    conn.prepare_cached("SELECT EXISTS(SELECT 1 FROM clips WHERE kind = 'image' AND content = ?1)")?
        .query_row(params![file], |r| r.get(0))
}

/// Inserts or bumps an item to the top, then trims loose history over the byte budget
/// (0 = unlimited). Returns image file names of any rows removed.
// Savepoints compose with backup imports and roll back the entire merge on failure.
fn write_atomic<T>(
    conn: &Connection,
    work: impl FnOnce() -> rusqlite::Result<T>,
) -> rusqlite::Result<T> {
    conn.execute_batch("SAVEPOINT clipkeep_write")?;
    match work() {
        Ok(value) => {
            conn.execute_batch("RELEASE clipkeep_write")?;
            Ok(value)
        }
        Err(error) => {
            conn.execute_batch("ROLLBACK TO clipkeep_write; RELEASE clipkeep_write")?;
            Err(error)
        }
    }
}

pub fn upsert(conn: &Connection, clip: &NewClip, max_bytes: i64) -> rusqlite::Result<Vec<String>> {
    write_atomic(conn, || {
        repair_content_keys(conn)?;
        conn.prepare_cached(
            "INSERT INTO clips (kind, content, preview, hash, width, height, size, source, created_at, updated_at, content_key, app_name)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?9, ?10, ?11)
             ON CONFLICT(hash) DO UPDATE SET updated_at = excluded.updated_at, use_count = use_count + 1,
                delete_at = NULL, app_name = excluded.app_name,
                source = CASE WHEN clips.kind = 'image' AND clips.source IS NOT NULL
                                  AND (excluded.source IS NULL OR excluded.source = '局域网')
                              THEN clips.source ELSE excluded.source END",
        )?.execute(
            params![clip.kind, clip.content, preview_of(clip.kind, clip.content), clip.hash,
                clip.width, clip.height, clip.size, clip.source, now_ms(), &content_key(clip.content)[..], clip.app_name],
        )?;
        let id = conn.query_row("SELECT id FROM clips WHERE hash=?1", [clip.hash], |r| {
            r.get(0)
        })?;
        let survivor = merge_equal(conn, id, false)?;
        // A future-dated legacy row may survive. Retain the canonical incoming hash for sync.
        conn.execute(
            "UPDATE clips SET hash=?2 WHERE id=?1 AND hash<>?2",
            params![survivor, clip.hash],
        )?;
        let trimmed = enforce_storage(conn, max_bytes)?;
        let retained: bool = conn.query_row(
            "SELECT EXISTS(SELECT 1 FROM clips WHERE id=?1)",
            [survivor],
            |row| row.get(0),
        )?;
        if !retained {
            // Roll back trimming too: a rejected incoming item must not remove existing history.
            return Err(rusqlite::Error::SqliteFailure(
                rusqlite::ffi::Error::new(rusqlite::ffi::SQLITE_TOOBIG),
                Some("容量清理无法保留本次内容，未保存；请调高普通历史容量上限".into()),
            ));
        }
        Ok(trimmed)
    })
}

/// Compare full stored content inside SQLite, transferring only IDs/metadata to Rust.
/// Equal image references share one file, which remains referenced by the survivor.
fn merge_equal(
    conn: &Connection,
    representative: i64,
    keep_identity: bool,
) -> rusqlite::Result<i64> {
    let equal = "kind=(SELECT kind FROM clips WHERE id=?1) AND content_key=(SELECT content_key FROM clips WHERE id=?1) AND content=(SELECT content FROM clips WHERE id=?1)";
    let matches: Vec<i64> = {
        let mut stmt = conn.prepare_cached(&format!(
            "SELECT id FROM clips WHERE {equal} ORDER BY updated_at DESC,id DESC LIMIT 2"
        ))?;
        stmt.query_map([representative], |row| row.get(0))?
            .collect::<rusqlite::Result<_>>()?
    };
    if matches.len() < 2 {
        return Ok(representative);
    }
    let survivor: i64 = if keep_identity {
        representative
    } else {
        matches[0]
    };
    // An edit or exact-content repair may absorb a previously reviewed
    // record. Transfer all its memberships before either primary changes.
    conn.execute(
        &format!(
            "INSERT OR IGNORE INTO clip_extra_groups(clip_id,group_id)
             SELECT ?2,group_id FROM clips WHERE {equal} AND group_id IS NOT NULL
             UNION ALL SELECT ?2,group_id FROM clip_extra_groups
                WHERE clip_id IN (SELECT id FROM clips WHERE {equal})"
        ),
        params![representative, survivor],
    )?;
    conn.execute(
        &format!(
            "INSERT OR IGNORE INTO image_ocr(clip_id,body)
            SELECT ?2,body FROM clips JOIN image_ocr ON clip_id=id
            WHERE {equal} ORDER BY updated_at DESC,id DESC LIMIT 1"
        ),
        params![representative, survivor],
    )?;
    conn.execute(
        &format!("UPDATE clips SET
            favorite=(SELECT MAX(favorite) FROM clips WHERE {equal}),
            fav_at=(SELECT MAX(fav_at) FROM clips WHERE {equal}),
            pinned=(SELECT MAX(pinned) FROM clips WHERE {equal}),
            pinned_at=(SELECT MAX(pinned_at) FROM clips WHERE {equal}),
            group_id=(SELECT group_id FROM clips WHERE {equal} AND group_id IS NOT NULL ORDER BY updated_at DESC,id DESC LIMIT 1),
            created_at=(SELECT MIN(created_at) FROM clips WHERE {equal}),
            updated_at=(SELECT MAX(updated_at) FROM clips WHERE {equal}),
            note=(SELECT group_concat(note, ' · ') FROM (
                SELECT note FROM clips WHERE {equal} AND note IS NOT NULL AND note<>''
                GROUP BY note ORDER BY MAX(id=?2) DESC, MAX(updated_at) DESC, MAX(id) DESC
            )),
            template=(SELECT MAX(template) FROM clips WHERE {equal}),
            use_count=(SELECT SUM(use_count) FROM clips WHERE {equal})
         WHERE id=?2"), params![representative, survivor],
    )?;
    conn.execute(
        "DELETE FROM clip_extra_groups WHERE clip_id=?1 AND
             group_id=(SELECT group_id FROM clips WHERE id=?1)",
        [survivor],
    )?;
    conn.execute(
        &format!("DELETE FROM clips WHERE {equal} AND id<>?2"),
        params![survivor, survivor],
    )?;
    Ok(survivor)
}

/// Startup/import repair, bounded to 64 representative IDs at a time. No text bodies or
/// duplicate groups are collected into application memory. Ordinary saves only inspect their item.
pub fn deduplicate(conn: &Connection) -> rusqlite::Result<Vec<String>> {
    write_atomic(conn, || {
        repair_content_keys(conn)?;
        loop {
            let ids: Vec<i64> = {
                let mut stmt = conn.prepare(
                    "SELECT MIN(id) FROM clips
                     WHERE (kind,content_key) IN (
                         SELECT kind,content_key FROM clips GROUP BY kind,content_key HAVING COUNT(*)>1
                     ) GROUP BY kind,content_key,content HAVING COUNT(*)>1 LIMIT 64",
                )?;
                stmt.query_map([], |row| row.get(0))?
                    .collect::<rusqlite::Result<_>>()?
            };
            if ids.is_empty() {
                break;
            }
            for id in ids {
                merge_equal(conn, id, false)?;
            }
        }
        Ok(Vec::new())
    })
}

pub fn enforce_storage(conn: &Connection, max_bytes: i64) -> rusqlite::Result<Vec<String>> {
    if max_bytes <= 0 {
        return Ok(Vec::new());
    }
    let total = storage_usage(conn)?.ordinary_bytes;
    if total <= max_bytes {
        return Ok(Vec::new());
    }
    // Walk oldest-first reading only id/size (and the file name for images), and stop as soon as
    // enough is freed — never loading the bodies of the texts being dropped.
    let (mut ids, mut files, mut freed) = (Vec::new(), Vec::new(), 0i64);
    {
        let mut stmt = conn.prepare(&format!(
            "SELECT id, size, CASE WHEN kind = 'image' THEN content END FROM clips
             WHERE NOT {KEEP_FOREVER} AND delete_at IS NULL ORDER BY updated_at ASC, id ASC"
        ))?;
        let mut rows = stmt.query([])?;
        while total - freed > max_bytes {
            let Some(row) = rows.next()? else { break };
            freed += row.get::<_, i64>(1)?;
            ids.push(row.get::<_, i64>(0)?);
            if let Some(file) = row.get::<_, Option<String>>(2)? {
                files.push(file);
            }
        }
    }
    write_atomic(conn, || {
        for id in ids {
            conn.execute("DELETE FROM clips WHERE id=?1", [id])?;
        }
        Ok(())
    })?;
    Ok(files)
}

/// Uses the same eligibility rule as automatic cleanup, so the displayed quota matches trimming.
pub fn storage_usage(conn: &Connection) -> rusqlite::Result<StorageUsage> {
    conn.prepare_cached(&format!(
        "SELECT ordinary_bytes - COALESCE(SUM(size) FILTER(WHERE NOT {KEEP_FOREVER}),0),
        protected_bytes - COALESCE(SUM(size) FILTER(WHERE {KEEP_FOREVER}),0)
        FROM storage_totals LEFT JOIN clips INDEXED BY idx_delete_at ON delete_at IS NOT NULL WHERE storage_totals.id=1"
    ))?
    .query_row([], |row| {
        Ok(StorageUsage {
            ordinary_bytes: row.get(0)?,
            protected_bytes: row.get(1)?,
        })
    })
}

fn delete_where(
    conn: &Connection,
    cond: &str,
    args: impl rusqlite::Params + Copy,
) -> rusqlite::Result<Vec<String>> {
    let files: Vec<String> = {
        let mut stmt = conn.prepare(&format!(
            "SELECT content FROM clips WHERE kind = 'image' AND ({cond})"
        ))?;
        stmt.query_map(args, |r| r.get(0))?
            .collect::<rusqlite::Result<_>>()?
    };
    conn.execute(&format!("DELETE FROM clips WHERE {cond}"), args)?;
    Ok(files)
}

fn escape_like(s: &str) -> String {
    s.replace('\\', "\\\\")
        .replace('%', "\\%")
        .replace('_', "\\_")
}

// Generate the SELECT list and its zero-based indices together. Each entry
// projects one column, with no per-row column name lookups.
macro_rules! list_projection {
    ($first:ident => $head:literal, $($field:ident => $sql:literal),+ $(,)?) => {
        const LIST_COLUMNS: &str = concat!($head, $(", ", $sql),+);
        enum ListColumn { $first, $($field),+ }
    };
}

list_projection! {
    Id => "id",
    Kind => "kind",
    PreviewOrFile => "CASE WHEN kind = 'image' THEN content ELSE COALESCE(preview, '') END",
    Size => "size",
    Truncated => "length(CAST(preview AS BLOB)) < size",
    Width => "width",
    Height => "height",
    Favorite => "favorite",
    Pinned => "pinned",
    UpdatedAt => "updated_at",
    Source => "source",
    GroupId => "group_id",
    AppName => "app_name",
    UseCount => "use_count",
    Note => "note",
    Template => "template",
    // Only images need the existence check. Never return saved OCR text in a list.
    HasOcr => "CASE WHEN kind='image' THEN
        EXISTS(SELECT 1 FROM image_ocr WHERE clip_id=clips.id) ELSE 0 END",
    ExtraGroupIds => "CASE WHEN group_id IS NOT NULL THEN
        (SELECT json_group_array(group_id) FROM clip_extra_groups WHERE clip_id=clips.id) END",
}

fn map_clip_row(r: &rusqlite::Row) -> rusqlite::Result<Clip> {
    use ListColumn::*;
    let kind: String = r.get(Kind as usize)?;
    let preview_or_file: String = r.get(PreviewOrFile as usize)?;
    let is_image = kind == KIND_IMAGE;
    let truncated = !is_image
        && r.get::<_, Option<bool>>(Truncated as usize)?
            .unwrap_or(false);
    let color = if !is_image && !truncated {
        hex_color(&preview_or_file)
    } else {
        None
    };
    let (preview, file) = if is_image {
        (String::new(), Some(preview_or_file))
    } else {
        (preview_or_file, None)
    };
    Ok(Clip {
        id: r.get(Id as usize)?,
        preview,
        file,
        kind,
        size: r.get(Size as usize)?,
        truncated,
        color,
        width: r.get(Width as usize)?,
        height: r.get(Height as usize)?,
        favorite: r.get::<_, i64>(Favorite as usize)? != 0,
        pinned: r.get::<_, i64>(Pinned as usize)? != 0,
        updated_at: r.get(UpdatedAt as usize)?,
        source: r.get(Source as usize)?,
        group_id: r.get(GroupId as usize)?,
        extra_group_ids: r
            .get::<_, Option<String>>(ExtraGroupIds as usize)?
            .map(|ids| serde_json::from_str(&ids).map_err(|_| rusqlite::Error::InvalidQuery))
            .transpose()?
            .unwrap_or_default(),
        app_name: r.get(AppName as usize)?,
        use_count: r.get(UseCount as usize)?,
        note: r.get(Note as usize)?,
        template: r.get(Template as usize)?,
        has_ocr: r.get(HasOcr as usize)?,
        masked: false,
        thumb: None,
    })
}

fn resolve_date_bound(
    conn: &Connection,
    bound: crate::search::DateBound,
    reference_ms: i64,
) -> rusqlite::Result<i64> {
    let seconds: i64 = match bound {
        crate::search::DateBound::RelativeDay(days) => {
            let offset = format!("{days:+} days");
            conn.prepare_cached(
                "SELECT CAST(strftime('%s', ?1 / 1000, 'unixepoch', 'localtime', 'start of day', ?2, 'utc') AS INTEGER)",
            )?
            .query_row(params![reference_ms, offset], |r| r.get(0))?
        }
        crate::search::DateBound::LocalDate(year, month, day) => {
            let literal = format!("{year:04}-{month:02}-{day:02} 00:00:00");
            conn.prepare_cached("SELECT CAST(strftime('%s', ?1, 'utc') AS INTEGER)")?
                .query_row(params![literal], |r| r.get(0))?
        }
    };
    Ok(seconds.saturating_mul(1000))
}

#[allow(dead_code)]
pub fn list(conn: &Connection, scope: Scope, query: &str) -> rusqlite::Result<Vec<Clip>> {
    list_at_page(conn, scope, query, now_ms(), 0, LIST_LIMIT as usize)
}

pub fn list_page(
    conn: &Connection,
    scope: Scope,
    query: &str,
    offset: usize,
    limit: usize,
) -> rusqlite::Result<Vec<Clip>> {
    list_at_page(conn, scope, query, now_ms(), offset, limit)
}

#[derive(Serialize)]
pub struct HistoryPage {
    pub offset: usize,
    pub rows: Vec<Clip>,
}

/// Rank visible IDs in exactly the same order as the unfiltered panel. Only the
/// requested neighborhood needs previews, even for a match deep in the history.
pub fn locate_clip(
    conn: &Connection,
    id: i64,
    limit: usize,
) -> rusqlite::Result<Option<HistoryPage>> {
    // Count disjoint index ranges in ORDER sequence. DESC places null pin
    // times last, while the final ID tie-break runs in ascending order.
    let position = conn
        .prepare_cached(
            "SELECT (SELECT count(*) FROM clips WHERE delete_at IS NULL AND pinned > a.pinned)
                + CASE WHEN a.pinned_at IS NULL THEN
                    (SELECT count(*) FROM clips WHERE delete_at IS NULL AND pinned=a.pinned AND pinned_at IS NOT NULL)
                  ELSE
                    (SELECT count(*) FROM clips WHERE delete_at IS NULL AND pinned=a.pinned AND pinned_at>a.pinned_at)
                  END
                + (SELECT count(*) FROM clips WHERE delete_at IS NULL AND pinned=a.pinned
                     AND pinned_at IS a.pinned_at AND updated_at>a.updated_at)
                + (SELECT count(*) FROM clips WHERE delete_at IS NULL AND pinned=a.pinned
                     AND pinned_at IS a.pinned_at AND updated_at=a.updated_at AND id<a.id)
             FROM clips a WHERE a.id=?1 AND a.delete_at IS NULL"
        )?
        .query_row([id], |row| row.get::<_, i64>(0))
        .optional()?;
    let Some(position) = position else {
        return Ok(None);
    };
    let limit = limit.clamp(1, LIST_LIMIT as usize);
    let offset = (position as usize).saturating_sub(limit / 2);
    let rows = list_page(conn, Scope::All, "", offset, limit)?;
    Ok(Some(HistoryPage { offset, rows }))
}

#[cfg(test)]
pub(crate) fn list_at(
    conn: &Connection,
    scope: Scope,
    query: &str,
    reference_ms: i64,
) -> rusqlite::Result<Vec<Clip>> {
    list_at_page(conn, scope, query, reference_ms, 0, LIST_LIMIT as usize)
}

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CleanSummary {
    pub count: usize,
    pub image_count: usize,
    pub total_bytes: u64,
    pub protected_count: usize,
}

#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CleanOutcome {
    pub deleted_count: usize,
    pub image_count: usize,
    pub freed_bytes: u64,
    pub protected_count: usize,
}

struct SearchTerm<'a> {
    text: &'a str,
    exclude: bool,
    exact: bool,
}

// Quoted phrases keep their whitespace. Limit the SQL expression depth for pasted long queries.
fn search_terms(mut input: &str) -> Vec<SearchTerm<'_>> {
    let mut terms = Vec::new();
    while !input.trim_start().is_empty() {
        input = input.trim_start();
        let mut word = input;
        let exclude =
            word.starts_with('-') && word.len() > 1 && !word[1..].starts_with(char::is_whitespace);
        if exclude {
            word = &word[1..];
        }
        let exact =
            word.starts_with('=') && word.len() > 1 && !word[1..].starts_with(char::is_whitespace);
        if exact {
            word = &word[1..];
        }
        if terms.len() == 31 {
            terms.push(SearchTerm {
                text: input,
                exclude: false,
                exact: false,
            });
            break;
        }
        let (text, rest) = match word.strip_prefix('"').and_then(|s| s.split_once('"')) {
            Some((phrase, rest))
                if !phrase.is_empty()
                    && (rest.is_empty() || rest.starts_with(char::is_whitespace)) =>
            {
                (phrase, rest)
            }
            _ => word.split_at(word.find(char::is_whitespace).unwrap_or(word.len())),
        };
        terms.push(SearchTerm {
            text,
            exclude,
            exact,
        });
        input = rest;
    }
    terms
}

const OCR_MIN_HITS: usize = 512;

// Avoid compiling the larger statement for small libraries and rare terms.
// This bounded probe is a cost hint only: a miss runs the original query
// over *all* OCR rows. A deep offset already suggests many hits.
fn use_ocr_index(
    conn: &Connection,
    predicate: &str,
    args: &[rusqlite::types::Value],
    offset: usize,
) -> rusqlite::Result<bool> {
    if offset >= OCR_MIN_HITS {
        return Ok(true);
    }
    let sql = format!(
        "SELECT CASE WHEN EXISTS(SELECT 1 FROM image_ocr LIMIT 1 OFFSET {OCR_MIN_HITS}-1)
         THEN EXISTS(SELECT 1 FROM (SELECT body FROM image_ocr LIMIT 32){predicate})
         ELSE 0 END"
    );
    conn.prepare_cached(&sql)?
        .query_row(rusqlite::params_from_iter(args), |r| r.get(0))
}

// Only a plain /ocr page in default order can use these covering indexes.
// Use rowid probes for few hits. A large ID span (e.g. gaps after deletions)
// can conservatively select the same fallback. This estimate never filters IDs.
fn ocr_page_candidates(predicate: &str) -> String {
    // For at least one hit per 16 IDs, scanning the order index can beat
    // reading every matched row. The CTEs retain only integer IDs.
    // LIMIT 0 skips both inactive branches. Only the reverse walk needs an
    // exact count of live image hits, including the final partial page.
    // The outer ORDER restores the page order after reversing all four keys.
    format!(
        "(WITH hits AS MATERIALIZED (SELECT clip_id FROM image_ocr{predicate}),
            plan AS MATERIALIZED (
                SELECT ? AS take, ? AS skip, count(*) AS n,
                    count(*) >= {OCR_MIN_HITS} AND count(*) * 16 >=
                        (SELECT max(id) FROM clips) - (SELECT min(id) FROM clips) + 1 AS dense
                FROM hits
            ),
            visible AS MATERIALIZED (
                SELECT clip_id FROM hits
                WHERE clip_id IN (SELECT id FROM clips INDEXED BY idx_clips_image_file WHERE kind='image')
                  AND clip_id NOT IN (SELECT id FROM clips INDEXED BY idx_delete_at WHERE delete_at IS NOT NULL)
            )
            SELECT id AS match_id FROM (
                SELECT id FROM clips NOT INDEXED
                WHERE delete_at IS NULL AND kind='image' AND id IN (SELECT clip_id FROM hits)
                {ORDER} LIMIT (SELECT CASE WHEN dense THEN 0 ELSE take END FROM plan)
                OFFSET (SELECT skip FROM plan)
            )
            UNION ALL
            SELECT id FROM (
                SELECT id FROM clips INDEXED BY idx_clips_order
                WHERE delete_at IS NULL AND id IN (SELECT clip_id FROM hits)
                  AND id IN (SELECT id FROM clips INDEXED BY idx_clips_image_file WHERE kind='image')
                {ORDER} LIMIT (SELECT CASE WHEN dense AND skip<=n/2 THEN take ELSE 0 END FROM plan)
                OFFSET (SELECT skip FROM plan)
            )
            UNION ALL
            SELECT id FROM (
                SELECT id FROM clips INDEXED BY idx_clips_order
                WHERE delete_at IS NULL AND id IN (SELECT clip_id FROM visible)
                ORDER BY pinned ASC, pinned_at ASC, updated_at ASC, id DESC
                LIMIT (SELECT CASE WHEN dense AND skip>n/2 THEN
                    min(take,max(0,(SELECT count(*) FROM visible)-skip)) ELSE 0 END FROM plan)
                OFFSET (SELECT max(0,(SELECT count(*) FROM visible)-skip-take) FROM plan)
            )
        ) CROSS JOIN clips ON clips.id=match_id {ORDER}"
    )
}

struct QueryFilters {
    predicates: Vec<String>,
    args: Vec<rusqlite::types::Value>,
    order_index: &'static str,
    ocr_predicate: Option<String>,
}

// Each path applies the complete image test in the page statement.
// The bounded probes may be stale on a standalone connection, but they
// never determine which rows can be returned.
fn image_page_candidates(
    conn: &Connection,
    offset: usize,
    conditions: &str,
    args: &[rusqlite::types::Value],
) -> rusqlite::Result<String> {
    let sparse = conn
        .prepare_cached(
            "SELECT CASE WHEN EXISTS(
                  SELECT 1 FROM clips INDEXED BY idx_clips_image_file
                  WHERE kind='image' LIMIT 1 OFFSET 1024
             ) THEN 0 ELSE EXISTS(
                  SELECT 1 FROM clips WHERE kind='text' LIMIT 1 OFFSET 1024
             ) END",
        )?
        .query_row([], |row| row.get::<_, bool>(0))?;
    if sparse {
        // Sort narrow keys first, then load cards only for the requested page.
        return Ok(format!(
            "(SELECT id AS match_id FROM clips INDEXED BY idx_clips_image_file
              WHERE kind='image' AND {conditions} {ORDER} LIMIT ? OFFSET ?)
             CROSS JOIN clips ON clips.id=match_id {ORDER}"
        ));
    }
    // For common terms a shallow page can stop early too. Sample a
    // bounded set of images, never restrict the real query to these rows.
    let common = || -> rusqlite::Result<bool> {
        let sql = format!(
            "SELECT count(*) >= 8 FROM (
                SELECT id, kind, content, note, source, delete_at
                FROM clips INDEXED BY idx_clips_image_file WHERE kind='image' LIMIT 16
             ) AS clips WHERE {conditions}"
        );
        conn.prepare_cached(&sql)?
            .query_row(rusqlite::params_from_iter(args), |row| row.get(0))
    };
    let predicate = if offset < 512 && (args.is_empty() || common()?) {
        // Let shallow pages stop as soon as they have enough rows.
        "kind='image'"
    } else {
        let dense = conn
            .prepare_cached(
                "SELECT count(*) >= 16 FROM (SELECT kind FROM clips ORDER BY id DESC LIMIT 32)
                 WHERE kind='image'",
            )?
            .query_row([], |row| row.get::<_, bool>(0))?;
        if !dense {
            // Skip text bodies while walking the live order index.
            "id IN (SELECT id FROM clips INDEXED BY idx_clips_image_file WHERE kind='image')"
        } else if !args.is_empty() {
            "kind='image'"
        } else {
            // Both endpoints of idx_clips_match prove an image-only history.
            // CASE keeps the per-row lookup lazy even if SQLite reorders OR.
            "CASE WHEN (SELECT min(kind) FROM clips)='image' AND (SELECT max(kind) FROM clips)='image'
                  THEN 1 ELSE kind='image' END"
        }
    };
    Ok(format!(
        "clips INDEXED BY idx_clips_order WHERE {predicate} AND {conditions} {ORDER} LIMIT ? OFFSET ?"
    ))
}

fn build_query_filters(
    conn: &Connection,
    scope: Scope,
    parsed: &crate::search::ParsedQuery<'_>,
    reference_ms: i64,
) -> rusqlite::Result<QueryFilters> {
    if parsed.keyword.contains('\0') {
        return Err(rusqlite::Error::InvalidQuery);
    }
    let mut filters = vec![String::from("delete_at IS NULL")];
    let mut args = Vec::<rusqlite::types::Value>::new();
    let mut order_index = match scope {
        Scope::All => "idx_clips_order",
        Scope::Favorites => {
            filters.push("favorite = 1".into());
            "idx_clips_favorite_order"
        }
        Scope::Group(id) => {
            args.push(id.into());
            if conn
                .prepare_cached("SELECT EXISTS(SELECT 1 FROM clip_extra_groups WHERE group_id=?)")?
                .query_row([id], |r| r.get::<_, bool>(0))?
            {
                filters.push(
                    "id IN (SELECT id FROM clips WHERE group_id=? UNION ALL
                                      SELECT clip_id FROM clip_extra_groups WHERE group_id=?)"
                        .into(),
                );
                args.push(id.into());
                ""
            } else {
                filters.push("group_id = ?".into());
                "idx_clips_group_order"
            }
        }
    };
    if parsed.favorite == Some(false) {
        filters.push("favorite = 0".into());
    } else if parsed.favorite == Some(true) && !matches!(scope, Scope::Favorites) {
        filters.push("favorite = 1".into());
        if matches!(scope, Scope::All) {
            order_index = "idx_clips_favorite_order";
        }
    }
    if let Some(grouped) = parsed.grouped {
        let negate = if grouped { "" } else { "NOT " };
        filters.push(format!("{negate}(group_id IS NOT NULL OR {EXTRA_GROUP})"));
    }
    if parsed.pinned_only {
        filters.push("pinned = 1".into());
    }
    if let Some(name) = parsed.app {
        filters.push("app_name LIKE ? ESCAPE '\\'".into());
        args.push(format!("%{}%", escape_like(name)).into());
    }
    if let Some(bytes) = parsed.larger_than {
        filters.push("size > ?".into());
        args.push(bytes.into());
    }
    if let Some(bytes) = parsed.smaller_than {
        filters.push("size < ?".into());
        args.push(bytes.into());
    }
    match parsed.kind {
        Some(crate::search::KindFilter::Image) => filters.push("kind = 'image'".into()),
        Some(crate::search::KindFilter::Text) => filters.push("kind = 'text'".into()),
        None => {}
    }
    for range in &parsed.date_ranges {
        if let Some(start) = range.start {
            filters.push("updated_at >= ?".into());
            args.push(resolve_date_bound(conn, start, reference_ms)?.into());
        }
        if let Some(end) = range.end {
            filters.push("updated_at < ?".into());
            args.push(resolve_date_bound(conn, end, reference_ms)?.into());
        }
    }
    if parsed.template_only {
        filters.push("template=1".into());
    }
    if parsed.note_only {
        filters.push("note IS NOT NULL AND note <> ''".into());
    }
    let mut ocr_filters = Vec::new();
    if matches!(scope, Scope::All) && parsed.favorite != Some(true) {
        if parsed.template_only {
            order_index = "idx_clips_template_order";
        } else if parsed.note_only {
            order_index = "idx_clips_note_order";
        }
    }
    for term in search_terms(parsed.keyword) {
        let (comparison, value) = if term.exact {
            ("= ? COLLATE NOCASE", term.text.to_owned())
        } else if parsed.ocr_only {
            // The leading wildcard is fixed. Let SQLite reuse the cached
            // statement instead of checking for prefix optimization per bind.
            ("LIKE '%' || ? || '%' ESCAPE '\\'", escape_like(term.text))
        } else {
            (
                "LIKE ? ESCAPE '\\'",
                format!("%{}%", escape_like(term.text)),
            )
        };
        let negate = if term.exclude { "NOT " } else { "" };
        if parsed.ocr_only {
            ocr_filters.push(format!("{negate}(body {comparison})"));
        } else if parsed.note_only {
            filters.push(format!("{negate}(note {comparison})"));
        } else {
            filters.push(format!(
                "{negate}(COALESCE(note,'') {comparison} OR
                (CASE WHEN kind='image' THEN COALESCE(source,'') ELSE content END) {comparison}
                OR (kind='image' AND EXISTS(SELECT 1 FROM image_ocr WHERE clip_id=clips.id AND body {comparison})))"
            ));
            args.push(value.clone().into());
            args.push(value.clone().into());
        }
        args.push(value.into());
    }
    let mut ocr_predicate = None;
    if parsed.ocr_only {
        // Evaluate the terms together in the sparse OCR table. Only matching
        // IDs need to visit the main history, even on a deep page.
        let predicate = if ocr_filters.is_empty() {
            String::new()
        } else {
            format!(" WHERE {}", ocr_filters.join(" AND "))
        };
        filters.push(format!("id IN (SELECT clip_id FROM image_ocr{predicate})"));
        ocr_predicate = Some(predicate);
    }
    for &content_filter in &parsed.content_filters {
        if let Some(prefilter) = content_filter.sql_prefilter() {
            filters.push(prefilter.into());
        }
    }
    Ok(QueryFilters {
        predicates: filters,
        args,
        order_index,
        ocr_predicate,
    })
}

pub(crate) fn list_at_page(
    conn: &Connection,
    scope: Scope,
    query: &str,
    reference_ms: i64,
    offset: usize,
    limit: usize,
) -> rusqlite::Result<Vec<Clip>> {
    let parsed = crate::search::parse_query(query);
    // A page stays bounded even when its offset is deep in a search, favorite,
    // or group result. The caller can walk those pages without loading every
    // matching row into one response.
    let page_limit = limit.min(LIST_LIMIT as usize);
    if parsed.impossible || page_limit == 0 {
        return Ok(Vec::new());
    }

    // Only plain /img or /ocr in the default scope and order qualify.
    // Cleanup, custom orderings and any future filters keep the general path.
    use crate::search::{KindFilter, ParsedQuery, Sort};
    let plain_image = matches!(scope, Scope::All)
        && parsed
            == ParsedQuery {
                kind: Some(KindFilter::Image),
                ocr_only: parsed.ocr_only,
                keyword: parsed.keyword,
                ..Default::default()
            };
    let image_page = plain_image && !parsed.ocr_only;
    // The image page supplies its own kind predicate. Reuse the ordinary
    // keyword builder for exact, escaped, negative and cross-field terms.
    let terms = ParsedQuery {
        keyword: parsed.keyword,
        ..Default::default()
    };
    let QueryFilters {
        predicates: mut filters,
        mut args,
        order_index,
        ocr_predicate,
    } = build_query_filters(
        conn,
        scope,
        if image_page { &terms } else { &parsed },
        reference_ms,
    )?;
    if parsed.clean {
        filters.push(format!("NOT ({KEEP_FOREVER} OR {EXTRA_GROUP})"));
    }
    let conditions = filters.join(" AND ");
    let where_clause = format!("WHERE {conditions}");

    let order = match parsed.sort {
        Sort::Recent => ORDER,
        Sort::Frequent => "ORDER BY use_count DESC, updated_at DESC, id DESC",
        Sort::Largest => "ORDER BY size DESC, updated_at DESC, id DESC",
        Sort::Oldest => "ORDER BY updated_at ASC, id ASC",
    };
    let index = if parsed.sort == Sort::Recent && !order_index.is_empty() {
        format!("INDEXED BY {order_index}")
    } else {
        String::new()
    };
    if parsed.content_filters.is_empty() {
        let candidates = if image_page {
            image_page_candidates(conn, offset, &conditions, &args)?
        } else if plain_image
            && let Some(predicate) = &ocr_predicate
            && use_ocr_index(conn, predicate, &args, offset)?
        {
            ocr_page_candidates(predicate)
        } else if parsed.ocr_only {
            // Look up matching rowids directly. Sort only IDs and order keys,
            // then load preview fields for the requested page.
            format!("(SELECT id AS match_id FROM clips NOT INDEXED {where_clause} {order} LIMIT ? OFFSET ?)
                     CROSS JOIN clips ON clips.id=match_id")
        } else {
            // An ordered scan avoids random reads of clipboard bodies for /text.
            format!("clips {index} {where_clause} {order} LIMIT ? OFFSET ?")
        };
        let sql = format!("SELECT {LIST_COLUMNS} FROM {candidates}");
        args.push((page_limit as i64).into());
        args.push((offset as i64).into());
        if !parsed.has_filter() || plain_image {
            let mut stmt = conn.prepare_cached(&sql)?;
            let rows = stmt.query_map(rusqlite::params_from_iter(args), map_clip_row)?;
            return rows.collect();
        }
        let mut stmt = conn.prepare(&sql)?;
        let rows = stmt.query_map(rusqlite::params_from_iter(args), map_clip_row)?;
        return rows.collect();
    }

    // Stream ordered candidates and evaluate deterministic Rust matchers without cloning rejected bodies.
    // For a custom order, sort just row IDs and keys. OFFSET prevents SQLite from
    // flattening the subquery and putting entire clipboard bodies in the sorter.
    let candidates = if parsed.sort == Sort::Recent {
        format!("clips {index} {where_clause} {order}")
    } else {
        format!(
            "(SELECT id AS clip_id FROM clips {where_clause} {order} LIMIT -1 OFFSET 0)
                 CROSS JOIN clips ON clips.id = clip_id"
        )
    };
    let sql = format!("SELECT {LIST_COLUMNS}, content AS match_content FROM {candidates}");
    let mut stmt = conn.prepare(&sql)?;
    let content_index = stmt.column_index("match_content")?;
    let mut rows = stmt.query(rusqlite::params_from_iter(args))?;
    let mut result = Vec::with_capacity(page_limit.min(128));
    let mut skipped = 0usize;
    while let Some(row) = rows.next()? {
        let content = row.get_ref(content_index)?.as_str()?;
        if parsed
            .content_filters
            .iter()
            .all(|&filter| crate::search::matches_content_filter(filter, content))
        {
            if skipped < offset {
                skipped += 1;
                continue;
            }
            result.push(map_clip_row(row)?);
            if result.len() >= page_limit {
                break;
            }
        }
    }
    Ok(result)
}

#[derive(Debug, Serialize)]
pub struct CleanPreview {
    #[serde(flatten)]
    pub summary: CleanSummary,
    pub revision: String,
}

#[derive(Serialize)]
pub struct CleanPage {
    pub rows: Vec<Clip>,
    pub preview: CleanPreview,
}

pub fn clean_page(
    conn: &Connection,
    scope: Scope,
    query: &str,
    limit: usize,
) -> rusqlite::Result<CleanPage> {
    let now = now_ms();
    let preview = review_clean(conn, scope, query, now, None)?;
    let rows = list_at_page(conn, scope, query, now, 0, limit)?;
    Ok(CleanPage { rows, preview })
}

#[cfg(test)]
fn preview_clean(conn: &Connection, scope: Scope, query: &str) -> rusqlite::Result<CleanPreview> {
    review_clean(conn, scope, query, now_ms(), None)
}

/// The review covers all matches, including those beyond the UI's page limit.
/// Only the confirmation pass needs file names and IDs for Rust-only filters.
#[derive(Default)]
struct CleanTargets {
    ids: Vec<i64>,
    files: Vec<String>,
}

fn review_clean(
    conn: &Connection,
    scope: Scope,
    query: &str,
    reference_ms: i64,
    mut targets: Option<&mut CleanTargets>,
) -> rusqlite::Result<CleanPreview> {
    let parsed = crate::search::parse_query(query);
    let mut summary = CleanSummary::default();
    if !parsed.clean || parsed.impossible || !parsed.has_filter() {
        return Ok(CleanPreview {
            summary,
            revision: String::new(),
        });
    }
    let mut revision = Hasher::new();
    match scope {
        Scope::All => revision.update(b"all"),
        Scope::Favorites => revision.update(b"fav"),
        Scope::Group(id) => revision.update(b"grp").update(&id.to_le_bytes()),
    };
    revision
        .update(&(query.len() as u64).to_le_bytes())
        .update(query.as_bytes());
    let QueryFilters {
        predicates: filters,
        args,
        ..
    } = build_query_filters(conn, scope, &parsed, reference_ms)?;
    let where_clause = filters.join(" AND ");
    let check_content = !parsed.content_filters.is_empty();
    // A plain SQL filter needs only the metadata, never a copy of a long text.
    let body = if check_content {
        "content"
    } else {
        "CASE WHEN kind='image' THEN content END"
    };
    let sql = format!(
        "SELECT id, kind, size, updated_at, use_count, hash, ({KEEP_FOREVER} OR {EXTRA_GROUP}), {body}, COALESCE(note,''),
                CASE WHEN kind='image' THEN (SELECT body FROM image_ocr WHERE clip_id=clips.id) END
         FROM clips WHERE {where_clause} ORDER BY id"
    );
    let mut stmt = conn.prepare(&sql)?;
    let mut rows = stmt.query(rusqlite::params_from_iter(args))?;
    while let Some(row) = rows.next()? {
        if check_content {
            let content = row.get_ref(7)?.as_str()?;
            if !parsed
                .content_filters
                .iter()
                .all(|&filter| crate::search::matches_content_filter(filter, content))
            {
                continue;
            }
        }
        let id: i64 = row.get(0)?;
        let image = row.get_ref(1)?.as_str()? == KIND_IMAGE;
        let size: i64 = row.get(2)?;
        let kept: bool = row.get(6)?;
        let hash = row.get_ref(5)?.as_bytes()?;
        let note = row.get_ref(8)?.as_bytes()?;
        // A replacement of equal size, a re-copy, or a protection change
        // must invalidate the old confirmation even when totals still match.
        revision
            .update(&id.to_le_bytes())
            .update(&[image as u8, kept as u8])
            .update(&size.to_le_bytes())
            .update(&row.get::<_, i64>(3)?.to_le_bytes())
            .update(&row.get::<_, i64>(4)?.to_le_bytes())
            .update(&(hash.len() as u64).to_le_bytes())
            .update(hash)
            .update(&(note.len() as u64).to_le_bytes())
            .update(note);
        let ocr = row.get_ref(9)?.as_bytes_or_null()?.unwrap_or_default();
        revision
            .update(&(ocr.len() as u64).to_le_bytes())
            .update(ocr);
        if kept {
            summary.protected_count += 1;
            continue;
        }
        summary.count += 1;
        summary.image_count += usize::from(image);
        summary.total_bytes = summary.total_bytes.saturating_add(size.max(0) as u64);
        if let Some(targets) = targets.as_deref_mut() {
            if check_content {
                targets.ids.push(id);
            }
            if image {
                targets.files.push(row.get(7)?);
            }
        }
    }
    Ok(CleanPreview {
        summary,
        revision: revision.finalize().to_hex().to_string(),
    })
}

/// Recheck and delete inside the same transaction. None asks the user to review
/// again. Never keep a transaction open while the confirmation is on screen.
pub fn clean_matching(
    conn: &Connection,
    scope: Scope,
    query: &str,
    revision: &str,
) -> rusqlite::Result<Option<(CleanOutcome, Vec<String>)>> {
    write_atomic(conn, || {
        let now = now_ms();
        let mut targets = CleanTargets::default();
        let review = review_clean(conn, scope, query, now, Some(&mut targets))?;
        if revision.is_empty() || review.revision != revision {
            return Ok(None);
        }
        let parsed = crate::search::parse_query(query);
        if parsed.content_filters.is_empty() {
            let QueryFilters {
                predicates: mut filters,
                args,
                ..
            } = build_query_filters(conn, scope, &parsed, now)?;
            filters.push(format!("NOT ({KEEP_FOREVER} OR {EXTRA_GROUP})"));
            conn.execute(
                &format!("DELETE FROM clips WHERE {}", filters.join(" AND ")),
                rusqlite::params_from_iter(args),
            )?;
        } else {
            let mut stmt = conn.prepare_cached("DELETE FROM clips WHERE id = ?1")?;
            for id in targets.ids {
                stmt.execute([id])?;
            }
        }
        let summary = review.summary;
        let outcome = CleanOutcome {
            deleted_count: summary.count,
            image_count: summary.image_count,
            freed_bytes: summary.total_bytes,
            protected_count: summary.protected_count,
        };
        Ok(Some((outcome, targets.files)))
    })
}

pub fn source(conn: &Connection, id: i64) -> rusqlite::Result<Option<String>> {
    conn.query_row("SELECT source FROM clips WHERE id=?1", [id], |r| r.get(0))
}

pub fn get(conn: &Connection, id: i64) -> rusqlite::Result<Option<(String, String)>> {
    conn.query_row(
        "SELECT kind, content FROM clips WHERE id = ?1 AND delete_at IS NULL",
        params![id],
        |r| Ok((r.get(0)?, r.get(1)?)),
    )
    .optional()
}

pub fn merge_text(conn: &Connection, ids: &[i64], separator: &str) -> Result<String, String> {
    let mut merged = Vec::new();
    write_texts(
        conn,
        ids,
        separator,
        &mut merged,
        crate::lan_wire::MAX_TEXT_BYTES,
    )?;
    String::from_utf8(merged).map_err(|e| e.to_string())
}

pub fn write_texts(
    conn: &Connection,
    ids: &[i64],
    separator: &str,
    mut output: impl std::io::Write,
    max_bytes: usize,
) -> Result<(), String> {
    if !(2..=LIST_LIMIT as usize).contains(&ids.len()) {
        return Err("请选择 2 至 1000 条文本".into());
    }
    let mut stmt = conn
        .prepare_cached("SELECT content FROM clips WHERE id=?1 AND kind='text'")
        .map_err(|e| e.to_string())?;
    let mut remaining = max_bytes;
    for (index, id) in ids.iter().enumerate() {
        let mut rows = stmt.query([id]).map_err(|e| e.to_string())?;
        let row = rows
            .next()
            .map_err(|e| e.to_string())?
            .ok_or("记录已移除或包含图片，请重新选择文本")?;
        let text = row
            .get_ref(0)
            .map_err(|e| e.to_string())?
            .as_str()
            .map_err(|e| e.to_string())?;
        let prefix = if index == 0 { "" } else { separator };
        if text.contains('\0') || prefix.contains('\0') {
            return Err("合并文本不能含空字符".into());
        }
        remaining = remaining
            .checked_sub(prefix.len() + text.len())
            .ok_or("合并文本不能超过 2 MiB")?;
        output
            .write_all(prefix.as_bytes())
            .and_then(|()| output.write_all(text.as_bytes()))
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

/// Edits a text row in place, preserving its ID, favorite, pin and group.
pub fn edit_text(
    conn: &Connection,
    id: i64,
    text: &str,
    max_bytes: i64,
) -> Result<Vec<String>, String> {
    let row: Option<(String, bool, bool, bool)> = conn
        .query_row(
            "SELECT kind, favorite, pinned, group_id IS NOT NULL FROM clips WHERE id = ?1",
            params![id],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
        )
        .optional()
        .map_err(|e| e.to_string())?;
    match row.as_ref().map(|r| r.0.as_str()) {
        Some(KIND_TEXT) => {}
        Some(_) => return Err("只能编辑文本条目".into()),
        None => return Err("条目不存在".into()),
    }
    let (_, favorite, pinned, grouped) = row.unwrap();
    if max_bytes > 0 && text.len() as i64 > max_bytes && !favorite && !pinned && !grouped {
        return Err("文本超过普通历史容量上限，请先收藏或调高阈值".into());
    }
    let hash = text_hash(text);
    write_atomic(conn, || {
        repair_content_keys(conn)?;
        // Change content first while retaining the old unique hash until duplicate rows are gone.
        conn.execute(
            "UPDATE clips SET content=?2, preview=?3, size=?4, updated_at=?5, content_key=?6 WHERE id=?1",
            params![
                id,
                text,
                preview_of(KIND_TEXT, text),
                text.len() as i64,
                now_ms(),
                &content_key(text)[..]
            ],
        )?;
        merge_equal(conn, id, true)?;
        conn.execute("UPDATE clips SET hash=?2 WHERE id=?1", params![id, hash])?;
        enforce_storage(conn, max_bytes)
    })
    .map_err(|e| e.to_string())
}

pub fn touch(conn: &Connection, id: i64, to_top: bool) -> rusqlite::Result<()> {
    if to_top {
        conn.execute(
            "UPDATE clips SET updated_at = ?2, use_count = use_count + 1 WHERE id = ?1",
            params![id, now_ms()],
        )?;
    } else {
        conn.execute(
            "UPDATE clips SET use_count = use_count + 1 WHERE id = ?1",
            params![id],
        )?;
    }
    Ok(())
}

fn toggle(conn: &Connection, id: i64, flag: &str, stamp: &str) -> rusqlite::Result<bool> {
    conn.execute(
        &format!("UPDATE clips SET {flag} = 1 - {flag}, {stamp} = CASE WHEN {flag} = 0 THEN ?2 ELSE NULL END WHERE id = ?1"),
        params![id, now_ms()],
    )?;
    conn.query_row(
        &format!("SELECT {flag} FROM clips WHERE id = ?1"),
        params![id],
        |r| r.get::<_, i64>(0),
    )
    .map(|v| v != 0)
}

pub fn toggle_favorite(conn: &Connection, id: i64) -> rusqlite::Result<bool> {
    toggle(conn, id, "favorite", "fav_at")
}

pub fn toggle_pinned(conn: &Connection, id: i64) -> rusqlite::Result<bool> {
    toggle(conn, id, "pinned", "pinned_at")
}

pub fn set_group(conn: &Connection, id: i64, group_id: Option<i64>) -> rusqlite::Result<()> {
    write_atomic(conn, || {
        conn.execute("DELETE FROM clip_extra_groups WHERE clip_id=?1", [id])?;
        conn.execute(
            "UPDATE clips SET group_id = ?2 WHERE id = ?1",
            params![id, group_id],
        )?;
        Ok(())
    })
}

pub fn delete(conn: &Connection, id: i64) -> rusqlite::Result<Vec<String>> {
    delete_where(conn, "id = ?1", [id])
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum BatchAction {
    Favorite,
    Unfavorite,
    Pin,
    Unpin,
    Move,
    Delete,
}

pub fn batch_update(
    conn: &Connection,
    ids: &[i64],
    action: BatchAction,
    group_id: Option<i64>,
) -> rusqlite::Result<Option<i64>> {
    if ids.is_empty() || ids.len() > LIST_LIMIT as usize {
        return Err(rusqlite::Error::InvalidQuery);
    }
    write_atomic(conn, || {
        let (sql, value) = match action {
            BatchAction::Favorite => (
                "UPDATE clips SET favorite=1, fav_at=?2 WHERE id=?1",
                Some(now_ms()),
            ),
            BatchAction::Unfavorite => ("UPDATE clips SET favorite=0, fav_at=?2 WHERE id=?1", None),
            BatchAction::Pin => (
                "UPDATE clips SET pinned=1, pinned_at=?2 WHERE id=?1",
                Some(now_ms()),
            ),
            BatchAction::Unpin => ("UPDATE clips SET pinned=0, pinned_at=?2 WHERE id=?1", None),
            BatchAction::Move => {
                if let Some(group) = group_id {
                    conn.query_row(
                        "SELECT 1 FROM clipboard_groups WHERE id=?1",
                        [group],
                        |_| Ok(()),
                    )?;
                }
                ("UPDATE clips SET group_id=?2 WHERE id=?1", group_id)
            }
            BatchAction::Delete => {
                // The deadline also identifies a single undo operation. Windows clock ticks can
                // span several requests, so reserve the first unused millisecond.
                let mut deadline = now_ms() + 5000;
                let mut taken =
                    conn.prepare("SELECT EXISTS(SELECT 1 FROM clips WHERE delete_at=?1)")?;
                while taken.query_row([deadline], |row| row.get::<_, bool>(0))? {
                    deadline += 1;
                }
                (
                    "UPDATE clips SET delete_at=?2 WHERE id=?1 AND delete_at IS NULL",
                    Some(deadline),
                )
            }
        };
        let mut stmt = conn.prepare(sql)?;
        for id in ids {
            if matches!(action, BatchAction::Move) {
                conn.prepare_cached("DELETE FROM clip_extra_groups WHERE clip_id=?1")?
                    .execute([id])?;
            }
            if stmt.execute(params![id, value])? != 1 {
                return Err(rusqlite::Error::QueryReturnedNoRows);
            }
        }
        Ok(if matches!(action, BatchAction::Delete) {
            value
        } else {
            None
        })
    })
}

pub fn undo_delete(conn: &Connection, deadline: i64) -> rusqlite::Result<usize> {
    conn.execute(
        "UPDATE clips SET delete_at=NULL WHERE delete_at=?1 AND delete_at>?2",
        params![deadline, now_ms()],
    )
}

pub fn next_delete(conn: &Connection) -> rusqlite::Result<Option<i64>> {
    conn.query_row(
        "SELECT MIN(delete_at) FROM clips WHERE delete_at IS NOT NULL",
        [],
        |r| r.get(0),
    )
}

pub fn finish_deletes(conn: &Connection, now: i64) -> rusqlite::Result<Vec<String>> {
    // Collect only filenames from the rows actually deleted. A separate
    // kind='image' lookup can scan every image even when nothing is due.
    write_atomic(conn, || {
        let mut stmt = conn.prepare(
            "DELETE FROM clips INDEXED BY idx_delete_at WHERE delete_at <= ?1
             RETURNING CASE WHEN kind='image' THEN content END",
        )?;
        stmt.query_map([now], |row| row.get::<_, Option<String>>(0))?
            .filter_map(Result::transpose)
            .collect()
    })
}

pub fn preview_expiry(conn: &Connection, cutoff: i64) -> rusqlite::Result<CleanSummary> {
    conn.query_row(
        &format!(
            "SELECT COUNT(*),COALESCE(SUM(size),0),COUNT(*) FILTER (WHERE kind='image')
        FROM clips WHERE delete_at IS NULL AND updated_at < ?1 AND NOT {KEEP_FOREVER}"
        ),
        [cutoff],
        |row| {
            Ok(CleanSummary {
                count: row.get::<_, i64>(0)? as usize,
                total_bytes: row.get::<_, i64>(1)?.max(0) as u64,
                image_count: row.get::<_, i64>(2)? as usize,
                protected_count: 0,
            })
        },
    )
}

pub fn set_details(conn: &Connection, id: i64, note: &str, template: bool) -> rusqlite::Result<()> {
    let note = note.trim();
    let updated = conn.execute(
        "UPDATE clips SET note=NULLIF(?2,''), template=?3,
        favorite=CASE WHEN ?3 AND NOT template THEN 1 ELSE favorite END,
        fav_at=CASE WHEN ?3 AND NOT template THEN COALESCE(fav_at,?4) ELSE fav_at END
        WHERE id=?1 AND delete_at IS NULL AND (kind='text' OR NOT ?3)",
        params![id, note, template, now_ms()],
    )?;
    if updated == 0 {
        return Err(rusqlite::Error::QueryReturnedNoRows);
    }
    Ok(())
}

// Reuse the pin timestamp as a rank. Assign distinct values even for pins made in one batch.
pub fn reorder_pins(conn: &Connection, ids: &[i64]) -> rusqlite::Result<()> {
    if ids.len() < 2
        || ids.len() > LIST_LIMIT as usize
        || ids.iter().collect::<HashSet<_>>().len() != ids.len()
    {
        return Err(rusqlite::Error::InvalidQuery);
    }
    write_atomic(conn, || {
        let mut stmt = conn.prepare(&format!(
            "SELECT id FROM clips WHERE pinned=1 AND delete_at IS NULL {ORDER} LIMIT ?1"
        ))?;
        let current = stmt
            .query_map([ids.len() as i64], |r| r.get::<_, i64>(0))?
            .collect::<rusqlite::Result<HashSet<_>>>()?;
        if current.len() != ids.len() || ids.iter().any(|id| !current.contains(id)) {
            return Err(rusqlite::Error::QueryReturnedNoRows);
        }
        let start = now_ms();
        let mut update = conn.prepare("UPDATE clips SET pinned_at=?2 WHERE id=?1")?;
        for (i, id) in ids.iter().enumerate() {
            update.execute(params![id, start - i as i64])?;
        }
        Ok(())
    })
}

pub fn expire(conn: &Connection, cutoff: i64) -> rusqlite::Result<Vec<String>> {
    write_atomic(conn, || {
        delete_where(
            conn,
            &format!("delete_at IS NULL AND updated_at < ?1 AND NOT {KEEP_FOREVER}"),
            [cutoff],
        )
    })
}

/// Clears loose history; the flags extend it to pinned/grouped, or wipe everything.
pub fn clear_data(
    conn: &Connection,
    include_pinned: bool,
    include_grouped: bool,
    include_all: bool,
) -> rusqlite::Result<Vec<String>> {
    if include_all {
        return delete_where(conn, "1 = 1", []);
    }
    // Favorites survive every option except "all".
    let mut parts = vec![format!("NOT {KEEP_FOREVER}")];
    if include_pinned {
        parts.push("(pinned = 1 AND favorite = 0)".into());
    }
    if include_grouped {
        parts.push("(group_id IS NOT NULL AND favorite = 0)".into());
    }
    let cond = format!("({})", parts.join(" OR "));
    delete_where(conn, &cond, [])
}

pub fn list_groups(conn: &Connection) -> rusqlite::Result<Vec<Group>> {
    let mut stmt =
        conn.prepare("SELECT id, name, sort_order FROM clipboard_groups ORDER BY sort_order, id")?;
    stmt.query_map([], |r| {
        Ok(Group {
            id: r.get(0)?,
            name: r.get(1)?,
            sort_order: r.get(2)?,
        })
    })?
    .collect()
}

pub fn create_group(conn: &Connection, name: &str) -> rusqlite::Result<Group> {
    let next: i64 = conn.query_row(
        "SELECT COALESCE(MAX(sort_order), -1) + 1 FROM clipboard_groups",
        [],
        |r| r.get(0),
    )?;
    conn.execute(
        "INSERT INTO clipboard_groups (name, sort_order, created_at) VALUES (?1, ?2, ?3)",
        params![name, next, now_ms()],
    )?;
    Ok(Group {
        id: conn.last_insert_rowid(),
        name: name.to_string(),
        sort_order: next,
    })
}

pub fn rename_group(conn: &Connection, id: i64, name: &str) -> rusqlite::Result<()> {
    conn.execute(
        "UPDATE clipboard_groups SET name = ?2 WHERE id = ?1",
        params![id, name],
    )?;
    Ok(())
}

/// Removes a group; its clips are deleted (when delete_items) or returned to loose history.
pub fn delete_group(
    conn: &Connection,
    id: i64,
    delete_items: bool,
) -> rusqlite::Result<Vec<String>> {
    write_atomic(conn, || {
        // Promote a remaining membership before removing the primary group.
        // Shared items stay accessible from their other groups.
        conn.execute(
            "UPDATE clips SET group_id=(SELECT MIN(group_id) FROM clip_extra_groups WHERE clip_id=clips.id)
             WHERE group_id=?1 AND id IN (SELECT clip_id FROM clip_extra_groups)", [id],
        )?;
        conn.execute(
            "DELETE FROM clip_extra_groups WHERE group_id=?1 OR
             group_id=(SELECT group_id FROM clips WHERE id=clip_id)",
            [id],
        )?;
        let files = if delete_items {
            delete_where(conn, "group_id = ?1", [id])?
        } else {
            conn.execute("UPDATE clips SET group_id = NULL WHERE group_id = ?1", [id])?;
            Vec::new()
        };
        conn.execute("DELETE FROM clipboard_groups WHERE id = ?1", [id])?;
        Ok(files)
    })
}

pub fn reorder_groups(conn: &Connection, ids: &[i64]) -> rusqlite::Result<()> {
    let tx = conn.unchecked_transaction()?;
    for (order, id) in ids.iter().enumerate() {
        tx.execute(
            "UPDATE clipboard_groups SET sort_order = ?2 WHERE id = ?1",
            params![id, order as i64],
        )?;
    }
    tx.commit()
}

/// Export freezes the upper ID bound, then visits at most 128 IDs per batch.
pub fn last_clip_id(conn: &Connection) -> rusqlite::Result<i64> {
    conn.query_row("SELECT COALESCE(MAX(id), 0) FROM clips", [], |r| r.get(0))
}

/// Count backup rows that already have the same content hash in the local database.
/// The hashes are streamed so preview memory remains independent of backup size.
pub fn hash_exists(conn: &Connection, hash: &str) -> rusqlite::Result<bool> {
    conn.prepare_cached("SELECT EXISTS(SELECT 1 FROM clips WHERE hash=?1)")?
        .query_row([hash], |row| row.get(0))
}

#[cfg(test)]
fn count_existing_hashes(
    conn: &Connection,
    hashes: impl IntoIterator<Item = String>,
) -> rusqlite::Result<usize> {
    let mut statement = conn.prepare_cached("SELECT EXISTS(SELECT 1 FROM clips WHERE hash=?1)")?;
    let mut count = 0;
    for hash in hashes {
        count += statement.query_row([hash], |row| row.get::<_, bool>(0))? as usize;
    }
    Ok(count)
}

pub fn clip_id_batch(conn: &Connection, after: i64, last: i64) -> rusqlite::Result<Vec<i64>> {
    let mut stmt =
        conn.prepare("SELECT id FROM clips WHERE id > ?1 AND id <= ?2 AND delete_at IS NULL ORDER BY id LIMIT 128")?;
    stmt.query_map(params![after, last], |r| r.get(0))?
        .collect()
}

pub fn export_one(conn: &Connection, id: i64) -> rusqlite::Result<Option<RawClip>> {
    conn.query_row(
        "SELECT kind, content, hash, width, height, size, favorite, pinned, group_id, created_at, updated_at,
                app_name, source, note, template, use_count, pinned_at,
                (SELECT body FROM image_ocr WHERE clip_id=clips.id)
         FROM clips WHERE id = ?1 AND delete_at IS NULL",
        params![id],
        |r| {
            let ocr_text: Option<String> = r.get(17)?;
            Ok(RawClip {
                kind: r.get(0)?,
                content: r.get(1)?,
                hash: r.get(2)?,
                width: r.get(3)?,
                height: r.get(4)?,
                // RawClip contains the payload size before metadata is attached.
                size: r.get::<_, i64>(5)? - ocr_text.as_ref().map_or(0, String::len) as i64,
                favorite: r.get::<_, i64>(6)? != 0,
                pinned: r.get::<_, i64>(7)? != 0,
                group_id: r.get(8)?,
                created_at: r.get(9)?,
                updated_at: r.get(10)?,
                meta: ClipMeta {
                    app_name: r.get(11)?, source: r.get(12)?, note: r.get(13)?,
                    template: r.get(14)?, use_count: r.get(15)?, pinned_at: r.get(16)?,
                    ocr_text,
                },
            })
        },
    )
    .optional()
}

/// Inserts an imported row, preserving timestamps and flags; merges onto an existing hash.
pub fn import_clip(conn: &Connection, c: &RawClip) -> rusqlite::Result<()> {
    c.meta
        .validate_ocr(&c.kind)
        .map_err(|_| rusqlite::Error::InvalidQuery)?;
    let stamp = now_ms();
    let fav_at = c.favorite.then_some(stamp);
    let pinned_at = c.pinned.then_some(c.meta.pinned_at.unwrap_or(stamp));
    conn.prepare_cached(
        "INSERT INTO clips (kind, content, preview, hash, width, height, size, favorite, fav_at, pinned, pinned_at, group_id, created_at, updated_at, content_key,
            app_name,source,note,template,use_count)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11, ?12, ?13, ?14, ?15, ?16, ?17, ?18, ?19, ?20)
         ON CONFLICT(hash) DO UPDATE SET
             favorite = MAX(favorite, excluded.favorite),
             fav_at = COALESCE(fav_at, excluded.fav_at),
             pinned = MAX(pinned, excluded.pinned),
             pinned_at = COALESCE(pinned_at, excluded.pinned_at),
             group_id = COALESCE(group_id, excluded.group_id),
             delete_at = NULL,
             app_name = COALESCE(app_name, excluded.app_name),
             source = COALESCE(source, excluded.source),
             note = COALESCE(note, excluded.note),
             use_count = MAX(use_count, excluded.use_count),
             updated_at = MAX(updated_at, excluded.updated_at)",
    )?.execute(
        params![
            c.kind, c.content, preview_of(&c.kind, &c.content), c.hash, c.width, c.height, c.size,
            c.favorite as i64, fav_at, c.pinned as i64, pinned_at, c.group_id, c.created_at, c.updated_at, &content_key(&c.content)[..],
            c.meta.app_name, c.meta.source, c.meta.note, c.kind == KIND_TEXT && c.meta.template, c.meta.use_count.clamp(1, i64::from(u32::MAX))
        ],
    )?;
    if let Some(text) = &c.meta.ocr_text {
        conn.execute(
            "INSERT OR IGNORE INTO image_ocr(clip_id,body)
             SELECT id,?2 FROM clips WHERE hash=?1 AND kind='image' AND content=?3",
            params![c.hash, text, c.content],
        )?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn assert_totals(conn: &Connection) {
        let expected = conn
            .query_row(
                &format!(
                    "SELECT COALESCE(SUM(CASE WHEN {KEEP_FOREVER} THEN 0 ELSE size END),0),
                    COALESCE(SUM(CASE WHEN {KEEP_FOREVER} THEN size ELSE 0 END),0) FROM clips"
                ),
                [],
                |row| {
                    Ok(StorageUsage {
                        ordinary_bytes: row.get(0)?,
                        protected_bytes: row.get(1)?,
                    })
                },
            )
            .unwrap();
        assert_eq!(storage_usage(conn).unwrap(), expected);
    }

    #[test]
    fn incremental_totals_match_full_scan_through_mutations_and_rollback() {
        let conn = mem();
        let group = create_group(&conn, "kept").unwrap();
        let mut seed = 17u64;
        for step in 0..300 {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
            let text = format!("entry {} 中😀", (seed >> 32) % 40);
            let id = add(&conn, &text, text.len() as i64);
            match step % 9 {
                0 => {
                    toggle_favorite(&conn, id).unwrap();
                }
                1 => {
                    toggle_pinned(&conn, id).unwrap();
                }
                2 => {
                    set_group(&conn, id, Some(group.id)).unwrap();
                }
                3 => {
                    set_group(&conn, id, None).unwrap();
                }
                4 => {
                    edit_text(&conn, id, &format!("edited {step}"), 0).unwrap();
                }
                5 => {
                    delete(&conn, id).unwrap();
                }
                6 => {
                    enforce_storage(&conn, 200).unwrap();
                }
                7 => {
                    let before = storage_usage(&conn).unwrap();
                    {
                        let tx = conn.unchecked_transaction().unwrap();
                        clear_data(&tx, true, true, true).unwrap();
                        add(&tx, "rolled back", 11);
                        assert_totals(&tx);
                    }
                    assert_eq!(storage_usage(&conn).unwrap(), before);
                }
                _ => {
                    clear_data(&conn, false, false, false).unwrap();
                }
            }
            assert_totals(&conn);
        }
        delete_group(&conn, group.id, false).unwrap();
        assert_totals(&conn);
        let text = "x".repeat(300);
        let before = storage_usage(&conn).unwrap();
        assert!(
            upsert(
                &conn,
                &NewClip {
                    kind: KIND_TEXT,
                    content: &text,
                    hash: &text_hash(&text),
                    width: None,
                    height: None,
                    size: 300,
                    source: None,
                    app_name: None,
                },
                100
            )
            .is_err()
        );
        assert_eq!(storage_usage(&conn).unwrap(), before);
        assert_totals(&conn);
    }

    #[test]
    fn indexed_match_still_compares_exact_content_on_digest_collision() {
        let conn = mem();
        let prefix = "同样的预览😀".repeat(100);
        let first = format!("{prefix}one");
        let second = format!("{prefix}two");
        let a = add(&conn, &first, first.len() as i64);
        let b = add(&conn, &second, second.len() as i64);
        // Deliberately manufacture a hash collision: equality must still use the entire body.
        conn.execute(
            "UPDATE clips SET content_key=?1 WHERE id=?2",
            params![&content_key(&first)[..], b],
        )
        .unwrap();
        deduplicate(&conn).unwrap();
        assert_eq!(add(&conn, &first, first.len() as i64), a);
        assert_eq!(get(&conn, b).unwrap().unwrap().1, second);
        assert_eq!(list(&conn, Scope::All, "").unwrap().len(), 2);
        // Raw legacy edits invalidate their old lookup key and are repaired before matching.
        conn.execute("UPDATE clips SET content=?1 WHERE id=?2", params![first, b])
            .unwrap();
        deduplicate(&conn).unwrap();
        assert_eq!(list(&conn, Scope::All, "").unwrap().len(), 1);
        assert_totals(&conn);
    }

    #[test]
    fn v3_upgrade_is_atomic_and_preserves_content() {
        let mut conn = Connection::open_in_memory().unwrap();
        {
            let tx = conn.transaction().unwrap();
            migrate_v1(&tx).unwrap();
            migrate_v2(&tx).unwrap();
            migrate_v3(&tx).unwrap();
            tx.execute("INSERT INTO clips(kind,content,hash,size,created_at,updated_at,favorite) VALUES('text',?1,'legacy',17,1,2,1)", ["中\0文😀"] ).unwrap();
            tx.pragma_update(None, "user_version", 3).unwrap();
            tx.commit().unwrap();
        }
        conn.execute_batch("CREATE TRIGGER fail_key BEFORE UPDATE ON clips BEGIN SELECT RAISE(ABORT,'simulated migration failure'); END;").unwrap();
        assert!(migrate(&mut conn).is_err());
        assert_eq!(
            conn.query_row("PRAGMA user_version", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            3
        );
        assert_eq!(
            conn.query_row(
                "SELECT COUNT(*) FROM pragma_table_info('clips') WHERE name='content_key'",
                [],
                |r| r.get::<_, i64>(0)
            )
            .unwrap(),
            0
        );
        let stored: String = conn
            .query_row("SELECT content FROM clips WHERE id=1", [], |row| row.get(0))
            .unwrap();
        assert_eq!(stored, "中\0文😀");
        conn.execute_batch("DROP TRIGGER fail_key").unwrap();
        migrate(&mut conn).unwrap();
        assert_eq!(get(&conn, 1).unwrap().unwrap().1, "中\0文😀");
        assert_eq!(
            conn.query_row("SELECT content_key FROM clips", [], |r| r
                .get::<_, Vec<u8>>(0))
                .unwrap(),
            content_key("中\0文😀")
        );
        assert_totals(&conn);
        assert!(list(&conn, Scope::Favorites, "中").unwrap()[0].favorite);
        assert!(list(&conn, Scope::Group(99), "中").unwrap().is_empty());
    }

    fn mem() -> Connection {
        let mut conn = Connection::open_in_memory().unwrap();
        migrate(&mut conn).unwrap();
        conn
    }

    #[test]
    fn sqlite_full_preserves_the_original_failure_and_allows_retry() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("history.db");
        let conn = open(&path).unwrap();
        add(&conn, "keep", 4);
        let pages: i64 = conn
            .query_row("PRAGMA page_count", [], |row| row.get(0))
            .unwrap();
        // Exhaust SQLite pages in this fixture only, not space on the host.
        conn.pragma_update(None, "max_page_count", pages).unwrap();
        let text = "x".repeat(512 * 1024);
        let incoming = NewClip {
            kind: KIND_TEXT,
            content: &text,
            hash: &text_hash(&text),
            width: None,
            height: None,
            size: text.len() as i64,
            source: None,
            app_name: None,
        };
        let error = upsert(&conn, &incoming, 0).unwrap_err();
        assert_eq!(
            error.sqlite_error_code(),
            Some(rusqlite::ErrorCode::DiskFull),
            "{error}"
        );
        assert!(conn.is_autocommit());
        assert_eq!(texts(&conn), vec!["keep"]);
        assert_totals(&conn);
        conn.pragma_update(None, "max_page_count", pages + 2048)
            .unwrap();
        upsert(&conn, &incoming, 0).unwrap();
        drop(conn);
        let reopened = open(&path).unwrap();
        assert_eq!(texts(&reopened).len(), 2);
        assert_totals(&reopened);
    }

    #[test]
    fn rejected_incoming_item_rolls_back_quota_trimming_and_preserves_history() {
        let conn = mem();
        let original = add(&conn, "keep", 4);
        let text = "x".repeat(1_500_000);
        let clip = NewClip {
            kind: KIND_TEXT,
            content: &text,
            hash: &text_hash(&text),
            width: None,
            height: None,
            size: text.len() as i64,
            source: Some("局域网"),
            app_name: None,
        };
        assert!(
            upsert(&conn, &clip, 1024 * 1024)
                .unwrap_err()
                .to_string()
                .contains("未保存")
        );
        assert_eq!(texts(&conn), vec!["keep"]);
        assert!(get(&conn, original).unwrap().is_some());
        upsert(&conn, &clip, 0).unwrap();
        let id = last_clip_id(&conn).unwrap();
        toggle_favorite(&conn, id).unwrap();
        // A previously protected item remains valid even when larger than the ordinary quota.
        upsert(&conn, &clip, 1024 * 1024).unwrap();
        assert_eq!(get(&conn, id).unwrap().unwrap().1, text);
    }

    #[test]
    fn export_batches_exclude_later_inserts_and_survive_deletions() {
        let conn = mem();
        for i in 0..300 {
            add(&conn, &format!("item {i}"), 10);
        }
        let last = last_clip_id(&conn).unwrap();
        let first = clip_id_batch(&conn, 0, last).unwrap();
        assert_eq!(first.len(), 128);
        add(&conn, "arrived after snapshot", 10);
        delete(&conn, 150).unwrap();
        let mut after = *first.last().unwrap();
        let mut count = first.len();
        loop {
            let batch = clip_id_batch(&conn, after, last).unwrap();
            if batch.is_empty() {
                break;
            }
            assert!(batch.len() <= 128);
            assert!(batch.iter().all(|id| *id > after && *id <= last));
            count += batch.len();
            after = *batch.last().unwrap();
        }
        assert_eq!(count, 299);
    }

    #[test]
    fn refuses_newer_schema_without_changing_data() {
        let mut conn = Connection::open_in_memory().unwrap();
        conn.execute_batch("CREATE TABLE sentinel(value TEXT); INSERT INTO sentinel VALUES ('keep'); PRAGMA user_version = 99;").unwrap();
        assert!(migrate(&mut conn).is_err());
        let version: i64 = conn
            .query_row("PRAGMA user_version", [], |r| r.get(0))
            .unwrap();
        let value: String = conn
            .query_row("SELECT value FROM sentinel", [], |r| r.get(0))
            .unwrap();
        assert_eq!(version, 99);
        assert_eq!(value, "keep");
    }

    fn add(conn: &Connection, text: &str, size: i64) -> i64 {
        let hash = text_hash(text);
        let clip = NewClip {
            kind: KIND_TEXT,
            content: text,
            hash: &hash,
            width: None,
            height: None,
            size,
            source: None,
            app_name: None,
        };
        upsert(conn, &clip, 0).unwrap();
        conn.query_row("SELECT id FROM clips WHERE hash = ?1", [&hash], |r| {
            r.get(0)
        })
        .unwrap()
    }

    #[test]
    fn backup_preview_counts_existing_rows_including_pending_deletes() {
        let conn = mem();
        add(&conn, "same", 4);
        add(&conn, "other", 5);
        let same = text_hash("same");
        let other = text_hash("other");
        let missing = text_hash("missing");
        assert_eq!(
            count_existing_hashes(&conn, [same.clone(), other.clone(), missing]).unwrap(),
            2
        );
        let id: i64 = conn
            .query_row("SELECT id FROM clips WHERE hash=?1", [&same], |row| {
                row.get(0)
            })
            .unwrap();
        batch_update(&conn, &[id], BatchAction::Delete, None).unwrap();
        assert_eq!(count_existing_hashes(&conn, [same]).unwrap(), 1);
    }

    #[test]
    fn recognises_only_a_single_complete_hex_colour() {
        for (text, color) in [
            ("#fff", "#fff"),
            ("#AbCd", "#AbCd"),
            ("#2563eb", "#2563eb"),
            ("#AaBbCcDD", "#AaBbCcDD"),
            (" \t#123456\r\n", "#123456"),
            ("\u{3000}#123\u{3000}", "#123"),
        ] {
            assert_eq!(hex_color(text).as_deref(), Some(color), "{text:?}");
        }
        for text in [
            "",
            "#",
            "#12",
            "#12345",
            "#1234567",
            "#123456789",
            "#12x",
            "#ＦＦＦ",
            "FFFFFF",
            "0xFFFFFF",
            "color: #fff",
            "#fff #000",
            "#fff\n#000",
            "https://example.com/#fff",
        ] {
            assert_eq!(hex_color(text), None, "{text:?}");
        }
    }

    #[test]
    fn using_an_item_moves_it_to_the_top_only_when_asked() {
        let conn = mem();
        let order = |conn: &Connection| -> Vec<i64> {
            list(conn, Scope::All, "")
                .unwrap()
                .iter()
                .map(|c| c.id)
                .collect()
        };
        let oldest = add(&conn, "姓名", 6);
        std::thread::sleep(std::time::Duration::from_millis(2));
        let newest = add(&conn, "电话", 6);
        assert_eq!(order(&conn), [newest, oldest]);

        // Pinned window: pasting keeps the list still.
        touch(&conn, oldest, false).unwrap();
        assert_eq!(order(&conn), [newest, oldest]);

        std::thread::sleep(std::time::Duration::from_millis(2));
        touch(&conn, oldest, true).unwrap();
        assert_eq!(order(&conn), [oldest, newest]);

        let uses: i64 = conn
            .query_row("SELECT use_count FROM clips WHERE id = ?1", [oldest], |r| {
                r.get(0)
            })
            .unwrap();
        assert_eq!(uses, 3);
    }

    fn texts(conn: &Connection) -> Vec<String> {
        let mut stmt = conn
            .prepare("SELECT content FROM clips ORDER BY id")
            .unwrap();
        stmt.query_map([], |r| r.get(0))
            .unwrap()
            .map(|r| r.unwrap())
            .collect()
    }

    #[test]
    fn migrates_v0_rows_to_latest() {
        let mut conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE clips (id INTEGER PRIMARY KEY AUTOINCREMENT, content TEXT NOT NULL UNIQUE,
                 favorite INTEGER NOT NULL DEFAULT 0, fav_at INTEGER, created_at INTEGER NOT NULL,
                 updated_at INTEGER NOT NULL, use_count INTEGER NOT NULL DEFAULT 1);
             CREATE INDEX idx_clips_updated ON clips(updated_at DESC);
             INSERT INTO clips (content, favorite, created_at, updated_at) VALUES ('旧数据', 1, 1, 1);",
        )
        .unwrap();
        migrate(&mut conn).unwrap();
        let version: i64 = conn
            .query_row("PRAGMA user_version", [], |r| r.get(0))
            .unwrap();
        assert_eq!(version, SCHEMA_VERSION);
        let (hash, size, fav, preview): (String, i64, i64, String) = conn
            .query_row(
                "SELECT hash, size, favorite, preview FROM clips WHERE content = '旧数据'",
                [],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
            )
            .unwrap();
        assert_eq!(hash, text_hash("旧数据"));
        assert_eq!(size, "旧数据".len() as i64);
        assert_eq!(fav, 1);
        assert_eq!(preview, "旧数据");
    }

    #[test]
    fn list_uses_stored_preview_and_flags_truncation() {
        let conn = mem();
        let long: String = "字".repeat(PREVIEW_CHARS + 50);
        add(&conn, &long, long.len() as i64);
        add(&conn, "short", 5);
        let clips = list(&conn, Scope::All, "").unwrap();
        let long_clip = clips.iter().find(|c| c.size == long.len() as i64).unwrap();
        assert_eq!(long_clip.preview.chars().count(), PREVIEW_CHARS);
        assert!(long_clip.truncated);
        assert!(
            !clips
                .iter()
                .find(|c| c.preview == "short")
                .unwrap()
                .truncated
        );
        // Search still matches text beyond the preview.
        let tail_hit = list(&conn, Scope::All, &"字".repeat(PREVIEW_CHARS + 10)).unwrap();
        assert_eq!(tail_hit.len(), 1);
    }

    #[test]
    fn edit_text_preserves_identity_and_merges_duplicates() {
        let conn = mem();
        let id = add(&conn, "first", 5);
        let other = add(&conn, "already here", 12);
        toggle_favorite(&conn, id).unwrap();
        toggle_pinned(&conn, id).unwrap();
        let group = create_group(&conn, "常用").unwrap();
        set_group(&conn, id, Some(group.id)).unwrap();
        let long = "新内容".repeat(PREVIEW_CHARS);
        edit_text(&conn, id, &long, 0).unwrap();
        let row = list(&conn, Scope::Group(group.id), "").unwrap().remove(0);
        assert_eq!(row.id, id);
        assert!(row.favorite && row.pinned && row.truncated);
        assert_eq!(row.preview.chars().count(), PREVIEW_CHARS);
        assert_eq!(get(&conn, id).unwrap().unwrap().1, long);
        edit_text(&conn, id, "already here", 0).unwrap();
        assert!(get(&conn, other).unwrap().is_none());
        assert_eq!(get(&conn, id).unwrap().unwrap().1, "already here");
    }

    #[test]
    fn editing_text_reports_trimmed_image_files() {
        let conn = mem();
        upsert(
            &conn,
            &NewClip {
                kind: KIND_IMAGE,
                content: "old.png",
                hash: "image-old",
                width: Some(1),
                height: Some(1),
                size: 50,
                source: None,
                app_name: None,
            },
            0,
        )
        .unwrap();
        let id = add(&conn, "small", 5);
        let removed = edit_text(&conn, id, &"x".repeat(100), 120).unwrap();
        assert_eq!(removed, vec!["old.png"]);
        assert_eq!(get(&conn, id).unwrap().unwrap().1.len(), 100);
        assert!(!is_file_referenced(&conn, "old.png").unwrap());
        assert!(edit_text(&conn, id, &"y".repeat(121), 120).is_err());
    }

    #[test]
    fn storage_limit_trims_oldest_loose_items_only() {
        let conn = mem();
        let fav = add(&conn, "fav", 100);
        toggle_favorite(&conn, fav).unwrap();
        add(&conn, "a", 10);
        add(&conn, "b", 10);
        add(&conn, "c", 10);
        // Loose total 30 > 25: only the oldest loose one ("a") goes; the 100-byte favorite isn't counted.
        enforce_storage(&conn, 25).unwrap();
        assert_eq!(texts(&conn), vec!["fav", "b", "c"]);
        // 0 means unlimited.
        add(&conn, "d", 1_000_000);
        enforce_storage(&conn, 0).unwrap();
        assert_eq!(texts(&conn).len(), 4);
    }

    #[test]
    fn storage_usage_matches_the_cleanup_boundary() {
        let conn = mem();
        assert_eq!(
            storage_usage(&conn).unwrap(),
            StorageUsage {
                ordinary_bytes: 0,
                protected_bytes: 0,
            }
        );

        add(&conn, "loose", 10);
        let favorite = add(&conn, "favorite", 20);
        toggle_favorite(&conn, favorite).unwrap();
        let pinned = add(&conn, "pinned", 30);
        toggle_pinned(&conn, pinned).unwrap();
        let grouped = add(&conn, "grouped", 40);
        let group = create_group(&conn, "work").unwrap();
        set_group(&conn, grouped, Some(group.id)).unwrap();
        upsert(
            &conn,
            &NewClip {
                kind: KIND_IMAGE,
                content: "loose.png",
                hash: "loose-image",
                width: Some(1),
                height: Some(1),
                size: 50,
                source: None,
                app_name: None,
            },
            0,
        )
        .unwrap();

        assert_eq!(
            storage_usage(&conn).unwrap(),
            StorageUsage {
                ordinary_bytes: 60,
                protected_bytes: 90,
            }
        );
        enforce_storage(&conn, 55).unwrap();
        assert_eq!(
            storage_usage(&conn).unwrap(),
            StorageUsage {
                ordinary_bytes: 50,
                protected_bytes: 90,
            }
        );
    }

    #[test]
    fn storage_trim_reports_image_files() {
        let conn = mem();
        let clip = NewClip {
            kind: KIND_IMAGE,
            content: "abc.png",
            hash: "abc",
            width: Some(1),
            height: Some(1),
            size: 50,
            source: None,
            app_name: None,
        };
        upsert(&conn, &clip, 0).unwrap();
        add(&conn, "newer", 10);
        assert_eq!(enforce_storage(&conn, 20).unwrap(), vec!["abc.png"]);
        assert!(!is_file_referenced(&conn, "abc.png").unwrap());
    }

    #[test]
    fn clear_data_respects_each_option() {
        let setup = || {
            let conn = mem();
            add(&conn, "loose", 1);
            let p = add(&conn, "pinned", 1);
            toggle_pinned(&conn, p).unwrap();
            let pf = add(&conn, "pinned+fav", 1);
            toggle_pinned(&conn, pf).unwrap();
            toggle_favorite(&conn, pf).unwrap();
            let g = create_group(&conn, "工作").unwrap();
            let gi = add(&conn, "grouped", 1);
            set_group(&conn, gi, Some(g.id)).unwrap();
            let f = add(&conn, "fav", 1);
            toggle_favorite(&conn, f).unwrap();
            conn
        };

        let conn = setup();
        clear_data(&conn, false, false, false).unwrap();
        assert_eq!(texts(&conn), vec!["pinned", "pinned+fav", "grouped", "fav"]);

        let conn = setup();
        clear_data(&conn, true, false, false).unwrap();
        assert_eq!(texts(&conn), vec!["pinned+fav", "grouped", "fav"]);

        let conn = setup();
        clear_data(&conn, true, true, false).unwrap();
        assert_eq!(texts(&conn), vec!["pinned+fav", "fav"]);

        let conn = setup();
        clear_data(&conn, false, false, true).unwrap();
        assert!(texts(&conn).is_empty());
    }

    #[test]
    fn groups_reorder_and_delete_returns_items_to_history() {
        let conn = mem();
        let a = create_group(&conn, "A").unwrap();
        let b = create_group(&conn, "B").unwrap();
        reorder_groups(&conn, &[b.id, a.id]).unwrap();
        let names: Vec<String> = list_groups(&conn)
            .unwrap()
            .into_iter()
            .map(|g| g.name)
            .collect();
        assert_eq!(names, vec!["B", "A"]);

        let id = add(&conn, "in-a", 1);
        set_group(&conn, id, Some(a.id)).unwrap();
        assert_eq!(list(&conn, Scope::Group(a.id), "").unwrap().len(), 1);

        delete_group(&conn, a.id, false).unwrap();
        let gid: Option<i64> = conn
            .query_row("SELECT group_id FROM clips WHERE id = ?1", [id], |r| {
                r.get(0)
            })
            .unwrap();
        assert_eq!(gid, None);
        assert_eq!(list_groups(&conn).unwrap().len(), 1);
    }

    #[test]
    fn import_merges_flags_onto_existing_item() {
        let conn = mem();
        add(&conn, "same", 4);
        let raw = RawClip {
            meta: ClipMeta::default(),
            kind: KIND_TEXT.into(),
            content: "same".into(),
            hash: text_hash("same"),
            width: None,
            height: None,
            size: 4,
            favorite: true,
            pinned: false,
            group_id: None,
            created_at: 1,
            updated_at: 1,
        };
        import_clip(&conn, &raw).unwrap();
        let (count, fav): (i64, i64) = conn
            .query_row("SELECT COUNT(*), MAX(favorite) FROM clips", [], |r| {
                Ok((r.get(0)?, r.get(1)?))
            })
            .unwrap();
        assert_eq!((count, fav), (1, 1));
    }

    #[test]
    fn deduplicate_merges_legacy_rows_and_keeps_newest() {
        let conn = mem();
        conn.execute(
            "INSERT INTO clips (kind, content, preview, hash, favorite, fav_at, pinned, pinned_at,
             group_id, created_at, updated_at, use_count, size)
             VALUES ('text','same','same','legacy-a',1,10,0,NULL,NULL,1,10,2,4)",
            [],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO clips (kind, content, preview, hash, favorite, fav_at, pinned, pinned_at,
             group_id, created_at, updated_at, use_count, size)
             VALUES ('text','same','same','legacy-b',0,NULL,1,20,NULL,2,20,3,4)",
            [],
        )
        .unwrap();
        let removed = deduplicate(&conn).unwrap();
        assert!(removed.is_empty());
        let rows = list(&conn, Scope::All, "").unwrap();
        assert_eq!(rows.len(), 1);
        assert!(rows[0].favorite && rows[0].pinned);
        assert_eq!(rows[0].updated_at, 20);
        assert_eq!(rows[0].id, 2);
        assert_eq!(rows[0].size, 4);
        let uses: i64 = conn
            .query_row("SELECT use_count FROM clips", [], |r| r.get(0))
            .unwrap();
        assert_eq!(uses, 5);
    }

    #[test]
    fn deduplication_composes_with_import_transaction_and_rollback() {
        let mut conn = mem();
        let id = add(&conn, "original", 8);
        {
            let tx = conn.transaction().unwrap();
            tx.execute("INSERT INTO clips(kind,content,hash,size,created_at,updated_at,favorite) VALUES('text','original','old-hash',8,1,2,1)", []).unwrap();
            deduplicate(&tx).unwrap();
            assert_eq!(list(&tx, Scope::All, "").unwrap().len(), 1);
            assert!(list(&tx, Scope::All, "").unwrap()[0].favorite);
            // Dropping the import transaction restores both the deletion and merged flags.
        }
        assert_eq!(list(&conn, Scope::All, "").unwrap().len(), 1);
        assert_eq!(list(&conn, Scope::All, "").unwrap()[0].id, id);
        assert!(!list(&conn, Scope::All, "").unwrap()[0].favorite);
    }

    #[test]
    fn save_reconciles_hash_when_future_dated_legacy_row_survives() {
        let conn = mem();
        conn.execute("INSERT INTO clips(kind,content,hash,size,created_at,updated_at,pinned,pinned_at) VALUES('text','same','old-hash',4,1,9999999999999,1,20)", []).unwrap();
        let old = conn.last_insert_rowid();
        assert_eq!(add(&conn, "same", 4), old);
        assert_eq!(add(&conn, "same", 4), old);
        let rows = list(&conn, Scope::All, "").unwrap();
        assert_eq!(rows.len(), 1);
        assert!(rows[0].pinned);
        assert_eq!(
            conn.query_row("SELECT pinned_at FROM clips", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            20
        );
    }

    #[test]
    fn failed_edit_merge_rolls_back_content_flags_and_deletion() {
        let conn = mem();
        let id = add(&conn, "original", 8);
        let duplicate = add(&conn, "target", 6);
        toggle_favorite(&conn, duplicate).unwrap();
        conn.execute_batch("CREATE TRIGGER fail_merge BEFORE DELETE ON clips BEGIN SELECT RAISE(ABORT,'simulated failure'); END;").unwrap();
        assert!(edit_text(&conn, id, "target", 0).is_err());
        assert_eq!(get(&conn, id).unwrap().unwrap().1, "original");
        assert_eq!(get(&conn, duplicate).unwrap().unwrap().1, "target");
        assert!(!list(&conn, Scope::All, "original").unwrap()[0].favorite);
        assert_eq!(
            conn.query_row("SELECT hash FROM clips WHERE id=?1", [id], |r| r
                .get::<_, String>(0))
                .unwrap(),
            text_hash("original")
        );
    }

    #[test]
    fn startup_repair_handles_many_groups_and_preserves_exact_content() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("history.db");
        let conn = open(&path).unwrap();
        for index in 0..70 {
            let text = format!("duplicate {index}");
            add(&conn, &text, text.len() as i64);
            conn.execute("INSERT INTO clips(kind,content,hash,size,created_at,updated_at) VALUES('text',?1,?2,10,1,2)", params![text, format!("legacy-{index}")]).unwrap();
        }
        let prefix = "x".repeat(400);
        for text in [
            format!("{prefix}a"),
            format!("{prefix}b"),
            " A ".into(),
            "a".into(),
            "A".into(),
        ] {
            add(&conn, &text, text.len() as i64);
        }
        drop(conn);
        let repaired = open(&path).unwrap();
        assert_eq!(list(&repaired, Scope::All, "").unwrap().len(), 75);
        deduplicate(&repaired).unwrap();
        assert_eq!(list(&repaired, Scope::All, "").unwrap().len(), 75);
    }

    #[test]
    fn duplicate_image_rows_retain_shared_file_reference_and_flags() {
        let conn = mem();
        conn.execute_batch("INSERT INTO clips(kind,content,hash,size,created_at,updated_at,favorite) VALUES('image','same.png','legacy-image-a',50,1,10,1);
            INSERT INTO clips(kind,content,hash,size,created_at,updated_at,pinned) VALUES('image','same.png','legacy-image-b',50,2,20,1);
            INSERT INTO clips(kind,content,hash,size,created_at,updated_at) VALUES('text','same.png','text-hash',8,3,30);").unwrap();
        conn.execute("INSERT INTO image_ocr VALUES(1,'receipt')", [])
            .unwrap();
        assert!(deduplicate(&conn).unwrap().is_empty());
        assert!(is_file_referenced(&conn, "same.png").unwrap());
        let images: Vec<_> = list(&conn, Scope::All, "")
            .unwrap()
            .into_iter()
            .filter(|r| r.kind == KIND_IMAGE)
            .collect();
        assert_eq!(images.len(), 1);
        assert!(images[0].favorite && images[0].pinned && images[0].has_ocr);
        assert_eq!(list(&conn, Scope::All, "/ocr receipt").unwrap()[0].id, 2);
        assert_eq!(
            storage_usage(&conn).unwrap(),
            StorageUsage {
                ordinary_bytes: 8,
                protected_bytes: 57
            }
        );
        conn.execute("UPDATE clips SET content='other.png' WHERE id=2", [])
            .unwrap();
        assert!(list(&conn, Scope::All, "/ocr").unwrap().is_empty());
        assert_eq!(storage_usage(&conn).unwrap().protected_bytes, 50);
    }

    #[test]
    fn ocr_is_a_separate_search_field_and_supports_deep_pages() {
        let conn = mem();
        conn.execute_batch(
            "WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<2500)
             INSERT INTO clips(id,kind,content,hash,source,note,favorite,group_id,created_at,updated_at)
             SELECT i,'image',i||'.png','hash-'||i,'旅行.png','报销',1,4,1,3000-i FROM n;
             INSERT INTO image_ocr SELECT id,'车票 50%_A '||id FROM clips;
             INSERT INTO clips(kind,content,hash,source,created_at,updated_at)
             VALUES('image','empty.png','empty','车票',1,0);"
        ).unwrap();
        add(&conn, "车票 50%_A 1", 10);
        let ids = |scope: Scope, query: &str, offset: usize| {
            list_page(&conn, scope, query, offset, 1)
                .unwrap()
                .first()
                .map(|c| c.id)
        };
        for scope in [Scope::All, Scope::Favorites, Scope::Group(4)] {
            assert_eq!(ids(scope, "/ocr 车票", 1000), Some(1001));
            assert_eq!(ids(scope, "/fav /OCR /old 50%_a", 2499), Some(1));
            assert_eq!(ids(scope, "/ocr", 2500), None);
        }
        assert_eq!(ids(Scope::All, "/img 旅行 报销 车票", 0), Some(1));
        assert_eq!(ids(Scope::All, r#"/ocr ="车票 50%_a 2""#, 0), Some(2));
        assert_eq!(ids(Scope::All, "/ocr 车票 -1", 0), Some(2));
        assert_eq!(ids(Scope::All, "/img 车票 -50%", 0), Some(2501));
        for query in [
            "/note 车票",
            "/ocr 报销",
            "/ocr 旅行",
            "/ocr /note",
            "/note /ocr",
            "/text /ocr",
            "/ocr /link",
            "/ocr -车票",
            "/ocr 50%_z",
        ] {
            assert_eq!(ids(Scope::All, query, 0), None, "{query}");
        }
    }

    #[test]
    fn ocr_changes_invalidate_cleanup_even_for_same_length_and_matching_keywords() {
        let conn = mem();
        conn.execute_batch(
            "INSERT INTO clips(kind,content,hash,size,created_at,updated_at,favorite)
             VALUES('image','a.png','a',42,1,1,0),('image','b.png','b',42,1,1,1);
             INSERT INTO image_ocr VALUES (1,'abcd'),(2,'abef');",
        )
        .unwrap();
        for query in ["/img clean", "/ocr ab clean"] {
            let before = preview_clean(&conn, Scope::All, query).unwrap();
            assert_eq!(before.summary.count, 1);
            assert_eq!(before.summary.protected_count, 1);
            conn.execute("UPDATE image_ocr SET body=CASE body WHEN 'abcd' THEN 'abxy' ELSE 'abcd' END WHERE clip_id=1", []).unwrap();
            let after = preview_clean(&conn, Scope::All, query).unwrap();
            assert_eq!(before.summary, after.summary);
            assert!(
                clean_matching(&conn, Scope::All, query, &before.revision)
                    .unwrap()
                    .is_none()
            );
        }
        let (outcome, files) = clean_reviewed(&conn, Scope::All, "/ocr ab clean").unwrap();
        assert_eq!(files, ["a.png"]);
        assert_eq!(outcome.freed_bytes, 46);
        assert_eq!(
            conn.query_row("SELECT count(*) FROM image_ocr", [], |r| r.get::<_, i64>(0))
                .unwrap(),
            1
        );
        assert_eq!(list(&conn, Scope::All, "/ocr").unwrap()[0].id, 2);
        assert_totals(&conn);
    }

    #[test]
    fn status_filters_intersect_scopes_and_keywords_without_writing() {
        let conn = mem();
        conn.execute_batch(
            "INSERT INTO clips(id,kind,content,hash,favorite,group_id,pinned,created_at,updated_at)
             VALUES (1,'text','车票 上海','a',1,7,0,1,1),
                    (2,'text','车票 北京','b',0,7,0,1,2),
                    (3,'text','车票 广州','c',1,NULL,0,1,3),
                    (4,'text','车票 深圳 /grouped','d',0,NULL,1,1,4),
                    (5,'text','酒店 /unfav','e',0,NULL,0,1,5),
                    (6,'text','机票','f',0,NULL,0,1,6);
             INSERT INTO clip_extra_groups VALUES (1,8),(1,9),(6,8);
             PRAGMA query_only=ON;",
        )
        .unwrap();
        let ids = |scope, query: &str| {
            list(&conn, scope, query)
                .unwrap()
                .into_iter()
                .map(|clip| clip.id)
                .collect::<Vec<_>>()
        };
        let all = |query: &str| ids(Scope::All, query);
        assert_eq!(all("/grouped"), [6, 2, 1]);
        assert_eq!(all("/ungrouped"), [4, 5, 3]);
        assert_eq!(all("/fav"), [3, 1]);
        assert_eq!(all("/unfav"), [4, 6, 5, 2]);
        assert_eq!(all("/fav /grouped 车票"), [1]);
        assert_eq!(all("/grouped /unfav 车票"), [2]);
        assert_eq!(all("/ungrouped /fav 车票"), [3]);
        assert_eq!(all("/unfav /ungrouped 车票"), [4]);
        assert_eq!(all(" /STAR /favorite /group　车票 -北京"), [1]);
        assert_eq!(all("/ungroup /UNFAVORITE /pin 车票"), [4]);
        assert_eq!(all("/unfav /text //grouped"), [4]);
        assert_eq!(all("//unfav"), [5]);
        assert_eq!(all("酒店 /unfav"), [5]);
        assert_eq!(ids(Scope::Favorites, "/ungrouped"), [3]);
        assert_eq!(ids(Scope::Group(8), "/grouped /fav"), [1]);
        assert_eq!(ids(Scope::Group(8), "/unfav"), [6]);
        assert!(ids(Scope::Group(7), "/ungrouped").is_empty());
        assert!(ids(Scope::Favorites, "/unfav").is_empty());
        for query in [
            "/fav /unfav",
            "/unfav /star /unfav",
            "/group /ungrouped",
            "/ungroup /grouped",
            "/fav /grouped 北京",
        ] {
            assert!(all(query).is_empty(), "{query}");
        }
        let preview = clean_page(&conn, Scope::All, "/unfav clean", 10).unwrap();
        assert_eq!(preview.preview.summary.protected_count, 3);
        assert_eq!(preview.preview.summary.count, 1);
        assert_eq!(preview.rows[0].id, 5);
        assert_eq!(all(""), [4, 6, 5, 3, 2, 1]);
    }

    #[test]
    fn status_filters_apply_before_page_offsets_including_content_matchers() {
        let conn = mem();
        conn.execute_batch(
            "WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<4012)
             INSERT INTO clips(id,kind,content,hash,favorite,group_id,created_at,updated_at)
             SELECT i,'text','https://example.org/ticket/'||i,'link-'||i,i%2,
                    CASE WHEN i%4<2 THEN 7 END,1,i FROM n;
             UPDATE clips SET delete_at=1 WHERE id=2;
             UPDATE clips SET content='other' WHERE id=6;",
        )
        .unwrap();
        for query in [
            "/unfav /ungrouped /old ticket",
            "/old /ungrouped /link /unfav ticket",
        ] {
            let page = |offset, limit| {
                list_page(&conn, Scope::All, query, offset, limit)
                    .unwrap()
                    .into_iter()
                    .map(|clip| clip.id)
                    .collect::<Vec<_>>()
            };
            assert_eq!(page(0, 2), [10, 14]);
            assert_eq!(page(998, 2), [4002, 4006]);
            assert_eq!(page(1000, 2), [4010]);
            assert!(page(1001, 2).is_empty());
        }
    }

    #[test]
    fn slash_commands_filter_metadata_content_and_combinations() {
        let conn = mem();
        let img1 = {
            let clip = NewClip {
                kind: KIND_IMAGE,
                content: "shot1.png",
                hash: "img-shot1",
                width: Some(100),
                height: Some(80),
                size: 500,
                source: Some("微信截图_2026.png"),
                app_name: None,
            };
            upsert(&conn, &clip, 0).unwrap();
            conn.query_row("SELECT id FROM clips WHERE hash = 'img-shot1'", [], |r| {
                r.get::<_, i64>(0)
            })
            .unwrap()
        };
        let _img2 = {
            let clip = NewClip {
                kind: KIND_IMAGE,
                content: "shot2.png",
                hash: "img-shot2",
                width: Some(200),
                height: Some(120),
                size: 800,
                source: Some("diagram.png"),
                app_name: None,
            };
            upsert(&conn, &clip, 0).unwrap();
            conn.query_row("SELECT id FROM clips WHERE hash = 'img-shot2'", [], |r| {
                r.get::<_, i64>(0)
            })
            .unwrap()
        };

        let key_openai = add(&conn, concat!("sk-proj-", "abcDEF1234567890"), 24);
        let key_anthropic = add(&conn, concat!("sk-ant-", "api03-abcdef1234567890"), 29);
        let link_gh = add(&conn, "https://github.com/BevalZ/clipkeep", 36);
        let link_docs = add(&conn, "https://example.com/docs", 24);
        let git_cmd = add(&conn, "git rebase -i main", 18);
        let git_ssh = add(&conn, "git@github.com:BevalZ/clipkeep.git", 34);
        let ip_lan = add(&conn, "192.168.1.50:45788", 18);
        let cmd_docker = add(&conn, "docker compose up -d", 20);
        let json_cfg = add(&conn, r#"{"host":"127.0.0.1","port":8080}"#, 32);
        let win_path = add(&conn, r"C:\Users\alice\clipkeep\notes.txt", 33);
        let email_row = add(&conn, "support@clipkeep.dev", 20);
        let color_row = add(&conn, "#2563eb", 7);
        let literal_slash = add(&conn, "/img is a command and /api/v1/key is a route", 44);
        let _false_key = add(&conn, "task-1234567890abcdef", 21);

        toggle_favorite(&conn, link_gh).unwrap();
        toggle_pinned(&conn, key_openai).unwrap();

        let ids = |q: &str| -> Vec<i64> {
            list(&conn, Scope::All, q)
                .unwrap()
                .into_iter()
                .map(|c| c.id)
                .collect()
        };

        // Type & state commands
        assert_eq!(ids("/img").len(), 2);
        assert_eq!(ids("/img 截图"), vec![img1]);
        assert!(ids("/text").iter().all(|&id| id != img1));
        assert_eq!(ids("/pin"), vec![key_openai]);
        assert_eq!(ids("/fav"), vec![link_gh]);

        // Content commands
        let key_hits = ids("/key");
        assert!(key_hits.contains(&key_openai) && key_hits.contains(&key_anthropic));
        assert_eq!(key_hits.len(), 2);
        assert_eq!(ids("/key sk-ant"), vec![key_anthropic]);

        let link_hits = ids("/link");
        assert!(link_hits.contains(&link_gh) && link_hits.contains(&link_docs));
        assert_eq!(ids("/link github"), vec![link_gh]);
        assert_eq!(ids("/fav /link"), vec![link_gh]);

        let git_hits = ids("/git");
        assert!(git_hits.contains(&git_cmd) && git_hits.contains(&git_ssh));
        assert_eq!(ids("/git rebase"), vec![git_cmd]);

        let ip_hits = ids("/ip");
        assert!(ip_hits.contains(&ip_lan) && ip_hits.contains(&json_cfg));

        let cmd_hits = ids("/cmd");
        assert!(cmd_hits.contains(&cmd_docker) && cmd_hits.contains(&git_cmd));

        assert_eq!(ids("/json"), vec![json_cfg]);
        assert!(ids("/path").contains(&win_path));
        assert_eq!(ids("/email"), vec![email_row]);
        assert_eq!(ids("/color"), vec![color_row]);

        // Contradictory filters return empty cleanly
        assert!(ids("/img /link").is_empty());

        // Literal escape and unrecognized slash fallback
        assert_eq!(ids("//img"), vec![literal_slash]);
        assert_eq!(ids("/api/v1/key"), vec![literal_slash]);
    }

    #[test]
    fn slash_date_and_date_range_commands_filter_by_local_time() {
        let conn = mem();
        let local_ms = |literal: &str| -> i64 {
            conn.query_row(
                "SELECT CAST(strftime('%s', ?1, 'utc') AS INTEGER) * 1000",
                [literal],
                |r| r.get(0),
            )
            .unwrap()
        };
        let add_at = |text: &str, when: &str| -> i64 {
            let id = add(&conn, text, text.len() as i64);
            let ts = local_ms(when);
            conn.execute(
                "UPDATE clips SET created_at = ?2, updated_at = ?2 WHERE id = ?1",
                params![id, ts],
            )
            .unwrap();
            id
        };

        let y2025 = add_at("2025 报销单", "2025-11-10 10:00:00");
        let jan2026 = add_at("2026-01 发票 https://a.example.com", "2026-01-15 09:00:00");
        let may2026 = add_at("2026-05 发票 sk-1234567890abcdef", "2026-05-20 12:00:00");
        let yest = add_at("昨天的备忘", "2026-06-14 23:30:00");
        let today = add_at(
            "今天的链接 https://today.example.com",
            "2026-06-15 08:15:00",
        );
        let reference = local_ms("2026-06-15 18:00:00");

        let ids_at = |q: &str| -> Vec<i64> {
            list_at(&conn, Scope::All, q, reference)
                .unwrap()
                .into_iter()
                .map(|c| c.id)
                .collect()
        };

        assert_eq!(ids_at("/today"), vec![today]);
        assert_eq!(ids_at("/yesterday"), vec![yest]);
        assert_eq!(ids_at("/yestoday"), vec![yest]);
        assert_eq!(ids_at("/7d"), vec![today, yest]);
        assert_eq!(ids_at("/30d"), vec![today, yest, may2026]);
        assert_eq!(ids_at("/2025"), vec![y2025]);
        assert_eq!(ids_at("/2026-01"), vec![jan2026]);
        assert_eq!(ids_at("/2026-01-15"), vec![jan2026]);

        // Date range + keyword + content filter combinations
        assert_eq!(ids_at("/2026-01to2026-12 发票"), vec![may2026, jan2026]);
        assert_eq!(ids_at("/2026-01to2026-12 /key"), vec![may2026]);
        assert_eq!(ids_at("/2026-01..2026-05 /link"), vec![jan2026]);
        assert_eq!(ids_at("/today /link"), vec![today]);
        assert_eq!(ids_at("/to2026-01"), vec![jan2026, y2025]);
        assert_eq!(ids_at("/2026-06to"), vec![today, yest]);
    }

    #[test]
    fn locating_history_handles_ties_pins_images_and_hidden_deletions() {
        let conn = mem();
        conn.execute_batch(
            "WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<1300)
             INSERT INTO clips(id,kind,content,preview,hash,size,created_at,updated_at)
             SELECT i,'text','item '||i,'same preview','hash-'||i,12,1,1 FROM n;
             UPDATE clips SET kind='image', content='photo.png', source='photo.png', preview=NULL, favorite=1 WHERE id=1200;
             UPDATE clips SET pinned=1, pinned_at=id WHERE id IN (1201,1300);
             UPDATE clips SET delete_at=123 WHERE id=1199;",
        )
        .unwrap();
        let image = list_page(&conn, Scope::Favorites, "/img photo", 0, 1).unwrap();
        let page = locate_clip(&conn, image[0].id, 5).unwrap().unwrap();
        assert_eq!(page.offset, 1198);
        assert_eq!(
            page.rows.iter().map(|c| c.id).collect::<Vec<_>>(),
            [1197, 1198, 1200, 1202, 1203]
        );
        assert_eq!(page.rows[2].file.as_deref(), Some("photo.png"));
        let next = list_page(&conn, Scope::All, "", page.offset + 5, 1).unwrap();
        assert_eq!(next[0].id, 1204);
        let first = locate_clip(&conn, 1300, 5).unwrap().unwrap();
        assert_eq!(first.offset, 0);
        assert_eq!([first.rows[0].id, first.rows[1].id], [1300, 1201]);
        let last = locate_clip(&conn, 1299, 5).unwrap().unwrap();
        assert_eq!(last.rows.len(), 3);
        assert_eq!(last.rows[2].id, 1299);
        assert!(locate_clip(&conn, 1199, 5).unwrap().is_none());
        assert!(locate_clip(&conn, -1, 5).unwrap().is_none());
        assert_eq!(
            locate_clip(&conn, 1, usize::MAX)
                .unwrap()
                .unwrap()
                .rows
                .len(),
            LIST_LIMIT as usize
        );
    }

    #[test]
    fn history_rank_matches_current_order_for_mixed_and_null_pin_times() {
        let conn = mem();
        conn.execute_batch(
            "WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i<167)
             INSERT INTO clips(id,kind,content,hash,pinned,pinned_at,created_at,updated_at,delete_at)
             SELECT i,'text','row'||i,'hash-'||i, i%2,
                    CASE WHEN i%3<>0 THEN i%7 END,1,i%5,
                    CASE WHEN i%13=0 THEN 123 END FROM n;",
        )
        .unwrap();
        let expected = list_page(&conn, Scope::All, "", 0, 167).unwrap();
        for (rank, item) in expected.iter().enumerate() {
            let page = locate_clip(&conn, item.id, 1).unwrap().unwrap();
            assert_eq!(page.offset, rank);
            assert_eq!(page.rows[0].id, item.id);
        }
    }

    #[test]
    fn schema_six_history_indexes_upgrade_once_and_follow_edits() {
        let mut conn = mem();
        let id = add(&conn, "收据", 6);
        set_details(&conn, id, "报销", true).unwrap();
        conn.execute_batch(
            "DROP INDEX idx_clips_order;
             DROP INDEX idx_clips_note_order;
             DROP INDEX idx_clips_template_order;
             CREATE INDEX idx_clips_order ON clips(pinned DESC,pinned_at DESC,updated_at DESC);",
        )
        .unwrap();
        migrate(&mut conn).unwrap();
        let version = |c: &Connection| {
            c.query_row("PRAGMA schema_version", [], |row| row.get::<_, i64>(0))
                .unwrap()
        };
        let after = version(&conn);
        migrate(&mut conn).unwrap();
        assert_eq!(after, version(&conn));
        let count: i64 = conn
            .query_row(
                "SELECT count(*) FROM pragma_index_list('clips') WHERE partial=1
             AND name IN ('idx_clips_order','idx_clips_note_order','idx_clips_template_order')",
                [],
                |row| row.get(0),
            )
            .unwrap();
        assert_eq!(count, 3);
        for query in [
            "/note 报销",
            "/template",
            "/template /note 收据 -草稿",
            "/fav /template",
        ] {
            let rows = list_page(&conn, Scope::All, query, 0, 10).unwrap();
            if query == "/template /note 收据 -草稿" {
                assert!(rows.is_empty());
            } else {
                assert_eq!(rows[0].id, id);
            }
        }
        set_details(&conn, id, "", false).unwrap();
        for query in ["/note", "/template"] {
            assert!(
                list_page(&conn, Scope::All, query, 0, 10)
                    .unwrap()
                    .is_empty()
            );
        }
    }

    #[test]
    fn clean_page_reviews_all_matches_and_returns_only_visible_candidates() {
        let conn = mem();
        let one = add(&conn, "one", 3);
        let two = add(&conn, "two", 3);
        let kept = add(&conn, "protected", 9);
        toggle_favorite(&conn, kept).unwrap();
        let page = clean_page(&conn, Scope::All, "/text clean", 1).unwrap();
        assert_eq!(page.rows.len(), 1);
        assert!([one, two].contains(&page.rows[0].id));
        assert_eq!(page.preview.summary.count, 2);
        assert_eq!(page.preview.summary.protected_count, 1);
        let result = clean_matching(&conn, Scope::All, "/text clean", &page.preview.revision)
            .unwrap()
            .unwrap();
        assert_eq!(result.0.deleted_count, 2);
        assert_eq!(list_page(&conn, Scope::All, "", 0, 10).unwrap()[0].id, kept);
    }

    #[test]
    fn list_page_paginates_plain_and_content_filtered_queries() {
        let conn = mem();
        for i in 0..7 {
            let text = if i % 2 == 0 {
                format!("https://example.com/{i}")
            } else {
                // Pass the SQL prefilter, but fail the matcher before counting OFFSET.
                format!("invalid://example.com/{i}")
            };
            let id = add(&conn, &text, text.len() as i64);
            let ts = 1000 + i as i64 * 10;
            conn.execute(
                "UPDATE clips SET created_at = ?2, updated_at = ?2 WHERE id = ?1",
                params![id, ts],
            )
            .unwrap();
        }
        let page_ids = |q: &str, offset: usize, limit: usize| -> Vec<i64> {
            list_page(&conn, Scope::All, q, offset, limit)
                .unwrap()
                .into_iter()
                .map(|c| c.id)
                .collect()
        };
        let all = page_ids("", 0, 20);
        assert_eq!(all.len(), 7);
        assert_eq!(page_ids("", 0, 3), all[0..3]);
        assert_eq!(page_ids("", 3, 3), all[3..6]);
        assert_eq!(page_ids("", 6, 3), all[6..7]);
        assert!(page_ids("", 10, 3).is_empty());

        let links = page_ids("/link", 0, 20);
        assert_eq!(links, [all[0], all[2], all[4], all[6]]);
        assert_eq!(page_ids("/link", 0, 2), links[0..2]);
        assert_eq!(page_ids("/link", 2, 2), links[2..4]);
        assert!(page_ids("/link", 4, 2).is_empty());
        assert_eq!(page_ids("/old /link", 1, 2), [links[2], links[1]]);
        let page = list_page(&conn, Scope::All, "/link", 1, 1).unwrap();
        assert_eq!(page[0].preview, "https://example.com/4");
        assert!(!page[0].truncated && page[0].note.is_none() && page[0].group_id.is_none());
    }

    #[test]
    fn filtered_favorite_and_group_pages_continue_after_the_thousandth_row() {
        let conn = mem();
        let group = create_group(&conn, "深层记录").unwrap();
        conn.execute(
            "WITH RECURSIVE n(i) AS (
                 VALUES(1) UNION ALL SELECT i + 1 FROM n WHERE i < 2500
             )
             INSERT INTO clips(
                 kind, content, preview, hash, size, favorite, fav_at, group_id,
                 created_at, updated_at
             )
             SELECT 'text', 'needle-' || i, 'needle-' || i, 'needle-hash-' || i,
                    10, 1, i, ?1, 1, 10000000 - i
             FROM n",
            [group.id],
        )
        .unwrap();

        let ids = |scope: Scope, query: &str, offset: usize| {
            list_page(&conn, scope, query, offset, 1)
                .unwrap()
                .into_iter()
                .map(|clip| clip.id)
                .collect::<Vec<_>>()
        };
        for (scope, query) in [
            (Scope::All, "needle"),
            (Scope::Favorites, ""),
            (Scope::Group(group.id), ""),
        ] {
            assert_eq!(ids(scope, query, 999), [1000]);
            assert_eq!(ids(scope, query, 1000), [1001]);
            assert_eq!(ids(scope, query, 1001), [1002]);
            assert_eq!(ids(scope, query, 2499), [2500]);
            assert!(ids(scope, query, 2500).is_empty());
        }
    }

    #[test]
    fn v4_upgrade_and_repeat_copy_keep_the_record_and_refresh_its_owner() {
        let mut conn = Connection::open_in_memory().unwrap();
        let tx = conn.transaction().unwrap();
        migrate_v1(&tx).unwrap();
        migrate_v2(&tx).unwrap();
        migrate_v3(&tx).unwrap();
        migrate_v4(&tx).unwrap();
        tx.pragma_update(None, "user_version", 4).unwrap();
        let hash = text_hash("test");
        tx.execute(
            "INSERT INTO clips(kind,content,hash,size,created_at,updated_at,favorite,source)
            VALUES('text','test',?1,4,1,2,1,'局域网')",
            [&hash],
        )
        .unwrap();
        tx.commit().unwrap();
        migrate(&mut conn).unwrap();
        let old = list(&conn, Scope::Favorites, "").unwrap().remove(0);
        assert!(old.app_name.is_none());
        for name in ["Editor.exe", "Browser.exe"] {
            upsert(
                &conn,
                &NewClip {
                    kind: KIND_TEXT,
                    content: "test",
                    hash: &hash,
                    size: 4,
                    width: None,
                    height: None,
                    source: None,
                    app_name: Some(name),
                },
                0,
            )
            .unwrap();
        }
        let rows = list(&conn, Scope::Favorites, "/app:browser").unwrap();
        assert_eq!(rows[0].id, old.id);
        assert_eq!(rows[0].use_count, old.use_count + 2);
        assert_eq!(rows[0].source, None);
        assert!(list(&conn, Scope::All, "/app:editor").unwrap().is_empty());
    }

    #[test]
    fn batch_and_retention_preserve_protected_rows_and_rollback_stale_ids() {
        let conn = mem();
        let group = create_group(&conn, "test").unwrap().id;
        let ids: Vec<_> = (1..=5).map(|i| add(&conn, &i.to_string(), i)).collect();
        assert!(batch_update(&conn, &[ids[0], -1], BatchAction::Delete, None).is_err());
        assert!(get(&conn, ids[0]).unwrap().is_some());
        batch_update(&conn, &ids[..2], BatchAction::Favorite, None).unwrap();
        batch_update(&conn, &ids[1..2], BatchAction::Unfavorite, None).unwrap();
        batch_update(&conn, &ids[1..2], BatchAction::Pin, None).unwrap();
        batch_update(&conn, &ids[2..3], BatchAction::Move, Some(group)).unwrap();
        assert!(batch_update(&conn, &ids, BatchAction::Move, Some(-1)).is_err());
        conn.execute("UPDATE clips SET updated_at=10", []).unwrap();
        expire(&conn, 10).unwrap();
        assert_eq!(list(&conn, Scope::All, "").unwrap().len(), 5);
        expire(&conn, 11).unwrap();
        assert_eq!(list(&conn, Scope::All, "").unwrap().len(), 3);
        assert_eq!(list(&conn, Scope::Group(group), "").unwrap()[0].id, ids[2]);
        assert_totals(&conn);
    }

    #[test]
    fn image_sources_survive_repeated_copies_and_batch_removal_is_atomic() {
        let conn = mem();
        let mut image = NewClip {
            kind: KIND_IMAGE,
            content: "test.png",
            hash: "test",
            width: Some(1),
            height: Some(1),
            size: 100,
            source: Some("photo.jpg"),
            app_name: Some("explorer.exe"),
        };
        upsert(&conn, &image, 0).unwrap();
        image.source = None;
        image.app_name = Some("editor.exe");
        upsert(&conn, &image, 0).unwrap();
        let id = list(&conn, Scope::All, "/app:editor /img photo").unwrap()[0].id;
        set_details(&conn, id, "合同 #项目甲 #签章", false).unwrap();
        upsert(&conn, &image, 0).unwrap();
        assert_eq!(list(&conn, Scope::All, "签章").unwrap()[0].id, id);
        assert_eq!(
            list(&conn, Scope::All, "/img /note 合同 #项目甲").unwrap()[0].id,
            id
        );
        assert!(list(&conn, Scope::All, "/note photo").unwrap().is_empty());
        assert!(batch_update(&conn, &[id, -1], BatchAction::Delete, None).is_err());
        assert!(is_file_referenced(&conn, "test.png").unwrap());
        let text = add(&conn, "text", 4);
        let until = batch_update(&conn, &[id, text], BatchAction::Delete, None)
            .unwrap()
            .unwrap();
        assert!(list(&conn, Scope::All, "").unwrap().is_empty());
        assert_eq!(undo_delete(&conn, until).unwrap(), 2);
        assert_eq!(list(&conn, Scope::All, "").unwrap().len(), 2);
        let until = batch_update(&conn, &[id, text], BatchAction::Delete, None)
            .unwrap()
            .unwrap();
        assert!(finish_deletes(&conn, until - 1).unwrap().is_empty());
        let files = finish_deletes(&conn, until).unwrap();
        assert_eq!(files, ["test.png"]);
        assert!(!is_file_referenced(&conn, "test.png").unwrap());
        assert_totals(&conn);
    }

    #[test]
    fn successive_deletes_have_independent_undo_actions() {
        let conn = mem();
        let a = add(&conn, "first", 5);
        let b = add(&conn, "second", 6);
        let delete = |id| {
            batch_update(&conn, &[id], BatchAction::Delete, None)
                .unwrap()
                .unwrap()
        };
        let first = delete(a);
        let second = delete(b);
        assert_ne!(first, second);
        assert_eq!(undo_delete(&conn, second).unwrap(), 1);
        assert_eq!(list(&conn, Scope::All, "").unwrap()[0].id, b);
        assert_eq!(undo_delete(&conn, first).unwrap(), 1);
        assert_totals(&conn);
    }

    #[test]
    fn pending_delete_does_not_remove_a_fresh_copy() {
        let conn = mem();
        let id = add(&conn, "copy", 4);
        let until = batch_update(&conn, &[id], BatchAction::Delete, None)
            .unwrap()
            .unwrap();
        assert_eq!(next_delete(&conn).unwrap(), Some(until));
        assert!(clip_id_batch(&conn, 0, id).unwrap().is_empty());
        assert_eq!(storage_usage(&conn).unwrap().ordinary_bytes, 0);
        assert_eq!(add(&conn, "copy", 4), id);
        finish_deletes(&conn, until).unwrap();
        assert!(get(&conn, id).unwrap().is_some());
        assert_eq!(next_delete(&conn).unwrap(), None);
        assert_totals(&conn);
    }

    #[test]
    fn search_notes_independently_from_clipboard_text() {
        let conn = mem();
        let id = add(&conn, "原文", 6);
        add(&conn, "客户 #售后", 14);
        set_details(&conn, id, "客户回复 #售后 #退款", false).unwrap();
        assert_eq!(list(&conn, Scope::All, "客户").unwrap().len(), 2);
        assert_eq!(list(&conn, Scope::All, "原文 退款").unwrap()[0].id, id);
        for query in ["/note", "/note 客户", "/note #售后 -发票"] {
            let rows = list(&conn, Scope::All, query).unwrap();
            assert_eq!(rows.len(), 1);
            assert_eq!(rows[0].id, id);
        }
        assert!(list(&conn, Scope::All, "/note 原文").unwrap().is_empty());
        assert_eq!(get(&conn, id).unwrap().unwrap().1, "原文");
        set_details(&conn, id, "  ", false).unwrap();
        assert!(list(&conn, Scope::All, "/note").unwrap().is_empty());
    }

    #[test]
    fn details_search_pins_and_expiry_agree_with_cleanup() {
        let conn = mem();
        let one = add(&conn, "alpha red blue", 14);
        let two = add(&conn, "blue alpha", 10);
        let three = add(&conn, "blue alpha draft", 16);
        set_details(&conn, one, "  回复 100%  ", true).unwrap();
        set_details(&conn, two, "1000", false).unwrap();
        for q in [
            "blue 回复",
            "alpha blue -draft -1000",
            "=\"alpha red blue\"",
            "100%",
            "/template",
        ] {
            let rows = list(&conn, Scope::All, q).unwrap();
            assert_eq!(rows.len(), 1, "{q}");
            assert_eq!(rows[0].id, one);
            assert!(rows[0].template && rows[0].favorite);
        }
        assert_eq!(list(&conn, Scope::All, "\"blue alpha\"").unwrap().len(), 2);
        toggle_pinned(&conn, one).unwrap();
        toggle_pinned(&conn, two).unwrap();
        reorder_pins(&conn, &[two, one]).unwrap();
        assert_eq!(list(&conn, Scope::All, "").unwrap()[0].id, two);
        assert!(reorder_pins(&conn, &[one, three]).is_err());
        let cutoff = now_ms() + 1;
        let estimate = preview_expiry(&conn, cutoff).unwrap();
        assert_eq!((estimate.count, estimate.total_bytes), (1, 16));
        assert_eq!(
            preview_clean(&conn, Scope::All, "/text blue -red clean")
                .unwrap()
                .summary
                .count,
            1
        );
        expire(&conn, cutoff).unwrap();
        assert!(get(&conn, three).unwrap().is_none());
        assert_totals(&conn);
    }

    #[test]
    fn sensitive_previews_recognize_codes_cards_and_keys() {
        for text in [
            "登录验证码：132468",
            "012345",
            "+86 13812345678",
            "6222 1234 5678 8888",
            "sk-abcdefghijk",
        ] {
            assert!(crate::search::sensitive(text), "{text}");
        }
        assert!(!crate::search::sensitive("明天 14:00 会议"));
    }

    #[test]
    fn app_filter_and_sort_are_independent_of_cleanup() {
        let conn = mem();
        let one = add(&conn, "first", 5);
        let two = add(&conn, "second", 6);
        conn.execute(
            "UPDATE clips SET updated_at=id, app_name='My_App.exe' WHERE id=?1",
            [one],
        )
        .unwrap();
        conn.execute(
            "UPDATE clips SET updated_at=id, app_name='MyXApp.exe' WHERE id=?1",
            [two],
        )
        .unwrap();
        touch(&conn, one, false).unwrap();
        for (query, expected) in [
            ("/freq", one),
            ("/old", one),
            ("/large", two),
            ("/app:my_app", one),
        ] {
            assert_eq!(list(&conn, Scope::All, query).unwrap()[0].id, expected);
        }
        assert!(!crate::search::parse_query("/freq clean").clean);
        let q = "/app:my_app /freq clean";
        assert_eq!(
            preview_clean(&conn, Scope::All, q).unwrap().summary.count,
            1
        );
        assert_eq!(
            clean_reviewed(&conn, Scope::All, q)
                .unwrap()
                .0
                .deleted_count,
            1
        );
        assert!(get(&conn, two).unwrap().is_some());
    }

    #[test]
    fn merge_checks_every_item_and_separator_before_copying() {
        let conn = mem();
        let first = add(&conn, "one", 3);
        let second = add(&conn, "二", 3);
        assert_eq!(
            merge_text(&conn, &[second, first], "、").unwrap(),
            "二、one"
        );
        assert!(merge_text(&conn, &[first, -1], "").is_err());
        let oversized = "a".repeat(crate::lan_wire::MAX_TEXT_BYTES - 5);
        assert!(merge_text(&conn, &[first, second], &oversized).is_err());
        let mut exported = Vec::new();
        write_texts(
            &conn,
            &[first, second],
            &oversized,
            &mut exported,
            usize::MAX,
        )
        .unwrap();
        assert_eq!(exported.len(), crate::lan_wire::MAX_TEXT_BYTES + 1);
        conn.execute("UPDATE clips SET kind='image' WHERE id=?1", [second])
            .unwrap();
        assert!(merge_text(&conn, &[first, second], "").is_err());
    }

    #[test]
    fn size_filters_use_the_same_byte_bounds_for_search_and_cleanup() {
        let conn = mem();
        let small = add(&conn, "small", 1024);
        let target = add(&conn, "target", 1025);
        let keep = add(&conn, "keep", 2047);
        toggle_favorite(&conn, keep).unwrap();
        let large = add(&conn, "large", 2048);
        let query = "/text /size>1KB /size<2kib /size>0 /size<1mb clean";
        let rows = list(&conn, Scope::All, query).unwrap();
        assert_eq!(rows.len(), 1);
        assert_eq!(rows[0].id, target);
        let preview = preview_clean(&conn, Scope::All, query).unwrap().summary;
        assert_eq!(
            (preview.count, preview.total_bytes, preview.protected_count),
            (1, 1025, 1)
        );
        assert_eq!(
            clean_reviewed(&conn, Scope::All, query)
                .unwrap()
                .0
                .deleted_count,
            1
        );
        for id in [small, keep, large] {
            assert!(get(&conn, id).unwrap().is_some());
        }
        for invalid in [
            "/size>mb",
            "/size<-1",
            "/size>99999999999999999gb",
            "//size>1kb",
        ] {
            assert!(!crate::search::parse_query(&format!("{invalid} clean")).clean);
        }
    }

    fn clean_reviewed(
        conn: &Connection,
        scope: Scope,
        query: &str,
    ) -> rusqlite::Result<(CleanOutcome, Vec<String>)> {
        let preview = preview_clean(conn, scope, query)?;
        Ok(clean_matching(conn, scope, query, &preview.revision)?.unwrap_or_default())
    }

    #[test]
    fn cleaning_rejects_stale_results_even_when_summaries_match() {
        for query in ["/text clean", "/link clean"] {
            let conn = mem();
            let a = add(&conn, "https://example.com/a", 21);
            let first = preview_clean(&conn, Scope::All, query).unwrap();
            let b = add(&conn, "https://example.com/b", 21);
            assert!(
                clean_matching(&conn, Scope::All, query, &first.revision)
                    .unwrap()
                    .is_none()
            );
            assert!(get(&conn, a).unwrap().is_some());
            delete(&conn, a).unwrap();
            let second = preview_clean(&conn, Scope::All, query).unwrap();
            assert_eq!(first.summary, second.summary);
            assert!(
                clean_matching(&conn, Scope::All, query, &first.revision)
                    .unwrap()
                    .is_none()
            );
            assert!(
                clean_matching(&conn, Scope::All, query, "")
                    .unwrap()
                    .is_none()
            );
            touch(&conn, b, false).unwrap();
            assert!(
                clean_matching(&conn, Scope::All, query, &second.revision)
                    .unwrap()
                    .is_none()
            );
            let updated = preview_clean(&conn, Scope::All, query).unwrap();
            toggle_favorite(&conn, b).unwrap();
            assert!(
                clean_matching(&conn, Scope::All, query, &updated.revision)
                    .unwrap()
                    .is_none()
            );
            assert!(get(&conn, b).unwrap().is_some());
        }
    }

    #[test]
    fn cleaning_checks_edits_beyond_the_display_limit() {
        let conn = mem();
        conn.execute_batch("WITH RECURSIVE numbers(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM numbers WHERE i<1002)
            INSERT INTO clips(id,kind,content,hash,size,created_at,updated_at)
            SELECT i,'text','review-'||i,'hash-'||i,9,i,i FROM numbers").unwrap();
        let query = "/text clean";
        let first = preview_clean(&conn, Scope::All, query).unwrap();
        assert_eq!(first.summary.count, 1002);
        set_details(&conn, 1, "new note", false).unwrap();
        assert!(
            clean_matching(&conn, Scope::All, query, &first.revision)
                .unwrap()
                .is_none()
        );
        assert!(get(&conn, 1).unwrap().is_some());
        assert_eq!(
            clean_reviewed(&conn, Scope::All, query)
                .unwrap()
                .0
                .deleted_count,
            1002
        );
    }

    #[test]
    fn cleaning_is_bound_to_the_filter_and_can_ignore_unrelated_writes() {
        let conn = mem();
        let a = add(&conn, "target", 6);
        let query = "/text target clean";
        let preview = preview_clean(&conn, Scope::All, query).unwrap();
        let other = add(&conn, "other", 5);
        assert!(
            clean_matching(&conn, Scope::All, "/text tar clean", &preview.revision)
                .unwrap()
                .is_none()
        );
        let (outcome, _) = clean_matching(&conn, Scope::All, query, &preview.revision)
            .unwrap()
            .unwrap();
        assert_eq!(outcome.deleted_count, 1);
        assert!(get(&conn, a).unwrap().is_none());
        assert!(get(&conn, other).unwrap().is_some());
        assert!(
            clean_matching(&conn, Scope::All, query, &preview.revision)
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn clean_matching_deletes_unprotected_and_preserves_fav_pinned_grouped() {
        let conn = mem();
        let group = create_group(&conn, "keep").unwrap();
        let add_img = |name: &str, hash: &str, size: i64, source: &str| -> i64 {
            upsert(
                &conn,
                &NewClip {
                    kind: KIND_IMAGE,
                    content: name,
                    hash,
                    width: Some(100),
                    height: Some(100),
                    size,
                    source: Some(source),
                    app_name: None,
                },
                0,
            )
            .unwrap();
            conn.query_row("SELECT id FROM clips WHERE hash = ?1", [hash], |r| r.get(0))
                .unwrap()
        };

        let img_loose1 = add_img("aa.png", "hash_aa", 1000, "shot1.png");
        let img_loose2 = add_img("bb.png", "hash_bb", 2000, "shot2.png");
        let img_fav = add_img("cc.png", "hash_cc", 3000, "fav.png");
        let img_pin = add_img("dd.png", "hash_dd", 4000, "pin.png");
        let img_grp = add_img("ee.png", "hash_ee", 5000, "grp.png");
        toggle_favorite(&conn, img_fav).unwrap();
        toggle_pinned(&conn, img_pin).unwrap();
        set_group(&conn, img_grp, Some(group.id)).unwrap();

        let link_loose = add(&conn, "https://example.com/a", 21);
        let link_fav = add(&conn, "https://example.com/b", 21);
        toggle_favorite(&conn, link_fav).unwrap();
        let note = add(&conn, "plain text note", 15);

        // Preview /img clean sees 2 loose images (3000 bytes) and 3 protected images.
        let summary = preview_clean(&conn, Scope::All, "/img clean")
            .unwrap()
            .summary;
        assert_eq!(
            summary,
            CleanSummary {
                count: 2,
                image_count: 2,
                total_bytes: 3000,
                protected_count: 3,
            }
        );
        // list_page in clean mode shows only the 2 deletable images.
        let preview_rows = list_page(&conn, Scope::All, "/img clean", 0, 50).unwrap();
        let preview_ids: Vec<i64> = preview_rows.iter().map(|c| c.id).collect();
        assert!(preview_ids.contains(&img_loose1) && preview_ids.contains(&img_loose2));
        assert_eq!(preview_ids.len(), 2);

        // Execute /img clean: deletes loose images, returns their filenames, keeps protected ones.
        let (outcome, mut files) = clean_reviewed(&conn, Scope::All, "/img clean").unwrap();
        files.sort();
        assert_eq!(
            outcome,
            CleanOutcome {
                deleted_count: 2,
                image_count: 2,
                freed_bytes: 3000,
                protected_count: 3,
            }
        );
        assert_eq!(files, vec!["aa.png", "bb.png"]);
        let remaining_imgs: Vec<i64> = list(&conn, Scope::All, "/img")
            .unwrap()
            .into_iter()
            .map(|c| c.id)
            .collect();
        assert_eq!(remaining_imgs.len(), 3);
        assert!(remaining_imgs.contains(&img_fav));
        assert!(remaining_imgs.contains(&img_pin));
        assert!(remaining_imgs.contains(&img_grp));

        // Content-filter path: /link clean deletes only the loose link, preserving fav link & note.
        let link_summary = preview_clean(&conn, Scope::All, "/link clean")
            .unwrap()
            .summary;
        assert_eq!(link_summary.count, 1);
        assert_eq!(link_summary.protected_count, 1);
        let (link_out, link_files) = clean_reviewed(&conn, Scope::All, "/link clean").unwrap();
        assert_eq!(link_out.deleted_count, 1);
        assert_eq!(link_out.protected_count, 1);
        assert!(link_files.is_empty());
        assert!(get(&conn, link_loose).unwrap().is_none());
        assert!(get(&conn, link_fav).unwrap().is_some());
        assert!(get(&conn, note).unwrap().is_some());

        // /fav clean and bare `clean` delete nothing.
        let (fav_out, _) = clean_reviewed(&conn, Scope::All, "/fav clean").unwrap();
        assert_eq!(fav_out.deleted_count, 0);
        assert_eq!(fav_out.protected_count, 2);
        let (bare_out, _) = clean_reviewed(&conn, Scope::All, "clean").unwrap();
        assert_eq!(bare_out.deleted_count, 0);

        assert_totals(&conn);
    }
}
