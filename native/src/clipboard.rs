#[cfg(not(any(target_os = "linux", target_os = "macos")))]
use crate::images::MAX_PIXELS;
use crate::images::Rgba;
#[cfg(any(target_os = "macos", test))]
mod mac_policy;
#[cfg(target_os = "macos")]
pub mod macos;
#[cfg(target_os = "linux")]
mod x11;
#[cfg(not(target_os = "macos"))]
use arboard::ImageData;
#[cfg(not(any(target_os = "linux", target_os = "macos")))]
use clipboard_master::{CallbackResult, ClipboardHandler, Master};
#[cfg(target_os = "macos")]
pub use macos::{start_monitor, write_image, write_text};
#[cfg(not(target_os = "macos"))]
use std::borrow::Cow;
#[cfg(windows)]
use std::ffi::OsString;
#[cfg(windows)]
use std::os::windows::ffi::OsStringExt;
#[cfg(windows)]
use std::path::{Path, PathBuf};
#[cfg(windows)]
use std::ptr::null_mut;
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, AtomicI64, Ordering};
#[cfg(not(target_os = "macos"))]
use std::thread;
use std::time::{Duration, Instant};
#[cfg(windows)]
use windows_sys::Win32::System::DataExchange::{
    CloseClipboard, EnumClipboardFormats, GetClipboardData, GetClipboardFormatNameW,
    GetClipboardSequenceNumber, IsClipboardFormatAvailable, OpenClipboard,
    RegisterClipboardFormatW,
};
#[cfg(windows)]
use windows_sys::Win32::System::Memory::{GlobalLock, GlobalSize, GlobalUnlock};
#[cfg(windows)]
use windows_sys::Win32::UI::Shell::DragQueryFileW;

#[cfg(windows)]
pub mod paste;

pub const MAX_TEXT_BYTES: usize = crate::lan_wire::MAX_TEXT_BYTES;

/// Pairing codes grant send permission and should not become searchable history on either PC.
fn should_record_text(text: &str) -> bool {
    !text.trim().is_empty() && text.len() <= MAX_TEXT_BYTES && !text.contains("cklan1://")
}

/// Writeback guard suppression TTL. Writeback events typically arrive within milliseconds,
/// but we allow extra headroom without risking false positives from later real copies.
const SUPPRESS_TTL: Duration = Duration::from_secs(2);

#[cfg(windows)]
const CF_BITMAP: u32 = 2;
#[cfg(windows)]
const CF_DIB: u32 = 8;
#[cfg(windows)]
const CF_UNICODETEXT: u32 = 13;
#[cfg(windows)]
const CF_HDROP: u32 = 15;
#[cfg(windows)]
const CF_DIBV5: u32 = 17;
#[cfg(windows)]
const MAX_IMAGE_FILE_DROP: u32 = 128;

static CAPTURE_IMAGES: AtomicBool = AtomicBool::new(true);
// Zero records normally, -1 pauses until resumed, -2 skips one external copy,
// and positive values are epoch milliseconds.
pub const SKIP_NEXT: i64 = -2;
static PAUSE_UNTIL: AtomicI64 = AtomicI64::new(0);

pub fn set_pause_until(deadline: i64) {
    PAUSE_UNTIL.store(deadline, Ordering::SeqCst);
}

pub fn pause_until() -> i64 {
    let deadline = PAUSE_UNTIL.load(Ordering::SeqCst);
    if deadline > 0 && deadline <= crate::db::now_ms() {
        // An expired pause must never overwrite a newer pause from the tray.
        let _ = PAUSE_UNTIL.compare_exchange(deadline, 0, Ordering::SeqCst, Ordering::SeqCst);
        return PAUSE_UNTIL.load(Ordering::SeqCst);
    }
    deadline
}

pub fn capture_paused() -> bool {
    !matches!(pause_until(), 0 | SKIP_NEXT)
}

/// Writeback echo suppression guard.
///
/// Our app writing to the clipboard triggers OS change notifications, which would be captured
/// as a new copy, forming a loop. Before writing, we register the `content_hash` of what we're
/// about to write; when the change callback reads content, it checks this guard and skips if matched.
///
/// Uses `content_hash` comparison rather than a simple boolean flag to avoid false positives:
/// if a real user copy arrives before our writeback event, it won't be mistakenly suppressed.
/// Each entry has a TTL to prevent stale hashes from blocking later legitimate copies of the same content.
struct WritebackGuard {
    pending: Mutex<Vec<PendingWriteback>>,
}

