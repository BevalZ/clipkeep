// A confirmed combo retains record identities, never clipboard bodies, while armed.
use crate::{
    AppHandle, CmdResult, Core, Emitter, Manager, Ordering, WINDOW_VISIBLE, changed, clipboard,
    dismiss_main, focus, put_on_clipboard, to_err, transfer_content, win,
};
use std::sync::Mutex;
use std::time::{Duration, Instant};

#[derive(Debug, PartialEq, serde::Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Separator {
    Tab,
    Space,
    Enter,
    None,
    Text(String),
}

#[derive(serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Pick {
    id: i64,
    updated_at: i64,
}

struct Plan {
    ticket: u64,
    records: Vec<(Pick, String, bool)>,
    separators: Vec<Separator>,
}

static PLAN: Mutex<Option<Plan>> = Mutex::new(None);
const STALE: &str = "组合中有记录被修改或移除，请重新选择";
const STOPPED: &str = "粘贴 Combo 已停止，输入位置或按键状态已变化";

pub fn cancel() {
    win::combo::cancel();
    if let Ok(mut plan) = PLAN.lock() {
        *plan = None;
    }
}

fn identity(core: &Core, pick: &Pick) -> CmdResult<(String, bool)> {
    core.conn()?
        .query_row(
            "SELECT hash, template FROM clips WHERE id=?1 AND updated_at=?2 AND delete_at IS NULL",
            [pick.id, pick.updated_at],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )
        .map_err(|_| STALE.into())
}

fn validate(count: usize, separators: &[Separator]) -> CmdResult<()> {
    if !(2..=32).contains(&count) {
        return Err("请选择 2 至 32 条记录".into());
    }
    if separators.len() != count - 1 {
        return Err("请为每两条记录之间选择切换方式".into());
    }
    for separator in separators {
        if let Separator::Text(text) = separator
            && (text.is_empty()
                || text.chars().count() > 128
                || text
                    .chars()
                    .any(|c| c.is_control() || matches!(c, '\u{2028}' | '\u{2029}')))
        {
            return Err("请输入 1 至 128 个字符，换行或制表请使用 Enter 或 Tab 键".into());
        }
    }
    Ok(())
}

#[tauri::command]
pub fn arm_paste_combo(
    app: AppHandle,
    picks: Vec<Pick>,
    separators: Vec<Separator>,
) -> CmdResult<()> {
    validate(picks.len(), &separators)?;
    let core = app.state::<Core>();
    let mut records = Vec::with_capacity(picks.len());
    let mut unique = std::collections::HashSet::new();
    for pick in picks {
        if !unique.insert(pick.id) {
            return Err("组合里有重复的记录".into());
        }
        let (hash, template) = identity(&core, &pick)?;
        records.push((pick, hash, template));
    }
    if !WINDOW_VISIBLE.load(Ordering::Acquire) || !focus::owns_foreground() {
        return Err("请在拾贴面板中确认组合".into());
    }
    let handle = app.clone();
    win::combo::install(move |ticket, window, sequence| {
        if let Err(message) = execute(&handle, ticket, window, sequence) {
            let _ = handle.emit("focus-error", message);
        }
        changed(&handle);
    });
    let mut slot = PLAN.lock().map_err(to_err)?;
    *slot = Some(Plan {
        ticket: win::combo::arm(),
        records,
        separators,
    });
    drop(slot);
    dismiss_main(&app);
    Ok(())
}

fn ready(ticket: u64, action: focus::Action) -> CmdResult<()> {
    if !win::combo::running(ticket)
        || !focus::modifiers_released()
        || !focus::target_focused(action)?
    {
        return Err(STOPPED.into());
    }
    Ok(())
}

