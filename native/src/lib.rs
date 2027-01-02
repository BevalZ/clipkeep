mod atomic_file;
mod backup;
mod clipboard;
#[cfg(test)]
mod consistency_tests;
mod db;
#[cfg(any(windows, test))]
mod dib;
#[cfg(windows)]
mod focus;
mod history;
mod images;
mod lan;
mod lan_address;
mod lan_wire;
#[cfg(target_os = "linux")]
mod linux_desktop;
#[cfg(target_os = "linux")]
pub mod linux_rendering;
#[cfg(target_os = "macos")]
mod mac_focus;
#[cfg(any(target_os = "macos", test))]
mod mac_paste;
pub mod mcp;
mod mcp_history;
mod ocr;
#[cfg(windows)]
mod paste_combo;
#[cfg(any(windows, test))]
mod paste_files;
#[cfg(windows)]
mod recover;
mod recovery;
mod search;
mod settings;
mod template;
mod update;
#[cfg(windows)]
mod win;
#[cfg(not(windows))]
#[path = "platform_unix.rs"]
mod win;

use backup::{BundleClip, BundleGroup};
use clipboard::Captured;
use db::{Group, NewClip, RawClip, Scope};
use images::ImageStore;
use rusqlite::Connection;
use serde::Serialize;
use settings::{Settings, SettingsFile, SettingsPatch};
use std::collections::HashMap;
use std::io::{self, BufWriter, Seek, Write};
#[cfg(windows)]
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::Command;
#[cfg(windows)]
use std::process::Output;
use std::sync::atomic::{AtomicBool, AtomicI64, AtomicU64, Ordering};
use std::sync::{Mutex, MutexGuard, RwLock};
use tauri::tray::TrayIconBuilder;
#[cfg(not(target_os = "macos"))]
use tauri::tray::{MouseButton, MouseButtonState, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, PhysicalPosition, State, WebviewWindow, WindowEvent};
use tauri_plugin_autostart::ManagerExt;
use tauri_plugin_dialog::DialogExt;
#[cfg(windows)]
use windows_sys::Win32::System::Threading::CREATE_NO_WINDOW;

const AUTOSTART_ARG: &str = "--minimized";
#[cfg(windows)]
const AUTOSTART_TASK: &str = "\\clipkeep-clipboard";
#[cfg(windows)]
const AUTOSTART_MARKER: &str = "autostart.pending";
const MAX_IMPORT_FILE: u64 = 2 * 1024 * 1024 * 1024;
/// Window won't auto-hide on blur until this epoch-ms (briefly after show or while dragging).
static SUPPRESS_HIDE_UNTIL: AtomicI64 = AtomicI64::new(0);
const SHOW_BLUR_GRACE_MS: i64 = 80;
/// Only an actual title-bar drag may extend the blur grace on Moved events.
/// Showing the window also moves it near the cursor and emits Moved.
static DRAG_HIDE_UNTIL: AtomicI64 = AtomicI64::new(0);
/// Invalidates a pending blur check whenever the window is shown, hidden, or focused again.
static FOCUS_EPOCH: AtomicU64 = AtomicU64::new(0);
/// Our own record of whether the window is shown. `WebviewWindow::is_visible()` proved unreliable
/// here (stale `true` after a hide), which made the toggle hotkey need two presses; every show/hide
/// goes through show_main/hide_main, so this flag is the authoritative toggle state.
static WINDOW_VISIBLE: AtomicBool = AtomicBool::new(false);
static PASTE_SEQUENCE: AtomicBool = AtomicBool::new(false);
/// Ignore a transient blur while WebView2 is being shown, then check real focus.
#[cfg(windows)]
static NOACTIVATE_VISIBLE: AtomicBool = AtomicBool::new(false);
static PRESERVE_EDITOR_MODE: AtomicBool = AtomicBool::new(false);
static TRAY_MENU_CREATING: AtomicBool = AtomicBool::new(false);
static TRAY_MENU_READY: AtomicBool = AtomicBool::new(false);
static TRAY_MENU_POINTER: Mutex<Option<PhysicalPosition<f64>>> = Mutex::new(None);
static TRAY_MENU_VISIBLE: AtomicBool = AtomicBool::new(false);
static TRAY_MENU_EPOCH: AtomicU64 = AtomicU64::new(0);
static TRAY_MENU_BLUR_GRACE_UNTIL: AtomicI64 = AtomicI64::new(0);

struct McpWorker {
    stop: std::sync::Arc<AtomicBool>,
    join: std::thread::JoinHandle<()>,
}

struct Core {
    db: Mutex<Connection>,
    history: Option<history::HistoryReader>,
    images: ImageStore,
    lan: lan::LanService,
    mcp: Mutex<mcp::Broker>,
    mcp_listener: Mutex<Option<McpWorker>>,
    settings: RwLock<Settings>,
    settings_file: SettingsFile,
    position_dirty: AtomicBool,
    data_dir: PathBuf,
    portable_data: bool,
    next_expiry_check: AtomicI64,
    pending_import: Mutex<Option<PendingImport>>,
    pending_import_revision: AtomicU64,
}

#[derive(serde::Serialize, Clone)]
#[serde(rename_all = "camelCase")]
struct ImportPreview {
    count: usize,
    image_count: usize,
    ocr_count: usize,
    duplicate_count: usize,
    group_count: usize,
}

struct PendingImport {
    staged: backup::Staged,
    created: std::time::Instant,
}

type CmdResult<T> = Result<T, String>;

fn to_err(e: impl std::fmt::Display) -> String {
    e.to_string()
}

impl Core {
    fn conn(&self) -> CmdResult<MutexGuard<'_, Connection>> {
        self.db.lock().map_err(to_err)
    }

    fn read_history<T>(
        &self,
        request: Option<String>,
        work: impl FnOnce(&Connection) -> rusqlite::Result<T>,
    ) -> CmdResult<T> {
        if let Some(reader) = &self.history {
            reader.read(request, work).map_err(to_err)
        } else {
            // Preserve history access on filesystems where a second handle
            // isn't available. Never interrupt this shared writer.
            work(&*self.conn()?).map_err(to_err)
        }
    }

    fn settings(&self) -> Settings {
        self.settings.read().map(|s| s.clone()).unwrap_or_default()
    }

    fn max_bytes(&self) -> i64 {
        self.settings
            .read()
            .map(|s| s.max_storage_bytes())
            .unwrap_or_default()
    }

    fn enforce_current_limit(&self) -> CmdResult<Vec<String>> {
        // A newer patch may have relaxed the limit while we waited for the DB.
        // Use the same DB -> settings lock order as a normal save.
        let conn = self.conn()?;
        let settings = self.settings.read().map_err(to_err)?;
        db::enforce_storage(&conn, settings.max_storage_bytes()).map_err(to_err)
    }

    // Called under the DB lock at startup, on saves and when the policy changes.
    fn expire_history(&self, conn: &Connection) -> CmdResult<Vec<String>> {
        let now = db::now_ms();
        if now < self.next_expiry_check.load(Ordering::Relaxed) {
            return Ok(Vec::new());
        }
        let days = self.settings.read().map_err(to_err)?.retention_days;
        let day = 86_400_000;
        let files = if days > 0 {
            db::expire(conn, now - i64::from(days) * day).map_err(to_err)?
        } else {
            Vec::new()
        };
        self.next_expiry_check.store(now + day, Ordering::Relaxed);
        Ok(files)
    }

    /// Inserts under the lock and deletes any trimmed image files while still holding it, so a
    /// concurrent save of the same image can't re-add a row pointing at a file we then remove.
    fn upsert(&self, clip: NewClip) -> CmdResult<()> {
        let conn = self.conn()?;
        let mut trimmed = db::upsert(&conn, &clip, self.max_bytes()).map_err(to_err)?;
        match self.expire_history(&conn) {
            Ok(files) => trimmed.extend(files),
            Err(error) => eprintln!("清理过期记录失败：{error}"),
        }
        for file in &trimmed {
            if !db::is_file_referenced(&conn, file).unwrap_or(true) {
                self.images.remove(file);
            }
        }
        Ok(())
    }

    fn save_text(&self, text: &str, source: Option<&str>, app_name: Option<&str>) -> CmdResult<()> {
        let hash = db::text_hash(text);
        self.upsert(NewClip {
            kind: db::KIND_TEXT,
            content: text,
            hash: &hash,
            width: None,
            height: None,
            size: text.len() as i64,
            source,
            app_name,
        })
    }

    fn save_image(
        &self,
        saved: &images::Saved,
        source: Option<&str>,
        app_name: Option<&str>,
    ) -> CmdResult<()> {
        self.upsert(NewClip {
            kind: db::KIND_IMAGE,
            content: &saved.file,
            hash: &saved.hash,
            width: Some(saved.width),
            height: Some(saved.height),
            size: saved.bytes as i64,
            source,
            app_name,
        })
    }

    fn edit_text(&self, id: i64, text: &str) -> CmdResult<()> {
        let conn = self.conn()?;
        let trimmed = db::edit_text(&conn, id, text, self.max_bytes())?;
        for file in &trimmed {
            if !db::is_file_referenced(&conn, file).unwrap_or(true) {
                self.images.remove(file);
            }
        }
        Ok(())
    }

    /// Removes image files for rows just deleted, but only those no surviving row still points at.
    fn drop_files(&self, files: &[String]) {
        if files.is_empty() {
            return;
        }
        let Ok(conn) = self.conn() else { return };
        for file in files {
            if !db::is_file_referenced(&conn, file).unwrap_or(true) {
                self.images.remove(file);
            }
        }
    }

    fn persist_position(&self) {
        if !self.position_dirty.swap(false, Ordering::Relaxed) {
            return;
        }
        let result = self
            .settings
            .read()
            .map_err(to_err)
            .and_then(|settings| self.settings_file.save(&settings).map_err(to_err));
        if let Err(error) = result {
            self.position_dirty.store(true, Ordering::Relaxed);
            eprintln!("saving window position failed: {error}");
        }
    }
}

fn changed(app: &AppHandle) {
    let _ = app.emit("clips-changed", "edit");
}

// New captures may arrive continuously. Let the panel finish the current
// snapshot and coalesce those notifications, unlike explicit user changes.
fn notify_capture(app: &AppHandle) {
    let _ = app.emit("clips-changed", ());
}

// A wake-up shares the bounded capture queue. Timed receives are only needed while
// deletes await their undo deadline, including while the WebView is suspended.
type CaptureQueue = std::sync::mpsc::SyncSender<Option<clipboard::Capture>>;

fn pending_deadline(core: &Core) -> Option<i64> {
    core.conn()
        .and_then(|conn| db::next_delete(&conn).map_err(to_err))
        .unwrap_or_else(|error| {
            eprintln!("读取待删除记录失败：{error}");
            Some(db::now_ms() + 5000)
        })
}

fn start_capture_worker(app: AppHandle) -> CaptureQueue {
    use std::sync::mpsc::RecvTimeoutError;
    use std::time::Duration;
    let (queue, captures) = std::sync::mpsc::sync_channel(1);
    std::thread::spawn(move || {
        let core = app.state::<Core>();
        let mut deadline = pending_deadline(&core);
        loop {
            let message = match deadline {
                Some(at) => {
                    let delay = at.saturating_sub(db::now_ms()).clamp(0, 5000);
                    if delay == 0 {
                        let result = core.conn().and_then(|conn| {
                            db::finish_deletes(&conn, db::now_ms()).map_err(to_err)
                        });
                        match result {
                            Ok(files) => {
                                core.drop_files(&files);
                                deadline = pending_deadline(&core);
                            }
                            Err(error) => {
                                eprintln!("清除待删除记录失败：{error}");
                                deadline = Some(db::now_ms() + 5000);
                            }
                        }
                        continue;
                    }
                    captures.recv_timeout(Duration::from_millis(delay as u64))
                }
                None => captures.recv().map_err(|_| RecvTimeoutError::Disconnected),
            };
            match message {
                Ok(capture) => {
                    if let Some(captured) = capture {
                        on_local_copy(&app, captured);
                    }
                    // A queued capture also wakes the worker for pending deletions.
                    deadline = pending_deadline(&core);
                }
                Err(RecvTimeoutError::Timeout) => {}
                Err(RecvTimeoutError::Disconnected) => break,
            }
        }
    });
    queue
}

fn on_local_copy(app: &AppHandle, captured: clipboard::Capture) {
    if clipboard::capture_paused() {
        return;
    }
    let core = app.state::<Core>();
    let app_name = captured.app_name.as_deref();
    let Ok(settings) = core.settings.read() else {
        return;
    };
    #[cfg(any(target_os = "linux", target_os = "macos"))]
    if !settings.allow_unknown_capture() {
        return;
    }
    if app_name.is_some_and(|name| settings.ignores_app(name)) {
        return;
    }
    let sync_allowed = !cfg!(any(target_os = "linux", target_os = "macos")) || app_name.is_some();
    let ignore_sensitive = settings.ignore_sensitive;
    let block_sync = settings.block_sensitive_sync;
    drop(settings);
    let result = match captured.content {
        Captured::Text(text) => {
            let sensitive = (ignore_sensitive || block_sync) && search::sensitive(&text);
            if sensitive && ignore_sensitive {
                return;
            }
            core.save_text(&text, None, app_name).map(|()| {
                if sync_allowed && !(sensitive && block_sync) {
                    core.lan.queue_local(app, db::text_hash(&text));
                }
            })
        }
        Captured::Image(img) => {
            let _work = match images::IMAGE_WORK.lock() {
                Ok(guard) => guard,
                Err(error) => {
                    eprintln!("image worker lock failed: {error}");
                    return;
                }
            };
            let hash = images::hash(&img);
            core.images
                .write(&img, &hash)
                .and_then(|saved| core.save_image(&saved, None, app_name))
                .map(|()| {
                    if sync_allowed {
                        core.lan.queue_local(app, hash);
                    }
                })
        }
        #[cfg(windows)]
        Captured::ImageFiles(paths) => {
            let mut saved_any = false;
            for path in paths {
                if clipboard::capture_paused() {
                    break;
                }
                let _work = match images::IMAGE_WORK.lock() {
                    Ok(guard) => guard,
                    Err(error) => {
                        eprintln!("image worker lock failed: {error}");
                        break;
                    }
                };
                let result = images::decode_file(&path).and_then(|img| {
                    let hash = images::hash(&img);
                    let source = path.file_name().map(|name| name.to_string_lossy());
                    core.images
                        .write(&img, &hash)
                        .and_then(|saved| core.save_image(&saved, source.as_deref(), app_name))
                        .map(|()| core.lan.queue_local(app, hash))
                });
                match result {
                    Ok(()) => saved_any = true,
                    Err(error) => {
                        eprintln!("save copied image file {} failed: {error}", path.display())
                    }
                }
            }
            if saved_any {
                notify_capture(app);
            }
            return;
        }
    };
    match result {
        Ok(()) => notify_capture(app),
        Err(e) => eprintln!("save clip failed: {e}"),
    }
}

#[cfg(unix)]
fn start_mcp_listener(app: &AppHandle) -> CmdResult<()> {
    let handle = app.clone();
    start_mcp_worker(&app.state::<Core>(), move |stream| {
        let app = handle.clone();
        std::thread::spawn(move || {
            handle_mcp_connection(&app.state::<Core>(), stream, |prompt| {
                app.emit("mcp-confirmation-request", prompt).is_ok()
            });
        });
    })
}