struct PendingWriteback {
    content_hash: String,
    at: Instant,
}

impl WritebackGuard {
    fn new() -> Self {
        Self {
            pending: Mutex::new(Vec::new()),
        }
    }

    /// Register a writeback: before writing to clipboard, call this with the content hash.
    fn suppress(&self, content_hash: String) {
        let mut pending = self.pending.lock().expect("writeback guard poisoned");
        pending.retain(|p| p.at.elapsed() <= SUPPRESS_TTL);
        pending.push(PendingWriteback {
            content_hash,
            at: Instant::now(),
        });
    }

    /// Check if this content hash is from our own writeback. If matched (and still valid),
    /// consumes the entry and returns true. Expired entries are cleaned up automatically.
    fn should_skip(&self, content_hash: &str) -> bool {
        let mut pending = self.pending.lock().expect("writeback guard poisoned");
        pending.retain(|p| p.at.elapsed() <= SUPPRESS_TTL);

        if let Some(index) = pending.iter().position(|p| p.content_hash == content_hash) {
            pending.remove(index);
            return true;
        }
        false
    }
}

static WRITEBACK_GUARD: std::sync::OnceLock<WritebackGuard> = std::sync::OnceLock::new();

fn writeback_guard() -> &'static WritebackGuard {
    WRITEBACK_GUARD.get_or_init(WritebackGuard::new)
}

pub enum Captured {
    Text(String),
    Image(Rgba),
    #[cfg(windows)]
    ImageFiles(Vec<PathBuf>),
}

impl Captured {
    /// Compute content hash for writeback suppression.
    fn content_hash(&self) -> String {
        match self {
            Captured::Text(text) => crate::db::text_hash(text),
            Captured::Image(img) => crate::images::hash(img),
            #[cfg(windows)]
            Captured::ImageFiles(paths) => {
                let mut hasher = blake3::Hasher::new();
                hasher.update(b"image-files\0");
                for path in paths {
                    hasher.update(path.to_string_lossy().as_bytes());
                    hasher.update(&[0]);
                }
                hasher.finalize().to_hex().to_string()
            }
        }
    }
}

pub fn set_capture_images(enabled: bool) {
    CAPTURE_IMAGES.store(enabled, Ordering::Relaxed);
}

#[cfg(windows)]
fn owner_name() -> Option<String> {
    use windows_sys::Win32::{
        Foundation::CloseHandle,
        System::{
            DataExchange::GetClipboardOwner,
            Threading::{
                OpenProcess, PROCESS_QUERY_LIMITED_INFORMATION, QueryFullProcessImageNameW,
            },
        },
        UI::WindowsAndMessaging::GetWindowThreadProcessId,
    };
    unsafe {
        let owner = GetClipboardOwner();
        let mut pid = 0;
        if owner.is_null() || GetWindowThreadProcessId(owner, &mut pid) == 0 {
            return None;
        }
        let process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
        if process.is_null() {
            return None;
        }
        let mut path = [0u16; 1024];
        let mut length = path.len() as u32;
        let ok = QueryFullProcessImageNameW(process, 0, path.as_mut_ptr(), &mut length);
        CloseHandle(process);
        if ok == 0 {
            return None;
        }
        let name = path[..length as usize]
            .rsplit(|c| *c == b'\\' as u16)
            .next()?;
        Some(String::from_utf16_lossy(name))
    }
}

pub struct Capture {
    pub content: Captured,
    pub app_name: Option<String>,
}

#[cfg(not(any(target_os = "linux", target_os = "macos")))]
struct Handler<'a, F> {
    on_change: F,
    ignored: &'a dyn Fn(&str) -> bool,
    #[cfg(windows)]
    last_sequence: Option<u32>,
}

fn consume_skip() -> bool {
    PAUSE_UNTIL
        .compare_exchange(SKIP_NEXT, 0, Ordering::SeqCst, Ordering::SeqCst)
        .is_ok()
}

