// The low-level hook only recognizes the gesture. A bounded channel hands it to
// the clipboard worker, which never runs in the hook's message pump.
#[path = "double_v.rs"]
mod double_v;
use super::{MOD_CTRL, VK_V, current_mods, modifier_bit, send_keys, send_paste};
use double_v::{Chord, Effect, Press, WINDOW_MS};
use std::cell::{Cell, RefCell};
use std::ptr::null_mut;
use std::sync::OnceLock;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc::{SyncSender, sync_channel};
use windows_sys::Win32::System::DataExchange::GetClipboardSequenceNumber;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{VK_SPACE, VK_TAB};
use windows_sys::Win32::UI::WindowsAndMessaging::{GetForegroundWindow, KillTimer, SetTimer};

static NEXT: AtomicU64 = AtomicU64::new(2);
// Zero is idle, even tickets are armed, odd tickets are running.
static TICKET: AtomicU64 = AtomicU64::new(0);
static WORKER: OnceLock<SyncSender<Press>> = OnceLock::new();

thread_local! {
    static TAPS: RefCell<Chord> = RefCell::default();
    static TIMER: Cell<usize> = const { Cell::new(0) };
}

pub fn install(run: impl Fn(u64, usize, u32) + Send + 'static) {
    WORKER.get_or_init(|| {
        let (tx, rx) = sync_channel::<Press>(1);
        std::thread::spawn(move || {
            for press in rx {
                run(press.ticket, press.window, press.clipboard);
                let _ = TICKET.compare_exchange(
                    press.ticket + 1,
                    0,
                    Ordering::AcqRel,
                    Ordering::Acquire,
                );
            }
        });
        tx
    });
}

pub fn arm() -> u64 {
    let ticket = NEXT.fetch_add(2, Ordering::Relaxed);
    TICKET.store(ticket, Ordering::Release);
    ticket
}

pub fn cancel() {
    TICKET.store(0, Ordering::Release);
}

pub fn running(ticket: u64) -> bool {
    TICKET.load(Ordering::Acquire) == ticket + 1
}

pub fn sequence() -> u32 {
    unsafe { GetClipboardSequenceNumber() }
}

pub fn separate(tab: bool) -> bool {
    let key = if tab { VK_TAB } else { VK_SPACE };
    send_keys(&[(key, false), (key, true)])
}

fn stop_timer() {
    let id = TIMER.with(|timer| timer.replace(0));
    if id != 0 {
        unsafe { KillTimer(null_mut(), id) };
    }
}

fn replay(press: Press, releasing_ctrl: bool) {
    if TICKET.load(Ordering::Acquire) != press.ticket
        || unsafe { GetForegroundWindow() } as usize != press.window
        || sequence() != press.clipboard
    {
        return;
    }
    if releasing_ctrl || current_mods() == 0 {
        send_paste();
    } else if current_mods() == MOD_CTRL {
        send_keys(&[(VK_V, false), (VK_V, true)]);
    }
}

fn flush(releasing_ctrl: bool) {
    stop_timer();
    let press = TAPS.with(|state| state.borrow_mut().flush());
    if let Some(press) = press {
        replay(press, releasing_ctrl);
    }
}

pub(super) fn timer(id: usize) -> bool {
    if id == 0 || id != TIMER.with(Cell::get) {
        return false;
    }
    flush(false);
    true
}

pub(super) fn intercept(vk: u16, down: bool, time: u32) -> bool {
    if vk == VK_V && !down {
        return TAPS.with(|state| state.borrow_mut().up());
    }
    let ticket = TICKET.load(Ordering::Acquire);
    if ticket == 0 {
        return false;
    }
    if ticket & 1 != 0 {
        // A new keystroke means the user took over. Never swallow their Escape.
        if down && modifier_bit(vk) == 0 {
            if vk == VK_V && TAPS.with(|state| state.borrow_mut().down(None) == Effect::Swallow) {
                return true;
            }
            cancel();
        }
        return false;
    }
    if vk != VK_V {
        let ctrl = modifier_bit(vk) == MOD_CTRL;
        if (ctrl && !down) || (!ctrl && down) {
            flush(ctrl);
        }
        return false;
    }
    let press =
        (current_mods() == MOD_CTRL && crate::focus::external_foreground()).then(|| Press {
            ticket,
            window: unsafe { GetForegroundWindow() } as usize,
            time,
            clipboard: sequence(),
        });
    let effect = TAPS.with(|state| state.borrow_mut().down(press));
    match effect {
        Effect::Pass => return false,
        Effect::Swallow => {}
        Effect::Start(first) => {
            stop_timer();
            if TICKET
                .compare_exchange(ticket, ticket + 1, Ordering::AcqRel, Ordering::Acquire)
                .is_ok()
                && !WORKER.get().is_some_and(|tx| tx.try_send(first).is_ok())
            {
                cancel();
            }
        }
        Effect::Wait | Effect::Replay(_) => {
            if let Effect::Replay(first) = effect {
                replay(first, false);
            }
            stop_timer();
            let id = unsafe { SetTimer(null_mut(), 0, WINDOW_MS, None) };
            TIMER.with(|timer| timer.set(id));
            if id == 0 {
                flush(false);
            }
        }
    }
    true
}
