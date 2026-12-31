// Prevents additional console window on Windows in release, DO NOT REMOVE!!
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    #[cfg(target_os = "linux")]
    if *clipkeep_lib::linux_rendering::SKIP_EGL {
        // SAFETY: still single-threaded at entry, before starting GTK, WebKit or Tokio.
        unsafe { std::env::set_var(clipkeep_lib::linux_rendering::EGL_DIRS, "") };
    }
    clipkeep_lib::run()
}
