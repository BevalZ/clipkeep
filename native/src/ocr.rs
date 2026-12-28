//! OCR drafts stay transient until the user explicitly saves one for search.
use crate::{db, images::ImageStore, lan_wire::MAX_TEXT_BYTES};
use rusqlite::{Connection, OptionalExtension, params};
use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Draft {
    pub text: String,
    pub image_key: String,
    pub session: u64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub revision: Option<String>,
}

pub fn validate_text(text: &str) -> Result<(), String> {
    if text.len() > MAX_TEXT_BYTES {
        return Err("识别结果超过 2 MiB，请缩短文字".into());
    }
    if text.trim().is_empty() {
        return Err("没有可用的文字".into());
    }
    if text.contains('\0') {
        return Err("识别结果含空字符，请移除后重试".into());
    }
    Ok(())
}

pub fn image_key(conn: &Connection, id: i64) -> Result<String, String> {
    match db::get(conn, id).map_err(|e| e.to_string())? {
        Some((kind, key)) if kind == db::KIND_IMAGE => Ok(key),
        _ => Err("原图片记录已失效".into()),
    }
}

/// Recheck after recognition or editing. A soft-deleted row is already unavailable.
pub fn check_source(
    conn: &Connection,
    images: &ImageStore,
    id: i64,
    expected: &str,
) -> Result<(), String> {
    if image_key(conn, id)? != expected || images.original_file_path(expected).is_none() {
        return Err("原图片已变更或丢失".into());
    }
    Ok(())
}

fn revision(text: &str) -> String {
    blake3::hash(text.as_bytes()).to_hex().to_string()
}

fn saved_text(conn: &Connection, id: i64) -> Result<Option<String>, String> {
    conn.query_row("SELECT body FROM image_ocr WHERE clip_id=?1", [id], |r| {
        r.get(0)
    })
    .optional()
    .map_err(|e| e.to_string())
}

pub fn load_saved(conn: &Connection, id: i64, session: u64) -> Result<Draft, String> {
    let image_key = image_key(conn, id)?;
    let text = saved_text(conn, id)?.ok_or("图片文字已移除，请重新打开预览")?;
    Ok(Draft {
        revision: Some(revision(&text)),
        text,
        image_key,
        session,
    })
}

