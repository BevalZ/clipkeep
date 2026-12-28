//! Transient OCR results. Never store them in the history or its backups.
#[cfg(any(windows, test))]
use crate::{db, images::ImageStore, lan_wire::MAX_TEXT_BYTES};
#[cfg(any(windows, test))]
use rusqlite::Connection;
use serde::{Deserialize, Serialize};

#[derive(Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Draft {
    pub text: String,
    pub image_key: String,
    pub session: u64,
}

#[cfg(any(windows, test))]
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

#[cfg(any(windows, test))]
pub fn image_key(conn: &Connection, id: i64) -> Result<String, String> {
    match db::get(conn, id).map_err(|e| e.to_string())? {
        Some((kind, key)) if kind == db::KIND_IMAGE => Ok(key),
        _ => Err("原图片记录已失效".into()),
    }
}

/// Recheck after recognition or editing. A soft-deleted row is already unavailable.
#[cfg(any(windows, test))]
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

    #[test]
    fn requires_the_same_live_image_and_original_file() {
        let dir = tempfile::tempdir().unwrap();
        let conn = db::open(&dir.path().join("test.db")).unwrap();
        let images = ImageStore::new(dir.path()).unwrap();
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
}
