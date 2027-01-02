//! Publish every format of one selection while holding the clipboard just once.
//! Clipboard ownership identifies this write across CloseClipboard, which can
//! itself advance the sequence as Windows synthesizes more text/bitmap formats.
use super::{
    CF_DIBV5, CF_HDROP, CF_UNICODETEXT, OpenedClipboard, paste_dir, suppress_writeback, wide,
};
use crate::{dib, focus, images::Rgba};
use image::{ExtendedColorType, ImageEncoder, codecs::png::PngEncoder};
use std::os::windows::ffi::OsStrExt;
use std::path::Path;
use windows_sys::Win32::Foundation::{GlobalFree, HGLOBAL, HWND};
use windows_sys::Win32::System::DataExchange::{
    EmptyClipboard, GetClipboardOwner, GetClipboardSequenceNumber, RegisterClipboardFormatW,
    SetClipboardData,
};
use windows_sys::Win32::System::Memory::{
    GMEM_MOVEABLE, GMEM_ZEROINIT, GlobalAlloc, GlobalLock, GlobalUnlock,
};

const CHANGED: &str = "剪贴板已变化，已取消自动粘贴，请重新选择";
const WRITE_FAILED: &str = "无法写入剪贴板，请重试";

pub struct Guard {
    owner: HWND,
    sequence: u32,
}

impl Guard {
    pub fn sequence(&self) -> u32 {
        self.sequence
    }

    pub fn check(&self) -> Result<(), String> {
        let owner = unsafe { GetClipboardOwner() };
        let sequence = unsafe { GetClipboardSequenceNumber() };
        if self.matches(owner, sequence) {
            Ok(())
        } else {
            Err(CHANGED.into())
        }
    }

    fn matches(&self, owner: HWND, sequence: u32) -> bool {
        sequence != 0 && sequence == self.sequence && owner == self.owner && !owner.is_null()
    }
}

/// Allocate and fill movable memory before opening the clipboard. Until a
/// successful SetClipboardData the allocation belongs to this process.
struct Format {
    id: u32,
    handle: HGLOBAL,
}

impl Drop for Format {
    fn drop(&mut self) {
        unsafe { GlobalFree(self.handle) };
    }
}

impl Format {
    fn new(id: u32, len: usize, fill: impl FnOnce(&mut [u8])) -> Result<Self, String> {
        if id == 0 || len == 0 {
            return Err(WRITE_FAILED.into());
        }
        let handle = unsafe { GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len) };
        if handle.is_null() {
            return Err(WRITE_FAILED.into());
        }
        let data = Self { id, handle };
        let ptr = unsafe { GlobalLock(handle) }.cast::<u8>();
        if ptr.is_null() {
            return Err(WRITE_FAILED.into());
        }
        // GlobalAlloc zero-initialized len bytes. This is the only reference,
        // and it expires before unlocking or transferring the handle.
        fill(unsafe { std::slice::from_raw_parts_mut(ptr, len) });
        unsafe { GlobalUnlock(handle) };
        Ok(data)
    }

    fn publish(self) -> Result<(), String> {
        if unsafe { SetClipboardData(self.id, self.handle) }.is_null() {
            return Err(WRITE_FAILED.into());
        }
        std::mem::forget(self); // The system owns this handle now.
        Ok(())
    }

    fn file(path: &Path) -> Result<Self, String> {
        // DROPFILES header and a double-NUL-terminated list of UTF-16 paths.
        let units = path.as_os_str().encode_wide();
        let len = 20 + 2 * (units.clone().count() + 2);
        Self::new(CF_HDROP, len, |out| {
            out[0..4].copy_from_slice(&20u32.to_le_bytes());
            out[16..20].copy_from_slice(&1u32.to_le_bytes());
            for (word, buf) in units.zip(out[20..].as_chunks_mut::<2>().0) {
                buf.copy_from_slice(&word.to_le_bytes());
            }
        })
    }
}

pub struct Writer {
    owner: HWND,
    action: focus::Action,
    combo: Option<(u64, u32)>,
}

impl Writer {
    pub fn new(app: &tauri::AppHandle, action: focus::Action) -> Result<Self, String> {
        let window = crate::main_window(app).ok_or(focus::CANCELLED)?;
        let owner = window.hwnd().map_err(crate::to_err)?.0;
        if owner.is_null() {
            return Err(focus::CANCELLED.into());
        }
        Ok(Self {
            owner,
            action,
            combo: None,
        })
    }

    pub fn for_combo(mut self, ticket: u64, sequence: u32) -> Self {
        self.combo = Some((ticket, sequence));
        self
    }