#[cfg(not(any(target_os = "linux", target_os = "macos")))]
impl<F> Handler<'_, F> {
    fn read_allowed(&self) -> Option<Capture> {
        if capture_paused() || is_excluded() {
            return None;
        }
        #[cfg(windows)]
        let app_name = owner_name();
        #[cfg(not(windows))]
        let app_name: Option<String> = None;
        if app_name.as_deref().is_some_and(self.ignored) || too_large() {
            return None;
        }
        Some(Capture {
            content: read()?,
            app_name,
        })
    }

    #[cfg(windows)]
    fn read_stable(&mut self) -> Option<Capture> {
        // Delayed rendering can advance the sequence while reading. Retry once with
        // fresh ownership and exclusion checks, then leave rapid updates to the next event.
        for _ in 0..2 {
            let sequence = unsafe { GetClipboardSequenceNumber() };
            if sequence != 0 && self.last_sequence == Some(sequence) {
                return None;
            }
            let captured = self.read_allowed();
            if sequence == unsafe { GetClipboardSequenceNumber() } {
                if captured.is_some() {
                    self.last_sequence = Some(sequence);
                }
                return captured;
            }
        }
        None
    }
}

#[cfg(not(any(target_os = "linux", target_os = "macos")))]
impl<F: FnMut(Option<Capture>)> ClipboardHandler for Handler<'_, F> {
    fn on_clipboard_change(&mut self) -> CallbackResult {
        #[cfg(windows)]
        let captured = self.read_stable();
        #[cfg(not(windows))]
        let captured = self.read_allowed();
        if let Some(captured) = captured {
            // Check if this is our own writeback echo
            let content_hash = captured.content.content_hash();
            if writeback_guard().should_skip(&content_hash) {
                return CallbackResult::Next;
            }
            if consume_skip() {
                (self.on_change)(None);
            } else if !capture_paused() {
                (self.on_change)(Some(captured));
            }
        }
        CallbackResult::Next
    }

    fn on_clipboard_error(&mut self, _error: std::io::Error) -> CallbackResult {
        CallbackResult::Next
    }
}

#[cfg(target_os = "linux")]
static MONITOR_ONLINE: AtomicBool = AtomicBool::new(false);

#[cfg(target_os = "linux")]
pub fn monitor_online() -> bool {
    MONITOR_ONLINE.load(Ordering::Acquire)
}

#[cfg(target_os = "linux")]
pub fn start_monitor(
    blocked: impl Fn() -> bool + Send + 'static,
    mut on_change: impl FnMut(Option<Capture>) + Send + 'static,
) {
    if crate::linux_desktop::backend() != crate::linux_desktop::Backend::X11 {
        return;
    }
    thread::spawn(move || {
        let mut delay = 1;
        loop {
            let allowed = || !capture_paused() && !blocked();
            let result = x11::listen(allowed, |content| {
                if !allowed() || writeback_guard().should_skip(&content.content_hash()) {
                    return;
                }
                if consume_skip() {
                    on_change(None);
                } else {
                    // Selection owners (often clipboard managers) do not prove the source.
                    on_change(Some(Capture {
                        content,
                        app_name: None,
                    }));
                }
            });
            MONITOR_ONLINE.store(false, Ordering::Release);
            if result.is_err() {
                eprintln!("X11 剪贴板监听中断，将重试");
            }
            thread::sleep(Duration::from_secs(delay));
            delay = (delay * 2).min(30);
        }
    });
}

/// Runs for the life of the app; if the listener ever fails it is restarted rather than leaving
/// the app silently not recording.
#[cfg(not(any(target_os = "linux", target_os = "macos")))]
pub fn start_monitor(
    ignored: impl Fn(&str) -> bool + Send + 'static,
    on_change: impl FnMut(Option<Capture>) + Send + 'static,
) {
    thread::spawn(move || {
        let mut handler = Handler {
            on_change,
            ignored: &ignored,
            #[cfg(windows)]
            last_sequence: None,
        };
        let mut backoff = Duration::from_millis(500);
        loop {
            match Master::new(&mut handler) {
                Ok(mut master) => {
                    if let Err(e) = master.run() {
                        eprintln!("clipboard monitor stopped: {e}");
                    }
                }
                Err(e) => eprintln!("clipboard monitor failed to start: {e}"),
            }
            thread::sleep(backoff);
            backoff = (backoff * 2).min(Duration::from_secs(30));
        }
    });
}

#[cfg(not(any(target_os = "linux", target_os = "macos")))]
impl<F: FnMut(Option<Capture>)> ClipboardHandler for &mut Handler<'_, F> {
    fn on_clipboard_change(&mut self) -> CallbackResult {
        (**self).on_clipboard_change()
    }

    fn on_clipboard_error(&mut self, error: std::io::Error) -> CallbackResult {
        (**self).on_clipboard_error(error)
    }
}

