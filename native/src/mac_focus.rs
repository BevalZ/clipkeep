// Accessibility is queried silently. Only explicit user action opens System Settings.
use crate::clipboard::macos::Payload;
use crate::mac_paste::{CANCELLED, DENIED, guarded_send};
use core_foundation::base::{CFType, CFTypeID, CFTypeRef, TCFType};
use core_foundation::string::CFString;
use core_graphics::event::{CGEvent, CGEventFlags};
use core_graphics::event_source::{CGEventSource, CGEventSourceStateID};
use objc2_app_kit::{NSPasteboard, NSWorkspace};
use std::sync::Mutex;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

#[link(name = "ApplicationServices", kind = "framework")]
unsafe extern "C" {
    fn AXIsProcessTrusted() -> bool;
    fn AXUIElementCreateApplication(pid: i32) -> CFTypeRef;
    fn AXUIElementGetTypeID() -> CFTypeID;
    fn AXUIElementSetMessagingTimeout(element: CFTypeRef, seconds: f32) -> i32;
    fn AXUIElementCopyAttributeValue(
        element: CFTypeRef,
        key: CFTypeRef,
        result: *mut CFTypeRef,
    ) -> i32;
    fn CGPreflightPostEventAccess() -> bool;
}

pub fn trusted() -> bool {
    // Neither call asks the user to grant access.
    unsafe { AXIsProcessTrusted() && CGPreflightPostEventAccess() }
}

fn frontmost() -> Option<i32> {
    NSWorkspace::sharedWorkspace()
        .frontmostApplication()
        .map(|app| app.processIdentifier())
}

// SAFETY: Only retained AXUIElement references cross from the UI to the worker.
// These are remote CF handles, never NSWindow / NSView pointers. Ownership moves
// exclusively through the mutex and no reference is shared between threads.
struct Element(CFType);
unsafe impl Send for Element {}

impl Element {
    fn attribute(&self, name: &str) -> Option<CFType> {
        let key = CFString::new(name);
        let mut value = std::ptr::null();
        // SAFETY: valid owned CF objects. Copy returns a retained value on success.
        unsafe {
            if AXUIElementCopyAttributeValue(self.0.as_CFTypeRef(), key.as_CFTypeRef(), &mut value)
                != 0
                || value.is_null()
            {
                return None;
            }
            Some(CFType::wrap_under_create_rule(value))
        }
    }

    fn child(&self, name: &str) -> Option<Self> {
        let value = self.attribute(name)?;
        (value.type_of() == unsafe { AXUIElementGetTypeID() }).then_some(Self(value))
    }
}

struct Target {
    pid: i32,
    window: Element,
    input: Element,
}

impl Target {
    fn current() -> Option<Self> {
        let pid = frontmost()?;
        if pid <= 0 || pid == std::process::id() as i32 {
            return None;
        }
        // SAFETY: valid external PID, Create returns a retained AX application handle.
        let app = unsafe {
            let raw = AXUIElementCreateApplication(pid);
            if raw.is_null() {
                return None;
            }
            let app = Element(CFType::wrap_under_create_rule(raw));
            if AXUIElementSetMessagingTimeout(raw, 0.08) != 0 {
                return None;
            }
            app
        };
        let window = app.child("AXFocusedWindow")?;
        let input = app.child("AXFocusedUIElement")?;
        let role = input
            .attribute("AXRole")?
            .downcast::<CFString>()?
            .to_string();
        if !matches!(role.as_str(), "AXTextField" | "AXTextArea" | "AXComboBox")
            || input
                .attribute("AXSubrole")
                .and_then(|v| v.downcast::<CFString>())
                .is_some_and(|s| s == "AXSecureTextField")
            || frontmost() != Some(pid)
        {
            return None;
        }
        Some(Self { pid, window, input })
    }

    fn unchanged(&self) -> bool {
        Self::current().is_some_and(|now| {
            now.pid == self.pid && now.window.0 == self.window.0 && now.input.0 == self.input.0
        })
    }
}

static SESSION: AtomicU64 = AtomicU64::new(1);
static TARGET: Mutex<Option<Target>> = Mutex::new(None);

pub fn session() -> u64 {
    SESSION.load(Ordering::Acquire)
}

pub fn cancel() {
    SESSION.fetch_add(1, Ordering::AcqRel);
    if let Ok(mut target) = TARGET.lock() {
        *target = None;
    }
}

pub fn remember(enabled: bool) {
    cancel();
    let generation = session();
    if enabled
        && trusted()
        && let Some(target) = Target::current()
        && let Ok(mut slot) = TARGET.lock()
        && session() == generation
    {
        *slot = Some(target);
    }
}

pub struct Ticket {
    session: u64,
    original: isize,
    target: Target,
}

impl Ticket {
    pub fn claim(enabled: bool, generation: u64) -> Result<Self, String> {
        if !enabled {
            return Err("模拟粘贴未开启，请使用仅复制".into());
        }
        if !trusted() {
            return Err(DENIED.into());
        }
        let mut slot = TARGET.lock().map_err(|_| CANCELLED)?;
        if generation != session() || frontmost() != Some(std::process::id() as i32) {
            return Err(CANCELLED.into());
        }
        Ok(Self {
            session: generation,
            original: NSPasteboard::generalPasteboard().changeCount(),
            target: slot.take().ok_or(CANCELLED)?,
        })
    }

    pub fn generation(&self) -> u64 {
        self.session
    }

    pub fn current(&self) -> bool {
        self.session == session()
    }

    pub fn send(self, payload: Payload, enabled: impl Fn() -> bool) -> Result<(), String> {
        // Only wait while our own panel is yielding focus. Never wait through a third app.
        let until = Instant::now() + Duration::from_millis(400);
        while frontmost() == Some(std::process::id() as i32) {
            if !self.current() || Instant::now() >= until {
                return Err(CANCELLED.into());
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        if !enabled() || !trusted() {
            return Err(DENIED.into());
        }
        // Prepare the entire Command-V pair before touching the pasteboard. Target
        // a single process, without injecting a global modifier press or cursor keys.
        let key = |down| {
            let source = CGEventSource::new(CGEventSourceStateID::Private)?;
            let event = CGEvent::new_keyboard_event(source, 0x09, down)?;
            event.set_flags(CGEventFlags::CGEventFlagCommand);
            Ok::<_, ()>(event)
        };
        let down = key(true).map_err(|_| CANCELLED)?;
        let up = key(false).map_err(|_| CANCELLED)?;
        let board = NSPasteboard::generalPasteboard();
        guarded_send(
            || enabled() && trusted(),
            |revision| {
                self.current()
                    && self.target.unchanged()
                    && self.current()
                    && trusted()
                    && board.changeCount() == revision
            },
            self.original,
            || {
                payload
                    .write_if_unchanged(self.original)
                    .map_err(|e| e.to_string())
            },
            || {
                down.post_to_pid(self.target.pid);
                up.post_to_pid(self.target.pid);
            },
        )
    }
}
