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
        confirmation: mcp::Confirmation,
    ) -> mcp::RpcResponse {
        let authorized = || {
            self.mcp
                .lock()
                .is_ok_and(|broker| broker.check_confirmation(&confirmation).is_ok())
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
            .take_resolution(&request.request_id, 3)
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
        let response = core.mcp_history_response(json!(7), confirmed);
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
            let response = core.mcp_history_response(json!(1), confirmation);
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
        let response = core.mcp_history_response(json!(8), confirmed);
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
            core.mcp_history_response(json!(9), confirmed)
                .result
                .is_none()
        );
        let confirmed = approve(&core, &session, vec![first]);
        core.select_mcp_history(vec![second]).unwrap();
        assert!(
            core.mcp_history_response(json!(10), confirmed)
                .result
                .is_none()
        );
    }
    #[cfg(any(target_os = "linux", target_os = "macos"))]
    #[test]
    fn listener_start_and_stop_keep_the_broker_in_sync() {
        let dir = tempfile::tempdir().unwrap();
        let mut core = Core::for_test(dir.path());
        let run_dir = dir.path().join("mcp");
        let socket = run_dir.join("clipferry.sock");
        assert!(crate::start_mcp_worker(&core, |_| {}).is_err());
        assert!(!run_dir.exists());
        let path = dir.path().join("history.db");
        core.db = std::sync::Mutex::new(db::open(&path).unwrap());
        core.history = Some(HistoryReader::open(&path).unwrap());
        std::fs::create_dir(&run_dir).unwrap();
        std::fs::write(&socket, b"fixture").unwrap();
        assert!(crate::start_mcp_worker(&core, |_| {}).is_err());
        assert!(!core.mcp.lock().unwrap().enabled());
        assert_eq!(std::fs::read(&socket).unwrap(), b"fixture");
        std::fs::remove_file(&socket).unwrap();
        crate::start_mcp_worker(&core, |_| {}).unwrap();
        assert!(socket.exists() && core.mcp.lock().unwrap().enabled());
        crate::stop_mcp_listener(&core);
        assert!(!socket.exists() && !core.mcp.lock().unwrap().enabled());
    }

    #[cfg(any(target_os = "linux", target_os = "macos"))]
    #[test]
    fn unix_socket_checks_permissions_and_confirms_each_read() {
        use std::io::{BufRead, BufReader};
        use std::os::unix::fs::PermissionsExt;
        use std::os::unix::net::UnixStream;
        use std::time::Duration;

        let (dir, core, _) = fixture();
        let id = add(&core, "selected synthetic text");
        core.select_mcp_history(vec![id]).unwrap();
        let listener = mcp::bind_local_listener(dir.path()).unwrap();
        let run_dir = dir.path().join("mcp");
        let path = run_dir.join("clipferry.sock");
        assert_eq!(
            run_dir.metadata().unwrap().permissions().mode() & 0o777,
            0o700
        );
        assert_eq!(path.metadata().unwrap().permissions().mode() & 0o777, 0o600);
        let mut stream = UnixStream::connect(path).unwrap();
        assert!(mcp::peer_is_current_user(&stream));
        stream
            .set_read_timeout(Some(Duration::from_secs(2)))
            .unwrap();
        let (peer, _) = listener.accept().unwrap();
        let prompts = std::sync::atomic::AtomicUsize::new(0);
        std::thread::scope(|scope| {
            scope.spawn(|| {
                crate::handle_mcp_connection(&core, peer, |prompt| {
                    assert_eq!(prompt.count, 1);
                    let mut broker = core.mcp.lock().unwrap();
                    match prompts.fetch_add(1, std::sync::atomic::Ordering::SeqCst) {
                        0 => broker.approve(&prompt.request_id, 2).unwrap(),
                        1 => broker.reject(&prompt.request_id, 3).unwrap(),
                        _ => panic!("unexpected prompt"),
                    }
                    true
                });
            });
            let mut source = BufReader::new(stream.try_clone().unwrap());
            let mut receive = || {
                let mut line = String::new();
                source.read_line(&mut line).unwrap();
                serde_json::from_str::<serde_json::Value>(&line).unwrap()
            };
            let challenge = receive();
            assert_eq!(challenge["kind"], "challenge");
            let mut exchange = |frame| {
                crate::write_mcp_line(&mut stream, &frame).unwrap();
                receive()
            };
            assert_eq!(
                exchange(json!({"kind":"auth","challenge":challenge["challenge"]})),
                json!({"kind":"ready","ok":true})
            );
            let init = exchange(json!({"jsonrpc":"2.0","id":1,"method":"initialize"}));
            assert_eq!(init["result"]["protocolVersion"], mcp::PROTOCOL_VERSION);
            let list = json!({"jsonrpc":"2.0","id":2,"method":"tools/list"});
            assert_eq!(exchange(list.clone())["result"], mcp::advertised_tools());
            let call = |id: i64| json!({"jsonrpc":"2.0","id":id,"method":"tools/call","params":{"name":"history_read_selected"}});
            assert_eq!(
                exchange(call(3))["result"]["items"][0]["text"],
                "selected synthetic text"
            );
            assert_eq!(exchange(call(4))["error"]["message"], "mcp_unavailable");
            core.mcp.lock().unwrap().set_enabled(false, 4);
            core.mcp.lock().unwrap().set_enabled(true, 5);
            assert_eq!(exchange(list)["error"]["message"], "mcp_unavailable");
            assert_eq!(exchange(call(5))["error"]["message"], "mcp_unavailable");
            stream.shutdown(std::net::Shutdown::Both).unwrap();
        });
        assert_eq!(prompts.into_inner(), 2);
    }
}