#[cfg(windows)]
fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(Some(0)).collect()
}

/// Password managers mark secrets with these formats so history tools skip them.
#[cfg(windows)]
fn is_excluded() -> bool {
    [
        "ExcludeClipboardContentFromMonitorProcessing",
        "Clipboard Viewer Ignore",
    ]
    .iter()
    .any(|name| unsafe {
        let fmt = RegisterClipboardFormatW(wide(name).as_ptr());
        fmt != 0 && IsClipboardFormatAvailable(fmt) != 0
    })
}

#[cfg(windows)]
struct OpenedClipboard;

#[cfg(windows)]
impl OpenedClipboard {
    fn open() -> Option<Self> {
        Self::open_for(null_mut())
    }

    fn open_for(owner: windows_sys::Win32::Foundation::HWND) -> Option<Self> {
        for _ in 0..5 {
            if unsafe { OpenClipboard(owner) } != 0 {
                return Some(Self);
            }
            thread::sleep(Duration::from_millis(20));
        }
        None
    }

    /// Runs `f` over the first bytes (the header) of one clipboard format without copying the data.
    fn with_header<T>(&self, format: u32, f: impl FnOnce(&[u8]) -> Option<T>) -> Option<T> {
        unsafe {
            let handle = GetClipboardData(format);
            if handle.is_null() {
                return None;
            }
            let len = GlobalSize(handle).min(64);
            let ptr = GlobalLock(handle) as *const u8;
            if ptr.is_null() {
                return None;
            }
            let result = f(std::slice::from_raw_parts(ptr, len));
            GlobalUnlock(handle);
            result
        }
    }

    /// Copies one clipboard format's bytes.
    fn read(&self, format: u32) -> Option<Vec<u8>> {
        unsafe {
            let handle = GetClipboardData(format);
            if handle.is_null() {
                return None;
            }
            let len = GlobalSize(handle);
            if len > MAX_PIXELS as usize * 4 + 4096 {
                return None;
            }
            let ptr = GlobalLock(handle) as *const u8;
            if ptr.is_null() {
                return None;
            }
            let bytes = std::slice::from_raw_parts(ptr, len).to_vec();
            GlobalUnlock(handle);
            Some(bytes)
        }
    }

    fn size_of(&self, format: u32) -> usize {
        unsafe {
            let handle = GetClipboardData(format);
            if handle.is_null() {
                0
            } else {
                GlobalSize(handle)
            }
        }
    }
}

#[cfg(windows)]
impl Drop for OpenedClipboard {
    fn drop(&mut self) {
        unsafe { CloseClipboard() };
    }
}

#[cfg(windows)]
fn png_dims(bytes: &[u8]) -> Option<(u64, u64)> {
    if bytes.len() < 24 || &bytes[..8] != b"\x89PNG\r\n\x1a\n" || &bytes[12..16] != b"IHDR" {
        return None;
    }
    let w = u32::from_be_bytes(bytes[16..20].try_into().ok()?);
    let h = u32::from_be_bytes(bytes[20..24].try_into().ok()?);
    Some((w as u64, h as u64))
}

#[cfg(windows)]
fn dib_dims(bytes: &[u8]) -> Option<(u64, u64)> {
    if bytes.len() < 12 {
        return None;
    }
    let w = i32::from_le_bytes(bytes[4..8].try_into().ok()?);
    let h = i32::from_le_bytes(bytes[8..12].try_into().ok()?);
    Some((w.unsigned_abs() as u64, h.unsigned_abs() as u64))
}

#[cfg(windows)]
fn supported_image_file(path: &Path) -> bool {
    path.extension()
        .and_then(|extension| extension.to_str())
        .is_some_and(|extension| {
            ["png", "jpg", "jpeg", "gif", "webp", "bmp", "tif", "tiff"]
                .iter()
                .any(|known| extension.eq_ignore_ascii_case(known))
        })
}

#[cfg(windows)]
enum ImageFileDrop {
    Busy,
    Ignored,
    Paths(Vec<PathBuf>),
}