#[cfg(unix)]
fn start_mcp_worker(
    core: &Core,
    accept: impl Fn(std::os::unix::net::UnixStream) + Send + 'static,
) -> CmdResult<()> {
    if !mcp::SUPPORTED || core.history.is_none() {
        return Err("本机 MCP 需要受支持的平台和独立的只读历史连接".into());
    }
    let mut worker = core.mcp_listener.lock().map_err(to_err)?;
    if worker.is_some() {
        return Ok(());
    }
    let listener = mcp::bind_local_listener(&core.data_dir).map_err(to_err)?;
    listener.set_nonblocking(true).map_err(to_err)?;
    let stop = std::sync::Arc::new(AtomicBool::new(false));
    let stop_thread = stop.clone();
    core.mcp
        .lock()
        .map_err(to_err)?
        .set_enabled(true, db::now_ms());
    let join = std::thread::spawn(move || {
        while !stop_thread.load(Ordering::Relaxed) {
            match listener.accept() {
                Ok((stream, _)) => accept(stream),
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

#[cfg(not(unix))]
fn start_mcp_listener(_app: &AppHandle) -> CmdResult<()> {
    Err("本机 MCP 当前仅支持 Unix 本地套接字".into())
}

fn stop_mcp_listener(core: &Core) {
    if let Ok(mut worker) = core.mcp_listener.lock() {
        if let Ok(mut broker) = core.mcp.lock() {
            broker.set_enabled(false, db::now_ms());
        }
        let Some(worker) = worker.take() else {
            return;
        };
        worker.stop.store(true, Ordering::Relaxed);
        #[cfg(unix)]
        let _ = mcp::remove_local_socket(&core.data_dir);
        let _ = worker.join.join();
    }
}

#[cfg(unix)]
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct McpAuthFrame {
    kind: String,
    challenge: String,
}

#[cfg(unix)]
#[derive(serde::Serialize)]
struct McpChallengeFrame<'a> {
    kind: &'static str,
    challenge: &'a str,
}

#[cfg(unix)]
#[derive(serde::Serialize)]
struct McpReadyFrame {
    kind: &'static str,
    ok: bool,
}

#[cfg(unix)]
fn write_mcp_line<T: serde::Serialize>(
    stream: &mut std::os::unix::net::UnixStream,
    value: &T,
) -> io::Result<()> {
    let mut bytes = serde_json::to_vec(value).map_err(io::Error::other)?;
    if bytes.len() > mcp::MAX_MESSAGE_BYTES {
        return Err(io::ErrorKind::InvalidData.into());
    }
    bytes.push(b'\n');
    stream.write_all(&bytes)
}

#[cfg(unix)]
fn handle_mcp_connection(
    core: &Core,
    stream: std::os::unix::net::UnixStream,
    prompt: impl Fn(mcp::Prompt) -> bool,
) {
    if !mcp::peer_is_current_user(&stream) {
        return;
    }
    let Some((session_id, challenge)) = core
        .mcp
        .lock()
        .ok()
        .and_then(|mut broker| broker.open_session(true).ok())
    else {
        return;
    };
    let _ = serve_mcp_session(core, stream, &session_id, &challenge, prompt);
    if let Ok(mut broker) = core.mcp.lock() {
        broker.revoke_session(&session_id, db::now_ms());
    }
}

#[cfg(unix)]
fn serve_mcp_session(
    core: &Core,
    mut stream: std::os::unix::net::UnixStream,
    session_id: &str,
    challenge: &str,
    prompt: impl Fn(mcp::Prompt) -> bool,
) -> io::Result<()> {
    let handshake_timeout = Some(std::time::Duration::from_secs(5));
    stream.set_read_timeout(handshake_timeout)?;
    stream.set_write_timeout(handshake_timeout)?;
    write_mcp_line(
        &mut stream,
        &McpChallengeFrame {
            kind: "challenge",
            challenge,
        },
    )?;
    let mut reader = io::BufReader::new(stream.try_clone()?);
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
    write_mcp_line(&mut stream, &McpReadyFrame { kind: "ready", ok })?;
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
        match write_mcp_line(&mut stream, &response) {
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
                write_mcp_line(&mut stream, &error)?;
            }
            result => result?,
        }
    }
    Ok(())
}

#[cfg(unix)]
#[derive(Clone, Copy, PartialEq, Eq)]
enum McpPhase {
    New,
    Simple,
    AwaitingNotification,
    Ready,
}

#[cfg(unix)]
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

#[cfg(unix)]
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

fn scope_of(scope: &str, group_id: Option<i64>) -> Scope {
    match scope {
        "fav" => Scope::Favorites,
        "group" => Scope::Group(group_id.unwrap_or(-1)),
        _ => Scope::All,
    }
}

#[tauri::command]
fn cancel_history_read(core: State<Core>, request: String) {
    if let Some(reader) = &core.history {
        reader.cancel(request);
    }
}

#[tauri::command]
async fn list_clips(
    app: AppHandle,
    scope: String,
    group_id: Option<i64>,
    query: String,
    offset: Option<usize>,
    limit: Option<usize>,
    request: Option<String>,
) -> CmdResult<Vec<db::Clip>> {
    // Full substring searches and thumbnail filesystem checks must not occupy the UI thread.
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let mut clips = core.read_history(request, |conn| {
            db::list_page(
                conn,
                scope_of(&scope, group_id),
                query.trim(),
                offset.unwrap_or(0),
                limit.unwrap_or(1000),
            )
        })?;
        prepare_clip_previews(&core, &mut clips)?;
        Ok(clips)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn locate_clip(
    app: AppHandle,
    id: i64,
    limit: usize,
    request: Option<String>,
) -> CmdResult<Option<db::HistoryPage>> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let mut page = core.read_history(request, |conn| db::locate_clip(conn, id, limit))?;
        if let Some(page) = &mut page {
            prepare_clip_previews(&core, &mut page.rows)?;
        }
        Ok(page)
    })
    .await
    .map_err(to_err)?
}

fn prepare_clip_previews(core: &Core, clips: &mut [db::Clip]) -> CmdResult<()> {
    let mask = core.settings.read().map_err(to_err)?.mask_sensitive;
    for clip in clips {
        if mask && clip.note.as_deref().is_some_and(search::sensitive) {
            clip.note = None;
        }
        if mask && clip.kind == db::KIND_TEXT && search::sensitive(&clip.preview) {
            clip.note = None;
            clip.preview = "敏感内容 · 按空格查看".into();
            clip.color = None;
            clip.truncated = false;
            clip.masked = true;
        }
        if let Some(file) = &clip.file {
            clip.thumb = core
                .images
                .thumb_path(file)
                .map(|path| path.to_string_lossy().into_owned());
        }
    }
    Ok(())
}

#[tauri::command]
async fn preview_duplicates(app: AppHandle, request: String) -> CmdResult<db::duplicates::Preview> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let mask = core.settings.read().map_err(to_err)?.mask_sensitive;
        core.read_history(Some(request), |conn| db::duplicates::preview(conn, mask))
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn clear_duplicates(app: AppHandle, revision: String) -> CmdResult<Option<usize>> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let mask = core.settings.read().map_err(to_err)?.mask_sensitive;
        let count = db::duplicates::confirm(&*core.conn()?, &revision, mask).map_err(to_err)?;
        if count.is_some_and(|n| n > 0) {
            changed(&app);
        }
        Ok(count)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn preview_clean_clips(
    app: AppHandle,
    scope: String,
    group_id: Option<i64>,
    query: String,
    limit: usize,
    request: Option<String>,
) -> CmdResult<db::CleanPage> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let mut page = core.read_history(request, |conn| {
            db::clean_page(conn, scope_of(&scope, group_id), query.trim(), limit)
        })?;
        prepare_clip_previews(&core, &mut page.rows)?;
        Ok(page)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn clean_clips(
    app: AppHandle,
    scope: String,
    group_id: Option<i64>,
    query: String,
    revision: String,
) -> CmdResult<Option<db::CleanOutcome>> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let Some((outcome, files)) = ({
            let conn = core.conn()?;
            db::clean_matching(&conn, scope_of(&scope, group_id), query.trim(), &revision)
                .map_err(to_err)?
        }) else {
            return Ok(None);
        };
        if !files.is_empty() {
            core.drop_files(&files);
        }
        if outcome.deleted_count > 0 {
            changed(&app);
        }
        Ok(Some(outcome))
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn get_clip_image_path(app: AppHandle, id: i64) -> CmdResult<String> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let (kind, file) = db::get(&*core.conn()?, id)
            .map_err(to_err)?
            .ok_or("条目不存在")?;
        if kind != db::KIND_IMAGE {
            return Err("只能预览图片条目".into());
        }
        let path = core
            .images
            .original_file_path(&file)
            .ok_or("图片文件不存在")?;
        Ok(path.to_string_lossy().into_owned())
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn write_clipboard_text(text: String) -> CmdResult<()> {
    tauri::async_runtime::spawn_blocking(move || clipboard::write_text(&text).map_err(to_err))
        .await
        .map_err(to_err)?
}

#[tauri::command]
async fn merge_clips(app: AppHandle, ids: Vec<i64>, separator: String) -> CmdResult<()> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let text = db::merge_text(&*core.conn()?, &ids, &separator)?;
        clipboard::write_text(&text).map_err(to_err)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn get_clip_text(app: AppHandle, id: i64) -> CmdResult<String> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let (kind, text) = db::get(&*core.conn()?, id)
            .map_err(to_err)?
            .ok_or("条目不存在")?;
        if kind != db::KIND_TEXT {
            return Err("只能预览文本条目".into());
        }
        Ok(text)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
fn update_clip_text(app: AppHandle, core: State<Core>, id: i64, text: String) -> CmdResult<()> {
    if text.trim().is_empty() {
        return Err("文本不能为空".into());
    }
    if text.len() > clipboard::MAX_TEXT_BYTES {
        return Err("文本不能超过 2 MB".into());
    }
    core.edit_text(id, &text)?;
    changed(&app);
    Ok(())
}

#[tauri::command]
fn mcp_set_selection(core: State<Core>, item_ids: Vec<i64>) -> CmdResult<()> {
    core.select_mcp_history(item_ids)
        .map_err(|error| error.public_code().into())
}

#[tauri::command]
fn mcp_respond_confirmation(
    core: State<Core>,
    request_id: String,
    approved: bool,
) -> CmdResult<()> {
    if request_id.len() > 64 || !request_id.starts_with("request-") {
        return Err("mcp_unavailable".into());
    }
    let mut broker = core.mcp.lock().map_err(to_err)?;
    if approved {
        broker.approve(&request_id, db::now_ms())
    } else {
        broker.reject(&request_id, db::now_ms())
    }
    .map_err(|error| error.public_code().into())
}

#[tauri::command]
fn get_capture_paused() -> i64 {
    clipboard::pause_until()
}

#[tauri::command]
fn set_capture_pause(app: AppHandle, minutes: i32) -> CmdResult<()> {
    let deadline = match minutes {
        -2..=0 => i64::from(minutes),
        5 | 15 | 30 | 60 => db::now_ms() + i64::from(minutes) * 60_000,
        _ => return Err("暂停时长无效".into()),
    };
    clipboard::set_pause_until(deadline);
    let _ = app.emit("capture-paused-changed", deadline);
    Ok(())
}

#[tauri::command]
fn get_lan_state(core: State<Core>) -> CmdResult<lan::LanState> {
    core.lan.state()
}

#[tauri::command]
fn set_lan_receive(app: AppHandle, core: State<Core>, enabled: bool) -> CmdResult<lan::LanState> {
    core.lan.set_receive(&app, enabled)
}

#[tauri::command]
fn set_lan_auto_send(core: State<Core>, address: Option<String>) -> CmdResult<lan::LanState> {
    core.lan.set_auto_send(address)
}

#[tauri::command]
fn set_lan_copy_received(core: State<Core>, enabled: bool) -> CmdResult<lan::LanState> {
    core.lan.set_copy_received(enabled)
}

#[tauri::command]
fn add_lan_peer(core: State<Core>, name: String, code: String) -> CmdResult<lan::LanState> {
    core.lan.add_peer(&name, &code)
}

#[tauri::command]
fn remove_lan_peer(core: State<Core>, address: String) -> CmdResult<lan::LanState> {
    core.lan.remove_peer(&address)
}

#[tauri::command]
fn rotate_lan_code(app: AppHandle, core: State<Core>) -> CmdResult<lan::LanState> {
    core.lan.rotate_code(&app)
}

#[tauri::command]
fn copy_lan_code(core: State<Core>, address: String) -> CmdResult<()> {
    let code = core
        .lan
        .state()?
        .local_codes
        .into_iter()
        .find(|c| c.address == address)
        .ok_or("本机地址不存在")?
        .code;
    clipboard::write_text(&code).map_err(to_err)
}

#[tauri::command]
async fn send_clip_to_peer(app: AppHandle, id: i64, address: String) -> CmdResult<()> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        send_stored_clip(&core, id, &address, true)
    })
    .await
    .map_err(to_err)?
}

fn send_stored_clip(core: &Core, id: i64, address: &str, manual: bool) -> CmdResult<()> {
    let _send = lan::SEND_WORK.lock().map_err(to_err)?;
    let peer = core.lan.peer(address)?;
    let (kind, text) = db::get(&*core.conn()?, id)
        .map_err(to_err)?
        .ok_or("条目不存在")?;
    if kind == db::KIND_TEXT {
        if !manual
            && core.settings.read().map_err(to_err)?.block_sensitive_sync
            && search::sensitive(&text)
        {
            return Ok(());
        }
        peer.send_text(&text)?;
    } else {
        let png = core
            .images
            .png_bytes_limited(&text, lan_wire::MAX_IMAGE_BYTES)
            .map_err(to_err)?;
        let (w, h) =
            image::ImageReader::with_format(std::io::Cursor::new(&png), image::ImageFormat::Png)
                .into_dimensions()
                .map_err(to_err)?;
        if u64::from(w) * u64::from(h) > lan_wire::MAX_IMAGE_PIXELS {
            return Err("传送图片最多 1600 万像素".into());
        }
        peer.send_image(&png)?;
    }
    if manual && let Err(error) = core.lan.remember_sent(&peer) {
        eprintln!("无法保存最近发送设备：{error}");
    }
    Ok(())
}

#[tauri::command]
async fn batch_update(
    app: AppHandle,
    ids: Vec<i64>,
    action: db::BatchAction,
    group_id: Option<i64>,
) -> CmdResult<Option<i64>> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let deadline =
            db::batch_update(&*core.conn()?, &ids, action, group_id).map_err(|e| match e {
                rusqlite::Error::QueryReturnedNoRows => "记录或分组已变化，请重新选择".to_owned(),
                _ => to_err(e),
            })?;
        if deadline.is_some() {
            // Never hold the undo prompt behind a large clipboard image. A full queue
            // already guarantees that the worker will check the next deadline.
            if let Err(std::sync::mpsc::TrySendError::Disconnected(_)) =
                app.state::<CaptureQueue>().try_send(None)
            {
                eprintln!("采集线程已退出，待删除记录将在下次启动时清理");
            }
        }
        changed(&app);
        Ok(deadline)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
fn undo_delete(app: AppHandle, core: State<Core>, deadline: i64) -> CmdResult<usize> {
    let count = db::undo_delete(&*core.conn()?, deadline).map_err(to_err)?;
    changed(&app);
    Ok(count)
}

#[tauri::command]
fn get_note(core: State<Core>, id: i64) -> CmdResult<Option<String>> {
    core.conn()?
        .query_row(
            "SELECT note FROM clips WHERE id=?1 AND delete_at IS NULL",
            [id],
            |r| r.get(0),
        )
        .map_err(to_err)
}

#[tauri::command]
fn set_details(
    app: AppHandle,
    core: State<Core>,
    id: i64,
    note: String,
    template: bool,
) -> CmdResult<()> {
    let conn = core.conn()?;
    // Merging distinct notes can exceed the normal input limit. Allow edits
    // up to the stored length without truncating the existing note.
    let length = note.chars().count() as i64;
    let limit = if length > 120 {
        conn.query_row(
            "SELECT length(COALESCE(note,'')) FROM clips WHERE id=?1 AND delete_at IS NULL",
            [id],
            |row| row.get::<_, i64>(0),
        )
        .map_err(to_err)?
    } else {
        120
    };
    if note.contains('\0') || length > limit {
        return Err("新备注最多 120 个字符，合并后的长备注可保留原长度".into());
    }
    db::set_details(&conn, id, &note, template).map_err(to_err)?;
    drop(conn);
    changed(&app);
    Ok(())
}

#[tauri::command]
fn reorder_pins(app: AppHandle, core: State<Core>, ids: Vec<i64>) -> CmdResult<()> {
    db::reorder_pins(&*core.conn()?, &ids).map_err(|_| "置顶列表已变化，请重试".to_owned())?;
    changed(&app);
    Ok(())
}

