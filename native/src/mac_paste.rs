// The clipboard changes once. There is no reliable receipt for a posted key,
// so never roll the clipboard back or turn this into a history deletion.
pub const DENIED: &str = "未获辅助功能授权，剪贴板未更改。可用 Shift+Enter 仅复制";
pub const CANCELLED: &str = "原输入框或剪贴板已变化，已取消。请重新唤起拾贴或仅复制";
pub const COPIED: &str = "已复制，目标、授权或剪贴板已变化，未发送粘贴键";

pub fn guarded_send(
    mut authorized: impl FnMut() -> bool,
    mut unchanged: impl FnMut(isize) -> bool,
    original: isize,
    write: impl FnOnce() -> Result<isize, String>,
    send: impl FnOnce(),
) -> Result<(), String> {
    if !authorized() {
        return Err(DENIED.into());
    }
    if !unchanged(original) {
        return Err(CANCELLED.into());
    }
    let written = write()?;
    if !authorized() || !unchanged(written) {
        return Err(COPIED.into());
    }
    send();
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;

    #[test]
    fn macos_denied_or_changed_before_write_preserves_clipboard() {
        for (trusted, same, reason) in [(false, true, DENIED), (true, false, CANCELLED)] {
            let result = guarded_send(
                || trusted,
                |_| same,
                1,
                || panic!("write"),
                || panic!("send"),
            );
            assert_eq!(result.unwrap_err(), reason);
        }
    }

    #[test]
    fn macos_revocation_focus_switch_or_external_copy_stops_keys() {
        for scenario in 0..3 {
            let written = Cell::new(false);
            let result = guarded_send(
                || scenario != 0 || !written.get(),
                |expected| {
                    (!written.get() || scenario != 1)
                        && expected
                            == if !written.get() {
                                4
                            } else if scenario == 2 {
                                6
                            } else {
                                5
                            }
                },
                4,
                || {
                    assert!(!written.replace(true));
                    Ok(5)
                },
                || panic!("send"),
            );
            assert_eq!(result.unwrap_err(), COPIED);
            assert!(written.get());
        }
    }

    #[test]
    fn macos_write_error_stops_keys() {
        assert_eq!(
            guarded_send(
                || true,
                |_| true,
                4,
                || Err("busy".into()),
                || panic!("send")
            ),
            Err("busy".into())
        );
    }

    #[test]
    fn macos_rechecks_ownership_and_sends_once() {
        let count = Cell::new(0);
        guarded_send(
            || true,
            |revision| revision == 100 + count.get(),
            100,
            || {
                count.set(1);
                Ok(101)
            },
            || count.set(count.get() + 1),
        )
        .unwrap();
        assert_eq!(count.get(), 2);
    }
}