/// Explorer puts file paths in CF_HDROP instead of publishing the image pixels.
/// Read only the paths while the clipboard is open; file decoding happens later.
#[cfg(windows)]
fn read_image_file_drop() -> ImageFileDrop {
    let Some(_opened) = OpenedClipboard::open() else {
        return ImageFileDrop::Busy;
    };
    unsafe {
        let handle = GetClipboardData(CF_HDROP);
        if handle.is_null() {
            return ImageFileDrop::Busy;
        }
        let count = DragQueryFileW(handle, u32::MAX, null_mut(), 0);
        if count == 0 || count > MAX_IMAGE_FILE_DROP {
            return ImageFileDrop::Ignored;
        }
        let mut paths = Vec::with_capacity(count as usize);
        for index in 0..count {
            let len = DragQueryFileW(handle, index, null_mut(), 0);
            if len == 0 || len > 32_767 {
                return ImageFileDrop::Ignored;
            }
            let mut name = vec![0u16; len as usize + 1];
            if DragQueryFileW(handle, index, name.as_mut_ptr(), name.len() as u32) != len {
                return ImageFileDrop::Busy;
            }
            let path = PathBuf::from(OsString::from_wide(&name[..len as usize]));
            // A mixed file selection cannot be represented as a single image copy.
            if !supported_image_file(&path) {
                return ImageFileDrop::Ignored;
            }
            paths.push(path);
        }
        ImageFileDrop::Paths(paths)
    }
}

/// arboard reads the whole payload (and decodes PNGs with no size limit) before we could check it,
/// so a huge copy would exhaust memory and abort the app. Peek at sizes and headers first.
#[cfg(windows)]
fn too_large() -> bool {
    let Some(cb) = OpenedClipboard::open() else {
        return false;
    };
    unsafe {
        if IsClipboardFormatAvailable(CF_UNICODETEXT) != 0 {
            // UTF-16 is at most twice the UTF-8 byte length of the same text.
            return cb.size_of(CF_UNICODETEXT) > MAX_TEXT_BYTES * 2 + 16;
        }
        if !CAPTURE_IMAGES.load(Ordering::Relaxed) {
            return false;
        }
        let over = |(w, h): (u64, u64)| w == 0 || h == 0 || w * h > MAX_PIXELS;
        let png = RegisterClipboardFormatW(wide("PNG").as_ptr());
        if png != 0
            && IsClipboardFormatAvailable(png) != 0
            && let Some(dims) = cb.with_header(png, png_dims)
        {
            return over(dims);
        }
        for fmt in [CF_DIBV5, CF_DIB] {
            if IsClipboardFormatAvailable(fmt) != 0
                && let Some(dims) = cb.with_header(fmt, dib_dims)
            {
                return over(dims);
            }
        }
    }
    false
}

/// Decodes the clipboard bitmap ourselves when arboard can't (see `dib`). DIBV5 first, since it
/// may carry alpha; CF_DIB is what Windows synthesizes it from, or vice versa.
#[cfg(windows)]
fn read_dib_fallback() -> Option<Rgba> {
    let cb = OpenedClipboard::open()?;
    [CF_DIBV5, CF_DIB].into_iter().find_map(|format| unsafe {
        if IsClipboardFormatAvailable(format) == 0 {
            return None;
        }
        cb.read(format).and_then(|bytes| crate::dib::decode(&bytes))
    })
}

/// Any picture on the clipboard, including bitmaps Windows synthesizes from CF_BITMAP.
#[cfg(windows)]
fn has_bitmap() -> bool {
    unsafe {
        let png = RegisterClipboardFormatW(wide("PNG").as_ptr());
        [CF_DIBV5, CF_DIB, CF_BITMAP]
            .into_iter()
            .any(|format| IsClipboardFormatAvailable(format) != 0)
            || (png != 0 && IsClipboardFormatAvailable(png) != 0)
    }
}

/// The clipboard's formats, for the diagnostics log when a copy isn't recorded.
#[cfg(windows)]
fn format_names() -> String {
    let Some(_cb) = OpenedClipboard::open() else {
        return "<busy>".into();
    };
    let mut names = Vec::new();
    let mut format = 0;
    unsafe {
        loop {
            format = EnumClipboardFormats(format);
            if format == 0 {
                break;
            }
            let mut buf = [0u16; 128];
            let len = GetClipboardFormatNameW(format, buf.as_mut_ptr(), buf.len() as i32);
            names.push(if len > 0 {
                String::from_utf16_lossy(&buf[..len as usize])
            } else {
                format.to_string()
            });
        }
    }
    names.join(",")
}