    fn write(
        self,
        formats: impl IntoIterator<Item = Format>,
        file: Option<Format>,
        hash: Option<String>,
    ) -> Result<Guard, String> {
        let clipboard = OpenedClipboard::open_for(self.owner).ok_or("剪贴板正忙，请重试")?;
        // A new popup may have superseded slow image work or a clipboard retry.
        if !focus::current(self.action) {
            return Err(focus::CANCELLED.into());
        }
        if let Some((ticket, sequence)) = self.combo {
            if sequence != unsafe { GetClipboardSequenceNumber() } {
                return Err(CHANGED.into());
            }
            if !crate::win::combo::running(ticket)
                || !focus::target_focused(self.action)?
                || !focus::modifiers_released()
            {
                return Err(focus::CANCELLED.into());
            }
        }
        if unsafe { EmptyClipboard() } == 0 {
            return Err(WRITE_FAILED.into());
        }
        if let Some(hash) = hash {
            suppress_writeback(hash);
        }
        for format in formats {
            format.publish()?;
        }
        if let Some(file) = file {
            // The bitmap remains usable if the optional file format fails.
            let _ = file.publish();
        }
        drop(clipboard);
        // Read the sequence first. A competing writer after close must not
        // become the accepted baseline even if it wins before this read.
        let guard = Guard {
            owner: self.owner,
            sequence: unsafe { GetClipboardSequenceNumber() },
        };
        guard.check()?;
        Ok(guard)
    }

    pub fn text(self, text: &str) -> Result<Guard, String> {
        let len = (text.encode_utf16().count() + 1) * 2;
        let format = Format::new(CF_UNICODETEXT, len, |out| {
            for (unit, buf) in text.encode_utf16().zip(out.as_chunks_mut::<2>().0) {
                buf.copy_from_slice(&unit.to_le_bytes());
            }
        })?;
        self.write([format], None, Some(crate::db::text_hash(text)))
    }

    pub fn text_file(self, bytes: &[u8], name: &str) -> Result<Guard, String> {
        let path = crate::paste_files::write(&paste_dir(), bytes, name).map_err(crate::to_err)?;
        self.write([Format::file(&path)?], None, None)
    }

    pub fn image(self, img: &Rgba, file: Option<(&[u8], &str)>) -> Result<Guard, String> {
        let png = {
            let mut encoded = Vec::new();
            let bytes = if let Some((png, _)) = file {
                png
            } else {
                PngEncoder::new(&mut encoded)
                    .write_image(&img.pixels, img.width, img.height, ExtendedColorType::Rgba8)
                    .map_err(crate::to_err)?;
                &encoded
            };
            let id = unsafe { RegisterClipboardFormatW(wide("PNG").as_ptr()) };
            Format::new(id, bytes.len(), |out| out.copy_from_slice(bytes))?
        };
        let bitmap = Format::new(CF_DIBV5, dib::V5_HEADER + img.pixels.len(), |out| {
            dib::encode_v5(img, out)
        })?;
        let file_drop = file.and_then(|(bytes, name)| {
            let path = crate::paste_files::write(&paste_dir(), bytes, name)
                .inspect_err(|e| eprintln!("could not write the paste file: {e}"))
                .ok()?;
            Format::file(&path).ok()
        });
        // PNG first for applications which use the first supported format.
        self.write([png, bitmap], file_drop, Some(crate::images::hash(img)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn file_drop_represents_one_unicode_path() {
        use windows_sys::Win32::UI::Shell::DragQueryFileW;

        let path = Path::new(r"C:\临时目录\测试 🚢.txt");
        let file = Format::file(path).unwrap();
        let mut buf = [0u16; 260];
        // The handle belongs to the fixture. Never touch the real clipboard.
        let count = unsafe { DragQueryFileW(file.handle, u32::MAX, std::ptr::null_mut(), 0) };
        assert_eq!(count, 1);
        let len = unsafe { DragQueryFileW(file.handle, 0, buf.as_mut_ptr(), buf.len() as u32) };
        assert_eq!(
            String::from_utf16(&buf[..len as usize]).unwrap(),
            path.to_str().unwrap()
        );
    }

    #[test]
    fn requires_both_original_owner_and_nonzero_write_sequence() {
        let owner = std::ptr::dangling_mut();
        let guard = Guard {
            owner,
            sequence: 41,
        };
        assert!(guard.matches(owner, 41));
        assert!(!guard.matches(owner, 42)); // another write from the same panel
        assert!(!guard.matches(std::ptr::null_mut(), 41));
        assert!(!guard.matches(2usize as HWND, 41));
        assert!(!guard.matches(owner, 0));
        assert!(!Guard { owner, sequence: 0 }.matches(owner, 0));
    }
}
