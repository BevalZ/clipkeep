//! The desktop owns the selection. Only read its text after local confirmation.
use crate::Core;
use crate::mcp::{self, BrokerError, SelectedText};
#[cfg(any(unix, test))]
use crate::{db, search};

impl Core {
    pub(crate) fn select_mcp_history(&self, ids: Vec<i64>) -> Result<(), BrokerError> {
        let mut broker = self.mcp.lock().map_err(|_| BrokerError::Disabled)?;
        if !broker.enabled() {
            return Err(BrokerError::Disabled);
        }
        if ids.is_empty() || ids.len() > mcp::MAX_SELECTION || ids.iter().any(|id| *id <= 0) {
            return Err(BrokerError::InvalidRequest);
        }
        // Capture existing content versions only. Never fall back to the desktop writer.
        let reader = self.history.as_ref().ok_or(BrokerError::SelectionMissing)?;
        let items = reader
            .read(None, |conn| {
                let mut stmt = conn.prepare_cached(
                    "SELECT hash FROM clips WHERE id = ?1 AND kind = 'text' AND delete_at IS NULL",
                )?;
                ids.into_iter()
                    .map(|id| {
                        let hash = stmt.query_row([id], |row| row.get(0))?;
                        Ok(SelectedText { id, hash })
                    })
                    .collect()
            })
            .map_err(|_| BrokerError::SelectionMissing)?;
        broker.set_desktop_selection(items)
    }

    #[cfg(any(unix, test))]
    pub(crate) fn mcp_history_response(
        &self,
        id: serde_json::Value,
        confirmation: &mcp::Confirmation,
    ) -> mcp::RpcResponse {
        let authorized = || {
            self.mcp
                .lock()
                .is_ok_and(|broker| broker.check_confirmation(confirmation).is_ok())
        };
        if !authorized() {
            return mcp::rpc_error(id, -32000, "mcp_unavailable");
        }
        let Some(reader) = &self.history else {
            return mcp::rpc_error(id, -32000, "selection_unavailable");
        };
        let result = reader.read(None, |conn| {
            let mut items = Vec::with_capacity(confirmation.items.len());
            for item in &confirmation.items {
                let Some((kind, text)) = db::get(conn, item.id)? else {
                    return Ok(None);
                };
                if kind != db::KIND_TEXT
                    || text.len() > mcp::MAX_TEXT_BYTES
                    || search::sensitive(&text)
                    || db::text_hash(&text) != item.hash
                {
                    return Ok(None);
                }
                items.push(serde_json::json!({ "itemRef": mcp::item_ref(), "text": text }));
            }
            Ok(Some(items))
        });
        let Ok(Some(items)) = result else {
            return mcp::rpc_error(id, -32000, "selection_unavailable");
        };
        if !authorized() {
            return mcp::rpc_error(id, -32000, "mcp_unavailable");
        }
        mcp::rpc_result(id, serde_json::json!({ "items": items }))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::history::HistoryReader;
    use serde_json::json;

    fn fixture() -> (tempfile::TempDir, Core, String) {
        let dir = tempfile::tempdir().unwrap();
        let mut core = Core::for_test(dir.path());
        let path = dir.path().join("history.db");
        core.db = std::sync::Mutex::new(db::open(&path).unwrap());
        core.history = Some(HistoryReader::open(&path).unwrap());
        let session = {
            let mut broker = core.mcp.lock().unwrap();
            broker.set_enabled(true, 1);
            let (session, challenge) = broker.open_session(true).unwrap();
            broker.authenticate(&session, &challenge).unwrap();
            session
        };
        (dir, core, session)
    }

    fn add(core: &Core, text: &str) -> i64 {
        let conn = core.conn().unwrap();
        conn.execute(
            "INSERT INTO clips(kind, content, hash, created_at, updated_at, note)
             VALUES ('text', ?1, ?2, 1, 1, 'private note')",
            (text, db::text_hash(text)),
        )
        .unwrap();
        conn.last_insert_rowid()
    }

    fn approve(core: &Core, session: &str, ids: Vec<i64>) -> mcp::Confirmation {
        core.select_mcp_history(ids).unwrap();
        let mut broker = core.mcp.lock().unwrap();
        let request = broker
            .request_history_list(session, mcp::MAX_PAGE, 2)
            .unwrap();
        broker.approve(&request.request_id, 3).unwrap();
        broker
            .take_resolution(&request.request_id)
            .unwrap()
            .unwrap()
    }

    #[test]
    fn selected_sensitive_tail_rejects_the_whole_confirmed_read() {
        let (_dir, core, session) = fixture();
        let first = add(&core, "ordinary text");
        let prefix = "x".repeat(db::PREVIEW_CHARS + 1);
        assert!(!search::sensitive(&prefix));
        let sensitive = add(&core, &format!("{prefix}验证码"));
        let confirmed = approve(&core, &session, vec![first, sensitive]);
        let response = core.mcp_history_response(json!(7), &confirmed);
        assert_eq!(
            serde_json::to_value(response).unwrap(),
            json!({
                "jsonrpc":"2.0", "id":7, "error":{"code":-32000,"message":"selection_unavailable"}
            })
        );
        let audit = core.mcp.lock().unwrap();
        for record in audit.audit().records() {
            let rendered = format!("{record:?}");
            assert!(!rendered.contains(&prefix) && !rendered.contains("ordinary text"));
        }
    }

    #[test]
    fn pending_deletion_and_oversize_text_fail_without_partial_results() {
        let (_dir, core, session) = fixture();
        let safe = add(&core, "ordinary text");
        let pending = add(&core, "pending");
        let large = add(&core, &"文".repeat(mcp::MAX_TEXT_BYTES / 3 + 1));
        for id in [pending, large] {
            let confirmation = approve(&core, &session, vec![safe, id]);
            if id == pending {
                core.conn()
                    .unwrap()
                    .execute("UPDATE clips SET delete_at=1 WHERE id=?1", [pending])
                    .unwrap();
            }
            let response = core.mcp_history_response(json!(1), &confirmation);
            assert!(response.result.is_none());
            assert_eq!(response.error.unwrap().message, "selection_unavailable");
        }
    }

    #[test]
    fn confirmed_read_is_limited_to_unchanged_selected_text() {
        let (_dir, core, session) = fixture();
        let first = add(&core, "ordinary text");
        let second = add(&core, "unselected text");
        let confirmed = approve(&core, &session, vec![first]);
        let response = core.mcp_history_response(json!(8), &confirmed);
        let result = response.result.unwrap();
        let reference = result["items"][0]["itemRef"].as_str().unwrap();
        assert!(reference.starts_with("item-"));
        assert_eq!(
            result,
            json!({"items":[{"itemRef":reference, "text":"ordinary text"}]})
        );
        let confirmed = approve(&core, &session, vec![first]);
        db::edit_text(&core.conn().unwrap(), first, "changed since selection", 0).unwrap();
        assert!(
            core.mcp_history_response(json!(9), &confirmed)
                .result
                .is_none()
        );
        let confirmed = approve(&core, &session, vec![first]);
        core.select_mcp_history(vec![second]).unwrap();
        assert!(
            core.mcp_history_response(json!(10), &confirmed)
                .result
                .is_none()
        );
    }
}