/// Retry delays for clipboard read operations (exponential backoff).
/// Other clipboard listeners can briefly hold the clipboard open; we retry with increasing delays.
#[cfg(not(any(target_os = "linux", target_os = "macos")))]
const CLIPBOARD_RETRY_DELAYS: [Duration; 3] = [
    Duration::from_millis(15),
    Duration::from_millis(35),
    Duration::from_millis(75),
];

/// A large bitmap may be rendered only when asked for (screenshot tools, OLE data objects), and
/// can keep the clipboard busy longer than text does: allow about a second.
#[cfg(not(any(target_os = "linux", target_os = "macos")))]
const IMAGE_RETRY_DELAYS: [Duration; 5] = [
    Duration::from_millis(30),
    Duration::from_millis(60),
    Duration::from_millis(120),
    Duration::from_millis(250),
    Duration::from_millis(500),
];

#[cfg(any(target_os = "linux", target_os = "macos"))]
pub fn template_text(_: impl Fn(&str) -> bool) -> Result<String, String> {
    Err("当前平台暂不支持读取剪贴板模板变量".into())
}

#[cfg(not(any(target_os = "linux", target_os = "macos")))]
pub fn template_text(ignored: impl Fn(&str) -> bool) -> Result<String, String> {
    #[cfg(windows)]
    let sequence = unsafe { GetClipboardSequenceNumber() };
    #[cfg(windows)]
    if owner_name().as_deref().is_some_and(ignored) {
        return Err("当前应用已设为忽略".into());
    }
    #[cfg(not(windows))]
    let _ = ignored;
    if is_excluded() || too_large() {
        return Err("当前剪贴板受保护或过大".into());
    }
    let text = arboard::Clipboard::new()
        .and_then(|mut c| c.get_text())
        .map_err(|_| "当前剪贴板没有文本")?;
    #[cfg(windows)]
    if unsafe { GetClipboardSequenceNumber() } != sequence {
        return Err("剪贴板已变化，请重试".into());
    }
    if !should_record_text(&text) {
        return Err("剪贴板文本为空、受保护或过大".into());
    }
    Ok(text)
}

/// Text wins when both exist (e.g. spreadsheet cells also carry a bitmap).
#[cfg(not(any(target_os = "linux", target_os = "macos")))]
fn read() -> Option<Captured> {
    read_with_retry(&CLIPBOARD_RETRY_DELAYS)
}

/// Retry clipboard read with exponential backoff to handle concurrent access.
#[cfg(not(any(target_os = "linux", target_os = "macos")))]
fn read_with_retry(retry_delays: &[Duration]) -> Option<Captured> {
    // The source app may still hold the clipboard open right after the change notification.
    let max_attempts = retry_delays.len() + 1;

    for attempt in 0..max_attempts {
        #[cfg(windows)]
        if unsafe { IsClipboardFormatAvailable(CF_HDROP) != 0 } {
            if !CAPTURE_IMAGES.load(Ordering::Relaxed) {
                return None;
            }
            match read_image_file_drop() {
                // Our own paste of a picture can also offer it as a file (see paste::Writer).
                ImageFileDrop::Paths(paths) if paths.iter().all(|p| is_paste_file(p)) => {
                    return None;
                }
                ImageFileDrop::Paths(paths) => return Some(Captured::ImageFiles(paths)),
                ImageFileDrop::Busy if attempt < retry_delays.len() => {
                    thread::sleep(retry_delays[attempt]);
                    continue;
                }
                // Not image files, or unreadable: a picture copied alongside is still worth
                // keeping, e.g. from a screenshot tool that also offers the saved file.
                ImageFileDrop::Ignored | ImageFileDrop::Busy => {
                    if !has_bitmap() {
                        return None;
                    }
                    crate::win::log_diagnostic("clipboard-file-drop-skipped reading-bitmap");
                }
            }
        }
        let mut cb = match arboard::Clipboard::new() {
            Ok(cb) => cb,
            Err(e) => {
                if attempt < retry_delays.len() {
                    thread::sleep(retry_delays[attempt]);
                    continue;
                }
                eprintln!(
                    "clipboard read failed after {} attempts: {}",
                    max_attempts, e
                );
                return None;
            }
        };

        match cb.get_text() {
            Ok(text) if should_record_text(&text) => {
                return Some(Captured::Text(text));
            }
            // Blank text next to a picture: keep the picture.
            Ok(text) if text.trim().is_empty() => {}
            Ok(_) => return None, // Too large, or a pairing code
            Err(arboard::Error::ContentNotAvailable) => {
                // No text, try image below
            }
            Err(e) => {
                if attempt < retry_delays.len() {
                    thread::sleep(retry_delays[attempt]);
                    continue;
                }
                eprintln!(
                    "clipboard text read failed after {} attempts: {}",
                    max_attempts, e
                );
                // Fall through to try image
            }
        }

        if !CAPTURE_IMAGES.load(Ordering::Relaxed) {
            return None;
        }
        drop(cb);
        return read_image();
    }

    None
}

