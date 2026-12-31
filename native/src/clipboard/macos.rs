use super::mac_policy::{Format, select};
use super::{
    CAPTURE_IMAGES, Capture, Captured, Rgba, capture_paused, consume_skip, should_record_text,
};
use objc2::{rc::autoreleasepool, runtime::NSObjectProtocol, sel};
use objc2_app_kit::{NSPasteboard, NSPasteboardAccessBehavior as Access};
use objc2_foundation::{NSArray, NSData, NSString};
use std::sync::atomic::Ordering;
use std::time::Duration;

// Older systems do not have a per-app pasteboard access setting.
fn access(board: &NSPasteboard) -> Access {
    if board.respondsToSelector(sel!(accessBehavior)) {
        board.accessBehavior()
    } else {
        Access::AlwaysAllow
    }
}

pub fn access_status() -> &'static str {
    match access(&NSPasteboard::generalPasteboard()) {
        Access::AlwaysAllow => "allowed",
        Access::Default | Access::Ask => "ask",
        _ => "denied",
    }
}

pub fn request_access() {
    // Only a click in Settings may cause a prompt. Never save this sample.
    let board = NSPasteboard::generalPasteboard();
    if matches!(access(&board), Access::Default | Access::Ask) {
        let _ = board.pasteboardItems();
    }
}

fn read(board: &NSPasteboard, revision: isize) -> Option<Captured> {
    if access(board) != Access::AlwaysAllow || board.changeCount() != revision {
        return None;
    }
    let items = board.pasteboardItems()?;
    if items.len() != 1 {
        return None;
    }
    let item = items.objectAtIndex(0);
    let types = item.types();
    if types.len() > 128 {
        return None;
    }
    let names = (0..types.len())
        .map(|i| types.objectAtIndex(i).to_string())
        .collect::<Vec<_>>();
    let format = select(&names, CAPTURE_IMAGES.load(Ordering::Relaxed))?;
    if board.changeCount() != revision {
        return None;
    }
    let data = item.dataForType(&NSString::from_str(format.uti()))?;
    // AppKit materializes NSData. Bound our own copy and decoding before allocating either.
    if data.is_empty() || data.len() > format.limit() || board.changeCount() != revision {
        return None;
    }
    let bytes = data.to_vec();
    let content = match format {
        Format::Text => {
            let text = String::from_utf8(bytes).ok()?;
            should_record_text(&text).then_some(Captured::Text(text))?
        }
        Format::Png | Format::Tiff => {
            let _lock = crate::images::IMAGE_WORK.lock().ok()?;
            let kind = if format == Format::Png {
                image::ImageFormat::Png
            } else {
                image::ImageFormat::Tiff
            };
            Captured::Image(crate::images::decode_bytes(&bytes, kind).ok()?)
        }
    };
    (board.changeCount() == revision && access(board) == Access::AlwaysAllow).then_some(content)
}

fn poll(board: &NSPasteboard, last: &mut isize, allowed: impl Fn() -> bool) -> Option<Captured> {
    let revision = board.changeCount();
    if *last == revision {
        return None;
    }
    // Advance even when paused. Resuming must never collect a previous offer.
    *last = revision;
    if !allowed() {
        return None;
    }
    let content = read(board, revision)?;
    allowed().then_some(content)
}

pub fn start_monitor(
    blocked: impl Fn() -> bool + Send + 'static,
    mut on_change: impl FnMut(Option<Capture>) + Send + 'static,
) {
    std::thread::spawn(move || {
        let board = NSPasteboard::generalPasteboard();
        let mut last = board.changeCount();
        loop {
            std::thread::sleep(Duration::from_millis(200));
            autoreleasepool(|_| {
                let Some(content) = poll(&board, &mut last, || !capture_paused() && !blocked())
                else {
                    return;
                };
                if consume_skip() {
                    on_change(None);
                } else {
                    on_change(Some(Capture {
                        content,
                        app_name: None,
                    }));
                }
            });
        }
    });
}

pub struct Payload {
    format: Format,
    bytes: Vec<u8>,
}

impl Payload {
    pub fn text(text: &str) -> Self {
        Self {
            format: Format::Text,
            bytes: text.as_bytes().to_vec(),
        }
    }

    pub fn image(img: &Rgba) -> Result<Self, arboard::Error> {
        use image::ImageEncoder;
        let mut bytes = Vec::new();
        image::codecs::png::PngEncoder::new(&mut bytes)
            .write_image(
                &img.pixels,
                img.width,
                img.height,
                image::ExtendedColorType::Rgba8,
            )
            .map_err(|_| arboard::Error::ConversionFailure)?;
        Ok(Self {
            format: Format::Png,
            bytes,
        })
    }

