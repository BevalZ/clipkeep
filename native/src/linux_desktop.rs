//! Decide from the GTK connection once GTK has initialized. An X11 socket
//! on a Wayland desktop does not grant access to the native clipboard.
use gtk::prelude::*;
use std::sync::OnceLock;

#[derive(Clone, Copy, PartialEq, serde::Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Backend {
    X11,
    Wayland,
    XWayland,
    Unknown,
}

static BACKEND: OnceLock<Backend> = OnceLock::new();
static SHORTCUTS: OnceLock<bool> = OnceLock::new();

fn classify(display: &str, wayland_session: bool) -> Backend {
    match display {
        "GdkWaylandDisplay" => Backend::Wayland,
        "GdkX11Display" if wayland_session => Backend::XWayland,
        "GdkX11Display" => Backend::X11,
        _ => Backend::Unknown,
    }
}

pub fn initialize(app: &tauri::AppHandle) {
    let session = std::env::var_os("WAYLAND_DISPLAY").is_some_and(|v| !v.is_empty())
        || std::env::var("XDG_SESSION_TYPE").is_ok_and(|v| v.eq_ignore_ascii_case("wayland"));
    let backend = gtk::gdk::Display::default()
        .map(|d| classify(d.type_().name(), session))
        .unwrap_or(Backend::Unknown);
    let _ = BACKEND.set(backend);
    let shortcuts = backend == Backend::X11
        && app
            .plugin(tauri_plugin_global_shortcut::Builder::new().build())
            .is_ok();
    let _ = SHORTCUTS.set(shortcuts);
}

pub fn backend() -> Backend {
    BACKEND.get().copied().unwrap_or(Backend::Unknown)
}

pub fn shortcuts() -> bool {
    SHORTCUTS.get().copied().unwrap_or(false)
}

#[cfg(test)]
#[test]
fn gtk_backend_and_desktop_are_independent() {
    assert!(classify("GdkX11Display", false) == Backend::X11);
    assert!(classify("GdkX11Display", true) == Backend::XWayland);
    assert!(classify("GdkWaylandDisplay", false) == Backend::Wayland);
    assert!(classify("GdkWaylandDisplay", true) == Backend::Wayland);
    assert!(classify("other", false) == Backend::Unknown);
}

pub enum Offer {
    Text(String),
    Image(crate::images::Rgba),
}

fn foreground_offer(offer: Offer) -> Result<(), &'static str> {
    if !matches!(backend(), Backend::Wayland | Backend::XWayland)
        || !gtk::Window::list_toplevels().iter().any(|w| {
            w.downcast_ref::<gtk::Window>()
                .is_some_and(|w| w.is_active() && w.is_visible())
        })
    {
        return Err("请在拾贴窗口获得焦点后复制");
    }
    let display = gtk::gdk::Display::default().ok_or("无法访问当前桌面")?;
    let clipboard = gtk::Clipboard::default(&display).ok_or("当前桌面不提供剪贴板")?;
    let target = |mime| gtk::TargetEntry::new(mime, gtk::TargetFlags::empty(), 0);
    let ok = match offer {
        Offer::Text(text) => {
            if text.contains('\0') {
                return Err("文本中包含空字符");
            }
            let targets = ["text/plain;charset=utf-8", "UTF8_STRING", "text/plain"].map(target);
            clipboard.set_with_data(&targets, move |_, data, _| {
                data.set(&data.target(), 8, text.as_bytes());
            })
        }
        Offer::Image(image) => {
            let pixels = gtk::gdk_pixbuf::Pixbuf::from_mut_slice(
                image.pixels,
                gtk::gdk_pixbuf::Colorspace::Rgb,
                true,
                8,
                image.width as i32,
                image.height as i32,
                image.width as i32 * 4,
            );
            clipboard.set_with_data(&[target("image/png")], move |_, data, _| {
                data.set_pixbuf(&pixels);
            })
        }
    };
    if ok {
        Ok(())
    } else {
        Err("桌面拒绝了剪贴板写入")
    }
}

// GTK must own the offer before hiding the window. Keep callbacks alive
// until the compositor replaces the selection, without opening an X socket.
pub fn copy(offer: Offer) -> Result<(), arboard::Error> {
    let result = if gtk::is_initialized_main_thread() {
        foreground_offer(offer)
    } else {
        let (send, recv) = std::sync::mpsc::sync_channel(1);
        gtk::glib::idle_add_once(move || {
            let _ = send.send(foreground_offer(offer));
        });
        recv.recv().unwrap_or(Err("剪贴板写入已取消"))
    };
    result.map_err(|description| arboard::Error::Unknown {
        description: description.into(),
    })
}