/// Reads the clipboard picture. Whatever arboard can't deliver (a bitmap it fails to decode, a
/// clipboard that stays busy, a bitmap it doesn't look for) goes to our own DIB decoder.
#[cfg(not(any(target_os = "linux", target_os = "macos")))]
fn read_image() -> Option<Captured> {
    let mut last_error = String::new();
    for attempt in 0..=IMAGE_RETRY_DELAYS.len() {
        if is_excluded() || too_large() {
            return None;
        }
        match arboard::Clipboard::new().and_then(|mut cb| cb.get_image()) {
            Ok(img) if img.width as u64 * img.height as u64 <= MAX_PIXELS => {
                return Some(Captured::Image(Rgba {
                    width: img.width as u32,
                    height: img.height as u32,
                    pixels: img.bytes.into_owned(),
                }));
            }
            Ok(_) => return None,
            // A decode failure won't go away on retry.
            Err(arboard::Error::ConversionFailure) => {
                last_error = "arboard could not decode the bitmap".into();
                break;
            }
            Err(arboard::Error::ContentNotAvailable) => {
                if !has_bitmap() {
                    return None;
                }
                last_error = "arboard found no PNG or CF_DIBV5".into();
                break;
            }
            Err(e) => {
                last_error = e.to_string();
                if let Some(delay) = IMAGE_RETRY_DELAYS.get(attempt) {
                    thread::sleep(*delay);
                }
            }
        }
    }
    #[cfg(windows)]
    if let Some(img) = read_dib_fallback() {
        return Some(Captured::Image(img));
    }
    eprintln!("clipboard image not recorded: {last_error}");
    #[cfg(windows)]
    crate::win::log_diagnostic(&format!(
        "clipboard-image-skipped reason=\"{last_error}\" formats=[{}]",
        format_names()
    ));
    None
}

/// Register a writeback suppression before writing to clipboard, to prevent echo loops.
fn suppress_writeback(content_hash: String) {
    writeback_guard().suppress(content_hash);
}

#[cfg(windows)]
pub fn write_text(text: &str) -> Result<(), arboard::Error> {
    let hash = crate::db::text_hash(text);
    suppress_writeback(hash);
    arboard::Clipboard::new()?.set_text(text.to_owned())
}

#[cfg(windows)]
pub fn write_image(img: &Rgba) -> Result<(), arboard::Error> {
    suppress_writeback(crate::images::hash(img));
    arboard::Clipboard::new()?.set_image(ImageData {
        width: img.width as usize,
        height: img.height as usize,
        bytes: Cow::Borrowed(&img.pixels),
    })
}

/// Where a pasted picture is also offered as a file.
#[cfg(windows)]
fn paste_dir() -> PathBuf {
    std::env::temp_dir().join("clipkeep-bevalz-paste")
}

#[cfg(windows)]
fn is_paste_file(path: &Path) -> bool {
    path.starts_with(paste_dir())
}

// X11 selections stay available only while the owner connection is alive.
#[cfg(not(any(windows, target_os = "macos")))]
static WRITER: Mutex<Option<arboard::Clipboard>> = Mutex::new(None);

#[cfg(not(any(windows, target_os = "macos")))]
fn with_writer(
    write: impl FnOnce(&mut arboard::Clipboard) -> Result<(), arboard::Error>,
) -> Result<(), arboard::Error> {
    let mut writer = WRITER.lock().map_err(|_| arboard::Error::Unknown {
        description: "clipboard writer poisoned".into(),
    })?;
    if writer.is_none() {
        *writer = Some(arboard::Clipboard::new()?);
    }
    write(writer.as_mut().unwrap())
}

