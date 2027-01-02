//! The desktop owns the session and approvals on every local transport.
use crate::mcp::{self, transport, transport::Stream};
use crate::{CmdResult, Core, McpWorker, db, to_err};
use std::io::{self, Write};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{AppHandle, Emitter, Manager};

pub(crate) fn start_mcp_listener(app: &AppHandle) -> CmdResult<()> {
    let handle = app.clone();
    start_mcp_worker(&app.state::<Core>(), move |stream, stopped| {
        let app = handle.clone();
        std::thread::spawn(move || {
            handle_mcp_connection(&app.state::<Core>(), stream, &stopped, |prompt| {
                app.emit("mcp-confirmation-request", prompt).is_ok()
            });
        });
    })
}

pub(crate) fn start_mcp_worker(
    core: &Core,
    accept: impl Fn(Stream, Arc<AtomicBool>) + Send + 'static,
) -> CmdResult<()> {
    if !mcp::SUPPORTED || core.history.is_none() {
        return Err("本机 MCP 需要受支持的平台和独立的只读历史连接".into());
    }
    let mut worker = core.mcp_listener.lock().map_err(to_err)?;
    if worker.is_some() {
        return Ok(());
    }
    let mut listener = transport::Listener::bind(&core.data_dir).map_err(to_err)?;
    let stop = Arc::new(AtomicBool::new(false));
    let stop_thread = stop.clone();
    core.mcp
        .lock()
        .map_err(to_err)?
        .set_enabled(true, db::now_ms());
    let join = std::thread::spawn(move || {
        while !stop_thread.load(Ordering::Relaxed) {
            match listener.try_accept() {
                Ok(stream) => accept(stream, stop_thread.clone()),
                Err(error) if error.kind() == io::ErrorKind::WouldBlock => {
                    std::thread::sleep(std::time::Duration::from_millis(30));
                }
                Err(_) => break,
            }
        }
    });
    *worker = Some(McpWorker { stop, join });
    Ok(())
}

pub(crate) fn stop_mcp_listener(core: &Core) {
    if let Ok(mut worker) = core.mcp_listener.lock() {
        if let Ok(mut broker) = core.mcp.lock() {
            broker.set_enabled(false, db::now_ms());
        }
        let Some(worker) = worker.take() else {
            return;
        };
        worker.stop.store(true, Ordering::Relaxed);
        let _ = worker.join.join();
    }
}

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct McpAuthFrame {
    kind: String,
    challenge: String,
}

#[derive(serde::Serialize)]
struct McpChallengeFrame<'a> {
    kind: &'static str,
    challenge: &'a str,
}

#[derive(serde::Serialize)]
struct McpReadyFrame {
    kind: &'static str,
    ok: bool,
}

pub(crate) fn write_mcp_line<T: serde::Serialize>(
    stream: &mut impl Write,
    value: &T,
) -> io::Result<()> {
    let mut bytes = serde_json::to_vec(value).map_err(io::Error::other)?;
    if bytes.len() > mcp::MAX_MESSAGE_BYTES {
        return Err(io::ErrorKind::InvalidData.into());
    }
    bytes.push(b'\n');
    stream.write_all(&bytes)
}

pub(crate) fn handle_mcp_connection(
    core: &Core,
    stream: Stream,
    stopped: &AtomicBool,
    prompt: impl Fn(mcp::Prompt) -> bool,
) {
    if !transport::peer_is_current_user(&stream) {
        return;
    }
    let Some((session_id, challenge)) = core.mcp.lock().ok().and_then(|mut broker| {
        // The handler can be scheduled after a full disable/enable cycle.
        // Check its original listener while holding the session lock.
        if stopped.load(Ordering::Relaxed) {
            return None;
        }
        broker.open_session(true).ok()
    }) else {
        return;
    };
    let _ = serve_mcp_session(core, stream, &session_id, &challenge, prompt);
    if let Ok(mut broker) = core.mcp.lock() {
        broker.revoke_session(&session_id, db::now_ms());
    }
}