#[tauri::command]
async fn preview_expiry(app: AppHandle, days: u16) -> CmdResult<db::CleanSummary> {
    if !(1..=3650).contains(&days) {
        return Err("保留天数无效".into());
    }
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        db::preview_expiry(&*core.conn()?, db::now_ms() - i64::from(days) * 86_400_000)
            .map_err(to_err)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
fn toggle_favorite(app: AppHandle, core: State<Core>, id: i64) -> CmdResult<bool> {
    let on = db::toggle_favorite(&*core.conn()?, id).map_err(to_err)?;
    changed(&app);
    Ok(on)
}

#[tauri::command]
fn toggle_pinned(app: AppHandle, core: State<Core>, id: i64) -> CmdResult<bool> {
    let on = db::toggle_pinned(&*core.conn()?, id).map_err(to_err)?;
    changed(&app);
    Ok(on)
}

#[tauri::command]
fn move_clip(app: AppHandle, core: State<Core>, id: i64, group_id: Option<i64>) -> CmdResult<()> {
    db::set_group(&*core.conn()?, id, group_id).map_err(to_err)?;
    changed(&app);
    Ok(())
}

#[tauri::command]
async fn delete_clip(app: AppHandle, id: i64) -> CmdResult<Option<i64>> {
    batch_update(app, vec![id], db::BatchAction::Delete, None).await
}

#[tauri::command]
fn clear_data(
    app: AppHandle,
    core: State<Core>,
    include_pinned: bool,
    include_grouped: bool,
    include_all: bool,
) -> CmdResult<()> {
    let files = db::clear_data(&*core.conn()?, include_pinned, include_grouped, include_all)
        .map_err(to_err)?;
    core.drop_files(&files);
    changed(&app);
    Ok(())
}

#[tauri::command]
fn list_groups(core: State<Core>) -> CmdResult<Vec<Group>> {
    db::list_groups(&*core.conn()?).map_err(to_err)
}

#[tauri::command]
fn create_group(app: AppHandle, core: State<Core>, name: String) -> CmdResult<Group> {
    let name = name.trim();
    if name.is_empty() {
        return Err("分组名不能为空".into());
    }
    let group = db::create_group(&*core.conn()?, name).map_err(to_err)?;
    let _ = app.emit("groups-changed", ());
    Ok(group)
}

#[tauri::command]
fn rename_group(app: AppHandle, core: State<Core>, id: i64, name: String) -> CmdResult<()> {
    let name = name.trim();
    if name.is_empty() {
        return Err("分组名不能为空".into());
    }
    db::rename_group(&*core.conn()?, id, name).map_err(to_err)?;
    let _ = app.emit("groups-changed", ());
    Ok(())
}

#[tauri::command]
fn delete_group(app: AppHandle, core: State<Core>, id: i64, delete_items: bool) -> CmdResult<()> {
    let files = db::delete_group(&*core.conn()?, id, delete_items).map_err(to_err)?;
    core.drop_files(&files);
    let _ = app.emit("groups-changed", ());
    changed(&app);
    Ok(())
}

#[tauri::command]
fn reorder_groups(app: AppHandle, core: State<Core>, ids: Vec<i64>) -> CmdResult<()> {
    db::reorder_groups(&*core.conn()?, &ids).map_err(to_err)?;
    let _ = app.emit("groups-changed", ());
    Ok(())
}

struct Transfer {
    kind: String,
    content: String,
    moves: usize,
    hash: String,
    uses: i64,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct TemplatePreview {
    text: String,
    cursor_moves: usize,
    masked: bool,
}

fn expand_saved_template(
    core: &Core,
    text: &str,
    preview: bool,
) -> CmdResult<(String, usize, bool)> {
    let local_time: String = core
        .conn()?
        .query_row("SELECT datetime('now','localtime')", [], |row| row.get(0))
        .map_err(to_err)?;
    let clipboard_text = if text.contains("{{clipboard}}") {
        let clip = clipboard::template_text(|name| {
            core.settings
                .read()
                .map_or(true, |settings| settings.ignores_app(name))
        })?;
        let settings = core.settings.read().map_err(to_err)?;
        if search::sensitive(&clip) {
            if settings.ignore_sensitive {
                return Err("当前剪贴板文本已被敏感内容规则忽略".into());
            }
            if preview && settings.mask_sensitive {
                return Ok(("敏感剪贴板内容已遮罩".into(), 0, true));
            }
        }
        Some(clip)
    } else {
        None
    };
    let (expanded, moves) = template::expand(text, &local_time, clipboard_text.as_deref())?;
    Ok((expanded, moves, false))
}

#[tauri::command]
fn preview_template(core: State<Core>, id: i64) -> CmdResult<TemplatePreview> {
    let text: String = core
        .conn()?
        .query_row(
            "SELECT content FROM clips WHERE id=?1 AND kind='text' AND delete_at IS NULL",
            [id],
            |row| row.get(0),
        )
        .map_err(|_| "文本记录不存在")?;
    let (text, cursor_moves, masked) = expand_saved_template(&core, &text, true)?;
    Ok(TemplatePreview {
        text,
        cursor_moves,
        masked,
    })
}

fn transfer_content(
    core: &Core,
    id: i64,
    replacement: Option<String>,
    paste: bool,
) -> CmdResult<Transfer> {
    let (kind, original, template, hash, uses): (String, Option<String>, bool, String, i64) = core
        .conn()?
        .query_row(
            "SELECT kind, CASE WHEN ?2 THEN NULL ELSE content END, template, hash, use_count
             FROM clips WHERE id=?1 AND delete_at IS NULL",
            rusqlite::params![id, replacement.is_some()],
            |row| {
                Ok((
                    row.get(0)?,
                    row.get(1)?,
                    row.get(2)?,
                    row.get(3)?,
                    row.get(4)?,
                ))
            },
        )
        .map_err(|_| "条目不存在")?;
    let (content, moves) = if let Some(text) = replacement {
        if kind != db::KIND_TEXT
            || text.is_empty()
            || text.contains('\0')
            || text.len() > clipboard::MAX_TEXT_BYTES
        {
            return Err("处理结果无效或超过 2 MiB".into());
        }
        (text, 0)
    } else {
        let text = original.ok_or("条目不存在")?;
        if template && paste && kind == db::KIND_TEXT {
            let (expanded, moves, _) = expand_saved_template(core, &text, false)?;
            (expanded, moves)
        } else {
            (text, 0)
        }
    };
    Ok(Transfer {
        kind,
        content,
        moves,
        hash,
        uses,
    })
}

fn delete_after_paste(core: &Core, id: i64, transfer: &Transfer) -> CmdResult<()> {
    // Keep a newer edit or an external copy of the same content made during the paste.
    let files = {
        let conn = core.conn()?;
        let matches: bool = conn
            .query_row(
                "SELECT EXISTS(SELECT 1 FROM clips
                 WHERE id=?1 AND hash=?2 AND use_count=?3 AND delete_at IS NULL)",
                rusqlite::params![id, transfer.hash, transfer.uses + 1],
                |row| row.get(0),
            )
            .map_err(to_err)?;
        if !matches {
            return Err("已粘贴，原记录已变化，已保留".into());
        }
        db::delete(&conn, id).map_err(to_err)?
    };
    core.drop_files(&files);
    Ok(())
}

#[cfg(target_os = "macos")]
fn mac_deliver(
    app: &AppHandle,
    payload: clipboard::macos::Payload,
    ticket: Option<mac_focus::Ticket>,
) -> CmdResult<()> {
    let Some(ticket) = ticket else {
        payload.write().map_err(to_err)?;
        return Ok(());
    };
    if !ticket.current() || !WINDOW_VISIBLE.load(Ordering::Acquire) {
        return Err(mac_paste::CANCELLED.into());
    }
    let handle = app.clone();
    let generation = ticket.generation();
    let (tx, rx) = std::sync::mpsc::sync_channel(1);
    app.run_on_main_thread(move || {
        let current = generation == mac_focus::session()
            && main_window(&handle).is_some_and(|w| w.is_focused().unwrap_or(false));
        if current {
            conceal_main(&handle);
        }
        let _ = tx.send(current);
    })
    .map_err(to_err)?;
    if rx.recv_timeout(std::time::Duration::from_secs(1)) != Ok(true) {
        return Err(mac_paste::CANCELLED.into());
    }
    ticket.send(payload, || {
        app.state::<Core>().settings().mac_simulated_paste
    })
}

#[cfg(target_os = "macos")]
async fn transfer_clip(
    app: AppHandle,
    id: i64,
    paste: bool,
    replacement: Option<String>,
    remove: bool,
) -> CmdResult<()> {
    if remove {
        return Err("macOS 无法确认目标已接收，不支持粘贴并删除".into());
    }
    let generation = mac_focus::session();
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let ticket = paste
            .then(|| mac_focus::Ticket::claim(core.settings().mac_simulated_paste, generation))
            .transpose()?;
        let transfer = transfer_content(&core, id, replacement, paste)?;
        if transfer.moves != 0 {
            return Err("macOS 暂不支持模板光标移动，请仅复制".into());
        }
        let payload = if transfer.kind == db::KIND_IMAGE {
            let _work = images::IMAGE_WORK.lock().map_err(to_err)?;
            clipboard::macos::Payload::image(&core.images.load(&transfer.content)?)
                .map_err(to_err)?
        } else {
            clipboard::macos::Payload::text(&transfer.content)
        };
        mac_deliver(&app, payload, ticket)?;
        if !paste {
            hide_main(&app);
        }
        db::touch(&*core.conn()?, id, !core.settings().keep_on_blur).map_err(to_err)?;
        changed(&app);
        Ok(())
    })
    .await
    .map_err(to_err)?
}

#[cfg(not(any(windows, target_os = "macos")))]
async fn transfer_clip(
    app: AppHandle,
    id: i64,
    paste: bool,
    replacement: Option<String>,
    remove: bool,
) -> CmdResult<()> {
    // Never replace the clipboard or remove history on a stale paste request.
    #[cfg(target_os = "linux")]
    if paste || remove {
        return Err("Linux 仅支持复制，请切回目标窗口手动粘贴".into());
    }
    #[cfg(not(target_os = "linux"))]
    hide_main(&app);
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let transfer = transfer_content(&core, id, replacement, paste)?;
        if transfer.kind == db::KIND_IMAGE {
            let _work = images::IMAGE_WORK.lock().map_err(to_err)?;
            let img = core.images.load(&transfer.content)?;
            clipboard::write_image(&img).map_err(to_err)?;
        } else {
            clipboard::write_text(&transfer.content).map_err(to_err)?;
        }
        #[cfg(target_os = "linux")]
        hide_main(&app);
        db::touch(&*core.conn()?, id, !core.settings().keep_on_blur).map_err(to_err)?;
        if paste {
            win::paste_to_previous_window(transfer.moves)?;
            if remove {
                delete_after_paste(&core, id, &transfer)?;
            }
        }
        changed(&app);
        Ok(())
    })
    .await
    .map_err(to_err)?
}

#[cfg(not(windows))]
#[tauri::command]
fn hide_window(app: AppHandle) {
    hide_main(&app);
}

#[cfg(windows)]
fn put_on_clipboard(
    core: &Core,
    id: i64,
    transfer: &Transfer,
    to_top: bool,
    writer: clipboard::paste::Writer,
) -> CmdResult<clipboard::paste::Guard> {
    let content = transfer.content.as_str();
    let guard = if transfer.kind == db::KIND_IMAGE {
        let _work = images::IMAGE_WORK.lock().map_err(to_err)?;
        let file = if core.settings().paste_image_as_file {
            let source = db::source(&*core.conn()?, id).ok().flatten();
            core.images
                .png_bytes_limited(content, 16 * 1024 * 1024)
                .ok()
                .map(|png| (png, paste_file_name(source.as_deref())))
        } else {
            None
        };
        // The named file, PNG and bitmap must represent the same snapshot.
        if let Some((png, name)) = file {
            writer.image(&images::decode_png(&png)?, Some((&png, &name)))?
        } else {
            writer.image(&core.images.load(content)?, None)?
        }
    } else {
        writer.text(content)?
    };
    db::touch(&*core.conn()?, id, to_top).map_err(to_err)?;
    Ok(guard)
}

