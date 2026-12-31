//! Read only CLIPBOARD. Do not ask an owner for content until its TARGETS
//! have been checked. A new selection cancels an outstanding conversion.
use super::{CAPTURE_IMAGES, Captured, MAX_TEXT_BYTES, should_record_text};
use std::sync::atomic::Ordering;
use std::time::{Duration, Instant};
use x11rb::connection::Connection;
use x11rb::protocol::xproto::{
    Atom, AtomEnum, ConnectionExt, CreateWindowAux, EventMask, Property, Window, WindowClass,
};
use x11rb::protocol::{Event, xfixes};
use x11rb::rust_connection::RustConnection;
use x11rb::{COPY_DEPTH_FROM_PARENT, NONE};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const MAX_TARGETS: usize = 256;
const MAX_PNG: usize = 32 * 1024 * 1024;

x11rb::atom_manager! {
    pub Atoms: AtomsCookie {
        CLIPBOARD, TARGETS, INCR, UTF8_STRING, CLIPFERRY_DATA,
        utf8: b"text/plain;charset=utf-8",
        plain: b"text/plain",
        png: b"image/png",
        kde: b"x-kde-passwordManagerHint",
        secret: b"application/x-keepassxc",
        exclude: b"ExcludeClipboardContentFromMonitorProcessing",
        confidential: b"application/x-kde-passwordManagerHint",
        concealed: b"org.nspasteboard.ConcealedType",
        sensitive: b"x-special/gnome-copied-files",
    }
}

struct Reader {
    conn: RustConnection,
    atoms: Atoms,
    window: Window,
}

pub(super) fn listen(allowed: impl Fn() -> bool, mut deliver: impl FnMut(Captured)) -> Result<()> {
    let (conn, screen) = x11rb::connect(None)?;
    let a = Atoms::new(&conn)?.reply()?;
    let window = conn.generate_id()?;
    conn.create_window(
        COPY_DEPTH_FROM_PARENT,
        window,
        conn.setup().roots[screen].root,
        0,
        0,
        1,
        1,
        0,
        WindowClass::INPUT_OUTPUT,
        0,
        &CreateWindowAux::new().event_mask(EventMask::PROPERTY_CHANGE),
    )?
    .check()?;
    xfixes::query_version(&conn, 5, 0)?.reply()?;
    xfixes::select_selection_input(
        &conn,
        window,
        a.CLIPBOARD,
        xfixes::SelectionEventMask::SET_SELECTION_OWNER,
    )?
    .check()?;
    let reader = Reader {
        conn,
        atoms: a,
        window,
    };
    super::MONITOR_ONLINE.store(true, Ordering::Release);
    let mut pending = None;
    loop {
        let event = match pending.take() {
            Some(e) => e,
            None => reader.conn.wait_for_event()?,
        };
        if let Event::XfixesSelectionNotify(change) = event
            && change.owner != NONE
            && allowed()
            && let Ok(Some(content)) = reader.read(change, &mut pending)
        {
            deliver(content);
        }
    }
}

impl Reader {
    fn read(
        &self,
        change: xfixes::SelectionNotifyEvent,
        pending: &mut Option<Event>,
    ) -> Result<Option<Captured>> {
        let a = &self.atoms;
        let owner =
            || -> Result<_> { Ok(self.conn.get_selection_owner(a.CLIPBOARD)?.reply()?.owner) };
        if owner()? != change.owner {
            return Ok(None);
        }
        let mut get = |target, max| self.convert(target, change.selection_timestamp, max, pending);
        let bytes = get(a.TARGETS, MAX_TARGETS * 4)?;
        let targets: Vec<_> = bytes
            .as_chunks::<4>()
            .0
            .iter()
            .map(|v| u32::from_ne_bytes(*v))
            .collect();
        if [
            a.kde,
            a.secret,
            a.exclude,
            a.confidential,
            a.concealed,
            a.sensitive,
        ]
        .iter()
        .any(|x| targets.contains(x))
        {
            return Ok(None);
        }
        let content = if let Some(text) = [a.UTF8_STRING, a.utf8, a.plain]
            .into_iter()
            .find(|t| targets.contains(t))
        {
            let text = String::from_utf8(get(text, MAX_TEXT_BYTES)?)?;
            should_record_text(&text).then_some(Captured::Text(text))
        } else if targets.contains(&a.png) && CAPTURE_IMAGES.load(Ordering::Relaxed) {
            Some(Captured::Image(crate::images::decode_png(&get(
                a.png, MAX_PNG,
            )?)?))
        } else {
            None
        };
        if owner()? != change.owner {
            return Ok(None);
        }
        Ok(content)
    }

    fn convert(
        &self,
        target: Atom,
        time: u32,
        max: usize,
        pending: &mut Option<Event>,
    ) -> Result<Vec<u8>> {
        let a = &self.atoms;
        let prop = a.CLIPFERRY_DATA;
        let c = &self.conn;
        c.delete_property(self.window, prop)?;
        c.convert_selection(self.window, a.CLIPBOARD, target, prop, time)?;
        c.flush()?;
        let deadline = Instant::now() + Duration::from_secs(2);
        let mut data = Vec::new();
        let mut incremental = false;
        while Instant::now() < deadline {
            match c.poll_for_event()? {
                Some(event @ Event::XfixesSelectionNotify(_)) => {
                    *pending = Some(event);
                    return Err("selection changed".into());
                }
                Some(Event::SelectionNotify(e))
                    if !incremental
                        && e.requestor == self.window
                        && e.time == time
                        && e.target == target
                        && e.selection == a.CLIPBOARD =>
                {
                    if e.property != prop {
                        return Err("selection refused".into());
                    }
                }
                Some(Event::PropertyNotify(e))
                    if incremental
                        && e.window == self.window
                        && e.atom == prop
                        && e.state == Property::NEW_VALUE => {}
                Some(_) => continue,
                None => {
                    std::thread::sleep(Duration::from_millis(3));
                    continue;
                }
            }
            let limit = max - data.len();
            let reply = c
                .get_property(
                    true,
                    self.window,
                    prop,
                    AtomEnum::ANY,
                    0,
                    limit.div_ceil(4) as u32,
                )?
                .reply()?;
            if reply.bytes_after != 0 || reply.value.len() > limit {
                c.delete_property(self.window, prop)?.check()?;
                return Err("selection too large".into());
            }
            if !incremental && reply.type_ == a.INCR {
                if reply
                    .value32()
                    .and_then(|mut v| v.next())
                    .is_none_or(|size| size as usize > max)
                {
                    return Err("invalid INCR size".into());
                }
                incremental = true;
                continue;
            }
            let valid = if target == a.TARGETS {
                reply.format == 32 && reply.type_ == u32::from(AtomEnum::ATOM)
            } else {
                reply.format == 8 && reply.type_ == target
            };
            if !valid {
                return Err("unexpected selection format".into());
            }
            if reply.value.is_empty() {
                break;
            }
            data.extend(reply.value);
            if !incremental {
                return Ok(data);
            }
        }
        if incremental && Instant::now() < deadline {
            Ok(data)
        } else {
            Err("selection timeout".into())
        }
    }
}
