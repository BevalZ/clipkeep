//! Disk-backed import staging: memory grows with one record, not with the backup.
use crate::{db, images};
use base64::{Engine as _, engine::general_purpose::STANDARD};
use serde::{
    Deserialize, Serialize,
    de::{self, DeserializeSeed, MapAccess, SeqAccess, Visitor},
};
use std::{
    fmt,
    fs::File,
    io::{BufReader, BufWriter, Read, Seek, Write},
    path::Path,
};

// Stable on-disk identity shared by the importer and exporter, independent of branding.
pub const APP_ID: &str = "clipkeep";
pub const VERSION: u32 = 1;

#[derive(Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BundleGroup {
    pub id: i64,
    pub name: String,
    pub sort_order: i64,
}

#[derive(Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BundleClip {
    pub kind: String,
    pub text: Option<String>,
    pub image_b64: Option<String>,
    pub favorite: bool,
    pub pinned: bool,
    pub group_id: Option<i64>,
    pub created_at: i64,
    pub updated_at: i64,
    #[serde(default)]
    pub meta: db::ClipMeta,
}

impl BundleClip {
    pub fn from_raw(raw: db::RawClip, png: Option<Vec<u8>>) -> Self {
        Self {
            image_b64: png.map(|bytes| STANDARD.encode(bytes)),
            text: (raw.kind == db::KIND_TEXT).then_some(raw.content),
            kind: raw.kind,
            favorite: raw.favorite,
            pinned: raw.pinned,
            group_id: raw.group_id,
            created_at: raw.created_at,
            updated_at: raw.updated_at,
            meta: raw.meta,
        }
    }
}

struct Clips<'a, F>(&'a mut F);
impl<'de, F: FnMut(BundleClip) -> Result<(), String>> DeserializeSeed<'de> for Clips<'_, F> {
    type Value = ();
    fn deserialize<D: de::Deserializer<'de>>(self, d: D) -> Result<(), D::Error> {
        d.deserialize_seq(self)
    }
}
impl<'de, F: FnMut(BundleClip) -> Result<(), String>> Visitor<'de> for Clips<'_, F> {
    type Value = ();
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("clips array")
    }
    fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<(), A::Error> {
        while let Some(clip) = seq.next_element::<BundleClip>()? {
            (self.0)(clip).map_err(de::Error::custom)?;
        }
        Ok(())
    }
}
struct BundleVisitor<F>(F);
impl<'de, F: FnMut(BundleClip) -> Result<(), String>> Visitor<'de> for BundleVisitor<F> {
    type Value = Vec<BundleGroup>;
    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("拾贴 ClipFerry 备份对象")
    }
    fn visit_map<A: MapAccess<'de>>(mut self, mut map: A) -> Result<Self::Value, A::Error> {
        let (mut app, mut version, mut groups, mut clips) = (None, None, None, false);
        while let Some(key) = map.next_key::<String>()? {
            match key.as_str() {
                "app" if app.is_none() => app = Some(map.next_value::<String>()?),
                "version" if version.is_none() => version = Some(map.next_value::<u32>()?),
                "groups" if groups.is_none() => groups = Some(map.next_value()?),
                "clips" if !clips => {
                    map.next_value_seed(Clips(&mut self.0))?;
                    clips = true;
                }
                "app" | "version" | "groups" | "clips" => {
                    return Err(de::Error::custom("重复的备份字段"));
                }
                _ => {
                    map.next_value::<de::IgnoredAny>()?;
                }
            }
        }
        if app.as_deref() != Some(APP_ID) || version != Some(VERSION) || !clips {
            return Err(de::Error::custom("备份标识或版本无效"));
        }
        groups.ok_or_else(|| de::Error::missing_field("groups"))
    }
}

pub fn read(
    reader: impl Read,
    on_clip: impl FnMut(BundleClip) -> Result<(), String>,
) -> Result<Vec<BundleGroup>, String> {
    let mut deserializer = serde_json::Deserializer::from_reader(reader);
    let groups =
        serde::de::Deserializer::deserialize_map(&mut deserializer, BundleVisitor(on_clip))
            .map_err(|e| e.to_string())?;
    deserializer.end().map_err(|e| e.to_string())?;
    Ok(groups)
}

pub struct Staged {
    // Close the spool before deleting the directory (also works on Windows).
    pub rows: File,
    pub groups: Vec<BundleGroup>,
    pub images: images::ImageStore,
    pub count: usize,
    pub image_count: usize,
    pub ocr_count: usize,
    _directory: tempfile::TempDir,
}