fn execute(app: &AppHandle, ticket: u64, window: usize, mut sequence: u32) -> CmdResult<()> {
    let plan = PLAN
        .lock()
        .map_err(to_err)?
        .take_if(|p| p.ticket == ticket)
        .ok_or(focus::CANCELLED)?;
    let core = app.state::<Core>();
    if WINDOW_VISIBLE.load(Ordering::Acquire) || !win::combo::running(ticket) {
        return Err(STOPPED.into());
    }
    let _returning = focus::Returning::new();
    let mut action = focus::combo_target(window, None)?;
    let result = (|| {
        let deadline = Instant::now() + Duration::from_secs(2);
        while !focus::modifiers_released() {
            if !win::combo::running(ticket) || Instant::now() >= deadline {
                return Err("请在连按两次 V 后松开 Ctrl".into());
            }
            std::thread::sleep(focus::POLL_INTERVAL);
        }
        // Validate every selected version before sending anything. Expand templates
        // against the original clipboard, even when a template is not the first item.
        let mut transfers = Vec::with_capacity(plan.records.len());
        for (pick, hash, template) in &plan.records {
            if identity(&core, pick)? != (hash.clone(), *template) {
                return Err(STALE.into());
            }
            let transfer = transfer_content(&core, pick.id, None, true)?;
            if transfer.hash != *hash {
                return Err(STALE.into());
            }
            transfers.push(transfer);
        }
        for (i, transfer) in transfers.iter().enumerate() {
            ready(ticket, action)?;
            let (pick, hash, template) = &plan.records[i];
            if identity(&core, pick)? != (hash.clone(), *template) {
                return Err(STALE.into());
            }
            let writer = clipboard::paste::Writer::new(app, action)?.for_combo(ticket, sequence);
            let guard = put_on_clipboard(&core, pick.id, transfer, false, writer)?;
            ready(ticket, action)?;
            guard.check()?;
            if !win::send_paste() {
                return Err("无法发送组合粘贴按键".into());
            }
            // SendInput queues keystrokes. Give the receiver time to consume this
            // clipboard before replacing it, even for the no-separator option.
            std::thread::sleep(Duration::from_millis(150));
            for _ in 0..transfer.moves {
                ready(ticket, action)?;
                if !win::move_left() {
                    return Err("无法定位模板光标".into());
                }
            }
            let Some(separator) = plan.separators.get(i) else {
                break;
            };
            ready(ticket, action)?;
            guard.check()?;
            sequence = guard.sequence();
            use windows_sys::Win32::UI::Input::KeyboardAndMouse::{VK_RETURN, VK_SPACE, VK_TAB};
            let sent = match separator {
                Separator::None => continue,
                Separator::Text(text) => win::send_text(text),
                Separator::Tab => win::combo::separate(VK_TAB),
                Separator::Space => win::combo::separate(VK_SPACE),
                Separator::Enter => win::combo::separate(VK_RETURN),
            };
            if !sent {
                return Err("无法插入组合分隔内容".into());
            }
            std::thread::sleep(Duration::from_millis(90));
            if matches!(separator, Separator::Tab | Separator::Enter) {
                action = focus::combo_target(window, Some(action))?;
            }
        }
        Ok(())
    })();
    focus::finish(action);
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn separators_match_gaps_and_preserve_literal_text() {
        let separators: Vec<Separator> = serde_json::from_str(
            r#"[{"text":", "},{"text":"、"},"enter","tab","space","none",{"text":"Enter"}]"#,
        )
        .unwrap();
        assert_eq!(separators[0], Separator::Text(", ".into()));
        assert_eq!(separators[1], Separator::Text("、".into()));
        assert_eq!(separators[2], Separator::Enter);
        assert_eq!(separators[6], Separator::Text("Enter".into()));
        assert!(validate(8, &separators).is_ok());
        for count in [0, 1, 7, 9, 33] {
            assert!(validate(count, &separators).is_err());
        }
        assert!(validate(2, &[]).is_err());
        assert!(validate(32, &(0..31).map(|_| Separator::None).collect::<Vec<_>>()).is_ok());
    }

    #[test]
    fn reject_invalid_text_before_arming() {
        for text in ["", "a\nb", "a\tb", "\0", "\u{1b}", "\u{2028}"] {
            assert!(validate(2, &[Separator::Text(text.into())]).is_err());
        }
        assert!(validate(2, &[Separator::Text("🧭".repeat(128))]).is_ok());
        assert!(validate(2, &[Separator::Text("🧭".repeat(129))]).is_err());
        assert!(serde_json::from_str::<Separator>(r#""delete""#).is_err());
    }
}