/// File name offered for a pasted picture: the original name of a copied image file, otherwise
/// the time of the paste, so consecutive pastes into an upload form don't clash.
fn paste_file_name(source: Option<&str>) -> String {
    const RESERVED: [&str; 4] = ["CON", "PRN", "AUX", "NUL"];
    let stem = source
        .and_then(|s| Path::new(s).file_stem())
        .map(|stem| {
            stem.to_string_lossy()
                .chars()
                .filter(|c| !c.is_control() && !r#"<>:"/\|?*"#.contains(*c))
                .take(80)
                .collect::<String>()
                .trim()
                .trim_end_matches('.')
                .to_owned()
        })
        .filter(|stem| {
            let upper = stem.to_ascii_uppercase();
            !stem.is_empty()
                && !RESERVED.contains(&upper.as_str())
                && !((upper.starts_with("COM") || upper.starts_with("LPT")) && upper.len() == 4)
        });
    let stem = stem.unwrap_or_else(|| {
        format!(
            "clipferry_{}_{}",
            chrono_stamp(),
            db::now_ms().rem_euclid(1000)
        )
    });
    format!("{stem}.png")
}

/// Worker thread: keep image work and the bounded focus/modifier wait off the UI thread.
#[cfg(windows)]
fn return_to_input(
    app: &AppHandle,
    action: focus::Action,
    guard: Option<clipboard::paste::Guard>,
    keep_open: bool,
    moves: usize,
) -> CmdResult<()> {
    // Ignore foreground transitions caused by restoring focus and injecting this paste.
    let _returning = focus::Returning::new();
    // A pinned panel stays visible after every paste. Explorer's rename mode is nonfocusable, so
    // preserving that editor does not require hiding the pinned panel.
    let paste = guard.is_some();
    let hide_after = !keep_open;
    let (send, recv) = std::sync::mpsc::sync_channel(1);
    let handle = app.clone();
    app.run_on_main_thread(move || {
        if !focus::current(action) {
            let _ = send.send(Err(focus::CANCELLED.into()));
            return;
        }
        let restored = focus::restore(action);
        // A failed paste remains actionable if we still own the popup. Dismissals must
        // always close, including when the old application has already exited.
        if hide_after && (restored.is_ok() || !paste || !focus::owns_foreground()) {
            hide_main_window(&handle);
        }
        let _ = send.send(restored);
    })
    .map_err(to_err)?;
    let restored = recv.recv().map_err(to_err)?;
    let ready = restored
        .and_then(|()| focus::wait_ready(action, paste))
        .inspect_err(|error| {
            win::log_diagnostic(&format!(
                "restore-focus-failed {error} {}",
                focus::diagnostic(action)
            ));
        });
    let Some(guard) = guard else {
        return ready;
    };
    // A timeout or restore failure must not suggest manually pasting a replacement.
    if ready.is_err() && focus::current(action) {
        guard.check()?;
    }
    ready?;
    let focused = focus::target_focused(action)?;
    guard.check()?;
    if !focused {
        return Err("原输入框已失去焦点，内容已复制，请手动粘贴".into());
    }
    if !win::send_paste() {
        guard.check()?;
        return Err("无法发送粘贴按键，内容已复制，请手动粘贴".into());
    }
    for _ in 0..moves {
        if !focus::target_focused(action)? || !win::move_left() {
            return Err("已粘贴，无法定位光标".into());
        }
    }
    Ok(())
}

#[cfg(windows)]
async fn transfer_clip(
    app: AppHandle,
    id: i64,
    paste: bool,
    replacement: Option<String>,
    remove: bool,
) -> CmdResult<()> {
    let pinned = panel_pinned(&app);
    let action = focus::claim()?;
    tauri::async_runtime::spawn_blocking(move || {
        let result = (|| {
            if !focus::current(action) {
                return Err(focus::CANCELLED.into());
            }
            let core = app.state::<Core>();
            let transfer = transfer_content(&core, id, replacement, paste)?;
            let writer = clipboard::paste::Writer::new(&app, action)?;
            let guard = put_on_clipboard(&core, id, &transfer, !pinned, writer)?;
            changed(&app);
            // A pinned copy-only action leaves a normally focused panel ready for another choice.
            if !paste && pinned && !focus::preserves_editor(action) {
                return Ok(());
            }
            return_to_input(&app, action, paste.then_some(guard), pinned, transfer.moves)?;
            if remove {
                delete_after_paste(&core, id, &transfer)?;
                changed(&app);
            }
            Ok(())
        })();
        focus::finish(action);
        result
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn paste_clip(
    app: AppHandle,
    id: i64,
    replacement: Option<String>,
    remove: Option<bool>,
) -> CmdResult<()> {
    transfer_clip(app, id, true, replacement, remove.unwrap_or(false)).await
}

#[tauri::command]
async fn paste_text_file(app: AppHandle, id: i64) -> CmdResult<()> {
    #[cfg(windows)]
    {
        let action = focus::claim()?;
        tauri::async_runtime::spawn_blocking(move || {
            let result = (|| {
                if !focus::current(action) {
                    return Err(focus::CANCELLED.into());
                }
                let core = app.state::<Core>();
                let (kind, text) = db::get(&*core.conn()?, id)
                    .map_err(to_err)?
                    .ok_or("条目不存在")?;
                if kind != db::KIND_TEXT {
                    return Err("只能将文本记录粘贴为 TXT 文件".into());
                }
                let name = format!(
                    "clipferry_{}_{}.txt",
                    chrono_stamp(),
                    db::now_ms().rem_euclid(1000)
                );
                let guard = clipboard::paste::Writer::new(&app, action)?
                    .text_file(text.as_bytes(), &name)?;
                db::touch(&*core.conn()?, id, !core.settings().keep_on_blur).map_err(to_err)?;
                changed(&app);
                return_to_input(&app, action, Some(guard), panel_pinned(&app), 0)
            })();
            focus::finish(action);
            result
        })
        .await
        .map_err(to_err)?
    }
    #[cfg(not(windows))]
    {
        let _ = (app, id);
        Err("粘贴为文件目前仅支持 Windows".into())
    }
}

#[cfg(windows)]
fn recognize_clip(core: &Core, id: i64, session: u64) -> CmdResult<ocr::Draft> {
    // Serialize large decodes with normal image operations. Do not hold the
    // database mutex while Windows OCR works or while the user edits.
    let _work = images::IMAGE_WORK.lock().map_err(to_err)?;
    let image_key = ocr::image_key(&*core.conn()?, id)?;
    let text = recognize_image_text(core.images.load(&image_key)?)?;
    if text.trim().is_empty() {
        return Err("没有识别到文字".into());
    }
    Ok(ocr::Draft {
        text,
        image_key,
        session,
        revision: None,
    })
}

#[tauri::command]
async fn get_image_ocr(app: AppHandle, id: i64) -> CmdResult<ocr::Draft> {
    #[cfg(windows)]
    let session = focus::session_id()?;
    #[cfg(target_os = "macos")]
    let session = mac_focus::session();
    #[cfg(not(any(windows, target_os = "macos")))]
    let session = 0;
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        ocr::load_saved(&*core.conn()?, id, session)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn set_image_ocr(
    app: AppHandle,
    id: i64,
    image_key: String,
    revision: Option<String>,
    text: Option<String>,
) -> CmdResult<Option<String>> {
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let max_bytes = core.max_bytes();
        let saved = ocr::set_saved(
            &mut *core.conn()?,
            &core.images,
            id,
            &image_key,
            revision.as_deref(),
            text.as_deref(),
            max_bytes,
        )?;
        changed(&app);
        Ok(saved)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn ocr_image_text(app: AppHandle, id: i64) -> CmdResult<ocr::Draft> {
    #[cfg(windows)]
    {
        let session = focus::session_id()?;
        tauri::async_runtime::spawn_blocking(move || {
            let core = app.state::<Core>();
            let draft = recognize_clip(&core, id, session)?;
            ocr::check_source(&*core.conn()?, &core.images, id, &draft.image_key)?;
            Ok(draft)
        })
        .await
        .map_err(to_err)?
    }
    #[cfg(not(windows))]
    {
        let _ = (app, id);
        Err("图片 OCR 目前仅支持 Windows".into())
    }
}

#[tauri::command]
async fn ocr_and_paste_image(app: AppHandle, id: i64) -> CmdResult<()> {
    transfer_ocr(app, id, None, true).await
}

#[tauri::command]
async fn transfer_ocr_text(
    app: AppHandle,
    id: i64,
    draft: ocr::Draft,
    paste: bool,
) -> CmdResult<()> {
    transfer_ocr(app, id, Some(draft), paste).await
}

#[cfg(target_os = "macos")]
async fn transfer_ocr(
    app: AppHandle,
    id: i64,
    draft: Option<ocr::Draft>,
    paste: bool,
) -> CmdResult<()> {
    let draft = draft.ok_or("macOS 仅支持已保存的图片文字")?;
    ocr::validate_text(&draft.text)?;
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        let ticket = if paste {
            ocr::check_source(&*core.conn()?, &core.images, id, &draft.image_key)?;
            Some(mac_focus::Ticket::claim(
                core.settings().mac_simulated_paste,
                draft.session,
            )?)
        } else {
            None
        };
        mac_deliver(&app, clipboard::macos::Payload::text(&draft.text), ticket)?;
        if paste {
            db::touch(&*core.conn()?, id, !core.settings().keep_on_blur).map_err(to_err)?;
            changed(&app);
        }
        Ok(())
    })
    .await
    .map_err(to_err)?
}

#[cfg(not(any(windows, target_os = "macos")))]
async fn transfer_ocr(
    _app: AppHandle,
    _id: i64,
    _draft: Option<ocr::Draft>,
    _paste: bool,
) -> CmdResult<()> {
    Err("图片 OCR 目前仅支持 Windows".into())
}

#[cfg(windows)]
async fn transfer_ocr(
    app: AppHandle,
    id: i64,
    draft: Option<ocr::Draft>,
    paste: bool,
) -> CmdResult<()> {
    let pinned = panel_pinned(&app);
    let action = focus::claim()?;
    tauri::async_runtime::spawn_blocking(move || {
        let result = (|| {
            if !focus::current(action) {
                return Err(focus::CANCELLED.into());
            }
            let core = app.state::<Core>();
            let draft = match draft {
                Some(draft) => draft,
                None => recognize_clip(&core, id, action.session_id())?,
            };
            ocr::validate_text(&draft.text)?;
            if !WINDOW_VISIBLE.load(Ordering::Relaxed) || !focus::current(action) {
                return Err(focus::CANCELLED.into());
            }
            if !paste {
                // Copy remains available for recovery if the destination or source vanished.
                return clipboard::write_text(&draft.text).map_err(to_err);
            }
            let writer = clipboard::paste::Writer::new(&app, action)?;
            let guard = {
                let conn = core.conn()?;
                ocr::check_source(&conn, &core.images, id, &draft.image_key)?;
                action.check_destination(draft.session)?;
                let guard = writer.text(&draft.text)?;
                db::touch(&conn, id, !pinned).map_err(to_err)?;
                guard
            };
            changed(&app);
            return_to_input(&app, action, Some(guard), pinned, 0)
        })();
        focus::finish(action);
        result
    })
    .await
    .map_err(to_err)?
}

#[cfg(windows)]
fn recognize_image_text(image: images::Rgba) -> CmdResult<String> {
    use windows::Graphics::Imaging::BitmapDecoder;
    use windows_sys::Win32::System::Com::{COINIT_MULTITHREADED, CoInitializeEx, CoUninitialize};
    struct Apartment;
    impl Drop for Apartment {
        fn drop(&mut self) {
            unsafe { CoUninitialize() }
        }
    }
    let initialized = unsafe { CoInitializeEx(std::ptr::null(), COINIT_MULTITHREADED as u32) };
    if initialized < 0 {
        return Err("无法初始化 Windows OCR 组件".into());
    }
    let _apartment = Apartment;
    use windows::Media::Ocr::OcrEngine;
    use windows::Storage::Streams::{DataWriter, InMemoryRandomAccessStream};
    let mut png = std::io::Cursor::new(Vec::new());
    image::DynamicImage::ImageRgba8(
        image::RgbaImage::from_raw(image.width, image.height, image.pixels)
            .ok_or("图片数据无效")?,
    )
    .write_to(&mut png, image::ImageFormat::Png)
    .map_err(to_err)?;
    let stream = InMemoryRandomAccessStream::new().map_err(to_err)?;
    let writer = DataWriter::CreateDataWriter(&stream).map_err(to_err)?;
    writer.WriteBytes(png.get_ref()).map_err(to_err)?;
    writer
        .StoreAsync()
        .map_err(to_err)?
        .join()
        .map_err(to_err)?;
    writer.DetachStream().map_err(to_err)?;
    stream.Seek(0).map_err(to_err)?;
    let decoder = BitmapDecoder::CreateAsync(&stream)
        .map_err(to_err)?
        .join()
        .map_err(to_err)?;
    let bitmap = decoder
        .GetSoftwareBitmapAsync()
        .map_err(to_err)?
        .join()
        .map_err(to_err)?;
    let engine = OcrEngine::TryCreateFromUserProfileLanguages()
        .map_err(|_| "Windows 未安装当前识别语言的 OCR 组件")?;
    let result = engine
        .RecognizeAsync(&bitmap)
        .map_err(to_err)?
        .join()
        .map_err(to_err)?;
    let lines = result.Lines().map_err(to_err)?;
    let mut layout = Vec::with_capacity(lines.Size().map_err(to_err)? as usize);
    for index in 0..lines.Size().map_err(to_err)? {
        let line = lines.GetAt(index).map_err(to_err)?;
        let words = line.Words().map_err(to_err)?;
        let mut left = f32::MAX;
        let mut top = f32::MAX;
        let mut right = 0.0f32;
        let mut bottom = 0.0f32;
        for word_index in 0..words.Size().map_err(to_err)? {
            let bounds = words
                .GetAt(word_index)
                .map_err(to_err)?
                .BoundingRect()
                .map_err(to_err)?;
            left = left.min(bounds.X);
            top = top.min(bounds.Y);
            right = right.max(bounds.X + bounds.Width);
            bottom = bottom.max(bounds.Y + bounds.Height);
        }
        if left < f32::MAX {
            layout.push(OcrLayoutLine {
                text: line.Text().map_err(to_err)?.to_string(),
                left,
                right,
                top,
                bottom,
            });
        }
    }
    Ok(format_ocr_layout(layout))
}

#[cfg(any(windows, test))]
#[derive(Debug, Clone)]
struct OcrLayoutLine {
    text: String,
    left: f32,
    right: f32,
    top: f32,
    bottom: f32,
}

#[cfg(any(windows, test))]
fn format_ocr_layout(mut lines: Vec<OcrLayoutLine>) -> String {
    if lines.len() < 4 {
        lines.sort_by(|a, b| a.top.total_cmp(&b.top).then(a.left.total_cmp(&b.left)));
        return lines
            .into_iter()
            .map(|line| line.text)
            .collect::<Vec<_>>()
            .join("\n");
    }
    let median_height = {
        let mut heights = lines
            .iter()
            .map(|line| line.bottom - line.top)
            .collect::<Vec<_>>();
        heights.sort_by(f32::total_cmp);
        heights[heights.len() / 2].max(1.0)
    };
    let mut edges = lines
        .iter()
        .flat_map(|line| [line.left, line.right])
        .collect::<Vec<_>>();
    edges.sort_by(f32::total_cmp);
    edges.dedup_by(|a, b| (*a - *b).abs() < 1.0);
    let mut gutter: Option<(f32, f32)> = None;
    for pair in edges.windows(2) {
        let gap = pair[1] - pair[0];
        if gap < median_height * 1.6 {
            continue;
        }
        let split = (pair[0] + pair[1]) / 2.0;
        let left = lines
            .iter()
            .filter(|line| line.right <= split)
            .collect::<Vec<_>>();
        let right = lines
            .iter()
            .filter(|line| line.left >= split)
            .collect::<Vec<_>>();
        if left.len() < 2 || right.len() < 2 {
            continue;
        }
        if left.len() + right.len() != lines.len() {
            continue;
        }
        let top_left = left.iter().map(|line| line.top).fold(f32::MAX, f32::min);
        let bottom_left = left.iter().map(|line| line.bottom).fold(0.0, f32::max);
        let top_right = right.iter().map(|line| line.top).fold(f32::MAX, f32::min);
        let bottom_right = right.iter().map(|line| line.bottom).fold(0.0, f32::max);
        let overlap = (bottom_left.min(bottom_right) - top_left.max(top_right)).max(0.0);
        let shorter = (bottom_left - top_left)
            .min(bottom_right - top_right)
            .max(1.0);
        if overlap / shorter < 0.45 {
            continue;
        }
        if gutter.is_none_or(|(best_gap, _)| gap > best_gap) {
            gutter = Some((gap, split));
        }
    }
    if let Some((_, split)) = gutter {
        let (left, right): (Vec<_>, Vec<_>) =
            lines.into_iter().partition(|line| line.right <= split);
        let left_text = format_ocr_layout(left);
        let right_text = format_ocr_layout(right);
        format!("{left_text}\n\n{right_text}")
    } else {
        lines.sort_by(|a, b| a.top.total_cmp(&b.top).then(a.left.total_cmp(&b.left)));
        lines
            .into_iter()
            .map(|line| line.text)
            .collect::<Vec<_>>()
            .join("\n")
    }
}

#[cfg(test)]
mod ocr_layout_tests {
    use super::{OcrLayoutLine, format_ocr_layout};

    fn line(text: &str, left: f32, right: f32, top: f32) -> OcrLayoutLine {
        OcrLayoutLine {
            text: text.into(),
            left,
            right,
            top,
            bottom: top + 10.0,
        }
    }

    #[test]
    fn reads_two_columns_top_to_bottom_then_left_to_right() {
        let result = format_ocr_layout(vec![
            line("左上", 10.0, 90.0, 10.0),
            line("右上", 210.0, 290.0, 10.0),
            line("左下", 10.0, 90.0, 30.0),
            line("右下", 210.0, 290.0, 30.0),
        ]);
        assert_eq!(result, "左上\n左下\n\n右上\n右下");
    }

    #[test]
    fn keeps_full_width_text_in_top_to_bottom_order() {
        let result = format_ocr_layout(vec![
            line("第二行", 10.0, 290.0, 30.0),
            line("第一行", 10.0, 290.0, 10.0),
            line("第三行", 10.0, 290.0, 50.0),
        ]);
        assert_eq!(result, "第一行\n第二行\n第三行");
    }

    #[test]
    fn formats_three_columns_in_reading_order() {
        let result = format_ocr_layout(vec![
            line("一甲", 10.0, 70.0, 10.0),
            line("二甲", 110.0, 170.0, 10.0),
            line("三甲", 210.0, 270.0, 10.0),
            line("一乙", 10.0, 70.0, 30.0),
            line("二乙", 110.0, 170.0, 30.0),
            line("三乙", 210.0, 270.0, 30.0),
        ]);
        assert_eq!(result, "一甲\n一乙\n\n二甲\n二乙\n\n三甲\n三乙");
    }
}

#[tauri::command]
async fn copy_clip(app: AppHandle, id: i64) -> CmdResult<()> {
    transfer_clip(app, id, false, None, false).await
}

#[tauri::command]
#[cfg(windows)]
async fn hide_window(app: AppHandle) -> CmdResult<()> {
    let action = focus::dismiss()?;
    tauri::async_runtime::spawn_blocking(move || {
        let result = return_to_input(&app, action, None, false, 0);
        focus::finish(action);
        result
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
fn set_paste_sequence(app: AppHandle, active: bool) -> CmdResult<()> {
    if active && (!cfg!(windows) || !WINDOW_VISIBLE.load(Ordering::Relaxed)) {
        return Err("请在 Windows 面板中启动顺序粘贴".into());
    }
    let was_active = PASTE_SEQUENCE.swap(active, Ordering::Relaxed);
    if was_active
        && !active
        && !panel_pinned(&app)
        && main_window(&app).is_some_and(|w| !w.is_focused().unwrap_or(true))
    {
        hide_main(&app);
    }
    Ok(())
}

#[tauri::command]
fn get_rename_safe_mode() -> bool {
    PRESERVE_EDITOR_MODE.load(Ordering::Relaxed)
}

fn open_url_in_browser(url: &str) -> CmdResult<()> {
    let trimmed = url.trim();
    let lower = trimmed.to_ascii_lowercase();
    let valid_scheme = lower.starts_with("http://") || lower.starts_with("https://");
    let has_bad_char = trimmed.chars().any(|c| c.is_control() || c.is_whitespace());
    if !valid_scheme || trimmed.len() > 4096 || has_bad_char {
        return Err("仅支持打开 http/https 链接".into());
    }
    #[cfg(windows)]
    let opener = "explorer.exe";
    #[cfg(target_os = "macos")]
    let opener = "open";
    #[cfg(all(not(windows), not(target_os = "macos")))]
    let opener = "xdg-open";
    let mut command = Command::new(opener);
    #[cfg(target_os = "linux")]
    if *linux_rendering::SKIP_EGL {
        command.env_remove(linux_rendering::EGL_DIRS);
    }
    command.arg(trimmed).spawn().map(drop).map_err(to_err)
}

/// Opens the download page in the user's browser. A link inside the WebView would navigate the
/// app's own window away; going through Explorer also keeps the browser out of our elevation.
#[tauri::command]
fn open_release_page() -> CmdResult<()> {
    open_url_in_browser(update::RELEASES_PAGE)
}

#[tauri::command]
fn open_external_url(url: String) -> CmdResult<()> {
    open_url_in_browser(&url)
}

#[tauri::command]
fn get_update_state() -> update::State {
    update::state()
}

#[tauri::command]
async fn check_update(app: AppHandle) {
    update::check(&app, false).await;
}

#[tauri::command]
fn download_update(app: AppHandle) {
    tauri::async_runtime::spawn(update::download(app));
}

#[tauri::command]
fn cancel_update() {
    update::cancel();
}

/// The installer closes ClipFerry itself; exiting right away just makes that immediate.
#[tauri::command]
async fn install_update(app: AppHandle) -> CmdResult<()> {
    tauri::async_runtime::spawn_blocking(update::install)
        .await
        .map_err(to_err)??;
    if let Some(core) = app.try_state::<Core>() {
        core.persist_position();
    }
    #[cfg(windows)]
    recover::quitting();
    app.exit(0);
    Ok(())
}

#[tauri::command]
fn start_drag(window: WebviewWindow) -> CmdResult<()> {
    // Dragging blurs the webview; hold off the blur-hide (extended by each Moved event).
    let until = db::now_ms() + 1500;
    DRAG_HIDE_UNTIL.store(until, Ordering::Relaxed);
    SUPPRESS_HIDE_UNTIL.fetch_max(until, Ordering::Relaxed);
    window.start_dragging().map_err(to_err)
}

#[tauri::command]
fn toggle_keep_on_blur(app: AppHandle, core: State<Core>) -> CmdResult<bool> {
    let mut current = core.settings.write().map_err(to_err)?;
    let mut s = current.clone();
    s.keep_on_blur = !s.keep_on_blur;
    core.settings_file.save(&s).map_err(to_err)?;
    *current = s.clone();
    drop(current);
    let _ = app.emit("settings-changed", ());
    Ok(s.keep_on_blur)
}

#[tauri::command]
fn get_autostart(app: AppHandle) -> CmdResult<bool> {
    Ok(autostart_task_exists() || app.autolaunch().is_enabled().map_err(to_err)?)
}

#[tauri::command]
fn set_autostart(app: AppHandle, enabled: bool) -> CmdResult<bool> {
    apply_autostart(&app, enabled)
}

#[cfg(windows)]
fn run_schtasks(args: &[&str]) -> CmdResult<Output> {
    Command::new("schtasks.exe")
        .args(args)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(to_err)
}

#[cfg(windows)]
fn autostart_task_exists() -> bool {
    run_schtasks(&["/Query", "/TN", AUTOSTART_TASK]).is_ok_and(|output| output.status.success())
}

#[cfg(windows)]
fn schtasks_error(output: &Output) -> String {
    win::oem_to_string(&output.stderr).trim().to_owned()
}

#[cfg(any(windows, test))]
fn xml_escape(text: &str) -> String {
    text.replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
}

/// Stored in the task's description; bump it when the definition changes so older tasks get
/// rewritten on startup.
#[cfg(any(windows, test))]
const AUTOSTART_TASK_VERSION: &str = "clipkeep-autostart-v2";

/// `schtasks /SC ONLOGON` gets several defaults wrong for a resident app: it fires on any user's
/// logon, won't start on battery, stops when unplugged, kills the process after 72 hours and runs
/// it at below-normal priority. Spell every one of them out.
#[cfg(any(windows, test))]
fn autostart_task_xml(executable: &str, user: &str) -> String {
    let (exe, user) = (xml_escape(executable), xml_escape(user));
    format!(
        r#"<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{AUTOSTART_TASK_VERSION}</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{user}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>4</Priority>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{exe}</Command>
      <Arguments>{AUTOSTART_ARG}</Arguments>
    </Exec>
  </Actions>
</Task>
"#
    )
}

#[cfg(windows)]
fn create_autostart_task(executable: &Path) -> CmdResult<()> {
    if cfg!(debug_assertions) {
        return Err("请使用发布版设置开机自启".into());
    }
    let user = match (std::env::var("USERDOMAIN"), std::env::var("USERNAME")) {
        (Ok(domain), Ok(name)) => format!("{domain}\\{name}"),
        (_, Ok(name)) => name,
        _ => return Err("创建开机自启任务失败：无法确定当前用户".into()),
    };
    let xml = autostart_task_xml(&executable.display().to_string(), &user);
    // schtasks reads the definition from a file, as UTF-16 to match the declaration.
    let path = std::env::temp_dir().join(format!("clipkeep-autostart-{}.xml", std::process::id()));
    let bytes: Vec<u8> = [0xFEFFu16]
        .into_iter()
        .chain(xml.encode_utf16())
        .flat_map(u16::to_le_bytes)
        .collect();
    std::fs::write(&path, bytes).map_err(to_err)?;
    let output = run_schtasks(&[
        "/Create",
        "/TN",
        AUTOSTART_TASK,
        "/XML",
        &path.display().to_string(),
        "/F",
    ]);
    let _ = std::fs::remove_file(&path);
    let output = output?;
    if !output.status.success() {
        return Err(format!("创建开机自启任务失败：{}", schtasks_error(&output)));
    }
    Ok(())
}

/// Upgrade this executable's task or repair a missing executable. Other installed copies
/// remain untouched until the user explicitly enables autostart from this one.
#[cfg(windows)]
fn upgrade_autostart_task(exe: &Path) {
    let Ok(output) = run_schtasks(&["/Query", "/TN", AUTOSTART_TASK, "/XML"]) else {
        return;
    };
    if !output.status.success() {
        return;
    }
    let task = win::oem_to_string(&output.stdout);
    let Some(target) = task_command(&task) else {
        return;
    };
    let stale = if exe == target {
        !task.contains(AUTOSTART_TASK_VERSION)
    } else {
        !target.exists() // Preserve another installed copy until an explicit self-start change.
    };
    if stale && let Err(e) = create_autostart_task(exe) {
        eprintln!("upgrading autostart task failed: {e}");
    }
}

/// The program a scheduled task starts, from its XML definition.
#[cfg(any(windows, test))]
fn task_command(xml: &str) -> Option<PathBuf> {
    let start = xml.find("<Command>")? + "<Command>".len();
    let end = start + xml[start..].find("</Command>")?;
    let command = xml[start..end]
        .replace("&quot;", "\"")
        .replace("&apos;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&");
    Some(PathBuf::from(command.trim().trim_matches('"')))
}

#[cfg(windows)]
fn delete_autostart_task() -> CmdResult<()> {
    if autostart_task_exists() {
        let output = run_schtasks(&["/Delete", "/TN", AUTOSTART_TASK, "/F"])?;
        if !output.status.success() {
            return Err(format!("删除开机自启任务失败：{}", schtasks_error(&output)));
        }
    }
    Ok(())
}

#[cfg(windows)]
fn apply_autostart(app: &AppHandle, enabled: bool) -> CmdResult<bool> {
    let launcher = app.autolaunch();
    if enabled {
        create_autostart_task(&std::env::current_exe().map_err(to_err)?)?;
    } else {
        delete_autostart_task()?;
    }
    // Old versions used HKCU Run. Remove it so only the elevated task starts at logon.
    if launcher.is_enabled().map_err(to_err)? {
        launcher.disable().map_err(to_err)?;
    }
    let now = autostart_task_exists();
    let _ = app.emit("autostart-changed", now);
    Ok(now)
}

#[cfg(not(windows))]
fn autostart_task_exists() -> bool {
    false
}

#[cfg(not(windows))]
fn apply_autostart(app: &AppHandle, enabled: bool) -> CmdResult<bool> {
    if enabled {
        app.autolaunch().enable().map_err(to_err)?;
    } else {
        app.autolaunch().disable().map_err(to_err)?;
    }
    let now = app.autolaunch().is_enabled().map_err(to_err)?;
    let _ = app.emit("autostart-changed", now);
    Ok(now)
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct HotkeyOption {
    id: &'static str,
    label: &'static str,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct SettingsView {
    #[cfg(target_os = "macos")]
    mac_clipboard_access: &'static str,
    #[cfg(target_os = "macos")]
    mac_accessibility: bool,
    #[cfg(target_os = "linux")]
    linux_backend: linux_desktop::Backend,
    #[cfg(target_os = "linux")]
    linux_shortcuts: bool,
    #[cfg(target_os = "linux")]
    linux_monitor: bool,
    settings: Settings,
    hotkeys: Vec<HotkeyOption>,
    data_dir: String,
    portable_data: bool,
    mcp_supported: bool,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct StorageUsageView {
    ordinary_bytes: i64,
    protected_bytes: i64,
    database_bytes: u64,
}

#[tauri::command]
fn open_accessibility_settings() -> CmdResult<()> {
    #[cfg(target_os = "macos")]
    {
        Command::new("/usr/bin/open")
            .arg("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")
            .spawn()
            .map(drop)
            .map_err(to_err)
    }
    #[cfg(not(target_os = "macos"))]
    Err("仅适用于 macOS".into())
}

#[tauri::command]
fn request_clipboard_access(_core: State<Core>) -> CmdResult<()> {
    #[cfg(target_os = "macos")]
    if _core.settings().allow_unknown_capture() && !clipboard::capture_paused() {
        clipboard::macos::request_access();
        return Ok(());
    }
    Err("请先开启本机记录并解除暂停".into())
}

#[tauri::command]
fn get_settings(core: State<Core>) -> SettingsView {
    SettingsView {
        #[cfg(target_os = "macos")]
        mac_clipboard_access: clipboard::macos::access_status(),
        #[cfg(target_os = "macos")]
        mac_accessibility: mac_focus::trusted(),
        #[cfg(target_os = "linux")]
        linux_backend: linux_desktop::backend(),
        #[cfg(target_os = "linux")]
        linux_shortcuts: linux_desktop::shortcuts(),
        #[cfg(target_os = "linux")]
        linux_monitor: clipboard::monitor_online(),
        settings: core.settings(),
        hotkeys: win::HOTKEYS
            .iter()
            .map(|&(id, _, _, label)| HotkeyOption { id, label })
            .collect(),
        data_dir: core.data_dir.to_string_lossy().into_owned(),
        portable_data: core.portable_data,
        mcp_supported: mcp::SUPPORTED,
    }
}

#[tauri::command]
fn get_storage_usage(core: State<Core>) -> CmdResult<StorageUsageView> {
    let usage = {
        let conn = core.conn()?;
        db::storage_usage(&conn).map_err(to_err)?
    };
    let file_len = |name: &str| -> CmdResult<u64> {
        match std::fs::metadata(core.data_dir.join(name)) {
            Ok(meta) => Ok(meta.len()),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(0),
            Err(error) => Err(format!("读取数据库大小失败：{error}")),
        }
    };
    // WAL contains writes not yet checkpointed into the main SQLite file.
    let database_bytes = file_len("clipkeep.db")?.saturating_add(file_len("clipkeep.db-wal")?);
    Ok(StorageUsageView {
        ordinary_bytes: usage.ordinary_bytes,
        protected_bytes: usage.protected_bytes,
        database_bytes,
    })
}

#[tauri::command]
async fn update_settings(app: AppHandle, patch: SettingsPatch) -> CmdResult<Settings> {
    tauri::async_runtime::spawn_blocking(move || apply_settings(&app, patch))
        .await
        .map_err(to_err)?
}

// Serialize the persisted patch and its immediate runtime effects. No
// database lock may be acquired while holding the settings write lock.
fn commit_settings(
    core: &Core,
    patch: SettingsPatch,
    mut set_hotkey: impl FnMut(bool, &str) -> bool,
    set_capture_images: impl FnOnce(bool),
) -> CmdResult<(Settings, Settings)> {
    let mut current = core.settings.write().map_err(to_err)?;
    let old = current.clone();
    let new = patch.apply(&old);
    if new.retention_days > 3650 {
        return Err("保留时间上限为 3650 天".into());
    }
    if new
        .ignored_apps
        .iter()
        .any(|name| name.trim().is_empty() || name.contains(['/', '\\']) || name.len() > 1024)
    {
        return Err("请填写应用程序文件名，例如 KeePass.exe".into());
    }
    if win::hotkey_label(&new.hotkey).is_none() {
        return Err("未知的快捷键".into());
    }
    if !set_hotkey(new.hotkey_enabled, &new.hotkey) {
        return Err("无法注册快捷键，可能已被其他应用占用".into());
    }
    if let Err(error) = core.settings_file.save(&new) {
        set_hotkey(old.hotkey_enabled, &old.hotkey);
        return Err(to_err(error));
    }
    *current = new.clone();
    set_capture_images(new.capture_images);
    Ok((old, new))
}

fn apply_settings(app: &AppHandle, patch: SettingsPatch) -> CmdResult<Settings> {
    let core = app.state::<Core>();
    let (old, new) = commit_settings(&core, patch, win::set_hotkey, clipboard::set_capture_images)?;
    if new.mcp_enabled != old.mcp_enabled {
        if new.mcp_enabled {
            if let Err(error) = start_mcp_listener(app) {
                let mut current = core.settings.write().map_err(to_err)?;
                current.mcp_enabled = false;
                core.settings_file.save(&current).map_err(to_err)?;
                return Err(error);
            }
        } else {
            stop_mcp_listener(&core);
        }
    }
    let _ = app.emit("settings-changed", ());
    #[cfg(target_os = "macos")]
    if new.mac_simulated_paste != old.mac_simulated_paste {
        mac_focus::cancel();
    }
    if new.mask_sensitive != old.mask_sensitive {
        let _ = app.emit("clips-changed", "privacy");
    }
    if new.retention_days != old.retention_days {
        let files = {
            let conn = core.conn()?;
            core.next_expiry_check.store(0, Ordering::Relaxed);
            core.expire_history(&conn)?
        };
        core.drop_files(&files);
        changed(app);
    }
    if new.max_storage_mb != old.max_storage_mb {
        let files = core.enforce_current_limit()?;
        core.drop_files(&files);
        changed(app);
    }
    Ok(new)
}

#[tauri::command]
async fn save_selection(
    app: AppHandle,
    window: WebviewWindow,
    ids: Vec<i64>,
    image: bool,
) -> CmdResult<bool> {
    let core = app.state::<Core>();
    let (name, extension) = if image {
        let [id] = ids.as_slice() else {
            return Err("请选择一张图片".into());
        };
        let source = db::source(&*core.conn()?, *id).map_err(to_err)?;
        (paste_file_name(source.as_deref()), "png")
    } else {
        (format!("clipferry-{}.txt", chrono_stamp()), "txt")
    };
    let Some(destination) = app
        .dialog()
        .file()
        .set_parent(&window)
        .add_filter(extension, &[extension])
        .set_file_name(&name)
        .blocking_save_file()
    else {
        return Ok(false);
    };
    let mut path = destination.into_path().map_err(to_err)?;
    if path.extension().is_none() {
        path.set_extension(extension);
        if path.exists() {
            return Err("文件已存在，请选择其他名称".into());
        }
    }
    if !path
        .extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case(extension))
    {
        return Err(format!("请选择 .{extension} 文件"));
    }
    let parent = path
        .parent()
        .ok_or("保存目录无效")?
        .canonicalize()
        .map_err(to_err)?;
    if parent.starts_with(core.data_dir.canonicalize().map_err(to_err)?) {
        return Err("请保存到拾贴数据目录之外".into());
    }
    tauri::async_runtime::spawn_blocking(move || {
        let core = app.state::<Core>();
        if image {
            let (kind, file) = db::get(&*core.conn()?, ids[0])
                .map_err(to_err)?
                .ok_or("图片已移除")?;
            if kind != db::KIND_IMAGE {
                return Err("请选择图片".into());
            }
            let original = core
                .images
                .original_file_path(&file)
                .ok_or("原图文件不存在")?;
            let mut input = std::fs::File::open(original).map_err(to_err)?;
            atomic_file::save_stream(&path, |output| io::copy(&mut input, output).map(|_| ()))
                .map_err(to_err)?;
        } else {
            atomic_file::save_stream(&path, |output| {
                let mut writer = BufWriter::new(output);
                let conn = core.conn().map_err(io::Error::other)?;
                db::write_texts(&conn, &ids, "\n", &mut writer, usize::MAX)
                    .map_err(io::Error::other)?;
                writer.flush()
            })
            .map_err(to_err)?;
        }
        Ok(true)
    })
    .await
    .map_err(to_err)?
}

#[tauri::command]
async fn export_data(app: AppHandle) -> CmdResult<Option<String>> {
    let default_name = format!("clipferry-backup-{}.ckbak", chrono_stamp());
    let Some(path) = app
        .dialog()
        .file()
        .add_filter("拾贴 ClipFerry 备份", &["ckbak"])
        .set_file_name(&default_name)
        .blocking_save_file()
    else {
        return Ok(None);
    };
    let path = path.into_path().map_err(to_err)?;

    // Snapshot the upper ID bound and groups, then export in bounded batches.
    let (last_id, groups) = {
        let core = app.state::<Core>();
        let conn = core.conn()?;
        (
            db::last_clip_id(&conn).map_err(to_err)?,
            db::list_groups(&conn).map_err(to_err)?,
        )
    };

    let groups: Vec<BundleGroup> = groups
        .into_iter()
        .map(|g| BundleGroup {
            id: g.id,
            name: g.name,
            sort_order: g.sort_order,
        })
        .collect();
    let mut count = 0usize;
    atomic_file::save_stream(&path, |file| {
        let mut w = BufWriter::new(file);
        let header = serde_json::json!({ "app": backup::APP_ID, "version": backup::VERSION, "exportedAt": db::now_ms() });
        write!(w, "{}", header.to_string().trim_end_matches('}'))?;
        write!(w, ",\"groups\":")?;
        serde_json::to_writer(&mut w, &groups).map_err(io::Error::other)?;
        write!(w, ",\"clips\":[")?;

        let mut after = 0;
        loop {
            let ids = {
                let core = app.state::<Core>();
                db::clip_id_batch(&*core.conn().map_err(io::Error::other)?, after, last_id).map_err(io::Error::other)?
            };
            if ids.is_empty() { break; }
            for id in ids {
                after = id;
                let (raw, png) = {
                    let core = app.state::<Core>();
                    let conn = core.conn().map_err(io::Error::other)?;
                    let Some(raw) = db::export_one(&conn, id).map_err(io::Error::other)? else {
                        continue;
                    };
                    let png = if raw.kind == db::KIND_IMAGE {
                        Some(core.images.png_bytes(&raw.content).map_err(|error| {
                            io::Error::other(format!("图片条目 {id} 无法导出：{error}"))
                        })?)
                    } else {
                        None
                    };
                    (raw, png)
                };
                let clip = BundleClip::from_raw(raw, png);
                if count > 0 {
                    write!(w, ",")?;
                }
                serde_json::to_writer(&mut w, &clip).map_err(io::Error::other)?;
                count += 1;
            }
        }
        write!(w, "]}}")?;
        w.flush()
    })
    .map_err(to_err)?;
    Ok(Some(format!("已导出 {count} 条到 {}", path.display())))
}

#[tauri::command]
async fn preview_import(app: AppHandle) -> CmdResult<Option<ImportPreview>> {
    let core = app.state::<Core>();
    let revision = core.pending_import_revision.fetch_add(1, Ordering::Relaxed) + 1;
    *core.pending_import.lock().map_err(to_err)? = None;
    let Some(path) = app
        .dialog()
        .file()
        .add_filter("拾贴 ClipFerry 备份", &["ckbak"])
        .blocking_pick_file()
    else {
        return Ok(None);
    };
    let path = path.into_path().map_err(to_err)?;
    if std::fs::metadata(&path).map(|m| m.len()).unwrap_or(0) > MAX_IMPORT_FILE {
        return Err("备份文件过大".into());
    }
    let mut staged = backup::stage(std::fs::File::open(&path).map_err(to_err)?, &core.data_dir)?;
    let duplicate_count = {
        let conn = core.conn()?;
        let mut duplicates = 0usize;
        for row in serde_json::Deserializer::from_reader(std::io::BufReader::new(&staged.rows))
            .into_iter::<RawClip>()
        {
            let raw = row.map_err(to_err)?;
            duplicates += db::hash_exists(&conn, &raw.hash).map_err(to_err)? as usize;
        }
        duplicates
    };
    staged.rows.rewind().map_err(to_err)?;
    let preview = ImportPreview {
        count: staged.count,
        image_count: staged.image_count,
        ocr_count: staged.ocr_count,
        duplicate_count,
        group_count: staged.groups.len(),
    };
    if core.pending_import_revision.load(Ordering::Relaxed) != revision {
        return Ok(None);
    }
    let mut pending = core.pending_import.lock().map_err(to_err)?;
    *pending = Some(PendingImport {
        staged,
        created: std::time::Instant::now(),
    });
    Ok(Some(preview))
}

#[tauri::command]
async fn cancel_import(core: State<'_, Core>) -> CmdResult<()> {
    core.pending_import_revision.fetch_add(1, Ordering::Relaxed);
    *core.pending_import.lock().map_err(to_err)? = None;
    Ok(())
}

#[tauri::command]
async fn confirm_import(app: AppHandle) -> CmdResult<Option<String>> {
    let core = app.state::<Core>();
    let pending = core
        .pending_import
        .lock()
        .map_err(to_err)?
        .take()
        .ok_or("导入预览已过期，请重新选择备份")?;
    if pending.created.elapsed() > std::time::Duration::from_secs(300) {
        return Err("导入预览已过期，请重新选择备份".into());
    }
    let staged = pending.staged;

    let imported = {
        let core = app.state::<Core>();
        let mut conn = core.conn()?;
        let tx = conn.transaction().map_err(to_err)?;
        let existing: HashMap<String, i64> = db::list_groups(&tx)
            .map_err(to_err)?
            .into_iter()
            .map(|g| (g.name, g.id))
            .collect();
        let mut id_map: HashMap<i64, i64> = HashMap::new();
        for g in &staged.groups {
            let new_id = match existing.get(&g.name) {
                Some(&id) => id,
                None => db::create_group(&tx, &g.name).map_err(to_err)?.id,
            };
            id_map.insert(g.id, new_id);
        }
        let mut count = 0usize;
        for row in serde_json::Deserializer::from_reader(std::io::BufReader::new(&staged.rows))
            .into_iter::<RawClip>()
        {
            let mut raw = row.map_err(to_err)?;
            raw.group_id = raw.group_id.and_then(|old| id_map.get(&old).copied());
            if raw.kind == db::KIND_IMAGE {
                core.images.copy_from(&staged.images, &raw.content)?;
            }
            db::import_clip(&tx, &raw).map_err(to_err)?;
            count += 1;
        }
        debug_assert_eq!(count, staged.count);
        let mut files = db::deduplicate(&tx).map_err(to_err)?;
        tx.commit().map_err(to_err)?;
        files.extend(db::enforce_storage(&conn, core.max_bytes()).map_err(to_err)?);
        drop(conn);
        core.drop_files(&files);
        count
    };

    let _ = app.emit("groups-changed", ());
    changed(&app);
    Ok(Some(format!("已导入 {imported} 条")))
}

/// UTC time as YYYYMMDD-HHMMSS, for default export file names.
fn chrono_stamp() -> String {
    use std::time::{SystemTime, UNIX_EPOCH};
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let (y, m, d) = civil_from_days((secs / 86400) as i64);
    let (hh, mm, ss) = ((secs / 3600) % 24, (secs / 60) % 60, secs % 60);
    format!("{y:04}{m:02}{d:02}-{hh:02}{mm:02}{ss:02}")
}

/// Howard Hinnant's days-to-civil-date algorithm (UTC); good enough for a file name.
fn civil_from_days(z: i64) -> (i64, u32, u32) {
    let z = z + 719468;
    let era = z.div_euclid(146097);
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { y + 1 } else { y }, m, d)
}

fn main_window(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("main")
}

fn tray_menu_window(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window("tray_menu")
}

fn hide_tray_menu_window(app: &AppHandle) {
    if !TRAY_MENU_VISIBLE.swap(false, Ordering::Relaxed) {
        return;
    }
    TRAY_MENU_EPOCH.fetch_add(1, Ordering::Relaxed);
    // A menu still loading will observe the cancelled request in tray_menu_ready.
    if TRAY_MENU_READY.load(Ordering::Relaxed)
        && let Some(window) = tray_menu_window(app)
    {
        dismiss_tray_menu(&window);
    }
}

fn dismiss_tray_menu(window: &WebviewWindow) {
    // On Linux each destroyed popup can leave another WebKit process cached.
    // Keep one reusable popup. Elsewhere drop the WebView when the menu closes.
    #[cfg(target_os = "linux")]
    if window.hide().is_ok() {
        return;
    }
    TRAY_MENU_READY.store(false, Ordering::Relaxed);
    if let Err(e) = window.destroy() {
        win::log_diagnostic(&format!("destroy-tray-menu-failed {e}"));
    }
}

/// The page has rendered its state: show the menu if it is still wanted.
#[tauri::command]
fn tray_menu_ready(app: AppHandle) {
    TRAY_MENU_READY.store(true, Ordering::Relaxed);
    let Some(window) = tray_menu_window(&app) else {
        return;
    };
    if TRAY_MENU_VISIBLE.load(Ordering::Relaxed) {
        reveal_tray_menu(&app, &window);
    } else {
        dismiss_tray_menu(&window);
    }
}

fn popup_axis(pointer: i32, extent: i32, start: i32, end: i32) -> i32 {
    let gap = 6;
    let after = pointer + gap;
    let before = pointer - extent - gap;
    let room_after = end - after;
    let room_before = pointer - start - gap;
    let desired = if room_after >= extent || room_after >= room_before {
        after
    } else {
        before
    };
    desired.clamp(start, (end - extent).max(start))
}

fn show_tray_menu(app: &AppHandle, cursor: PhysicalPosition<f64>) {
    #[cfg(windows)]
    focus::begin_session();
    let pointer = app.cursor_position().unwrap_or(cursor);
    if let Ok(mut slot) = TRAY_MENU_POINTER.lock() {
        *slot = Some(pointer);
    }
    TRAY_MENU_EPOCH.fetch_add(1, Ordering::Relaxed);
    let _already_open = TRAY_MENU_VISIBLE.swap(true, Ordering::Relaxed);
    if let Some(window) = tray_menu_window(app) {
        // Still loading: tray_menu_ready reveals it at the latest pointer.
        if !TRAY_MENU_READY.load(Ordering::Relaxed) {
            return;
        }
        #[cfg(target_os = "linux")]
        if !_already_open {
            // Wait for fresh settings and pause status before revealing a reused menu.
            TRAY_MENU_READY.store(false, Ordering::Relaxed);
            if let Err(e) = window.emit("tray-menu-shown", true) {
                TRAY_MENU_VISIBLE.store(false, Ordering::Relaxed);
                win::log_diagnostic(&format!("refresh-tray-menu-failed {e}"));
                let _ = window.destroy();
            }
            return;
        }
        reveal_tray_menu(app, &window);
        return;
    }
    if TRAY_MENU_CREATING.swap(true, Ordering::Relaxed) {
        return;
    }
    // Building a WebView on the event-loop thread can deadlock on Windows while it waits for
    // WebView2, so build elsewhere and let the builder hand the work to the main thread.
    let app = app.clone();
    std::thread::spawn(move || {
        let built = app
            .config()
            .app
            .windows
            .iter()
            .find(|config| config.label == "tray_menu")
            .ok_or_else(|| "tray menu window is not configured".to_string())
            .and_then(|config| {
                tauri::WebviewWindowBuilder::from_config(&app, config)
                    .and_then(|builder| builder.build())
                    .map_err(to_err)
            });
        TRAY_MENU_CREATING.store(false, Ordering::Relaxed);
        match built {
            Ok(_window) =>
            {
                #[cfg(windows)]
                if let Ok(hwnd) = _window.hwnd() {
                    win::disable_transitions(hwnd.0 as _);
                }
            }
            Err(e) => {
                TRAY_MENU_VISIBLE.store(false, Ordering::Relaxed);
                win::log_diagnostic(&format!("create-tray-menu-failed {e}"));
            }
        }
    });
}

fn reveal_tray_menu(app: &AppHandle, window: &WebviewWindow) {
    TRAY_MENU_BLUR_GRACE_UNTIL.store(db::now_ms() + 120, Ordering::Relaxed);
    let Ok(size) = window.outer_size() else {
        return;
    };
    let Some(pointer) = TRAY_MENU_POINTER.lock().ok().and_then(|slot| *slot) else {
        return;
    };
    let mut x = pointer.x.round() as i32 + 6;
    let mut y = pointer.y.round() as i32 + 6;
    if let Ok(Some(monitor)) = app.monitor_from_point(pointer.x, pointer.y) {
        let area = monitor.work_area();
        let left = area.position.x;
        let top = area.position.y;
        let right = left + area.size.width as i32;
        let bottom = top + area.size.height as i32;
        x = popup_axis(pointer.x.round() as i32, size.width as i32, left, right);
        y = popup_axis(pointer.y.round() as i32, size.height as i32, top, bottom);
    }
    let _ = window.set_position(PhysicalPosition::new(x, y));
    // Windows can restore the native caption on this secondary window. Enforce the borderless
    // style immediately before every show.
    if let Err(e) = window.set_decorations(false) {
        win::log_diagnostic(&format!("style-tray-menu-failed {e}"));
    }
    if let Err(e) = window.show() {
        TRAY_MENU_VISIBLE.store(false, Ordering::Relaxed);
        win::log_diagnostic(&format!("show-tray-menu-failed {e}"));
        return;
    }
    let _ = window.set_focus();
    #[cfg(not(target_os = "linux"))]
    let _ = window.emit("tray-menu-shown", ());
}

#[cfg(test)]
mod popup_position_tests {
    use super::popup_axis;

    #[test]
    fn menu_stays_near_pointer_on_both_screen_edges() {
        assert_eq!(popup_axis(5, 30, 0, 100), 11);
        assert_eq!(popup_axis(95, 30, 0, 100), 59);
        assert_eq!(popup_axis(50, 30, 0, 100), 56);
        assert_eq!(popup_axis(10, 120, 0, 100), 0);
    }
}

fn on_tray_menu_focus_changed(app: &AppHandle, focused: bool) {
    // A freshly built window reports a blur while its page is still loading, before it was ever
    // shown; that must not cancel the menu the user just asked for.
    if focused
        || !TRAY_MENU_VISIBLE.load(Ordering::Relaxed)
        || !TRAY_MENU_READY.load(Ordering::Relaxed)
    {
        return;
    }
    let epoch = TRAY_MENU_EPOCH.load(Ordering::Relaxed);
    let remaining = TRAY_MENU_BLUR_GRACE_UNTIL.load(Ordering::Relaxed) - db::now_ms();
    if remaining <= 0 {
        hide_tray_menu_window(app);
        return;
    }
    let handle = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(std::time::Duration::from_millis(remaining as u64));
        let target = handle.clone();
        let _ = handle.run_on_main_thread(move || {
            if TRAY_MENU_EPOCH.load(Ordering::Relaxed) == epoch
                && tray_menu_window(&target).is_some_and(|w| !w.is_focused().unwrap_or(false))
            {
                hide_tray_menu_window(&target);
            }
        });
    });
}

#[tauri::command]
fn hide_tray_menu(app: AppHandle) {
    hide_tray_menu_window(&app);
}

#[tauri::command]
fn tray_menu_action(app: AppHandle, action: String) -> CmdResult<()> {
    match action.as_str() {
        "show" => {
            hide_tray_menu_window(&app);
            show_main(&app);
        }
        "pause" => {
            set_capture_pause(app, if clipboard::capture_paused() { 0 } else { -1 })?;
        }
        "autostart" => {
            let enabled = get_autostart(app.clone())?;
            apply_autostart(&app, !enabled)?;
        }
        "quit" => {
            if let Some(core) = app.try_state::<Core>() {
                core.persist_position();
            }
            #[cfg(windows)]
            recover::quitting();
            app.exit(0);
        }
        // A newer version is known: downloading and installing are confirmed in Settings.
        "update" => {
            hide_tray_menu_window(&app);
            show_main(&app);
            if let Some(w) = main_window(&app) {
                let _ = w.emit("open-about", ());
            }
        }
        _ => return Err("未知的托盘操作".into()),
    }
    Ok(())
}

#[cfg(not(windows))]
fn hide_main(app: &AppHandle) {
    #[cfg(target_os = "macos")]
    mac_focus::cancel();
    conceal_main(app);
}

#[cfg(not(windows))]
fn conceal_main(app: &AppHandle) {
    win::log_diagnostic("hide-main");
    FOCUS_EPOCH.fetch_add(1, Ordering::Relaxed);
    DRAG_HIDE_UNTIL.store(0, Ordering::Relaxed);
    WINDOW_VISIBLE.store(false, Ordering::Relaxed);
    if let Some(w) = main_window(app) {
        let _ = w.emit("window-hidden", ());
        if let Err(e) = w.hide() {
            win::log_diagnostic(&format!("hide-main-failed {e}"));
        }
    }
    #[cfg(target_os = "macos")]
    let _ = app.hide();
    if let Some(core) = app.try_state::<Core>() {
        core.persist_position();
    }
}

#[cfg(not(windows))]
fn show_main(app: &AppHandle) {
    win::log_diagnostic("show-main-begin");
    hide_tray_menu_window(app);
    FOCUS_EPOCH.fetch_add(1, Ordering::Relaxed);
    DRAG_HIDE_UNTIL.store(0, Ordering::Relaxed);
    let Some(w) = main_window(app) else {
        win::log_diagnostic("show-main-no-window");
        return;
    };

    #[cfg(target_os = "macos")]
    {
        mac_focus::remember(
            app.try_state::<Core>()
                .is_some_and(|core| core.settings().mac_simulated_paste),
        );
        let _ = app.show();
    }
    place_window(app, &w);
    let _ = w.unminimize();
    // Showing and focusing the WebView can emit a transient blur event.
    SUPPRESS_HIDE_UNTIL.store(db::now_ms() + SHOW_BLUR_GRACE_MS, Ordering::Relaxed);
    // Tao otherwise restores accept-focus only after the first GTK draw.
    // A window manager can already have declined focus at map time.
    #[cfg(target_os = "linux")]
    let _ = w.set_focusable(true);
    if let Err(e) = w.show() {
        win::log_diagnostic(&format!("show-main-failed {e}"));
        eprintln!("show main window failed: {e}");
        return;
    }
    // Call force_foreground directly — show_main already runs on the main thread
    // (dispatched by the hook dispatcher thread via run_on_main_thread).
    // The previous nested run_on_main_thread here was redundant and caused
    // re-entrance / blocking that made run_on_main_thread take >300 ms,
    // causing Windows to silently remove the low-level keyboard hook.
    #[cfg(windows)]
    if let Ok(hwnd) = w.hwnd() {
        win::force_foreground(hwnd.0 as _);
    }
    #[cfg(not(windows))]
    let _ = w.set_focus();
    WINDOW_VISIBLE.store(true, Ordering::Relaxed);
    win::log_diagnostic("show-main-complete");
    let _ = w.emit("window-shown", ());
}

#[cfg(not(windows))]
fn toggle_main(app: &AppHandle) {
    let visible = WINDOW_VISIBLE.load(Ordering::Relaxed);
    win::log_diagnostic(&format!("toggle-main visible={}", visible));
    if visible {
        hide_main(app);
    } else {
        show_main(app);
    }
}

#[cfg(windows)]
fn set_low_memory(window: &WebviewWindow, low: bool) {
    use webview2_com::Microsoft::Web::WebView2::Win32::{
        COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW, COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL,
        ICoreWebView2_19,
    };
    use windows_core::Interface;

    let level = if low {
        COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_LOW
    } else {
        COREWEBVIEW2_MEMORY_USAGE_TARGET_LEVEL_NORMAL
    };
    let _ = window.with_webview(move |webview| unsafe {
        // ICoreWebView2_19 needs WebView2 Runtime 114+; older runtimes simply keep the default.
        if let Ok(core) = webview.controller().CoreWebView2()
            && let Ok(core) = core.cast::<ICoreWebView2_19>()
            && let Err(e) = core.SetMemoryUsageTargetLevel(level)
        {
            win::log_diagnostic(&format!("set-memory-level-failed {e}"));
        }
    });
}

#[cfg(windows)]
fn hide_main(app: &AppHandle) {
    focus::cancel();
    hide_main_window(app);
}

/// Native close/toggle callbacks cannot await IPC; report the same failure through an event.
#[cfg(windows)]
fn dismiss_main(app: &AppHandle) {
    let Ok(action) = focus::dismiss() else {
        hide_main(app);
        return;
    };
    let app = app.clone();
    std::thread::spawn(move || {
        let result = return_to_input(&app, action, None, false, 0);
        focus::finish(action);
        if let Err(error) = result
            && error != focus::CANCELLED
        {
            let _ = app.emit("focus-error", error);
        }
    });
}

#[cfg(windows)]
fn hide_main_window(app: &AppHandle) {
    PASTE_SEQUENCE.store(false, Ordering::Relaxed);
    win::log_diagnostic("hide-main");
    FOCUS_EPOCH.fetch_add(1, Ordering::Relaxed);
    DRAG_HIDE_UNTIL.store(0, Ordering::Relaxed);
    WINDOW_VISIBLE.store(false, Ordering::Relaxed);
    let no_activate = NOACTIVATE_VISIBLE.swap(false, Ordering::Relaxed);
    PRESERVE_EDITOR_MODE.store(false, Ordering::Relaxed);
    if let Some(w) = main_window(app) {
        let _ = w.emit("window-hidden", ());
        let hide_result = if no_activate {
            w.hwnd()
                .map(|hwnd| win::hide_no_activate(hwnd.0 as _))
                .map_err(to_err)
        } else {
            w.hide().map_err(to_err)
        };
        if let Err(e) = hide_result {
            win::log_diagnostic(&format!("hide-main-failed {e}"));
        }
        set_low_memory(&w, true);
    }
    if let Some(core) = app.try_state::<Core>() {
        core.persist_position();
    }
}

#[cfg(windows)]
fn show_main(app: &AppHandle) {
    if recover::blocks_show(app) {
        return;
    }
    PASTE_SEQUENCE.store(false, Ordering::Relaxed);
    paste_combo::cancel();
    win::log_diagnostic("show-main-begin");
    let preserve_editor = focus::begin_session();
    hide_tray_menu_window(app);
    FOCUS_EPOCH.fetch_add(1, Ordering::Relaxed);
    DRAG_HIDE_UNTIL.store(0, Ordering::Relaxed);
    let Some(w) = main_window(app) else {
        win::log_diagnostic("show-main-no-window");
        return;
    };
    set_low_memory(&w, false);
    place_window(app, &w);
    // Showing and focusing the WebView can emit a transient blur event.
    SUPPRESS_HIDE_UNTIL.store(db::now_ms() + SHOW_BLUR_GRACE_MS, Ordering::Relaxed);
    if preserve_editor {
        if let Err(error) = w.set_focusable(false) {
            focus::cancel();
            win::log_diagnostic(&format!("set-nonfocusable-failed {error}"));
            return;
        }
        let Ok(hwnd) = w.hwnd() else {
            focus::cancel();
            win::log_diagnostic("show-main-no-hwnd");
            return;
        };
        NOACTIVATE_VISIBLE.store(true, Ordering::Relaxed);
        PRESERVE_EDITOR_MODE.store(true, Ordering::Relaxed);
        WINDOW_VISIBLE.store(true, Ordering::Relaxed);
        if !win::show_no_activate(hwnd.0 as _) {
            NOACTIVATE_VISIBLE.store(false, Ordering::Relaxed);
            PRESERVE_EDITOR_MODE.store(false, Ordering::Relaxed);
            WINDOW_VISIBLE.store(false, Ordering::Relaxed);
            focus::cancel();
            win::log_diagnostic("show-main-noactivate-failed");
            return;
        }
    } else {
        NOACTIVATE_VISIBLE.store(false, Ordering::Relaxed);
        PRESERVE_EDITOR_MODE.store(false, Ordering::Relaxed);
        if let Err(e) = w.set_focusable(true) {
            hide_main(app);
            win::log_diagnostic(&format!("set-focusable-failed {e}"));
            return;
        }
        let _ = w.unminimize();
        // Finish handing keyboard focus to WebView2 before the panel becomes
        // visible. Detaching input queues while the first keys are arriving
        // can lose or reorder characters. Explorer's rename path skips this.
        let activated = w
            .hwnd()
            .is_ok_and(|hwnd| win::force_foreground(hwnd.0 as _));
        if let Err(e) = w.show() {
            // Even a hidden window may already have taken focus.
            dismiss_main(app);
            win::log_diagnostic(&format!("show-main-failed {e}"));
            eprintln!("show main window failed: {e}");
            return;
        }
        // Some windows can only be activated after showing.
        if !activated && let Ok(hwnd) = w.hwnd() {
            win::force_foreground(hwnd.0 as _);
        }
        WINDOW_VISIBLE.store(true, Ordering::Relaxed);
    }
    win::log_diagnostic("show-main-complete");
    let _ = w.emit("window-shown", preserve_editor);
    if preserve_editor {
        watch_preserved_editor(app);
    }
}

#[cfg(windows)]
fn watch_preserved_editor(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || {
        loop {
            if !WINDOW_VISIBLE.load(Ordering::Relaxed)
                || !PRESERVE_EDITOR_MODE.load(Ordering::Relaxed)
            {
                return;
            }
            if !focus::preserved_editor_active() {
                // Follow the new destination. If it is another Explorer rename edit, keep
                // protecting it; otherwise a pinned panel can return to normal interaction.
                if focus::foreground_changed() {
                    std::thread::sleep(std::time::Duration::from_millis(20));
                    continue;
                }
                let handle = app.clone();
                let _ = app.run_on_main_thread(move || {
                    if WINDOW_VISIBLE.load(Ordering::Relaxed)
                        && PRESERVE_EDITOR_MODE.load(Ordering::Relaxed)
                        && !focus::preserved_editor_active()
                    {
                        let pinned = panel_pinned(&handle);
                        if pinned {
                            if let Some(window) = main_window(&handle) {
                                if let Err(error) = window.set_focusable(true) {
                                    win::log_diagnostic(&format!("set-focusable-failed {error}"));
                                    return;
                                }
                                PRESERVE_EDITOR_MODE.store(false, Ordering::Relaxed);
                                let _ = window.emit("rename-safe-mode-changed", false);
                                win::log_diagnostic("preserved-editor-released-pinned");
                            }
                        } else {
                            win::log_diagnostic("preserved-editor-dismissed");
                            hide_main(&handle);
                        }
                    }
                });
                return;
            }
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
    });
}

#[cfg(windows)]
fn toggle_main(app: &AppHandle) {
    let visible = WINDOW_VISIBLE.load(Ordering::Relaxed);
    win::log_diagnostic(&format!("toggle-main visible={}", visible));
    if visible {
        dismiss_main(app);
    } else {
        show_main(app);
    }
}

fn place_window(app: &AppHandle, w: &WebviewWindow) {
    if let Some(core) = app.try_state::<Core>() {
        let s = core.settings();
        if let (true, Some(x), Some(y)) = (s.remember_position, s.window_x, s.window_y)
            && let Ok(Some(_)) = app.monitor_from_point(x as f64 + 40.0, y as f64 + 20.0)
        {
            let _ = w.set_position(PhysicalPosition::new(x, y));
            return;
        }
    }
    place_near_cursor(app, w);
}

fn place_near_cursor(app: &AppHandle, w: &WebviewWindow) {
    let (Ok(cursor), Ok(size)) = (app.cursor_position(), w.outer_size()) else {
        return;
    };
    let mut x = cursor.x as i32 + 4;
    let mut y = cursor.y as i32 + 4;
    if let Ok(Some(monitor)) = app.monitor_from_point(cursor.x, cursor.y) {
        let area = monitor.work_area();
        let (left, top) = (area.position.x, area.position.y);
        let right = left + area.size.width as i32;
        let bottom = top + area.size.height as i32;
        x = x.min(right - size.width as i32).max(left);
        y = y.min(bottom - size.height as i32).max(top);
    }
    let _ = w.set_position(PhysicalPosition::new(x, y));
}

fn on_window_moved(app: &AppHandle, pos: PhysicalPosition<i32>) {
    let now = db::now_ms();
    if now < DRAG_HIDE_UNTIL.load(Ordering::Relaxed) {
        DRAG_HIDE_UNTIL.store(now + 1500, Ordering::Relaxed);
        SUPPRESS_HIDE_UNTIL.fetch_max(now + 800, Ordering::Relaxed);
    }
    let Some(core) = app.try_state::<Core>() else {
        return;
    };
    let Ok(mut s) = core.settings.write() else {
        return;
    };
    if s.remember_position && (s.window_x, s.window_y) != (Some(pos.x), Some(pos.y)) {
        s.window_x = Some(pos.x);
        s.window_y = Some(pos.y);
        core.position_dirty.store(true, Ordering::Relaxed);
    }
}

/// Pinned (keep_on_blur) or mid-drag: don't auto-hide.
fn should_keep_open(app: &AppHandle) -> bool {
    if db::now_ms() < SUPPRESS_HIDE_UNTIL.load(Ordering::Relaxed) {
        return true;
    }
    panel_pinned(app)
}

fn panel_pinned(app: &AppHandle) -> bool {
    PASTE_SEQUENCE.load(Ordering::Relaxed)
        || app
            .try_state::<Core>()
            .is_some_and(|core| core.settings().keep_on_blur)
}

#[cfg(not(windows))]
fn on_main_focus_changed(app: &AppHandle, focused: bool) {
    let epoch = FOCUS_EPOCH.fetch_add(1, Ordering::Relaxed) + 1;
    let remaining = SUPPRESS_HIDE_UNTIL.load(Ordering::Relaxed) - db::now_ms();
    win::log_diagnostic(&format!(
        "main-focus focused={focused} visible={} hide-delay-ms={remaining}",
        WINDOW_VISIBLE.load(Ordering::Relaxed)
    ));
    if focused || !WINDOW_VISIBLE.load(Ordering::Relaxed) {
        return;
    }
    #[cfg(target_os = "macos")]
    mac_focus::cancel();
    if !should_keep_open(app) {
        hide_main(app);
        return;
    }
    // A real blur during the short show/drag grace period used to be discarded forever.
    // Check again when the grace expires, unless focus or visibility has changed meanwhile.
    let app = app.clone();
    std::thread::spawn(move || {
        loop {
            if FOCUS_EPOCH.load(Ordering::Relaxed) != epoch {
                return;
            }
            let remaining = SUPPRESS_HIDE_UNTIL.load(Ordering::Relaxed) - db::now_ms();
            if remaining <= 0 {
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(remaining.min(500) as u64));
        }
        let target = app.clone();
        let _ = app.run_on_main_thread(move || {
            if FOCUS_EPOCH.load(Ordering::Relaxed) == epoch
                && WINDOW_VISIBLE.load(Ordering::Relaxed)
                && !should_keep_open(&target)
                && main_window(&target).is_some_and(|window| !window.is_focused().unwrap_or(false))
            {
                win::log_diagnostic("deferred-blur-hide");
                hide_main(&target);
            }
        });
    });
}

#[cfg(windows)]
fn on_main_focus_changed(app: &AppHandle, focused: bool) {
    if PRESERVE_EDITOR_MODE.load(Ordering::Relaxed) {
        return;
    }
    let epoch = FOCUS_EPOCH.fetch_add(1, Ordering::Relaxed) + 1;
    let remaining = SUPPRESS_HIDE_UNTIL.load(Ordering::Relaxed) - db::now_ms();
    win::log_diagnostic(&format!(
        "main-focus focused={focused} visible={} hide-delay-ms={remaining}",
        WINDOW_VISIBLE.load(Ordering::Relaxed)
    ));
    if focused
        || !WINDOW_VISIBLE.load(Ordering::Relaxed)
        || focus::is_returning()
        || focus::owns_foreground()
    {
        return;
    }
    // Keep the destination current while pinned. If the newly focused window is an Explorer
    // rename edit, make the visible panel nonfocusable instead of dismissing the pinned window.
    if focus::external_foreground() {
        let pinned = panel_pinned(app);
        if pinned {
            if focus::foreground_changed() {
                if let Some(window) = main_window(app) {
                    if let Err(error) = window.set_focusable(false) {
                        win::log_diagnostic(&format!("set-nonfocusable-failed {error}"));
                        hide_main(app);
                        return;
                    }
                    PRESERVE_EDITOR_MODE.store(true, Ordering::Relaxed);
                    let _ = window.emit("rename-safe-mode-changed", true);
                    watch_preserved_editor(app);
                }
                return;
            }
        } else {
            focus::cancel();
        }
    }
    if !should_keep_open(app) {
        hide_main(app);
        return;
    }
    // A real blur during the short show/drag grace period used to be discarded forever.
    // Check again when the grace expires, unless focus or visibility has changed meanwhile.
    let app = app.clone();
    std::thread::spawn(move || {
        loop {
            if FOCUS_EPOCH.load(Ordering::Relaxed) != epoch {
                return;
            }
            let remaining = SUPPRESS_HIDE_UNTIL.load(Ordering::Relaxed) - db::now_ms();
            if remaining <= 0 {
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(remaining.min(500) as u64));
        }
        let target = app.clone();
        let _ = app.run_on_main_thread(move || {
            if FOCUS_EPOCH.load(Ordering::Relaxed) == epoch
                && WINDOW_VISIBLE.load(Ordering::Relaxed)
                && !should_keep_open(&target)
                && !focus::owns_foreground()
                && main_window(&target).is_some_and(|window| !window.is_focused().unwrap_or(false))
            {
                win::log_diagnostic("deferred-blur-hide");
                hide_main(&target);
            }
        });
    });
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let builder = TrayIconBuilder::with_id("main").tooltip(update::TRAY_TOOLTIP);
    #[cfg(target_os = "macos")]
    let mut tray = builder.icon_as_template(true).show_menu_on_left_click(true);
    #[cfg(not(target_os = "macos"))]
    let mut tray = builder.on_tray_icon_event(|tray, event| {
        if let TrayIconEvent::Click {
            button,
            button_state: MouseButtonState::Up,
            position,
            ..
        } = event
        {
            match button {
                MouseButton::Left => toggle_main(tray.app_handle()),
                MouseButton::Right => show_tray_menu(tray.app_handle(), position),
                _ => {}
            }
        }
    });
    // Use the system menu on both NSStatusItem and AppIndicator.
    #[cfg(any(target_os = "linux", target_os = "macos"))]
    {
        let menu = tauri::menu::MenuBuilder::new(app)
            .text("show", "打开拾贴")
            .text("pause", "暂停 / 恢复记录")
            .text("autostart", "开启 / 关闭登录自启")
            .text("update", "关于与更新")
            .separator()
            .text("quit", "退出拾贴")
            .build()?;
        tray = tray.menu(&menu).on_menu_event(|app, event| {
            if let Err(error) = tray_menu_action(app.clone(), event.id().as_ref().to_owned()) {
                eprintln!("托盘操作失败：{error}");
            }
        });
    }
    if let Some(icon) = update::tray_icon(app) {
        tray = tray.icon(icon);
    }
    tray.build(app)?;
    Ok(())
}

fn storage_paths(exe: &Path, local: &Path) -> (PathBuf, PathBuf) {
    if exe.with_file_name("portable.flag").is_file() {
        // Pairings and automatic sends are machine-local, even when history travels.
        (exe.with_file_name("data"), local.join("portable-lan"))
    } else {
        (local.to_owned(), local.to_owned())
    }
}

#[cfg(test)]
#[test]
fn portable_flag_separates_history_and_pairings() {
    let dir = tempfile::tempdir().unwrap();
    let exe = dir.path().join("clipkeep.exe");
    let local = dir.path().join("appdata");
    assert_eq!(storage_paths(&exe, &local), (local.clone(), local.clone()));
    std::fs::write(dir.path().join("portable.flag"), []).unwrap();
    assert_eq!(
        storage_paths(&exe, &local),
        (dir.path().join("data"), local.join("portable-lan"))
    );
}

struct Startup {
    data_dir: PathBuf,
    lan_dir: PathBuf,
    portable_data: bool,
    #[cfg(windows)]
    exe: PathBuf,
    database: std::thread::JoinHandle<Result<(Connection, Option<PathBuf>), String>>,
}

impl Startup {
    fn begin(app: &AppHandle) -> Result<Self, Box<dyn std::error::Error>> {
        let local = app.path().app_data_dir()?;
        let exe = std::env::current_exe()?;
        let (data_dir, lan_dir) = storage_paths(&exe, &local);
        let portable_data = data_dir != local;
        std::fs::create_dir_all(&data_dir)?;
        if portable_data {
            if images::is_reparse_point(&data_dir) {
                return Err("便携数据目录不能是符号链接或重解析点".into());
            }
            std::fs::create_dir_all(&lan_dir)?;
            for folder in ["images", "thumbs"] {
                app.asset_protocol_scope()
                    .allow_directory(data_dir.join(folder), true)?;
            }
        }

        let path = data_dir.clone();
        let database = std::thread::Builder::new().spawn(move || recovery::open(&path))?;
        Ok(Self {
            data_dir,
            lan_dir,
            portable_data,
            database,
            #[cfg(windows)]
            exe,
        })
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let autostart = tauri_plugin_autostart::Builder::new().arg(AUTOSTART_ARG);
    // Read and migrate the existing Run value even when the EXE displays the new brand.
    #[cfg(windows)]
    let autostart = autostart.app_name("clipkeep");
    let builder = tauri::Builder::default();
    #[cfg(not(any(windows, target_os = "linux")))]
    let builder = builder.plugin(tauri_plugin_global_shortcut::Builder::new().build());
    // The setup closure is installed before build() gives us the AppHandle.
    // Pass it the prepared paths and recovery handle once, before run().
    let prepared = std::sync::Arc::new(Mutex::new(None));
    let startup = prepared.clone();
    let app = builder
        // With WebView2 focused, Tauri's default device filter can starve the host process's
        // WH_KEYBOARD_LL hook. Always keeps Win+V observable inside our own window too.
        .device_event_filter(tauri::DeviceEventFilter::Always)
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            #[cfg(target_os = "macos")]
            {
                if !_args.iter().any(|arg| arg == AUTOSTART_ARG) {
                    let handle = app.clone();
                    let _ = app.run_on_main_thread(move || show_main(&handle));
                }
            }
            #[cfg(not(target_os = "macos"))]
            show_main(app)
        }))
        .plugin(autostart.build())
        .plugin(tauri_plugin_dialog::init())
        .setup(move |app| {
            let handle = app.handle().clone();
            let Startup {
                data_dir, lan_dir, portable_data, database,
                #[cfg(windows)]
                exe,
            } = startup.lock().unwrap().take().expect("storage not prepared");
            let settings_file = SettingsFile::new(&data_dir);
            #[cfg(windows)]
            win::start_hotkey_diagnostics(&data_dir);
            #[cfg(not(windows))]
            win::initialize(&handle);
            #[cfg(target_os = "linux")]
            linux_desktop::initialize(&handle);
            let mut settings = settings_file.load();
            if !win::set_hotkey(settings.hotkey_enabled, &settings.hotkey) {
                settings.hotkey = Settings::default().hotkey;
                if !win::set_hotkey(settings.hotkey_enabled, &settings.hotkey) {
                    settings.hotkey_enabled = false;
                    eprintln!("No global shortcut available; relaunch ClipFerry to open the panel");
                }
            }
            clipboard::set_capture_images(settings.capture_images);

            #[cfg(windows)]
            if !portable_data && !cfg!(debug_assertions) && handle.autolaunch().is_enabled().unwrap_or(false) {
                if let Err(e) = create_autostart_task(&exe) {
                    eprintln!("migrating autostart to elevated task failed: {e}");
                } else if let Err(e) = handle.autolaunch().disable() {
                    eprintln!("removing legacy autostart entry failed: {e}");
                }
            }
            #[cfg(target_os = "linux")]
            if let Err(error) = build_tray(&handle) {
                eprintln!("托盘不可用，请从应用启动器打开拾贴：{error}");
            }
            #[cfg(target_os = "macos")]
            let menu_available = build_tray(&handle).map_err(|error| {
                eprintln!("菜单栏不可用，请从 Dock 重开拾贴：{error}");
            }).is_ok();
            #[cfg(not(any(target_os = "linux", target_os = "macos")))]
            build_tray(&handle)?;

            // Finish recovery before consulting image references or starting any writers.
            let (db, recovered) = database.join().map_err(|_| "打开历史数据库的线程异常退出")?
                .map_err(io::Error::other)?;
            let images = ImageStore::new(&data_dir)?;
            // One-time cleanup: drop files left behind by a crash between writing and saving a row.
            if let Ok(referenced) = db::referenced_files(&db) {
                images.collect_garbage(&referenced);
            }

            let history = history::HistoryReader::open(&data_dir.join("clipkeep.db"))
                .map_err(|e| eprintln!("独立历史读取不可用，使用主连接：{e}")).ok();
            let core = Core {
                history,
                db: Mutex::new(db),
                images,
                lan: lan::LanService::new(&lan_dir),
                mcp: Mutex::new(mcp::Broker::default()),
                mcp_listener: Mutex::new(None),
                portable_data,
                next_expiry_check: AtomicI64::new(0),
                settings: RwLock::new(settings.clone()),
                settings_file,
                position_dirty: AtomicBool::new(false),
                data_dir,
                pending_import: Mutex::new(None),
                pending_import_revision: AtomicU64::new(0),
            };
            let expired = {
                let conn = core.conn().map_err(io::Error::other)?;
                core.expire_history(&conn)
            };
            match expired {
                Ok(files) => core.drop_files(&files),
                Err(error) => eprintln!("清理过期记录失败：{error}"),
            }
            app.manage(core);
            if settings.mcp_enabled && start_mcp_listener(&handle).is_err() {
                // Keep the UI off and let the user retry without restoring any old grant.
                if let Ok(mut current) = handle.state::<Core>().settings.write() {
                    current.mcp_enabled = false;
                }
            }
            if let Some(archive) = recovered {
                handle.dialog().message(format!(
                    "历史数据库损坏，已创建新的历史。旧数据库和原图均已保留在：\n{}\n请保留此目录以便恢复数据。", archive.display()
                )).title("历史数据已保留").show(|_| {});
            }
            handle.state::<Core>().lan.restore(&handle);
            #[cfg(windows)]
            {
                if !portable_data && !cfg!(debug_assertions) {
                    let task_exe = exe.clone();
                    std::thread::spawn(move || upgrade_autostart_task(&task_exe));
                    let marker = exe.with_file_name(AUTOSTART_MARKER);
                    if marker.exists() {
                        match create_autostart_task(&exe) {
                            Ok(()) => { let _ = std::fs::remove_file(marker); }
                            Err(error) => eprintln!("enabling autostart failed: {error}"),
                        }
                    }
                }
                if let Some(w) = main_window(&handle) {
                    if let Ok(hwnd) = w.hwnd() { win::disable_transitions(hwnd.0 as _); }
                    recover::watch(&handle, &w);
                    set_low_memory(&w, true);
                }
                win::start_foreground_tracking();
            }
            if !cfg!(debug_assertions) && settings.check_update_on_start {
                let h = handle.clone();
                std::thread::spawn(move || {
                    std::thread::sleep(update::STARTUP_DELAY);
                    if h.state::<Core>().settings().check_update_on_start {
                        tauri::async_runtime::block_on(update::check(&h, true));
                    }
                });
            }


            let captures = start_capture_worker(handle.clone());
            app.manage(captures.clone());
            let filter_handle = handle.clone();
            let capture_handle = handle.clone();
            #[cfg(any(target_os = "linux", target_os = "macos"))]
            let blocked = move || filter_handle.state::<Core>().settings.read().map_or(true, |s| !s.allow_unknown_capture());
            #[cfg(not(any(target_os = "linux", target_os = "macos")))]
            let blocked = move |name: &str| {
                filter_handle.state::<Core>().settings.read().map_or(true, |s| s.ignores_app(name))
            };
            clipboard::start_monitor(blocked, move |captured| {
                if let Some(captured) = captured {
                    if captures.send(Some(captured)).is_err() { eprintln!("capture worker stopped"); }
                } else {
                    let _ = capture_handle.emit("capture-paused-changed", clipboard::pause_until());
                }
            });

            #[cfg(windows)]
            let hook_handle = handle.clone();
            #[cfg(windows)]
            win::install_hotkey_hook(move || {
                let h = hook_handle.clone();
                if let Err(e) = hook_handle.run_on_main_thread(move || {
                    if PASTE_SEQUENCE.load(Ordering::Relaxed) {
                        if let Some(w) = main_window(&h) {
                            let _ = w.emit("sequence-next", ());
                        }
                    } else {
                        toggle_main(&h);
                    }
                }) {
                    win::log_diagnostic(&format!("dispatch-to-main-failed {e}"));
                }
            });

            let to_tray = std::env::args().any(|a| a == AUTOSTART_ARG);
            #[cfg(windows)]
            let to_tray = recover::resume_in_tray(&handle.state::<Core>().data_dir).unwrap_or(to_tray);
            #[cfg(target_os = "linux")]
            let to_tray = to_tray && settings.hotkey_enabled;
            #[cfg(target_os = "macos")]
            let to_tray = to_tray && (menu_available || settings.hotkey_enabled);
            if !to_tray {
                show_main(&handle);
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            if window.label() == "tray_menu" {
                match event {
                    WindowEvent::CloseRequested { api, .. } => {
                        api.prevent_close();
                        hide_tray_menu_window(window.app_handle());
                    }
                    WindowEvent::Focused(focused) => {
                        on_tray_menu_focus_changed(window.app_handle(), *focused)
                    }
                    _ => {}
                }
                return;
            }
            match event {
                WindowEvent::CloseRequested { api, .. } => {
                    api.prevent_close();
                    #[cfg(windows)]
                    dismiss_main(window.app_handle());
                    #[cfg(not(windows))]
                    hide_main(window.app_handle());
                }
                WindowEvent::Focused(focused) => {
                    on_main_focus_changed(window.app_handle(), *focused)
                }
                WindowEvent::Moved(pos) => on_window_moved(window.app_handle(), *pos),
                _ => {}
            }
        })
        .invoke_handler(tauri::generate_handler![
            list_clips,
            cancel_history_read,
            locate_clip,
            preview_duplicates,
            clear_duplicates,
            preview_clean_clips,
            clean_clips,
            get_clip_text,
            get_clip_image_path,
            get_image_ocr,
            set_image_ocr,
            ocr_image_text,
            write_clipboard_text,
            merge_clips,
            paste_text_file,
            ocr_and_paste_image,
            transfer_ocr_text,
            update_clip_text,
            get_capture_paused,
            mcp_set_selection,
            mcp_respond_confirmation,
            set_capture_pause,
            get_lan_state,
            set_lan_receive,
            set_lan_copy_received,
            set_lan_auto_send,
            add_lan_peer,
            remove_lan_peer,
            rotate_lan_code,
            copy_lan_code,
            send_clip_to_peer,
            batch_update,
            save_selection,
            toggle_favorite,
            toggle_pinned,
            move_clip,
            delete_clip,
            undo_delete,
            get_note,
            set_details,
            preview_template,
            reorder_pins,
            preview_expiry,
            clear_data,
            list_groups,
            create_group,
            rename_group,
            delete_group,
            reorder_groups,
            paste_clip,
            copy_clip,
            hide_window,
            set_paste_sequence,
            #[cfg(windows)]
            paste_combo::arm_paste_combo,
            get_rename_safe_mode,
            open_release_page,
            open_external_url,
            get_update_state,
            check_update,
            download_update,
            cancel_update,
            install_update,
            tray_menu_ready,
            hide_tray_menu,
            tray_menu_action,
            start_drag,
            toggle_keep_on_blur,
            get_autostart,
            set_autostart,
            get_settings,
            request_clipboard_access,
            open_accessibility_settings,
            get_storage_usage,
            update_settings,
            export_data,
            preview_import,
            cancel_import,
            confirm_import
        ])
        .build(tauri::generate_context!())
        .expect("error while building ClipFerry");
    // build() initializes single-instance handling. Only the primary instance
    // may touch history. run() creates the hidden WebView before calling setup.
    let storage = Startup::begin(app.handle()).expect("error preparing ClipFerry storage");
    *prepared.lock().unwrap() = Some(storage);
    drop(prepared);
    #[cfg(target_os = "macos")]
    app.run(|app, event| {
        if matches!(event, tauri::RunEvent::Reopen { .. }) {
            show_main(app);
        }
    });
    #[cfg(not(target_os = "macos"))]
    app.run(|_, _| {});
}

#[cfg(test)]
mod autostart_task_tests {
    use super::{AUTOSTART_TASK_VERSION, autostart_task_xml, paste_file_name, task_command};
    use std::path::PathBuf;

    #[test]
    fn reads_the_command_of_old_and_new_tasks() {
        let old = r#"<Exec><Command>"C:\Tools\clipkeep.exe"</Command><Arguments>--minimized</Arguments></Exec>"#;
        assert_eq!(
            task_command(old),
            Some(PathBuf::from(r"C:\Tools\clipkeep.exe"))
        );
        let new = autostart_task_xml(r"C:\Users\张三\A&B\clipkeep.exe", r"PC\张三");
        assert_eq!(
            task_command(&new),
            Some(PathBuf::from(r"C:\Users\张三\A&B\clipkeep.exe"))
        );
        assert_eq!(task_command("<Task/>"), None);
    }

    #[test]
    fn names_pasted_pictures_after_their_file_or_the_time() {
        assert_eq!(paste_file_name(Some("设计稿 v2.jpg")), "设计稿 v2.png");
        assert_eq!(paste_file_name(Some(r"a<b>:c?.png")), "abc.png");
        let timed = paste_file_name(None);
        assert!(timed.starts_with("clipferry_") && timed.ends_with(".png"));
        assert!(
            timed
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || "_.-".contains(c))
        );
        assert!(paste_file_name(Some("CON.png")).starts_with("clipferry_"));
        assert!(paste_file_name(Some("...")).starts_with("clipferry_"));
    }

    #[test]
    fn task_runs_on_battery_without_time_limit_for_this_user() {
        let xml = autostart_task_xml(r"C:\Users\张三\A&B\clipkeep.exe", r"PC\张三");
        for setting in [
            "<DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>",
            "<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>",
            "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>",
            "<Priority>4</Priority>",
            "<RunLevel>HighestAvailable</RunLevel>",
            AUTOSTART_TASK_VERSION,
        ] {
            assert!(xml.contains(setting), "missing {setting}");
        }
        // The logon trigger and the principal both name the user.
        assert_eq!(xml.matches(r"<UserId>PC\张三</UserId>").count(), 2);
        assert!(xml.contains(r"<Command>C:\Users\张三\A&amp;B\clipkeep.exe</Command>"));
    }
}
