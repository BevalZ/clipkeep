//! Explicit, whole-history review. Saving and startup repair still use exact equality.
use super::write_atomic;
use rusqlite::{Connection, Result, params};
use serde::Serialize;
use std::borrow::Cow;
use std::cmp::Reverse;
use std::collections::HashSet;

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Preview {
    pub groups: Vec<Group>,
    pub delete_count: usize,
    pub revision: String,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Group {
    keep: Item,
    remove: Vec<Item>,
    group_ids: Vec<i64>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Item {
    id: i64,
    preview: String,
    bytes: usize,
    favorite: bool,
    has_note: bool,
    group_ids: Vec<i64>,
    updated_at: i64,
    #[serde(skip)]
    metadata: Metadata,
}

// Never send full notes or stored content to the review dialog.
#[derive(Serialize)]
struct Metadata {
    note: Option<String>,
    fav_at: Option<i64>,
    pinned: bool,
    pinned_at: Option<i64>,
    template: bool,
    created_at: i64,
    // Counts are accumulated at commit, never used for matching, priority
    // or deciding whether a review is still current.
    #[serde(skip)]
    use_count: i64,
}

impl Item {
    fn priority(&self) -> (u8, i64, i64) {
        let fields = u8::from(self.favorite)
            + u8::from(self.has_note)
            + u8::from(!self.group_ids.is_empty());
        (fields, self.updated_at, self.id)
    }
}

/// Ignore only outer whitespace, line-ending style and whitespace at the
/// right of a line. Preserve case, interior indentation and repeated lines.
fn normalized(text: &str) -> Cow<'_, str> {
    let text = text.trim();
    if !text.contains('\r')
        && text
            .split('\n')
            .all(|line| !line.ends_with(char::is_whitespace))
    {
        return Cow::Borrowed(text);
    }
    let mut out = String::with_capacity(text.len());
    for (index, line) in text.split('\n').enumerate() {
        if index > 0 {
            out.push('\n');
        }
        out.push_str(line.trim_end());
    }
    Cow::Owned(out)
}

/// Store only fixed-size candidate keys, even for multi-MB clipboard entries.
/// Images are already keyed by their exact content hash (clips.hash UNIQUE).
/// Neither filenames nor OCR nor unknown kinds are evidence of a second copy.
fn candidates(conn: &Connection) -> Result<Vec<([u8; 32], i64)>> {
    let mut stmt =
        conn.prepare("SELECT id, content FROM clips WHERE delete_at IS NULL AND kind='text'")?;
    let mut keys = stmt
        .query_map([], |row| {
            let text = row.get_ref(1)?.as_str()?;
            let key = blake3::hash(normalized(text).as_bytes());
            Ok((*key.as_bytes(), row.get(0)?))
        })?
        .collect::<Result<Vec<_>>>()?;
    keys.sort_unstable();
    Ok(keys)
}

fn excerpt(text: &str, mask: bool) -> String {
    if mask && crate::search::sensitive(text) {
        return "敏感内容 · 已遮罩".into();
    }
    let mut chars = text.trim().chars();
    let mut preview: String = chars.by_ref().take(120).collect();
    if chars.next().is_some() {
        preview.push('…');
    }
    if preview.is_empty() {
        "（空白文本）".into()
    } else {
        preview
    }
}

pub fn preview(conn: &Connection, mask: bool) -> Result<Preview> {
    let keys = candidates(conn)?;
    let mut groups = Vec::new();
    let mut delete_count = 0;
    let mut revision = blake3::Hasher::new();
    let mut fetch = conn.prepare(
        "SELECT content, favorite, note, group_id, updated_at, fav_at, pinned,
                pinned_at, template, created_at, use_count
         FROM clips WHERE id=?1 AND kind='text' AND delete_at IS NULL",
    )?;
    let mut extras =
        conn.prepare("SELECT group_id FROM clip_extra_groups WHERE clip_id=?1 ORDER BY group_id")?;
    for rows in keys
        .chunk_by(|a, b| a.0 == b.0)
        .filter(|rows| rows.len() > 1)
    {
        // A digest is only a candidate. Recheck full strings before proposing
        // any deletion, keeping just one normalized body at a time.
        let mut expected = None;
        let mut items = Vec::with_capacity(rows.len());
        for &(_, id) in rows {
            let mut result = fetch.query([id])?;
            let row = result.next()?.ok_or(rusqlite::Error::QueryReturnedNoRows)?;
            let text = row.get_ref(0)?.as_str()?;
            let key = normalized(text);
            if let Some(first) = &expected {
                if first != key.as_ref() {
                    items.clear();
                    break;
                }
            } else {
                expected = Some(key.into_owned());
            }
            let note: Option<String> = row.get(2)?;
            let mut group_ids = Vec::from_iter(row.get::<_, Option<i64>>(3)?);
            if !group_ids.is_empty() {
                for other in extras.query_map([id], |row| row.get::<_, i64>(0))? {
                    group_ids.push(other?);
                }
            }
            let item = Item {
                id,
                preview: excerpt(text, mask),
                bytes: text.len(),
                favorite: row.get(1)?,
                has_note: note.as_ref().is_some_and(|s| !s.trim().is_empty()),
                group_ids,
                updated_at: row.get(4)?,
                metadata: Metadata {
                    note,
                    fav_at: row.get(5)?,
                    pinned: row.get(6)?,
                    pinned_at: row.get(7)?,
                    template: row.get(8)?,
                    created_at: row.get(9)?,
                    use_count: row.get(10)?,
                },
            };
            revision.update(blake3::hash(text.as_bytes()).as_bytes());
            serde_json::to_writer(&mut revision, &(&item, &item.metadata))
                .map_err(|_| rusqlite::Error::InvalidQuery)?;
            items.push(item);
        }
        if items.len() < 2 {
            continue;
        }
        items.sort_unstable_by_key(|item| Reverse(item.priority()));
        let mut seen = HashSet::new();
        let group_ids = items
            .iter()
            .flat_map(|item| item.group_ids.iter().copied())
            .filter(|id| seen.insert(*id))
            .collect();
        let keep = items.remove(0);
        delete_count += items.len();
        groups.push(Group {
            keep,
            remove: items,
            group_ids,
        });
    }
    groups.sort_unstable_by_key(|group| Reverse((group.keep.updated_at, group.keep.id)));
    Ok(Preview {
        groups,
        delete_count,
        revision: revision.finalize().to_hex().to_string(),
    })
}

/// A preview owns no transaction while waiting for confirmation. A stale review
/// or an empty revision can never authorize a different set of deletions.
pub fn confirm(conn: &Connection, revision: &str, mask: bool) -> Result<Option<usize>> {
    if revision.is_empty() {
        return Ok(None);
    }
    write_atomic(conn, || {
        let review = preview(conn, mask)?;
        if review.revision != revision {
            return Ok(None);
        }
        let mut deleted = 0;
        let mut delete =
            conn.prepare_cached("DELETE FROM clips WHERE id=?1 AND delete_at IS NULL")?;
        for group in &review.groups {
            merge(conn, group)?;
            for item in &group.remove {
                deleted += delete.execute([item.id])?;
            }
        }
        if deleted != review.delete_count {
            return Err(rusqlite::Error::QueryReturnedNoRows);
        }
        Ok(Some(deleted))
    })
}

fn merge(conn: &Connection, group: &Group) -> Result<()> {
    let keep = &group.keep;
    let all = || std::iter::once(keep).chain(&group.remove);
    let mut seen = HashSet::new();
    let notes: Vec<_> = all()
        .filter_map(|i| i.metadata.note.as_deref())
        .filter(|s| !s.is_empty() && seen.insert(*s))
        .collect();
    let updated = conn
        .prepare_cached(
            "UPDATE clips SET favorite=?2, fav_at=?3, pinned=?4, pinned_at=?5, template=?6,
            created_at=?7, updated_at=?8, use_count=?9, note=NULLIF(?10,''), group_id=?11
         WHERE id=?1 AND delete_at IS NULL",
        )?
        .execute(params![
            keep.id,
            all().any(|i| i.favorite),
            all().filter_map(|i| i.metadata.fav_at).max(),
            all().any(|i| i.metadata.pinned),
            all().filter_map(|i| i.metadata.pinned_at).max(),
            all().any(|i| i.metadata.template),
            all().map(|i| i.metadata.created_at).min(),
            all().map(|i| i.updated_at).max(),
            all().fold(0i64, |sum, i| sum.saturating_add(i.metadata.use_count)),
            notes.join(" · "),
            group.group_ids.first(),
        ])?;
    if updated != 1 {
        return Err(rusqlite::Error::QueryReturnedNoRows);
    }
    let mut add = conn.prepare_cached(
        "INSERT OR IGNORE INTO clip_extra_groups (clip_id,group_id) VALUES (?1,?2)",
    )?;
    for id in group.group_ids.iter().skip(1) {
        add.execute(params![keep.id, id])?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::db::{self, BatchAction, Scope};
    use std::path::Path;

    fn memory() -> Connection {
        db::open(Path::new(":memory:")).unwrap()
    }

    // Raw inserts model legacy rows with distinct stored hashes for equal text.
    fn add(conn: &Connection, text: &str, updated: i64) -> i64 {
        conn.execute(
            "INSERT INTO clips (kind, content, preview, hash, size, created_at, updated_at)
             VALUES ('text', ?1, ?1, hex(randomblob(32)), octet_length(?1), ?2, ?2)",
            params![text, updated],
        )
        .unwrap();
        conn.last_insert_rowid()
    }

    fn count(conn: &Connection) -> i64 {
        conn.query_row("SELECT count(*) FROM clips", [], |r| r.get(0))
            .unwrap()
    }

    fn clear(conn: &Connection) -> usize {
        let review = preview(conn, true).unwrap();
        confirm(conn, &review.revision, true).unwrap().unwrap()
    }

    #[test]
    fn exact_and_format_only_groups_require_a_current_confirmation() {
        let conn = memory();
        let old = add(&conn, "same", 1);
        let newest = add(&conn, "same", 1);
        add(&conn, " \t甲  \r\n  乙\t\r\n\r\n丙　\n", 2);
        let original = "甲\n  乙\n\n丙 ";
        let keep = add(&conn, original, 4);
        add(&conn, "\n甲\t\n  乙　\n \n丙", 3);
        let review = preview(&conn, true).unwrap();
        assert_eq!(review.groups.len(), 2);
        assert_eq!(review.delete_count, 3);
        assert_eq!(review.groups[0].keep.id, keep);
        assert_eq!(review.groups[0].remove.len(), 2);
        assert_eq!(review.groups[1].keep.id, newest);
        assert_eq!(review.groups[1].remove[0].id, old);
        assert_eq!(count(&conn), 5);
        for revision in ["", "unreviewed"] {
            assert_eq!(confirm(&conn, revision, true).unwrap(), None);
        }
        db::toggle_favorite(&conn, old).unwrap();
        assert_eq!(confirm(&conn, &review.revision, true).unwrap(), None);
        assert_eq!(count(&conn), 5);
        let fresh = preview(&conn, true).unwrap();
        assert_eq!(confirm(&conn, &fresh.revision, true).unwrap(), Some(3));
        assert_eq!(db::get(&conn, keep).unwrap().unwrap().1, original);
        assert!(db::get(&conn, old).unwrap().is_some());
        assert_eq!(confirm(&conn, &fresh.revision, true).unwrap(), None);
        assert_eq!(count(&conn), 2);
        assert_eq!(clear(&conn), 0);
    }

    #[test]
    fn merges_all_metadata_before_deleting_and_keeps_real_group_memberships() {
        let conn = memory();
        let groups = ["甲", "乙", "丙"].map(|name| db::create_group(&conn, name).unwrap().id);
        let keep = add(&conn, "文稿 ", 10);
        let other = add(&conn, " 文稿", 20);
        let third = add(&conn, "文稿", 30);
        let fourth = add(&conn, "\n文稿", 40);
        let long = "正".repeat(120);
        db::set_details(&conn, keep, &long, true).unwrap();
        db::set_group(&conn, keep, Some(groups[0])).unwrap();
        db::set_details(&conn, other, "#待办", false).unwrap();
        db::set_group(&conn, other, Some(groups[1])).unwrap();
        db::set_group(&conn, third, Some(groups[2])).unwrap();
        db::set_details(&conn, fourth, "#待办", false).unwrap();
        db::toggle_pinned(&conn, third).unwrap();
        conn.execute("UPDATE clips SET use_count=900 WHERE id=?1", [fourth])
            .unwrap();
        let review = preview(&conn, false).unwrap();
        assert_eq!(review.groups[0].keep.id, keep);
        assert_eq!(review.groups[0].group_ids, groups);
        db::touch(&conn, fourth, false).unwrap();
        assert_eq!(confirm(&conn, &review.revision, false).unwrap(), Some(3));
        let row = db::export_one(&conn, keep).unwrap().unwrap();
        assert_eq!(row.content, "文稿 ");
        assert!(row.pinned && row.favorite && row.meta.template);
        assert_eq!(row.created_at, 10);
        assert_eq!(row.updated_at, 40);
        assert_eq!(row.meta.use_count, 904);
        assert_eq!(row.meta.note.unwrap(), long + " · #待办");
        for id in groups {
            for query in ["", "/note #待办", "/freq"] {
                let rows = db::list(&conn, Scope::Group(id), query).unwrap();
                assert_eq!(rows.len(), 1);
                assert_eq!(rows[0].id, keep);
                assert_eq!(rows[0].extra_group_ids, groups[1..]);
            }
        }
        let another = add(&conn, "文稿\t", 50);
        db::toggle_favorite(&conn, another).unwrap();
        assert_eq!(clear(&conn), 1);
        db::delete_group(&conn, groups[0], false).unwrap();
        let item = db::list(&conn, Scope::Group(groups[1]), "")
            .unwrap()
            .remove(0);
        assert_eq!(item.group_id, Some(groups[1]));
        assert_eq!(item.extra_group_ids, [groups[2]]);
        db::batch_update(&conn, &[keep], BatchAction::Move, None).unwrap();
        assert!(
            db::list(&conn, Scope::Group(groups[2]), "")
                .unwrap()
                .is_empty()
        );
    }

    #[test]
    fn transfers_missing_fields_to_the_winner_and_preserves_count() {
        let conn = memory();
        let group = db::create_group(&conn, "工作").unwrap().id;
        let first = add(&conn, "text", 3);
        let second = add(&conn, "text ", 2);
        db::set_group(&conn, first, Some(group)).unwrap();
        db::set_details(&conn, first, "备注", false).unwrap();
        db::toggle_favorite(&conn, second).unwrap();
        assert_eq!(clear(&conn), 1);
        let clip = db::export_one(&conn, first).unwrap().unwrap();
        assert!(clip.favorite);
        assert_eq!(clip.meta.use_count, 2);
        let newer = add(&conn, "\ntext", 5);
        db::set_details(&conn, newer, "模板", true).unwrap();
        db::set_group(&conn, newer, Some(group)).unwrap();
        assert_eq!(clear(&conn), 1);
        assert_eq!(
            db::export_one(&conn, newer)
                .unwrap()
                .unwrap()
                .meta
                .note
                .as_deref(),
            Some("模板 · 备注")
        );
    }

    #[test]
    fn leaves_distinct_content_pending_deletes_and_uncertain_non_text_alone() {
        let conn = memory();
        assert_eq!(clear(&conn), 0);
        for text in [
            "a\nb",
            "a\n b",
            "a\n\nb",
            "a\nb\nb",
            "A\nb",
            "a b",
            "a  b",
            "photo.png",
        ] {
            add(&conn, text, 1);
        }
        conn.execute("UPDATE clips SET use_count=100000", [])
            .unwrap();
        let hidden = add(&conn, " a b", 2);
        db::batch_update(&conn, &[hidden], BatchAction::Delete, None).unwrap();
        for kind in ["image", "image", "file", "file"] {
            conn.execute(
                "INSERT INTO clips(kind,content,hash,created_at,updated_at)
                 VALUES (?1,'photo.png',hex(randomblob(32)),1,1)",
                [kind],
            )
            .unwrap();
        }
        assert!(preview(&conn, true).unwrap().groups.is_empty());
        assert_eq!(clear(&conn), 0);
        assert_eq!(count(&conn), 13);
    }

    #[test]
    fn changed_content_new_matches_or_notes_invalidate_review_and_preview_is_masked() {
        let conn = memory();
        let id = add(&conn, "验证码示例", 2);
        add(&conn, "验证码示例 ", 1);
        db::set_details(&conn, id, "私密备注", false).unwrap();
        let review = preview(&conn, true).unwrap();
        let json = serde_json::to_string(&review).unwrap();
        assert!(!json.contains("验证码示例") && !json.contains("私密备注"));
        assert!(json.contains("已遮罩"));
        db::set_details(&conn, id, "更改备注", false).unwrap();
        assert_eq!(confirm(&conn, &review.revision, true).unwrap(), None);
        let review = preview(&conn, true).unwrap();
        add(&conn, " 验证码示例", 3);
        assert_eq!(confirm(&conn, &review.revision, true).unwrap(), None);
        let review = preview(&conn, true).unwrap();
        conn.execute("UPDATE clips SET content='验证码示例  ' WHERE id=?1", [id])
            .unwrap();
        assert_eq!(confirm(&conn, &review.revision, true).unwrap(), None);
        assert_eq!(count(&conn), 3);
    }

    #[test]
    fn survives_reopen_exact_edit_and_explicit_move() {
        let temp = tempfile::tempdir().unwrap();
        let path = temp.path().join("history.db");
        let conn = db::open(&path).unwrap();
        let first = db::create_group(&conn, "甲").unwrap().id;
        let second = db::create_group(&conn, "乙").unwrap().id;
        let a = add(&conn, "copy", 1);
        let b = add(&conn, "copy ", 2);
        db::set_group(&conn, a, Some(first)).unwrap();
        db::set_group(&conn, b, Some(second)).unwrap();
        db::set_details(&conn, a, "一", false).unwrap();
        db::set_details(&conn, b, "二", false).unwrap();
        assert_eq!(clear(&conn), 1);
        drop(conn);
        let conn = db::open(&path).unwrap();
        assert_eq!(db::list(&conn, Scope::Group(first), "").unwrap()[0].id, b);
        let edit = add(&conn, "draft", 3);
        db::set_details(&conn, edit, "三", false).unwrap();
        db::edit_text(&conn, edit, "copy ", 0).unwrap();
        for id in [first, second] {
            let rows = db::list(&conn, Scope::Group(id), "").unwrap();
            assert_eq!(rows.len(), 1);
            assert_eq!(rows[0].id, edit);
            assert_eq!(rows[0].note.as_deref(), Some("三 · 二 · 一"));
        }
        db::set_group(&conn, edit, None).unwrap();
        for id in [first, second] {
            assert!(db::list(&conn, Scope::Group(id), "").unwrap().is_empty());
        }
    }

    #[test]
    fn review_is_not_limited_to_the_history_page_or_preview_length() {
        let conn = memory();
        let tx = conn.unchecked_transaction().unwrap();
        for i in 0..1001 {
            let text = format!("第 {i} 组");
            add(&tx, &text, 1);
            add(&tx, &format!(" {text}"), 2);
        }
        let prefix = "长".repeat(db::PREVIEW_CHARS + 1);
        add(&tx, &format!("{prefix}甲"), 1);
        add(&tx, &format!("{prefix}乙"), 2);
        tx.commit().unwrap();
        let review = preview(&conn, false).unwrap();
        assert_eq!(review.groups.len(), 1001);
        assert_eq!(review.delete_count, 1001);
        assert_eq!(confirm(&conn, &review.revision, false).unwrap(), Some(1001));
        assert_eq!(count(&conn), 1003);
        assert_eq!(clear(&conn), 0);
    }

    #[test]
    fn images_use_the_existing_unique_hash_not_similar_text_or_usage() {
        let conn = memory();
        for hash in ["a".repeat(64), "a".repeat(64), "b".repeat(64)] {
            let clip = db::NewClip {
                kind: db::KIND_IMAGE,
                content: &format!("{hash}.png"),
                hash: &hash,
                width: Some(4),
                height: Some(4),
                size: 60,
                source: Some("same.png"),
                app_name: None,
            };
            db::upsert(&conn, &clip, 0).unwrap();
        }
        conn.execute(
            "INSERT INTO image_ocr(clip_id,body) SELECT id,'same text' FROM clips",
            [],
        )
        .unwrap();
        add(&conn, "same text", 1);
        assert_eq!(clear(&conn), 0);
        let images = db::list(&conn, Scope::All, "/img /freq").unwrap();
        assert_eq!(images.len(), 2);
        assert_eq!(images[0].use_count, 2);
        assert!(images.iter().all(|image| image.has_ocr));
    }

    #[test]
    fn failure_rolls_back_earlier_groups_and_metadata() {
        let conn = memory();
        let keep = add(&conn, "first", 4);
        let remove = add(&conn, "first ", 3);
        db::set_details(&conn, keep, "A", false).unwrap();
        db::set_details(&conn, remove, "B", false).unwrap();
        add(&conn, "second", 2);
        add(&conn, "second ", 1);
        conn.execute_batch(
            "CREATE TRIGGER block_second BEFORE DELETE ON clips WHEN OLD.content='second '
             BEGIN SELECT RAISE(ABORT, 'simulated failure'); END;",
        )
        .unwrap();
        let before = preview(&conn, true).unwrap();
        assert!(confirm(&conn, &before.revision, true).is_err());
        assert_eq!(count(&conn), 4);
        assert_eq!(preview(&conn, true).unwrap().revision, before.revision);
    }
}
