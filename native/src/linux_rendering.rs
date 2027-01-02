//! X11 can paint this panel entirely in software. Even then, EGL vendor
//! discovery maps the installed GPU drivers into the host before the first show.
use std::ffi::OsString;
use std::sync::LazyLock;

pub const EGL_DIRS: &str = "__EGL_VENDOR_LIBRARY_DIRS";

// Remember the original choice so xdg-open doesn't inherit our override.
pub static SKIP_EGL: LazyLock<bool> = LazyLock::new(|| software_x11(|k| std::env::var_os(k)));

fn software_x11(get: impl Fn(&str) -> Option<OsString>) -> bool {
    // The WebKit shipped in an AppImage still needs an EGL display for
    // software rendering. Let the vendor loader find Mesa in that process.
    if get("APPIMAGE").is_some() || get("APPDIR").is_some() {
        return false;
    }
    let forced = get("LIBGL_ALWAYS_SOFTWARE").is_some_and(|value| {
        value == "1" || value.eq_ignore_ascii_case("true") || value.eq_ignore_ascii_case("yes")
    });
    let x11 = match get("GDK_BACKEND") {
        Some(backend) => backend == "x11",
        None => {
            get("DISPLAY").is_some()
                && get("WAYLAND_DISPLAY").is_none()
                && get("XDG_SESSION_TYPE").is_none_or(|s| s == "x11")
        }
    };
    forced && x11 && get(EGL_DIRS).is_none() && get("__EGL_VENDOR_LIBRARY_FILENAMES").is_none()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_skip_driver_discovery_for_explicit_software_x11() {
        let check = |env: &[(&str, &str)]| {
            software_x11(|key| env.iter().find(|(k, _)| *k == key).map(|(_, v)| v.into()))
        };
        let soft = ("LIBGL_ALWAYS_SOFTWARE", "1");
        let x = ("DISPLAY", ":1");
        assert!(check(&[soft, x]));
        assert!(!check(&[soft, x, ("APPIMAGE", "/tmp/ClipFerry.AppImage")]));
        assert!(!check(&[soft, x, ("APPDIR", "/tmp/squashfs-root")]));
        assert!(check(&[
            ("LIBGL_ALWAYS_SOFTWARE", "TRUE"),
            ("GDK_BACKEND", "x11")
        ]));
        assert!(!check(&[x]));
        assert!(!check(&[x, ("LIBGL_ALWAYS_SOFTWARE", "0")]));
        assert!(!check(&[soft, x, ("GDK_BACKEND", "wayland")]));
        assert!(!check(&[soft, x, ("WAYLAND_DISPLAY", "wayland-0")]));
        assert!(!check(&[soft, x, ("XDG_SESSION_TYPE", "wayland")]));
        assert!(!check(&[soft, x, (EGL_DIRS, "")]));
        assert!(!check(&[
            soft,
            x,
            ("__EGL_VENDOR_LIBRARY_FILENAMES", "custom.json")
        ]));
    }
}