/// Compare the saved version in the same transaction as the edit. A late
/// request must not replace a newer correction or restore a removed one.
pub fn set_saved(
    conn: &mut Connection,
    images: &ImageStore,
    id: i64,
    key: &str,
    expected: Option<&str>,
    text: Option<&str>,
    max_bytes: i64,
) -> Result<Option<String>, String> {
    let err = |e: rusqlite::Error| e.to_string();
    let tx = conn.transaction().map_err(err)?;
    if let Some(text) = text {
        validate_text(text)?;
        check_source(&tx, images, id, key)?;
    } else if image_key(&tx, id)? != key {
        // Allow removing sensitive text even if the PNG is missing on disk.
        return Err("原图片已变更".into());
    }
    let old = saved_text(&tx, id)?;
    if old.as_deref().map(revision).as_deref() != expected {
        return Err("图片文字已变化，请重新打开预览后再操作".into());
    }
    if let Some(text) = text {
        let before = (max_bytes > 0 && text.len() > old.as_ref().map_or(0, String::len))
            .then(|| db::storage_usage(&tx).map(|usage| usage.ordinary_bytes))
            .transpose()
            .map_err(err)?;
        tx.execute(
            "INSERT INTO image_ocr(clip_id, body) VALUES (?1, ?2)
             ON CONFLICT(clip_id) DO UPDATE SET body=excluded.body",
            params![id, text],
        )
        .map_err(err)?;
        // An annotation must not silently evict unrelated clipboard history.
        if let Some(before) = before
            && db::storage_usage(&tx).map_err(err)?.ordinary_bytes > max_bytes.max(before)
        {
            return Err("保存图片文字将超过普通历史容量上限，请先收藏图片或调高上限".into());
        }
    } else {
        tx.execute("DELETE FROM image_ocr WHERE clip_id=?1", [id])
            .map_err(err)?;
    }
    tx.commit().map_err(err)?;
    Ok(text.map(revision))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::images;

    #[test]
    fn validates_utf8_bytes_without_trimming_the_result() {
        for bad in ["", " \n\t\u{3000}", "a\0b"] {
            assert!(validate_text(bad).is_err());
        }
        let limit = "😀".repeat(MAX_TEXT_BYTES / 4);
        assert!(validate_text(&limit).is_ok());
        assert!(validate_text(&(limit + "x")).is_err());
        assert!(validate_text("  收据\n\n42  ").is_ok());
    }

    fn fixture(path: &std::path::Path) -> (Connection, ImageStore, String) {
        let conn = db::open(&path.join("test.db")).unwrap();
        let images = ImageStore::new(path).unwrap();
        let img = images::Rgba {
            width: 1,
            height: 1,
            pixels: vec![255; 4],
        };
        let key = images
            .write(&img, &images::hash(&img))
            .unwrap()
            .file
            .clone();
        conn.execute(
            "INSERT INTO clips(id, kind, content, hash, created_at, updated_at)
             VALUES(1, 'image', ?1, 'image', 1, 1), (2, 'text', ?1, 'text', 1, 1)",
            [&key],
        )
        .unwrap();
        (conn, images, key)
    }

    #[test]
    fn requires_the_same_live_image_and_original_file() {
        let dir = tempfile::tempdir().unwrap();
        let (conn, images, key) = fixture(dir.path());
        let check = |id| check_source(&conn, &images, id, &key);
        assert!(check(1).is_ok());
        assert!(check(2).is_err());
        assert!(check(3).is_err());
        assert!(check_source(&conn, &images, 1, "different.png").is_err());
        let deadline = db::batch_update(&conn, &[1], db::BatchAction::Delete, None)
            .unwrap()
            .unwrap();
        assert!(check(1).is_err());
        db::undo_delete(&conn, deadline).unwrap();
        assert!(check(1).is_ok());
        images.remove(&key);
        assert!(check(1).is_err());
    }

    #[test]
    fn only_explicit_saves_survive_reopen_and_stale_edits_cannot_overwrite() {
        let dir = tempfile::tempdir().unwrap();
        let (mut conn, images, key) = fixture(dir.path());
        let text = "  合同 50%_A\n编号 5841  ";
        let query = || db::list(&conn, db::Scope::All, "/ocr").unwrap();
        assert!(query().is_empty());
        assert!(load_saved(&conn, 1, 0).is_err());
        let raw = db::export_one(&conn, 1).unwrap().unwrap();
        assert!(
            !serde_json::to_string(&raw.meta)
                .unwrap()
                .contains("ocrText")
        );
        for (id, source, value) in [
            (1, &key[..], " \n"),
            (1, &key[..], "bad\0data"),
            (2, &key[..], text),
            (1, "other.png", text),
        ] {
            assert!(set_saved(&mut conn, &images, id, source, None, Some(value), 0).is_err());
        }
        assert!(saved_text(&conn, 1).unwrap().is_none());
        let first = set_saved(&mut conn, &images, 1, &key, None, Some(text), 0).unwrap();
        drop(conn);
        let mut conn = db::open(&dir.path().join("test.db")).unwrap();
        let draft = load_saved(&conn, 1, 7).unwrap();
        assert_eq!(draft.revision, first);
        assert_eq!(draft.session, 7);
        assert_eq!(draft.text, text);
        let rows = db::list(&conn, db::Scope::All, "5841").unwrap();
        assert_eq!(rows.len(), 1);
        assert!(rows[0].has_ocr && rows[0].preview.is_empty());
        assert!(!serde_json::to_string(&rows).unwrap().contains("5841"));
        assert_eq!(rows[0].updated_at, 1);
        assert!(set_saved(&mut conn, &images, 1, &key, None, Some("stale"), 0).is_err());
        let next = set_saved(
            &mut conn,
            &images,
            1,
            &key,
            first.as_deref(),
            Some("已修正"),
            0,
        )
        .unwrap();
        assert!(set_saved(&mut conn, &images, 1, &key, first.as_deref(), None, 0).is_err());
        assert!(db::list(&conn, db::Scope::All, "5841").unwrap().is_empty());
        assert_eq!(
            db::list(&conn, db::Scope::All, "/ocr 修正").unwrap().len(),
            1
        );
        images.remove(&key);
        assert!(set_saved(&mut conn, &images, 1, &key, next.as_deref(), Some("x"), 0).is_err());
        assert_eq!(
            set_saved(&mut conn, &images, 1, &key, next.as_deref(), None, 0).unwrap(),
            None
        );
        assert!(
            db::list(&conn, db::Scope::All, "已修正")
                .unwrap()
                .is_empty()
        );
        assert!(db::list(&conn, db::Scope::All, "/ocr").unwrap().is_empty());
        assert!(
            db::export_one(&conn, 1)
                .unwrap()
                .unwrap()
                .meta
                .ocr_text
                .is_none()
        );
        assert_eq!(image_key(&conn, 1).unwrap(), key);
    }

    #[test]
    fn quota_counts_saved_bytes_and_rejects_growth_without_trimming() {
        let dir = tempfile::tempdir().unwrap();
        let (mut conn, images, key) = fixture(dir.path());
        conn.execute("UPDATE clips SET size=50", []).unwrap();
        let set = |conn: &mut Connection, rev: Option<&str>, text: &str| {
            set_saved(conn, &images, 1, &key, rev, Some(text), 103)
        };
        let rev = set(&mut conn, None, "中").unwrap();
        assert_eq!(db::storage_usage(&conn).unwrap().ordinary_bytes, 103);
        assert!(set(&mut conn, rev.as_deref(), "中文").is_err());
        assert_eq!(load_saved(&conn, 1, 0).unwrap().text, "中");
        assert!(db::get(&conn, 2).unwrap().is_some());
        db::toggle_favorite(&conn, 1).unwrap();
        set(&mut conn, rev.as_deref(), "中文").unwrap();
        assert_eq!(db::storage_usage(&conn).unwrap().protected_bytes, 56);
        db::toggle_favorite(&conn, 1).unwrap();
        assert_eq!(db::enforce_storage(&conn, 103).unwrap(), [key]);
        assert!(saved_text(&conn, 1).unwrap().is_none());
        assert_eq!(db::storage_usage(&conn).unwrap().ordinary_bytes, 50);
    }

    #[test]
    fn soft_deletion_hides_text_until_undo_and_permanent_deletion_purges_it() {
        let dir = tempfile::tempdir().unwrap();
        let (mut conn, images, key) = fixture(dir.path());
        let rev = set_saved(&mut conn, &images, 1, &key, None, Some("票号"), 0).unwrap();
        let delete = |conn: &Connection| {
            db::batch_update(conn, &[1], db::BatchAction::Delete, None)
                .unwrap()
                .unwrap()
        };
        let deadline = delete(&conn);
        assert!(load_saved(&conn, 1, 0).is_err());
        assert!(set_saved(&mut conn, &images, 1, &key, rev.as_deref(), None, 0).is_err());
        assert!(db::export_one(&conn, 1).unwrap().is_none());
        assert!(db::list(&conn, db::Scope::All, "票号").unwrap().is_empty());
        assert_eq!(db::undo_delete(&conn, deadline).unwrap(), 1);
        assert_eq!(load_saved(&conn, 1, 0).unwrap().text, "票号");
        let deadline = delete(&conn);
        assert_eq!(db::finish_deletes(&conn, deadline).unwrap(), [key]);
        assert!(saved_text(&conn, 1).unwrap().is_none());
    }
}