fn serve_mcp_session(
    core: &Core,
    stream: Stream,
    session_id: &str,
    challenge: &str,
    prompt: impl Fn(mcp::Prompt) -> bool,
) -> io::Result<()> {
    let handshake_timeout = Some(std::time::Duration::from_secs(5));
    stream.set_read_timeout(handshake_timeout)?;
    stream.set_write_timeout(handshake_timeout)?;
    let mut writer = &stream;
    write_mcp_line(
        &mut writer,
        &McpChallengeFrame {
            kind: "challenge",
            challenge,
        },
    )?;
    let mut reader = io::BufReader::new(&stream);
    let mut line = Vec::new();
    if !mcp::read_frame(&mut reader, &mut line)? {
        return Ok(());
    }
    let ok = serde_json::from_slice::<McpAuthFrame>(&line).is_ok_and(|auth| {
        auth.kind == "auth"
            && core
                .mcp
                .lock()
                .is_ok_and(|mut broker| broker.authenticate(session_id, &auth.challenge).is_ok())
    });
    write_mcp_line(&mut writer, &McpReadyFrame { kind: "ready", ok })?;
    if !ok {
        return Ok(());
    }
    stream.set_read_timeout(None)?;
    let mut phase = McpPhase::New;
    while mcp::read_frame(&mut reader, &mut line)? {
        let Some(response) = handle_mcp_rpc(
            core,
            session_id,
            &mut phase,
            &line[..line.len() - 1],
            &prompt,
        ) else {
            continue;
        };
        match write_mcp_line(&mut writer, &response) {
            // A page can fit the per-item cap but exceed the wire cap after JSON escaping.
            // Fail atomically and keep the connection usable.
            Err(e) if e.kind() == io::ErrorKind::InvalidData => {
                let error = if phase == McpPhase::Ready
                    && response
                        .result
                        .as_ref()
                        .is_some_and(|r| r.get("content").is_some())
                {
                    mcp::tool_unavailable(response.id)
                } else {
                    mcp::rpc_error(response.id, -32000, "mcp_unavailable")
                };
                write_mcp_line(&mut writer, &error)?;
            }
            result => result?,
        }
    }
    Ok(())
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum McpPhase {
    New,
    Simple,
    AwaitingNotification,
    Ready,
}

fn handle_mcp_rpc(
    core: &Core,
    session_id: &str,
    phase: &mut McpPhase,
    line: &[u8],
    prompt: &impl Fn(mcp::Prompt) -> bool,
) -> Option<mcp::RpcResponse> {
    use mcp::RpcMethod;
    let Ok(request) = mcp::parse_rpc_request(line) else {
        return mcp::protocol_error(line);
    };
    let id = request.id;
    let authenticated = core
        .mcp
        .lock()
        .is_ok_and(|broker| broker.require_authenticated(session_id).is_ok());
    if request.method == RpcMethod::Initialized {
        if authenticated && *phase == McpPhase::AwaitingNotification {
            *phase = McpPhase::Ready;
        }
        return None;
    }
    if !authenticated {
        return Some(mcp::rpc_error(id, -32000, "mcp_unavailable"));
    }
    Some(match request.method {
        RpcMethod::Initialize(version) if *phase == McpPhase::New => {
            *phase = if version.is_some() {
                McpPhase::AwaitingNotification
            } else {
                McpPhase::Simple
            };
            mcp::rpc_result(
                id,
                serde_json::json!({
                    "protocolVersion": version.unwrap_or(mcp::PROTOCOL_VERSION),
                    "capabilities": { "tools": { "listChanged": false } },
                    "serverInfo": { "name": "clipferry-mcp", "version": env!("CARGO_PKG_VERSION") }
                }),
            )
        }
        RpcMethod::Ping => mcp::rpc_result(id, serde_json::json!({})),
        RpcMethod::Initialize(_) | RpcMethod::Initialized => {
            mcp::rpc_error(id, -32600, "invalid_request")
        }
        _ if matches!(phase, McpPhase::New | McpPhase::AwaitingNotification) => {
            mcp::rpc_error(id, -32000, "not_initialized")
        }
        RpcMethod::ListTools => {
            let tools = if *phase == McpPhase::Simple {
                mcp::advertised_tools()
            } else {
                mcp::standard_tools()
            };
            mcp::rpc_result(id, tools)
        }
        RpcMethod::ReadSelected(limit) => {
            let response = handle_mcp_tool_call(core, session_id, id, limit, prompt);
            if *phase == McpPhase::Simple {
                response
            } else {
                mcp::tool_result(response)
            }
        }
    })
}

fn handle_mcp_tool_call(
    core: &Core,
    session_id: &str,
    id: serde_json::Value,
    limit: usize,
    prompt: &impl Fn(mcp::Prompt) -> bool,
) -> mcp::RpcResponse {
    let request = {
        let Ok(mut broker) = core.mcp.lock() else {
            return mcp::rpc_error(id, -32000, "mcp_unavailable");
        };
        match broker.request_history_list(session_id, limit, db::now_ms()) {
            Ok(request) => request,
            Err(error) => return mcp::rpc_error(id, -32000, error.public_code()),
        }
    };
    let request_id = request.request_id.clone();
    if !prompt(request) {
        if let Ok(mut broker) = core.mcp.lock() {
            let _ = broker.reject(&request_id, db::now_ms());
        }
        return mcp::rpc_error(id, -32000, "mcp_unavailable");
    }
    loop {
        let resolution = {
            let Ok(mut broker) = core.mcp.lock() else {
                return mcp::rpc_error(id, -32000, "mcp_unavailable");
            };
            broker.take_resolution(&request_id, db::now_ms())
        };
        match resolution {
            Some(Ok(grant)) => return core.mcp_history_response(id, grant),
            Some(Err(_)) => return mcp::rpc_error(id, -32000, "mcp_unavailable"),
            None => std::thread::sleep(std::time::Duration::from_millis(100)),
        }
    }
}