    fn put(self, board: &NSPasteboard, expected: Option<isize>) -> Result<isize, arboard::Error> {
        let data = NSData::with_bytes(&self.bytes);
        let kind = NSString::from_str(self.format.uti());
        let marker = NSString::from_str("com.clipkeep.writeback");
        let types = NSArray::from_slice(&[&*kind, &*marker]);
        // A large NSData copy can take time. Recheck ownership immediately before
        // declaring our types, and serialize local LAN, OCR and panel writers.
        static WRITER: std::sync::Mutex<()> = std::sync::Mutex::new(());
        let _guard = WRITER
            .lock()
            .map_err(|_| arboard::Error::ClipboardOccupied)?;
        if expected.is_some_and(|revision| revision != board.changeCount()) {
            return Err(arboard::Error::ClipboardOccupied);
        }
        // SAFETY: nil owner, both types declared up front, no delayed data provider.
        let revision = unsafe { board.declareTypes_owner(&types, None) };
        if !board.setData_forType(Some(&NSData::with_bytes(b"1")), &marker)
            || board.changeCount() != revision
            || !board.setData_forType(Some(&data), &kind)
            || board.changeCount() != revision
        {
            return Err(arboard::Error::ClipboardOccupied);
        }
        Ok(revision)
    }

    pub fn write(self) -> Result<isize, arboard::Error> {
        autoreleasepool(|_| self.put(&NSPasteboard::generalPasteboard(), None))
    }

    pub fn write_if_unchanged(self, revision: isize) -> Result<isize, arboard::Error> {
        autoreleasepool(|_| self.put(&NSPasteboard::generalPasteboard(), Some(revision)))
    }
}

pub fn write_text(text: &str) -> Result<(), arboard::Error> {
    Payload::text(text).write().map(|_| ())
}

pub fn write_image(img: &Rgba) -> Result<(), arboard::Error> {
    Payload::image(img)?.write().map(|_| ())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[ignore = "requires the isolated Swift fixture compiled by macOS CI"]
    fn private_board_cross_process() {
        let fixture =
            std::path::PathBuf::from(std::env::var_os("RUNNER_TEMP").unwrap()).join("offer");
        let board = NSPasteboard::pasteboardWithUniqueName();
        let offer = |kind: &str| {
            let status = std::process::Command::new(&fixture)
                .current_dir(
                    std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
                        .parent()
                        .unwrap(),
                )
                .arg(kind)
                .arg(board.name().to_string())
                .status()
                .unwrap();
            assert!(status.success());
        };
        let mut last = board.changeCount();
        offer("text");
        assert!(poll(&board, &mut last, || false).is_none());
        assert!(poll(&board, &mut last, || true).is_none());
        offer("protected");
        assert!(poll(&board, &mut last, || true).is_none());
        offer("text");
        assert!(
            matches!(poll(&board, &mut last, || true), Some(Captured::Text(t)) if t == "拾贴 CI example")
        );
        assert!(poll(&board, &mut last, || true).is_none());
        offer("png");
        assert!(
            matches!(poll(&board, &mut last, || true), Some(Captured::Image(i)) if (i.width, i.height) == (32,32))
        );
        Payload::text("internal").put(&board, None).unwrap();
        assert!(poll(&board, &mut last, || true).is_none());
        board.clearContents();
        println!(
            "MAC-2 | private board, external process: pause, protected, text, duplicate, PNG, writeback 6/6 | 4 remaining"
        );
    }

    #[test]
    fn macos_private_board_external_text_image_and_own_write() {
        let board = NSPasteboard::pasteboardWithUniqueName();
        let kind = NSString::from_str(Format::Text.uti());
        board.clearContents();
        assert!(board.setString_forType(&NSString::from_str("中文 sample"), &kind));
        let original = board.changeCount();
        assert!(matches!(read(&board, original), Some(Captured::Text(t)) if t == "中文 sample"));
        let own = Payload::text("internal").put(&board, None).unwrap();
        assert!(Payload::text("stale").put(&board, Some(original)).is_err());
        assert_eq!(board.changeCount(), own);
        assert!(read(&board, original).is_none());
        assert!(read(&board, own).is_none());
        assert_eq!(board.stringForType(&kind).unwrap().to_string(), "internal");
        let img = Rgba {
            width: 1,
            height: 1,
            pixels: vec![1, 2, 3, 255],
        };
        let png = Payload::image(&img).unwrap();
        board.clearContents();
        let kind = NSString::from_str(Format::Png.uti());
        assert!(board.setData_forType(Some(&NSData::with_bytes(&png.bytes)), &kind));
        assert!(
            matches!(read(&board, board.changeCount()), Some(Captured::Image(x)) if x.pixels == img.pixels)
        );
        let own = png.put(&board, None).unwrap();
        assert!(read(&board, own).is_none());
        assert!(board.dataForType(&kind).is_some());
        board.clearContents();
    }
}
