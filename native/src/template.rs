use crate::clipboard::MAX_TEXT_BYTES;

// Expand only tokens from the saved template. A clipboard value can itself contain braces.
pub fn expand(
    source: &str,
    local_time: &str,
    clipboard: Option<&str>,
) -> Result<(String, usize), String> {
    let mut output = String::new();
    let mut cursor = None;
    let mut rest = source;
    while let Some((head, tail)) = rest.split_once("{{") {
        output.push_str(head);
        let Some((name, after)) = tail.split_once("}}") else {
            output.push_str("{{");
            rest = tail;
            break;
        };
        let value = match name {
            "date" => &local_time[..10],
            "time" => &local_time[11..],
            "datetime" => local_time,
            "clipboard" => clipboard.ok_or("当前剪贴板没有可用文本")?,
            "cursor" => {
                if cursor.replace(output.len()).is_some() {
                    return Err("模板只能有一个光标标记".into());
                }
                ""
            }
            _ => &rest[head.len()..rest.len() - after.len()],
        };
        if output.len() + value.len() > MAX_TEXT_BYTES {
            return Err("模板展开后超过 2 MiB".into());
        }
        output.push_str(value);
        rest = after;
    }
    output.push_str(rest);
    if output.is_empty() || output.len() > MAX_TEXT_BYTES || output.contains('\0') {
        return Err("模板结果为空、含空字符或超过 2 MiB".into());
    }
    // Bound the number of synthetic arrow keys, even for an imported template.
    let suffix = &output[cursor.unwrap_or(output.len())..];
    let moves = suffix.chars().filter(|&c| c != '\r').count();
    if moves > 256 {
        return Err("光标标记后最多保留 256 个字符".into());
    }
    Ok((output, moves))
}

#[test]
fn expands_once_and_bounds_the_result() {
    let date = "2026-12-22 15:00:02";
    let (text, moves) = expand(
        "{{date}} {{time}} {{clipboard}}{{cursor}}你好{{x}}",
        date,
        Some("{{date}}"),
    )
    .unwrap();
    assert_eq!(text, "2026-12-22 15:00:02 {{date}}你好{{x}}");
    assert_eq!(moves, 7);
    assert_eq!(expand("{{datetime}}", date, None).unwrap().0, date);
    assert!(expand("{{cursor}}{{cursor}}", date, None).is_err());
    assert!(expand("{{clipboard}}", date, None).is_err());
    assert!(
        expand(
            "{{clipboard}}{{clipboard}}",
            date,
            Some(&"x".repeat(MAX_TEXT_BYTES))
        )
        .is_err()
    );
}

#[test]
fn cursor_validation_handles_exact_limit_and_line_endings() {
    let date = "2026-12-22 15:00:02";
    let source = format!("{{{{cursor}}}}{}", "好".repeat(256));
    assert_eq!(expand(&source, date, None).unwrap().1, 256);
    assert!(expand(&(source + "多"), date, None).is_err());
    assert_eq!(expand("前{{cursor}}后\r\n行", date, None).unwrap().1, 3);
    assert!(expand("{{cursor}}", date, None).is_err());
}

#[test]
fn expansion_preserves_unknown_tokens_and_rejects_invalid_results() {
    let date = "2026-12-22 15:00:02";
    assert_eq!(
        expand("{{unknown}} {{open", date, None).unwrap().0,
        "{{unknown}} {{open"
    );
    assert!(expand("has\0null", date, None).is_err());
    assert!(expand(&"x".repeat(MAX_TEXT_BYTES + 1), date, None).is_err());
    assert_eq!(
        expand("{{clipboard}}", date, Some("hello")).unwrap().0,
        "hello"
    );
}