#[cfg(not(any(windows, target_os = "macos")))]
pub fn write_text(text: &str) -> Result<(), arboard::Error> {
    #[cfg(target_os = "linux")]
    if crate::linux_desktop::backend() != crate::linux_desktop::Backend::X11 {
        return crate::linux_desktop::copy(crate::linux_desktop::Offer::Text(text.to_owned()));
    }
    suppress_writeback(crate::db::text_hash(text));
    with_writer(|writer| writer.set_text(text.to_owned()))
}

#[cfg(not(any(windows, target_os = "macos")))]
pub fn write_image(img: &Rgba) -> Result<(), arboard::Error> {
    #[cfg(target_os = "linux")]
    if crate::linux_desktop::backend() != crate::linux_desktop::Backend::X11 {
        return crate::linux_desktop::copy(crate::linux_desktop::Offer::Image(Rgba {
            width: img.width,
            height: img.height,
            pixels: img.pixels.clone(),
        }));
    }
    suppress_writeback(crate::images::hash(img));
    with_writer(|writer| {
        writer.set_image(ImageData {
            width: img.width as usize,
            height: img.height as usize,
            bytes: Cow::Borrowed(&img.pixels),
        })
    })
}

#[cfg(not(any(windows, target_os = "linux", target_os = "macos")))]
fn is_excluded() -> bool {
    false
}

#[cfg(not(any(windows, target_os = "linux", target_os = "macos")))]
fn too_large() -> bool {
    false
}

#[cfg(not(any(windows, target_os = "linux", target_os = "macos")))]
fn has_bitmap() -> bool {
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pause_expires_without_a_timer_and_can_be_resumed() {
        set_pause_until(crate::db::now_ms() + 60_000);
        assert!(capture_paused());
        set_pause_until(crate::db::now_ms() - 1);
        assert!(!capture_paused());
        set_pause_until(-1);
        assert!(capture_paused());
        set_pause_until(SKIP_NEXT);
        assert!(!capture_paused());
        assert!(consume_skip());
        assert!(!consume_skip());
        assert!(!capture_paused());
    }

    #[test]
    fn pairing_credentials_never_enter_clipboard_history() {
        assert!(should_record_text("ordinary text"));
        assert!(!should_record_text("cklan1://192.168.1.2:45788/secret"));
        assert!(!should_record_text(
            "Message: cklan1://192.168.1.2:45788/secret"
        ));
    }

    #[test]
    #[cfg(windows)]
    fn reads_png_and_dib_headers() {
        let mut png = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR".to_vec();
        png.extend_from_slice(&20000u32.to_be_bytes());
        png.extend_from_slice(&30000u32.to_be_bytes());
        assert_eq!(png_dims(&png), Some((20000, 30000)));
        assert_eq!(png_dims(b"not a png at all, definitely not"), None);

        let mut dib = 124u32.to_le_bytes().to_vec();
        dib.extend_from_slice(&1920i32.to_le_bytes());
        dib.extend_from_slice(&(-1080i32).to_le_bytes()); // top-down DIBs use a negative height
        assert_eq!(dib_dims(&dib), Some((1920, 1080)));
    }

    #[test]
    fn writeback_guard_skips_once_then_resets() {
        let guard = WritebackGuard::new();
        guard.suppress("hash-a".to_owned());

        assert!(guard.should_skip("hash-a"));
        // Entry consumed, subsequent copy of same content should not be suppressed
        assert!(!guard.should_skip("hash-a"));
    }

    #[test]
    fn writeback_guard_supports_multiple_pending_hashes() {
        let guard = WritebackGuard::new();
        guard.suppress("hash-a".to_owned());
        guard.suppress("hash-b".to_owned());

        assert!(guard.should_skip("hash-a"));
        assert!(guard.should_skip("hash-b"));
        assert!(!guard.should_skip("hash-c"));
    }

    #[test]
    fn writeback_guard_does_not_skip_unrelated_content() {
        let guard = WritebackGuard::new();
        guard.suppress("hash-a".to_owned());

        // Writeback event hasn't arrived yet, but a different real copy comes in
        assert!(!guard.should_skip("hash-b"));
        // Original writeback event arrives later
        assert!(guard.should_skip("hash-a"));
    }

    #[test]
    fn writeback_guard_expired_suppression_is_ignored() {
        let guard = WritebackGuard::new();
        guard.pending.lock().unwrap().push(PendingWriteback {
            content_hash: "hash-expired".to_owned(),
            at: Instant::now() - SUPPRESS_TTL - Duration::from_millis(100),
        });

        assert!(!guard.should_skip("hash-expired"));
    }
}
