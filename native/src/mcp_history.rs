//! The desktop owns the selection. Only read its text after local confirmation.
use crate::Core;
use crate::mcp::{self, BrokerError, SelectedText};
#[cfg(any(unix, windows, test))]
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

    #[cfg(any(unix, windows, test))]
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
    #[cfg(any(windows, target_os = "linux", target_os = "macos"))]
    use crate::mcp::transport::Stream;
    use serde_json::json;
    #[cfg(any(windows, target_os = "linux", target_os = "macos"))]
    use std::sync::{Arc, atomic::AtomicBool};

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
    fn selection_and_text_boundaries_preserve_order_and_cap_results() {
        let (_dir, core, session) = fixture();
        assert_eq!(
            core.select_mcp_history(vec![]),
            Err(BrokerError::InvalidRequest)
        );
        let mut ids: Vec<_> = (0..20).map(|i| add(&core, &format!("item {i}"))).collect();
        ids.reverse();
        let page = approve(&core, &session, ids.clone());
        let result = core.mcp_history_response(json!(1), page).result.unwrap();
        let items = result["items"].as_array().unwrap();
        assert_eq!(items.len(), 10);
        for (i, item) in items.iter().enumerate() {
            assert_eq!(item["text"], format!("item {}", 19 - i));
        }
        ids.push(add(&core, "excess"));
        assert_eq!(
            core.select_mcp_history(ids),
            Err(BrokerError::InvalidRequest)
        );
        let text = "文".repeat(2730) + "ab";
        assert_eq!(text.len(), 8192);
        let max = add(&core, &text);
        let grant = approve(&core, &session, vec![max]);
        let result = core.mcp_history_response(json!(2), grant).result.unwrap();
        assert_eq!(result["items"][0]["text"], text);
    }

    #[test]
    fn disable_revokes_pending_and_already_approved_reads_across_reenable() {
        let (_dir, core, session) = fixture();
        let selected = add(&core, "only before disable");
        let grant = approve(&core, &session, vec![selected]);
        let mut broker = core.mcp.lock().unwrap();
        let pending = broker.request_history_list(&session, 1, 5).unwrap();
        broker.set_enabled(false, 6);
        broker.set_enabled(true, 7);
        assert!(broker.approve(&pending.request_id, 8).is_err());
        assert!(broker.require_authenticated(&session).is_err());
        let (other, challenge) = broker.open_session(true).unwrap();
        broker.authenticate(&other, &challenge).unwrap();
        assert_eq!(
            broker.request_history_list(&other, 1, 9),
            Err(BrokerError::SelectionMissing)
        );
        drop(broker);
        assert!(core.mcp_history_response(json!(5), grant).result.is_none());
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

    #[cfg(any(windows, target_os = "linux", target_os = "macos"))]
    fn connect(dir: &std::path::Path) -> Stream {
        #[cfg(windows)]
        let stream = mcp::transport::connect_profile(dir);
        #[cfg(unix)]
        let stream = mcp::transport::connect(&dir.join("mcp/clipferry.sock"));
        stream.unwrap()
    }

    #[cfg(any(windows, target_os = "linux", target_os = "macos"))]
    fn read_message(reader: &mut impl std::io::BufRead) -> serde_json::Value {
        let mut frame = Vec::new();
        assert!(mcp::read_frame(reader, &mut frame).unwrap());
        serde_json::from_slice(&frame).unwrap()
    }

    #[cfg(any(windows, target_os = "linux", target_os = "macos"))]
    fn accepted_connection(core: &Core) -> (Stream, Stream, Arc<AtomicBool>) {
        use std::time::Duration;

        let (tx, rx) = std::sync::mpsc::channel();
        crate::mcp_session::start_mcp_worker(core, move |stream, stopped| {
            tx.send((stream, stopped)).unwrap()
        })
        .unwrap();
        let client = connect(&core.data_dir);
        let timeout = Duration::from_secs(2);
        client.set_read_timeout(Some(timeout)).unwrap();
        let (peer, stopped) = rx.recv_timeout(timeout).unwrap();
        (client, peer, stopped)
    }

    #[cfg(any(windows, target_os = "linux", target_os = "macos"))]
    #[test]
    fn delayed_connection_from_a_stopped_listener_never_gets_a_challenge() {
        use crate::mcp_session::{handle_mcp_connection, start_mcp_worker, stop_mcp_listener};
        use std::io::{self, Read};

        let (_dir, core, _) = fixture();
        let (client, peer, stopped) = accepted_connection(&core);
        stop_mcp_listener(&core);
        start_mcp_worker(&core, |_, _| {}).unwrap();
        handle_mcp_connection(&core, peer, &stopped, |_| panic!("unexpected prompt"));
        stop_mcp_listener(&core);
        match (&client).read(&mut [0]) {
            Ok(bytes) => assert_eq!(bytes, 0),
            Err(e) => assert!(matches!(
                e.kind(),
                io::ErrorKind::BrokenPipe | io::ErrorKind::ConnectionReset
            )),
        }
    }

    #[cfg(any(windows, target_os = "linux", target_os = "macos"))]
    #[test]
    fn reenable_invalidates_an_unanswered_challenge() {
        use crate::mcp_session::{
            handle_mcp_connection, start_mcp_worker, stop_mcp_listener, write_mcp_line,
        };
        use std::io::BufReader;

        let (_dir, core, _) = fixture();
        let (client, peer, stopped) = accepted_connection(&core);
        std::thread::scope(|scope| {
            scope.spawn(|| {
                handle_mcp_connection(&core, peer, &stopped, |_| panic!("unexpected prompt"));
            });
            let connection = client;
            let mut reader = BufReader::new(&connection);
            let challenge = read_message(&mut reader);
            assert_eq!(challenge["kind"], "challenge");
            assert!(challenge["challenge"].is_string());
            stop_mcp_listener(&core);
            start_mcp_worker(&core, |_, _| {}).unwrap();
            assert!(core.mcp.lock().unwrap().enabled());
            let auth = json!({"kind":"auth","challenge":challenge["challenge"]});
            write_mcp_line(&mut &connection, &auth).unwrap();
            assert_eq!(
                read_message(&mut reader),
                json!({"kind":"ready","ok":false})
            );
        });
        stop_mcp_listener(&core);
    }

    #[cfg(any(target_os = "linux", target_os = "macos"))]
    #[test]
    fn listener_start_and_stop_keep_the_broker_in_sync() {
        let dir = tempfile::tempdir().unwrap();
        let mut core = Core::for_test(dir.path());
        let run_dir = dir.path().join("mcp");
        let socket = run_dir.join("clipferry.sock");
        assert!(crate::mcp_session::start_mcp_worker(&core, |_, _| {}).is_err());
        assert!(!run_dir.exists());
        let path = dir.path().join("history.db");
        core.db = std::sync::Mutex::new(db::open(&path).unwrap());
        core.history = Some(HistoryReader::open(&path).unwrap());
        std::fs::create_dir(&run_dir).unwrap();
        std::fs::write(&socket, b"fixture").unwrap();
        assert!(crate::mcp_session::start_mcp_worker(&core, |_, _| {}).is_err());
        assert!(!core.mcp.lock().unwrap().enabled());
        assert_eq!(std::fs::read(&socket).unwrap(), b"fixture");
        std::fs::remove_file(&socket).unwrap();
        crate::mcp_session::start_mcp_worker(&core, |_, _| {}).unwrap();
        assert!(socket.exists() && core.mcp.lock().unwrap().enabled());
        crate::stop_mcp_listener(&core);
        assert!(!socket.exists() && !core.mcp.lock().unwrap().enabled());
    }

    #[cfg(any(target_os = "linux", target_os = "macos"))]
    #[test]
    fn unix_socket_checks_permissions_and_confirms_each_read() {
        use std::io::{BufRead, BufReader};
        use std::os::unix::fs::PermissionsExt;
        use std::time::Duration;

        let (dir, core, _) = fixture();
        let id = add(&core, "selected synthetic text");
        core.select_mcp_history(vec![id]).unwrap();
        let mut listener = mcp::transport::Listener::bind(dir.path()).unwrap();
        let run_dir = dir.path().join("mcp");
        let path = run_dir.join("clipferry.sock");
        assert_eq!(
            run_dir.metadata().unwrap().permissions().mode() & 0o777,
            0o700
        );
        assert_eq!(path.metadata().unwrap().permissions().mode() & 0o777, 0o600);
        let mut stream = mcp::transport::connect(&path).unwrap();
        assert!(mcp::transport::peer_is_current_user(&stream));
        stream
            .set_read_timeout(Some(Duration::from_secs(2)))
            .unwrap();
        let peer = listener.try_accept().unwrap();
        let prompts = std::sync::atomic::AtomicUsize::new(0);
        std::thread::scope(|scope| {
            scope.spawn(|| {
                let stopped = AtomicBool::new(false);
                crate::mcp_session::handle_mcp_connection(&core, peer, &stopped, |prompt| {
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
                crate::mcp_session::write_mcp_line(&mut stream, &frame).unwrap();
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

    #[cfg(any(windows, target_os = "linux", target_os = "macos"))]
    #[test]
    fn negotiated_session_requires_notice_then_returns_atomic_tool_results() {
        use std::io::BufReader;
        use std::time::Duration;

        let (dir, core, _) = fixture();
        let text = "selected line\n\"quoted\"";
        let selected = add(&core, text);
        let _other = add(&core, "hidden text");
        let mut listener = mcp::transport::Listener::bind(dir.path()).unwrap();
        let stream = connect(dir.path());
        let peer = listener.try_accept().unwrap();
        stream
            .set_read_timeout(Some(Duration::from_secs(2)))
            .unwrap();
        std::thread::scope(|scope| {
            scope.spawn(|| {
                let stopped = AtomicBool::new(false);
                crate::mcp_session::handle_mcp_connection(&core, peer, &stopped, |prompt| {
                    core.mcp
                        .lock()
                        .unwrap()
                        .approve(&prompt.request_id, 2)
                        .unwrap();
                    true
                })
            });
            let connection = stream;
            let mut stream = &connection;
            let mut reader = BufReader::new(&connection);
            let mut read = || read_message(&mut reader);
            let auth = json!({"kind":"auth","challenge":read()["challenge"]});
            crate::mcp_session::write_mcp_line(&mut stream, &auth).unwrap();
            assert_eq!(read()["ok"], true);
            let mut send =
                |message| crate::mcp_session::write_mcp_line(&mut stream, &message).unwrap();
            let call = |id| json!({"jsonrpc":"2.0","id":id,"method":"tools/call","params":{"name":"history_read_selected"}});
            send(call(0));
            assert_eq!(read()["error"]["message"], "not_initialized");
            send(
                json!({"jsonrpc":"2.0","id":"init","method":"initialize","params":{
                    "protocolVersion":"2025-11-25","clientInfo":{"name":"offline","version":"1"},"capabilities":{}
                }}),
            );
            let init = read();
            assert_eq!(init["id"], "init");
            assert_eq!(init["result"]["protocolVersion"], "2025-11-25");
            send(call(1));
            assert_eq!(read()["error"]["message"], "not_initialized");
            send(json!({"jsonrpc":"2.0","method":"notifications/initialized"}));
            send(json!({"jsonrpc":"2.0","id":2,"method":"tools/list"}));
            let list = read();
            assert_eq!(list["id"], 2);
            assert_eq!(list["result"]["tools"].as_array().unwrap().len(), 1);
            assert_eq!(
                list["result"]["tools"][0]["annotations"]["readOnlyHint"],
                true
            );
            send(call(3));
            let unavailable = read();
            assert_eq!(
                unavailable["result"],
                json!({"content":[{"type":"text","text":"mcp_unavailable"}],"isError":true})
            );
            core.select_mcp_history(vec![selected]).unwrap();
            send(call(4));
            let result = read()["result"].take();
            assert_eq!(result["isError"], false);
            let data = &result["structuredContent"];
            let reference = data["items"][0]["itemRef"].as_str().unwrap();
            assert!(reference.starts_with("item-"));
            assert_eq!(data, &json!({"items":[{"itemRef":reference,"text":text}]}));
            assert_eq!(
                result["content"],
                json!([{"type":"text","text":data.to_string()}])
            );
            let ids = (0..5)
                .map(|i| {
                    add(
                        &core,
                        &format!("{}{}", "x".repeat(mcp::MAX_TEXT_BYTES - 1), i),
                    )
                })
                .collect();
            core.select_mcp_history(ids).unwrap();
            send(call(5));
            assert_eq!(read()["result"], unavailable["result"]);
            send(json!({"jsonrpc":"2.0","id":6,"method":"tools/list"}));
            assert_eq!(read()["result"], mcp::standard_tools());
            core.mcp.lock().unwrap().set_enabled(false, 5);
            core.mcp.lock().unwrap().set_enabled(true, 6);
            send(call(7));
            assert_eq!(read()["error"]["code"], -32000);
        });
    }
}