pub fn stage(reader: impl Read, data_dir: &Path) -> Result<Staged, String> {
    let directory = tempfile::Builder::new()
        .prefix("import-")
        .tempdir_in(data_dir)
        .map_err(|e| e.to_string())?;
    let images = images::ImageStore::new(directory.path()).map_err(|e| e.to_string())?;
    let mut rows = tempfile::tempfile_in(directory.path()).map_err(|e| e.to_string())?;
    let mut writer = BufWriter::new(&mut rows);
    let mut count = 0;
    let mut image_count = 0;
    let mut ocr_count = 0;
    let groups = read(BufReader::new(reader), |clip| {
        clip.meta.validate_ocr(&clip.kind)?;
        ocr_count += usize::from(clip.meta.ocr_text.is_some());
        let (kind, content, hash, width, height, size) =
            match (clip.kind.as_str(), clip.text, clip.image_b64) {
                (db::KIND_TEXT, Some(text), _) => {
                    let hash = db::text_hash(&text);
                    let size = text.len() as i64;
                    (db::KIND_TEXT, text, hash, None, None, size)
                }
                (db::KIND_IMAGE, _, Some(encoded)) => {
                    image_count += 1;
                    let _work = images::IMAGE_WORK.lock().map_err(|e| e.to_string())?;
                    let png = STANDARD.decode(&encoded).map_err(|_| "图片数据损坏")?;
                    drop(encoded);
                    let rgba = images::decode_png(&png)?;
                    drop(png);
                    let hash = images::hash(&rgba);
                    let saved = images.write(&rgba, &hash)?;
                    (
                        db::KIND_IMAGE,
                        saved.file,
                        hash,
                        Some(saved.width as i64),
                        Some(saved.height as i64),
                        saved.bytes as i64,
                    )
                }
                _ => return Err("备份条目类型或内容无效".into()),
            };
        let row = db::RawClip {
            kind: kind.into(),
            content,
            hash,
            width,
            height,
            size,
            favorite: clip.favorite,
            pinned: clip.pinned,
            group_id: clip.group_id,
            created_at: clip.created_at,
            updated_at: clip.updated_at,
            meta: clip.meta,
        };
        serde_json::to_writer(&mut writer, &row).map_err(|e| e.to_string())?;
        writer.write_all(b"\n").map_err(|e| e.to_string())?;
        count += 1;
        Ok(())
    })?;
    writer.flush().map_err(|e| e.to_string())?;
    drop(writer);
    rows.rewind().map_err(|e| e.to_string())?;
    Ok(Staged {
        rows,
        groups,
        images,
        count,
        image_count,
        ocr_count,
        _directory: directory,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn accepts_field_order_and_rejects_trailing_or_duplicate_data() {
        let valid = r#"{"clips":[],"groups":[],"version":1,"app":"clipkeep"}"#;
        assert!(read(valid.as_bytes(), |_| Ok(())).is_ok());
        for bad in [
            format!("{valid}x"),
            valid.replace("clipkeep", "ClipFerry"),
            valid.replace("\"version\":1", "\"version\":2"),
            valid.replace("\"groups\":[]", "\"groups\":[],\"groups\":[]"),
        ] {
            assert!(read(bad.as_bytes(), |_| Ok(())).is_err());
        }
    }
    #[test]
    fn restored_metadata_survives_streaming_and_repeated_imports() {
        let dir = tempfile::tempdir().unwrap();
        let conn = db::open(&dir.path().join("clips.db")).unwrap();
        let json = r#"{"app":"clipkeep","version":1,"groups":[],"clips":[{"kind":"text","text":"Hi {{date}}","favorite":true,"pinned":true,"createdAt":10,"updatedAt":20,"meta":{"template":true,"note":"reply","appName":"demo.exe","useCount":23,"pinnedAt":15}}]}"#;
        let staged = stage(json.as_bytes(), dir.path()).unwrap();
        let row: db::RawClip = serde_json::from_reader(staged.rows).unwrap();
        db::import_clip(&conn, &row).unwrap();
        db::import_clip(&conn, &row).unwrap();
        let clip = db::export_one(&conn, 1).unwrap().unwrap();
        assert_eq!(clip.meta.note.as_deref(), Some("reply"));
        assert_eq!(clip.meta.use_count, 23);
        assert_eq!(clip.meta.app_name.as_deref(), Some("demo.exe"));
        assert_eq!(clip.meta.pinned_at, Some(15));
        assert!(clip.meta.template);
    }

    #[test]
    fn saved_image_text_roundtrips_and_merges_without_overwriting_local_edits() {
        let dir = tempfile::tempdir().unwrap();
        let store = images::ImageStore::new(dir.path()).unwrap();
        let img = images::Rgba {
            width: 1,
            height: 1,
            pixels: vec![0, 1, 2, 255],
        };
        let hash = images::hash(&img);
        let file = store.write(&img, &hash).unwrap().file.clone();
        let png = store.png_bytes(&file).unwrap();
        let mut source = db::open(&dir.path().join("source.db")).unwrap();
        let image = db::NewClip {
            kind: db::KIND_IMAGE,
            content: &file,
            hash: &hash,
            width: Some(1),
            height: Some(1),
            size: png.len() as i64,
            source: Some("travel.png"),
            app_name: None,
        };
        db::upsert(&source, &image, 0).unwrap();
        let export = |conn: &rusqlite::Connection| {
            let raw = db::export_one(conn, 1).unwrap().unwrap();
            assert_eq!(raw.size, png.len() as i64);
            let clip = BundleClip::from_raw(raw, Some(png.clone()));
            serde_json::json!({"app":"clipkeep","version":1,"groups":[],"clips":[clip]}).to_string()
        };
        let legacy = export(&source);
        assert!(!legacy.contains("ocrText"));
        let text = "  旅行票据\nB-00012  ";
        crate::ocr::set_saved(&mut source, &store, 1, &file, None, Some(text), 0).unwrap();
        db::upsert(&source, &image, 0).unwrap();
        let backup = export(&source);
        assert!(backup.contains("ocrText"));
        let mut restored = db::open(&dir.path().join("restored.db")).unwrap();
        let import = |conn: &rusqlite::Connection, data: &str, expected| {
            let staged = stage(data.as_bytes(), dir.path()).unwrap();
            assert_eq!(
                (staged.count, staged.image_count, staged.ocr_count),
                (1, 1, expected)
            );
            let row: db::RawClip = serde_json::from_reader(staged.rows).unwrap();
            assert_eq!(row.content, file);
            db::import_clip(conn, &row).unwrap();
        };
        import(&restored, &legacy, 0);
        assert!(
            db::list(&restored, db::Scope::All, "/ocr")
                .unwrap()
                .is_empty()
        );
        import(&restored, &backup, 1);
        let loaded = crate::ocr::load_saved(&restored, 1, 0).unwrap();
        assert_eq!(loaded.text, text);
        assert_eq!(
            db::storage_usage(&restored).unwrap().ordinary_bytes,
            (png.len() + text.len()) as i64
        );
        crate::ocr::set_saved(
            &mut restored,
            &store,
            1,
            &file,
            loaded.revision.as_deref(),
            Some("本机修正"),
            0,
        )
        .unwrap();
        import(&restored, &backup, 1);
        import(&restored, &legacy, 0);
        assert_eq!(db::list(&restored, db::Scope::All, "").unwrap().len(), 1);
        assert_eq!(
            crate::ocr::load_saved(&restored, 1, 0).unwrap().text,
            "本机修正"
        );
        assert_eq!(
            db::storage_usage(&restored).unwrap().ordinary_bytes,
            (png.len() + "本机修正".len()) as i64
        );
    }

    #[test]
    fn invalid_ocr_metadata_is_rejected_during_preview() {
        let dir = tempfile::tempdir().unwrap();
        for (kind, text) in [
            ("text", "invalid"),
            ("image", "  "),
            ("image", "a\0b"),
            ("image", &"x".repeat(crate::lan_wire::MAX_TEXT_BYTES + 1)),
        ] {
            let bundle = serde_json::json!({
                "app":"clipkeep","version":1,"groups":[],"clips":[{
                    "kind":kind,"text":"content","favorite":false,"pinned":false,
                    "createdAt":1,"updatedAt":2,"meta":{"ocrText":text}
                }]
            });
            let error = stage(bundle.to_string().as_bytes(), dir.path())
                .err()
                .unwrap();
            assert!(
                error.contains("文字") || error.contains("识别结果"),
                "{error}"
            );
            assert_eq!(dir.path().read_dir().unwrap().count(), 0);
        }
    }

    #[test]
    fn stages_one_record_at_a_time_and_cleans_up_on_failure() {
        let directory = tempfile::tempdir().unwrap();
        let clip = r#"{"kind":"text","text":"你好","imageB64":null,"favorite":true,"pinned":false,"groupId":null,"createdAt":1,"updatedAt":2}"#;
        let json =
            format!(r#"{{"app":"clipkeep","version":1,"groups":[],"clips":[{clip},{clip}]}}"#);
        let staged = stage(json.as_bytes(), directory.path()).unwrap();
        assert_eq!(staged.count, 2);
        let rows: Vec<_> = serde_json::Deserializer::from_reader(BufReader::new(&staged.rows))
            .into_iter::<db::RawClip>()
            .collect();
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].as_ref().unwrap().content, "你好");
        assert_eq!(rows[0].as_ref().unwrap().meta.note, None);
        assert_eq!(rows[0].as_ref().unwrap().meta.ocr_text, None);
        assert_eq!(staged.ocr_count, 0);
        drop(staged);
        assert_eq!(directory.path().read_dir().unwrap().count(), 0);
        assert!(stage(format!("{json}broken").as_bytes(), directory.path()).is_err());
        assert_eq!(directory.path().read_dir().unwrap().count(), 0);
    }
}
