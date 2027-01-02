use crate::db::hex_color;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum KindFilter {
    Image,
    Text,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ContentFilter {
    Key,
    Link,
    Git,
    Ip,
    Cmd,
    Json,
    Path,
    Email,
    Color,
}

impl ContentFilter {
    /// Cheap SQL predicate that narrows candidate rows before exact Rust matching.
    /// Every row that satisfies `matches_content_filter` MUST satisfy this predicate.
    pub fn sql_prefilter(self) -> Option<&'static str> {
        match self {
            ContentFilter::Key => Some("size >= 11"),
            ContentFilter::Link => Some("(content LIKE '%://%' OR content LIKE '%www.%')"),
            ContentFilter::Git => Some("content LIKE '%git%'"),
            ContentFilter::Ip => Some("(content LIKE '%.%.%.%' OR content LIKE '%:%:%')"),
            ContentFilter::Cmd => None,
            ContentFilter::Json => Some(
                "size <= 524288 AND (ltrim(COALESCE(preview, ''), char(9, 10, 13, 32)) LIKE '{%' OR ltrim(COALESCE(preview, ''), char(9, 10, 13, 32)) LIKE '[%')",
            ),
            ContentFilter::Path => Some("(content LIKE '%\\%' OR content LIKE '%/%')"),
            ContentFilter::Email => Some("content LIKE '%@%.%'"),
            ContentFilter::Color => Some("size <= 128"),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DateBound {
    /// Local midnight shifted by `days` from today (`0` = today 00:00, `1` = tomorrow 00:00, `-1` = yesterday 00:00).
    RelativeDay(i32),
    /// Local midnight on `(year, month, day)`.
    LocalDate(i32, u8, u8),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct DateRange {
    /// Inclusive lower bound (`updated_at >= start`).
    pub start: Option<DateBound>,
    /// Exclusive upper bound (`updated_at < end`).
    pub end: Option<DateBound>,
}

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub enum Sort {
    #[default]
    Recent,
    Frequent,
    Oldest,
    Largest,
}

#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct ParsedQuery<'a> {
    pub kind: Option<KindFilter>,
    /// True when mutually exclusive filters are combined (e.g. `/img /text` or `/fav /unfav`).
    pub impossible: bool,
    pub pinned_only: bool,
    pub template_only: bool,
    pub note_only: bool,
    pub ocr_only: bool,
    pub app: Option<&'a str>,
    pub sort: Sort,
    pub favorite: Option<bool>,
    pub grouped: Option<bool>,
    pub larger_than: Option<i64>,
    pub smaller_than: Option<i64>,
    /// True when a clean action (`clean` or `/clean`) follows at least one filter command.
    pub clean: bool,
    pub content_filters: Vec<ContentFilter>,
    pub date_ranges: Vec<DateRange>,
    pub keyword: &'a str,
}

impl ParsedQuery<'_> {
    pub fn has_filter(&self) -> bool {
        self.kind.is_some()
            || self.pinned_only
            || self.template_only
            || self.note_only
            || self.app.is_some()
            || self.favorite.is_some()
            || self.grouped.is_some()
            || self.larger_than.is_some()
            || self.smaller_than.is_some()
            || !self.content_filters.is_empty()
            || !self.date_ranges.is_empty()
    }

    fn set_kind(&mut self, next: KindFilter) {
        if let Some(existing) = self.kind {
            if existing != next {
                self.impossible = true;
            }
        } else {
            self.kind = Some(next);
        }
    }

    fn add_content_filter(&mut self, filter: ContentFilter) {
        self.set_kind(KindFilter::Text);
        if !self.content_filters.contains(&filter) {
            self.content_filters.push(filter);
        }
    }
}

enum Command {
    Kind(KindFilter),
    Pinned,
    Template,
    Note,
    Ocr,
    Favorite(bool),
    Grouped(bool),
    App,
    Order(Sort),
    LargerThan(i64),
    SmallerThan(i64),
    Clean,
    Content(ContentFilter),
    Date(DateRange),
}

fn split_last_whitespace_token(s: &str) -> Option<(&str, &str)> {
    let trimmed = s.trim_end();
    let idx = trimmed.rfind(char::is_whitespace)?;
    let last = trimmed[idx..].trim_start();
    let before = trimmed[..idx].trim_end();
    Some((before, last))
}

/// Parses leading `/command` filters, date/date-range tokens, optional `clean` action, and trailing
/// search keyword.
///
/// - Multiple commands can be stacked: `/fav /link github`, `/2026-01to2026-12 /key sk-ant`.
/// - Trailing `clean` or `/clean` after at least one filter marks a bulk-clean preview/action
///   (e.g. `/img clean`, `/link /clean`, `/7d /img 截图 clean`).
/// - Unrecognized `/...` tokens (such as `/api/v1/users` or `/home/file`) fall back to normal substring search.
/// - Prefixing with `//` escapes literal slash search (`//img` searches literally for `/img`).
pub fn parse_query(raw: &str) -> ParsedQuery<'_> {
    if raw.is_empty() {
        return ParsedQuery::default();
    }

    let trimmed_start = raw.trim_start();
    if trimmed_start.starts_with("//") {
        return ParsedQuery {
            keyword: &trimmed_start[1..],
            ..Default::default()
        };
    }

    let mut parsed = ParsedQuery::default();
    let mut rest = raw;
    let mut matched_any = false;
    let mut clean_requested = false;

    loop {
        let probe = rest.trim_start();
        if !probe.starts_with('/') {
            break;
        }
        if matched_any && probe.starts_with("//") {
            parsed.keyword = &probe[1..];
            return parsed;
        }
        let token_end = probe.find(char::is_whitespace).unwrap_or(probe.len());
        let token = &probe[..token_end];
        let Some(cmd) = parse_command_token(token) else {
            break;
        };
        match cmd {
            Command::Kind(kind) => parsed.set_kind(kind),
            Command::App => {
                let name = &token[5..];
                if parsed
                    .app
                    .is_some_and(|previous| !previous.eq_ignore_ascii_case(name))
                {
                    parsed.impossible = true;
                }
                parsed.app = Some(name);
            }
            Command::Order(order) => parsed.sort = order,
            Command::Template => parsed.template_only = true,
            Command::Note => {
                parsed.note_only = true;
                parsed.impossible |= parsed.ocr_only;
            }
            Command::Ocr => {
                parsed.set_kind(KindFilter::Image);
                parsed.ocr_only = true;
                parsed.impossible |= parsed.note_only;
            }
            Command::Pinned => parsed.pinned_only = true,
            Command::Favorite(value) => {
                parsed.impossible |= parsed
                    .favorite
                    .replace(value)
                    .is_some_and(|old| old != value);
            }
            Command::Grouped(value) => {
                parsed.impossible |= parsed
                    .grouped
                    .replace(value)
                    .is_some_and(|old| old != value);
            }
            Command::LargerThan(bytes) => parsed.larger_than = parsed.larger_than.max(Some(bytes)),
            Command::SmallerThan(bytes) => {
                parsed.smaller_than = Some(parsed.smaller_than.unwrap_or(i64::MAX).min(bytes));
            }
            Command::Clean => {
                if !matched_any {
                    break;
                }
                clean_requested = true;
            }
            Command::Content(filter) => parsed.add_content_filter(filter),
            Command::Date(range) => parsed.date_ranges.push(range),
        }
        matched_any = true;
        rest = &probe[token_end..];
    }

    let mut keyword = if matched_any { rest.trim_start() } else { raw };
    if matched_any && !clean_requested {
        let kw_trimmed = keyword.trim_end();
        if kw_trimmed.eq_ignore_ascii_case("clean") {
            clean_requested = true;
            keyword = "";
        } else if let Some((before, last)) = split_last_whitespace_token(kw_trimmed)
            && (last.eq_ignore_ascii_case("clean") || last.eq_ignore_ascii_case("/clean"))
        {
            clean_requested = true;
            keyword = before;
        }
    }

    parsed.clean = clean_requested && parsed.has_filter();
    parsed.keyword = keyword;
    parsed
}

fn parse_command_token(token: &str) -> Option<Command> {
    let body = token.strip_prefix('/')?;
    if body.is_empty() || body.contains('/') {
        return None;
    }
    let lower = body.to_ascii_lowercase();
    match lower.as_str() {
        "img" | "image" => Some(Command::Kind(KindFilter::Image)),
        "text" | "txt" => Some(Command::Kind(KindFilter::Text)),
        "freq" => Some(Command::Order(Sort::Frequent)),
        "old" => Some(Command::Order(Sort::Oldest)),
        "large" => Some(Command::Order(Sort::Largest)),
        _ if lower.starts_with("app:") && lower.len() > 4 => Some(Command::App),
        "template" => Some(Command::Template),
        "note" => Some(Command::Note),
        "ocr" => Some(Command::Ocr),
        "pin" => Some(Command::Pinned),
        "fav" | "star" | "favorite" => Some(Command::Favorite(true)),
        "unfav" | "unfavorite" => Some(Command::Favorite(false)),
        "grouped" | "group" => Some(Command::Grouped(true)),
        "ungrouped" | "ungroup" => Some(Command::Grouped(false)),
        "clean" => Some(Command::Clean),
        "key" | "token" | "secret" => Some(Command::Content(ContentFilter::Key)),
        "link" | "url" => Some(Command::Content(ContentFilter::Link)),
        "git" => Some(Command::Content(ContentFilter::Git)),
        "ip" => Some(Command::Content(ContentFilter::Ip)),
        "cmd" | "sh" => Some(Command::Content(ContentFilter::Cmd)),
        "json" => Some(Command::Content(ContentFilter::Json)),
        "path" => Some(Command::Content(ContentFilter::Path)),
        "email" => Some(Command::Content(ContentFilter::Email)),
        "color" | "hex" => Some(Command::Content(ContentFilter::Color)),
        "today" | "td" => Some(Command::Date(DateRange {
            start: Some(DateBound::RelativeDay(0)),
            end: Some(DateBound::RelativeDay(1)),
        })),
        "yesterday" | "yestoday" | "yd" => Some(Command::Date(DateRange {
            start: Some(DateBound::RelativeDay(-1)),
            end: Some(DateBound::RelativeDay(0)),
        })),
        "week" | "7d" => Some(Command::Date(DateRange {
            start: Some(DateBound::RelativeDay(-6)),
            end: Some(DateBound::RelativeDay(1)),
        })),
        "month" | "30d" => Some(Command::Date(DateRange {
            start: Some(DateBound::RelativeDay(-29)),
            end: Some(DateBound::RelativeDay(1)),
        })),
        _ if lower.starts_with("size>") => parse_size(&lower[5..]).map(Command::LargerThan),
        _ if lower.starts_with("size<") => parse_size(&lower[5..]).map(Command::SmallerThan),
        _ => parse_dynamic_date(&lower).map(Command::Date),
    }
}

fn parse_size(value: &str) -> Option<i64> {
    let (digits, unit) = value.split_at(value.bytes().take_while(u8::is_ascii_digit).count());
    let multiplier = match unit {
        "" | "b" => 1,
        "kb" | "kib" => 1024,
        "mb" | "mib" => 1024 * 1024,
        "gb" | "gib" => 1024 * 1024 * 1024,
        _ => return None,
    };
    digits
        .parse::<i64>()
        .ok()?
        .checked_mul(multiplier)
        .filter(|&bytes| bytes <= 9_007_199_254_740_991)
}

fn parse_dynamic_date(lower: &str) -> Option<DateRange> {
    // Relative N-day window: `/3d`, `/14d`, `/90d`.
    if let Some(digits) = lower.strip_suffix('d')
        && !digits.is_empty()
        && digits.bytes().all(|b| b.is_ascii_digit())
    {
        let days: i32 = digits.parse().ok()?;
        if (1..=3650).contains(&days) {
            return Some(DateRange {
                start: Some(DateBound::RelativeDay(-(days - 1))),
                end: Some(DateBound::RelativeDay(1)),
            });
        }
        return None;
    }

    // Date range using `..` or `to`: e.g. `2026-01to2026-12`, `2026-01-01..2026-01-31`, `2026-01to`, `to2026-06`.
    if let Some((left, right)) = split_date_range(lower) {
        if left.is_empty() && right.is_empty() {
            return None;
        }
        let start = if left.is_empty() {
            None
        } else {
            Some(parse_date_atom(left)?.0)
        };
        let end = if right.is_empty() {
            None
        } else {
            Some(parse_date_atom(right)?.1)
        };
        return Some(DateRange { start, end });
    }

    // Single calendar year, month, or date: `2026`, `2026-01`, `2026-01-15`.
    let (start, end) = parse_date_atom(lower)?;
    Some(DateRange {
        start: Some(start),
        end: Some(end),
    })
}

fn split_date_range(s: &str) -> Option<(&str, &str)> {
    if let Some((left, right)) = s.split_once("..") {
        return (!right.contains("..")).then_some((left, right));
    }
    if let Some(rest) = s.strip_prefix("todayto") {
        return (!rest.contains("to") || matches!(rest, "today" | "yestoday"))
            .then_some(("today", rest));
    }
    if let Some(rest) = s.strip_prefix("yestodayto") {
        return (!rest.contains("to") || matches!(rest, "today" | "yestoday"))
            .then_some(("yestoday", rest));
    }
    if let Some((left, right)) = s.split_once("to") {
        if left.is_empty() && s == "today" {
            return None;
        }
        if right.is_empty() && s == "to" {
            return None;
        }
        if !right.contains("to") || matches!(right, "today" | "yestoday") {
            return Some((left, right));
        }
    }
    None
}

fn local_date(year: i32, month: u8, day: u8) -> DateBound {
    DateBound::LocalDate(year, month, day)
}

/// Parses a single date atom and returns `(inclusive_start, exclusive_end)`.
fn parse_date_atom(s: &str) -> Option<(DateBound, DateBound)> {
    match s {
        "today" | "td" => return Some((DateBound::RelativeDay(0), DateBound::RelativeDay(1))),
        "yesterday" | "yestoday" | "yd" => {
            return Some((DateBound::RelativeDay(-1), DateBound::RelativeDay(0)));
        }
        _ => {}
    }

    let mut parts = s.split('-');
    let year_str = parts.next()?;
    if year_str.len() != 4 || !year_str.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let year: i32 = year_str.parse().ok()?;
    if !(1970..=2100).contains(&year) {
        return None;
    }

    let Some(month_str) = parts.next() else {
        return Some((local_date(year, 1, 1), local_date(year + 1, 1, 1)));
    };

    if !(1..=2).contains(&month_str.len()) || !month_str.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let month: u8 = month_str.parse().ok()?;
    if !(1..=12).contains(&month) {
        return None;
    }

    let Some(day_str) = parts.next() else {
        let (ny, nm) = if month == 12 {
            (year + 1, 1)
        } else {
            (year, month + 1)
        };
        return Some((local_date(year, month, 1), local_date(ny, nm, 1)));
    };

    if parts.next().is_some()
        || !(1..=2).contains(&day_str.len())
        || !day_str.bytes().all(|b| b.is_ascii_digit())
    {
        return None;
    }
    let day: u8 = day_str.parse().ok()?;
    let max_day = days_in_month(year, month);
    if !(1..=max_day).contains(&day) {
        return None;
    }
    let (ny, nm, nd) = if day < max_day {
        (year, month, day + 1)
    } else if month < 12 {
        (year, month + 1, 1)
    } else {
        (year + 1, 1, 1)
    };
    Some((local_date(year, month, day), local_date(ny, nm, nd)))
}

fn days_in_month(year: i32, month: u8) -> u8 {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 => {
            if (year % 4 == 0 && year % 100 != 0) || year % 400 == 0 {
                29
            } else {
                28
            }
        }
        _ => 0,
    }
}

pub fn matches_content_filter(filter: ContentFilter, content: &str) -> bool {
    match filter {
        ContentFilter::Key => matches_key(content),
        ContentFilter::Link => matches_link(content),
        ContentFilter::Git => matches_git(content),
        ContentFilter::Ip => matches_ip(content),
        ContentFilter::Cmd => matches_cmd(content),
        ContentFilter::Json => matches_json(content),
        ContentFilter::Path => matches_path(content),
        ContentFilter::Email => matches_email(content),
        ContentFilter::Color => matches_color(content),
    }
}

fn is_token_char(b: u8) -> bool {
    b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-')
}

fn has_token_left_boundary(bytes: &[u8], i: usize) -> bool {
    i == 0 || !is_token_char(bytes[i - 1])
}

fn has_token_tail(bytes: &[u8], start: usize, min_len: usize) -> bool {
    let mut len = 0usize;
    let mut has_alnum = false;
    while start + len < bytes.len() && is_token_char(bytes[start + len]) {
        has_alnum |= bytes[start + len].is_ascii_alphanumeric();
        len += 1;
    }
    len >= min_len && has_alnum
}

fn has_base64_tail(bytes: &[u8], start: usize, min_len: usize) -> bool {
    let mut i = start;
    while i < bytes.len() && matches!(bytes[i], b' ' | b'\t') {
        i += 1;
    }
    let mut len = 0usize;
    while i + len < bytes.len()
        && (bytes[i + len].is_ascii_alphanumeric() || b"+/=-_.~".contains(&bytes[i + len]))
    {
        len += 1;
    }
    len >= min_len
}

fn is_b64url(b: u8) -> bool {
    b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_')
}

fn is_jwt_at(bytes: &[u8], start: usize) -> bool {
    let rest = &bytes[start..];
    if !rest.starts_with(b"eyJ") {
        return false;
    }
    let mut idx = 0usize;
    let mut seg1 = 0usize;
    while idx < rest.len() && is_b64url(rest[idx]) {
        idx += 1;
        seg1 += 1;
    }
    if seg1 < 10 || idx >= rest.len() || rest[idx] != b'.' {
        return false;
    }
    idx += 1;
    let mut seg2 = 0usize;
    while idx < rest.len() && is_b64url(rest[idx]) {
        idx += 1;
        seg2 += 1;
    }
    if seg2 < 10 || idx >= rest.len() || rest[idx] != b'.' {
        return false;
    }
    idx += 1;
    let mut seg3 = 0usize;
    while idx < rest.len() && is_b64url(rest[idx]) {
        idx += 1;
        seg3 += 1;
    }
    seg3 >= 10
}

fn starts_with_ignore_ascii_case(bytes: &[u8], prefix: &[u8]) -> bool {
    bytes.len() >= prefix.len() && bytes[..prefix.len()].eq_ignore_ascii_case(prefix)
}

/// Heuristics for list previews and optional local capture restrictions.
pub fn sensitive(text: &str) -> bool {
    let text = text.trim();
    if matches_key(text) || text.contains("验证码") || text.contains("动态密码") {
        return true;
    }
    if (4..=8).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_digit()) {
        return true;
    }
    let mut digits = 0;
    for byte in text.bytes().chain([0]) {
        match byte {
            b'0'..=b'9' => digits += 1,
            b' ' | b'-' => continue,
            _ if digits == 11 || (13..=19).contains(&digits) => return true,
            _ => digits = 0,
        }
    }
    false
}

fn matches_key(text: &str) -> bool {
    if text.contains("-----BEGIN ") && text.contains("PRIVATE KEY-----") {
        return true;
    }
    let bytes = text.as_bytes();
    for (i, &b) in bytes.iter().enumerate() {
        if !has_token_left_boundary(bytes, i) {
            continue;
        }
        let rest = &bytes[i..];
        match b {
            b's' => {
                if rest.starts_with(b"sk-") && has_token_tail(bytes, i + 3, 8) {
                    return true;
                }
                if (rest.starts_with(b"sk_live_") || rest.starts_with(b"sk_test_"))
                    && has_token_tail(bytes, i + 8, 12)
                {
                    return true;
                }
                if rest.starts_with(b"ssh-ed25519 ") && has_base64_tail(bytes, i + 12, 32) {
                    return true;
                }
                if rest.starts_with(b"ssh-rsa ") && has_base64_tail(bytes, i + 8, 32) {
                    return true;
                }
            }
            b'p' => {
                if (rest.starts_with(b"pk_live_") || rest.starts_with(b"pk_test_"))
                    && has_token_tail(bytes, i + 8, 12)
                {
                    return true;
                }
                if (rest.starts_with(b"pypi-") || rest.starts_with(b"pplx-"))
                    && has_token_tail(bytes, i + 5, 20)
                {
                    return true;
                }
            }
            b'r' => {
                if (rest.starts_with(b"rk_live_") || rest.starts_with(b"rk_test_"))
                    && has_token_tail(bytes, i + 8, 12)
                {
                    return true;
                }
            }
            b'g' => {
                if rest.starts_with(b"github_pat_") && has_token_tail(bytes, i + 11, 16) {
                    return true;
                }
                if (rest.starts_with(b"ghp_")
                    || rest.starts_with(b"gho_")
                    || rest.starts_with(b"ghu_")
                    || rest.starts_with(b"ghs_")
                    || rest.starts_with(b"ghr_"))
                    && has_token_tail(bytes, i + 4, 16)
                {
                    return true;
                }
                if rest.starts_with(b"glpat-") && has_token_tail(bytes, i + 6, 16) {
                    return true;
                }
                if rest.starts_with(b"gsk_") && has_token_tail(bytes, i + 4, 20) {
                    return true;
                }
            }
            b'A' => {
                if (rest.starts_with(b"AKIA") || rest.starts_with(b"ASIA"))
                    && rest.len() >= 20
                    && rest[4..20]
                        .iter()
                        .all(|b| b.is_ascii_uppercase() || b.is_ascii_digit())
                    && (rest.len() == 20 || !is_token_char(rest[20]))
                {
                    return true;
                }
                if rest.starts_with(b"AIza") && has_token_tail(bytes, i + 4, 20) {
                    return true;
                }
            }
            b'x' => {
                if (rest.starts_with(b"xoxb-")
                    || rest.starts_with(b"xoxp-")
                    || rest.starts_with(b"xoxa-")
                    || rest.starts_with(b"xoxr-"))
                    && has_token_tail(bytes, i + 5, 16)
                {
                    return true;
                }
            }
            b'h' => {
                if rest.starts_with(b"hf_") && has_token_tail(bytes, i + 3, 16) {
                    return true;
                }
            }
            b'n' => {
                if rest.starts_with(b"npm_") && has_token_tail(bytes, i + 4, 20) {
                    return true;
                }
            }
            b't' => {
                if rest.starts_with(b"tvly-") && has_token_tail(bytes, i + 5, 16) {
                    return true;
                }
            }
            b'b' | b'B' => {
                if starts_with_ignore_ascii_case(rest, b"bearer")
                    && rest.get(6).is_some_and(|c| matches!(c, b' ' | b'\t'))
                    && has_base64_tail(bytes, i + 7, 20)
                {
                    return true;
                }
            }
            b'e' => {
                if is_jwt_at(bytes, i) {
                    return true;
                }
                if rest.starts_with(b"ecdsa-sha2-")
                    && let Some(space) = rest.iter().position(|&b| b == b' ')
                    && has_base64_tail(bytes, i + space + 1, 32)
                {
                    return true;
                }
            }
            _ => {}
        }
    }
    false
}

fn is_url_host_terminator(b: u8) -> bool {
    b.is_ascii_whitespace() || b"/?#\"'<>)]},;".contains(&b)
}

fn valid_url_authority(authority: &[u8]) -> bool {
    if authority.is_empty() {
        return false;
    }
    let host_port = match authority.iter().rposition(|&b| b == b'@') {
        Some(pos) => &authority[pos + 1..],
        None => authority,
    };
    if host_port.is_empty() {
        return false;
    }
    if host_port.starts_with(b"[") {
        return host_port.contains(&b']');
    }
    let host = match host_port.iter().position(|&b| b == b':') {
        Some(pos) => &host_port[..pos],
        None => host_port,
    };
    if host.is_empty() || !host[0].is_ascii_alphanumeric() {
        return false;
    }
    if host.eq_ignore_ascii_case(b"localhost") {
        return true;
    }
    if let Some(dot) = host.iter().rposition(|&b| b == b'.') {
        let tld = &host[dot + 1..];
        let before = &host[..dot];
        return !before.is_empty()
            && !tld.is_empty()
            && host
                .iter()
                .all(|&b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'-' | b'_'));
    }
    // Allow internal hostnames with explicit port (e.g. `http://nas:8080`).
    host_port.contains(&b':')
}

const URL_SCHEMES: &[&[u8]] = &[b"https://", b"http://", b"wss://", b"ftp://", b"ws://"];

fn url_scheme_len(rest: &[u8]) -> Option<usize> {
    for &scheme in URL_SCHEMES {
        if rest.len() > scheme.len() && rest[..scheme.len()].eq_ignore_ascii_case(scheme) {
            return Some(scheme.len());
        }
    }
    None
}

fn matches_link(text: &str) -> bool {
    let bytes = text.as_bytes();
    for i in 0..bytes.len() {
        let rest = &bytes[i..];
        let scheme_len = url_scheme_len(rest);
        let left_ok = i == 0 || !bytes[i - 1].is_ascii_alphanumeric();
        if let Some(len) = scheme_len
            && left_ok
        {
            let after = &rest[len..];
            let end = after.iter().position(|&b| is_url_host_terminator(b));
            let host = &after[..end.unwrap_or(after.len())];
            if valid_url_authority(host) {
                return true;
            }
        }
        let www_left = left_ok && (i == 0 || bytes[i - 1] != b'.');
        if rest.len() > 7 && rest[..4].eq_ignore_ascii_case(b"www.") && www_left {
            let after = &rest[4..];
            let end = after.iter().position(|&b| is_url_host_terminator(b));
            let host = &after[..end.unwrap_or(after.len())];
            if let Some(dot) = host.iter().rposition(|&b| b == b'.') {
                let label = &host[..dot];
                let tld = &host[dot + 1..];
                if !label.is_empty()
                    && tld.len() >= 2
                    && tld.iter().all(|b| b.is_ascii_alphabetic())
                {
                    return true;
                }
            }
        }
    }
    false
}

const GIT_SUBCOMMANDS: &[&str] = &[
    "add",
    "am",
    "apply",
    "archive",
    "bisect",
    "blame",
    "branch",
    "bundle",
    "checkout",
    "cherry-pick",
    "clean",
    "clone",
    "commit",
    "config",
    "describe",
    "diff",
    "fetch",
    "format-patch",
    "gc",
    "grep",
    "init",
    "log",
    "ls-files",
    "ls-remote",
    "merge",
    "mv",
    "notes",
    "pull",
    "push",
    "rebase",
    "reflog",
    "remote",
    "reset",
    "restore",
    "revert",
    "rev-parse",
    "rm",
    "shortlog",
    "show",
    "sparse-checkout",
    "stash",
    "status",
    "submodule",
    "switch",
    "tag",
    "worktree",
];

fn strip_shell_prompt(mut s: &str) -> &str {
    s = s.trim_start();
    for prefix in ["PS> ", "$ ", "> ", "# "] {
        if let Some(rest) = s.strip_prefix(prefix) {
            return rest.trim_start();
        }
    }
    s
}

fn is_git_command_segment(segment: &str) -> bool {
    let seg = strip_shell_prompt(segment);
    let Some(after_git) = seg.strip_prefix("git") else {
        return false;
    };
    if !after_git.starts_with([' ', '\t']) {
        return false;
    }
    let mut tokens = after_git.split_whitespace();
    for _ in 0..6 {
        let Some(tok) = tokens.next() else {
            return false;
        };
        if matches!(tok, "-C" | "-c" | "--git-dir" | "--work-tree") {
            let _ = tokens.next();
            continue;
        }
        if tok.starts_with("--git-dir=")
            || tok.starts_with("--work-tree=")
            || matches!(tok, "--no-pager" | "-p" | "--paginate")
        {
            continue;
        }
        if matches!(tok, "--version" | "-v" | "--help") {
            return true;
        }
        return GIT_SUBCOMMANDS.contains(&tok);
    }
    false
}

fn matches_git_ssh_scp(text: &str) -> bool {
    let bytes = text.as_bytes();
    for i in 0..bytes.len() {
        if bytes[i..].starts_with(b"git@") && (i == 0 || !bytes[i - 1].is_ascii_alphanumeric()) {
            let after = &bytes[i + 4..];
            let end = after
                .iter()
                .position(|b| b.is_ascii_whitespace() || matches!(b, b'"' | b'\'' | b')' | b'>'))
                .unwrap_or(after.len());
            let target = &after[..end];
            if let Some(colon) = target.iter().position(|&b| b == b':') {
                let host = &target[..colon];
                let path = &target[colon + 1..];
                if !host.is_empty()
                    && !path.is_empty()
                    && host
                        .iter()
                        .all(|&b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'-' | b'_'))
                {
                    return true;
                }
            }
        }
    }
    false
}

fn is_quote_or_punct(c: char) -> bool {
    "\"'()[]<>,;".contains(c)
}

fn contains_ignore_ascii_case(haystack: &[u8], needle: &[u8]) -> bool {
    haystack
        .windows(needle.len())
        .any(|w| w.eq_ignore_ascii_case(needle))
}

fn matches_git(text: &str) -> bool {
    let bytes = text.as_bytes();
    if !contains_ignore_ascii_case(bytes, b"git") {
        return false;
    }
    if text.starts_with("diff --git ") || text.contains("\ndiff --git ") {
        return true;
    }
    if matches_git_ssh_scp(text) {
        return true;
    }
    if contains_ignore_ascii_case(bytes, b"ssh://git@") {
        return true;
    }
    for token in text.split_whitespace() {
        let clean = token.trim_matches(is_quote_or_punct);
        let clean_bytes = clean.as_bytes();
        if clean_bytes.len() > 11
            && clean_bytes[clean_bytes.len() - 4..].eq_ignore_ascii_case(b".git")
            && (starts_with_ignore_ascii_case(clean_bytes, b"https://")
                || starts_with_ignore_ascii_case(clean_bytes, b"http://")
                || starts_with_ignore_ascii_case(clean_bytes, b"git://")
                || starts_with_ignore_ascii_case(clean_bytes, b"ssh://"))
        {
            return true;
        }
    }
    for line in text.lines().take(40) {
        for part in line.split("&&") {
            for sub in part.split("||") {
                for seg in sub.split([';', '|']) {
                    if is_git_command_segment(seg) {
                        return true;
                    }
                }
            }
        }
    }
    false
}

fn parse_ipv4_octet(bytes: &[u8], start: usize) -> Option<usize> {
    if start >= bytes.len() || !bytes[start].is_ascii_digit() {
        return None;
    }
    let mut len = 0usize;
    let mut value = 0u16;
    while start + len < bytes.len() && bytes[start + len].is_ascii_digit() && len < 4 {
        value = value * 10 + u16::from(bytes[start + len] - b'0');
        len += 1;
    }
    if len > 3 || value > 255 || (len > 1 && bytes[start] == b'0') {
        return None;
    }
    Some(start + len)
}

fn is_ipv6_token(raw: &str) -> bool {
    let token = match raw.split_once('/') {
        Some((addr, prefix)) => {
            let digits_only = prefix.bytes().all(|b| b.is_ascii_digit());
            if prefix.is_empty() || prefix.len() > 3 || !digits_only {
                return false;
            }
            let bits: u16 = match prefix.parse() {
                Ok(v) => v,
                Err(_) => return false,
            };
            if bits > 128 {
                return false;
            }
            addr
        }
        None => raw,
    };
    if token.len() < 3 || !token.contains(':') || token.contains(":::") {
        return false;
    }
    if !token.bytes().all(|b| b.is_ascii_hexdigit() || b == b':') {
        return false;
    }
    let double_colons = token.matches("::").count();
    if double_colons > 1 {
        return false;
    }
    let colons = token.bytes().filter(|&b| b == b':').count();
    // Reject HH:MM:SS timestamps (2 colons without `::`).
    if double_colons == 0 && colons < 3 {
        return false;
    }
    if token.starts_with(':') && !token.starts_with("::") {
        return false;
    }
    if token.ends_with(':') && !token.ends_with("::") {
        return false;
    }
    let mut groups = 0usize;
    for part in token.split(':') {
        if part.len() > 4 {
            return false;
        }
        if !part.is_empty() {
            groups += 1;
        }
    }
    if double_colons == 0 {
        groups == 8
    } else {
        groups <= 7
    }
}

fn matches_ip(text: &str) -> bool {
    let bytes = text.as_bytes();
    for i in 0..bytes.len() {
        if !bytes[i].is_ascii_digit() {
            continue;
        }
        if i > 0 && (bytes[i - 1].is_ascii_alphanumeric() || bytes[i - 1] == b'.') {
            continue;
        }
        if let Some(p1) = parse_ipv4_octet(bytes, i)
            && p1 < bytes.len()
            && bytes[p1] == b'.'
            && let Some(p2) = parse_ipv4_octet(bytes, p1 + 1)
            && p2 < bytes.len()
            && bytes[p2] == b'.'
            && let Some(p3) = parse_ipv4_octet(bytes, p2 + 1)
            && p3 < bytes.len()
            && bytes[p3] == b'.'
            && let Some(p4) = parse_ipv4_octet(bytes, p3 + 1)
            && (p4 == bytes.len() || !(bytes[p4].is_ascii_alphanumeric() || bytes[p4] == b'.'))
        {
            return true;
        }
    }

    if text.contains(':') {
        for raw in text.split(is_ipv6_delimiter) {
            if is_ipv6_token(raw) {
                return true;
            }
        }
    }
    false
}

fn is_ipv6_delimiter(c: char) -> bool {
    c.is_whitespace() || "[]()\"',;<>".contains(c)
}

const UNAMBIGUOUS_CLI_TOOLS: &[&str] = &[
    "adb",
    "apt",
    "apt-get",
    "awk",
    "brew",
    "bun",
    "cargo",
    "choco",
    "chmod",
    "chown",
    "claude",
    "cmake",
    "codex",
    "conda",
    "curl",
    "deno",
    "dnf",
    "docker",
    "docker-compose",
    "fastboot",
    "ffmpeg",
    "gh",
    "gzip",
    "helm",
    "ifconfig",
    "journalctl",
    "kubectl",
    "mkdir",
    "netstat",
    "npm",
    "npx",
    "nslookup",
    "pacman",
    "paru",
    "pip",
    "pip3",
    "pkill",
    "pnpm",
    "podman",
    "powershell",
    "pwsh",
    "python3",
    "rg",
    "rsync",
    "rustc",
    "rustup",
    "scoop",
    "scp",
    "sed",
    "setx",
    "sftp",
    "ssh",
    "sudo",
    "systemctl",
    "tailscale",
    "tar",
    "tmux",
    "unzip",
    "uv",
    "wget",
    "winget",
    "wsl",
    "yarn",
    "yay",
];

fn is_cli_segment(segment: &str) -> bool {
    if is_git_command_segment(segment) {
        return true;
    }
    let seg = strip_shell_prompt(segment);
    let Some(space) = seg.find([' ', '\t']) else {
        return false;
    };
    let tool = &seg[..space];
    let args = seg[space..].trim_start();
    if args.is_empty() {
        return false;
    }
    if UNAMBIGUOUS_CLI_TOOLS.contains(&tool) {
        return true;
    }
    // Context-checked common commands to avoid matching English prose ("make a cake", "find the answer").
    match tool {
        "go" => {
            let sub = args.split_whitespace().next().unwrap_or("");
            matches!(
                sub,
                "run" | "build" | "test" | "mod" | "get" | "install" | "fmt" | "vet" | "env"
            )
        }
        "python" | "node" => {
            args.starts_with('-')
                || args.contains(".py")
                || args.contains(".js")
                || args.contains(".ts")
                || args.contains(".mjs")
                || args.starts_with("./")
        }
        "cd" | "rm" | "cp" | "mv" | "ls" | "cat" => has_cli_arg_shape(args),
        "grep" | "find" | "kill" | "ping" | "export" | "make" => has_cli_arg_shape(args),
        _ => false,
    }
}

fn has_cli_arg_shape(args: &str) -> bool {
    args.starts_with(['-', '/', '~', '.'])
        || args.contains("--")
        || args.contains('=')
        || args.contains('\\')
        || args.contains('/')
}

fn matches_cmd(text: &str) -> bool {
    for line in text.lines().take(24) {
        for part in line.split("&&") {
            for sub in part.split("||") {
                for seg in sub.split([';', '|']) {
                    if is_cli_segment(seg) {
                        return true;
                    }
                }
            }
        }
    }
    false
}

fn matches_json(text: &str) -> bool {
    if text.len() > 512 * 1024 {
        return false;
    }
    let trimmed = text.trim();
    if trimmed.len() < 2 {
        return false;
    }
    let container = (trimmed.starts_with('{') && trimmed.ends_with('}'))
        || (trimmed.starts_with('[') && trimmed.ends_with(']'));
    container && serde_json::from_str::<serde::de::IgnoredAny>(trimmed).is_ok()
}

fn is_path_delimiter(b: u8) -> bool {
    b.is_ascii_whitespace() || b"\"'()[]<>,;".contains(&b)
}

fn matches_path(text: &str) -> bool {
    let bytes = text.as_bytes();
    for i in 0..bytes.len() {
        // Windows drive path: `C:\...` or `C:/...`
        if i + 2 < bytes.len()
            && bytes[i].is_ascii_alphabetic()
            && bytes[i + 1] == b':'
            && matches!(bytes[i + 2], b'\\' | b'/')
            && (i == 0 || !(bytes[i - 1].is_ascii_alphanumeric() || bytes[i - 1] == b':'))
        {
            if bytes[i + 2] == b'\\' {
                return true;
            }
            if i + 3 < bytes.len() && bytes[i + 3] != b'/' && !is_path_delimiter(bytes[i + 3]) {
                return true;
            }
        }
        // Windows environment variable path: `%APPDATA%\...`
        let path_start = i == 0 || is_path_delimiter(bytes[i - 1]) || bytes[i - 1] == b'=';
        if bytes[i] == b'%' && path_start {
            let mut j = i + 1;
            while j < bytes.len() && (bytes[j].is_ascii_alphanumeric() || bytes[j] == b'_') {
                j += 1;
            }
            if j > i + 1 && j + 1 < bytes.len() && bytes[j] == b'%' && bytes[j + 1] == b'\\' {
                return true;
            }
        }
        // Windows UNC path: `\\server\share`
        if bytes[i..].starts_with(b"\\\\")
            && (i == 0 || bytes[i - 1] != b'\\')
            && i + 4 < bytes.len()
            && bytes[i + 2].is_ascii_alphanumeric()
        {
            let rest = &bytes[i + 2..];
            let end = rest.iter().position(|&b| is_path_delimiter(b));
            let slice = &rest[..end.unwrap_or(rest.len())];
            if let Some(sep) = slice.iter().position(|&b| b == b'\\')
                && sep > 0
                && sep + 1 < slice.len()
            {
                return true;
            }
        }
        // Unix home path: `~/...`
        if bytes[i..].starts_with(b"~/")
            && path_start
            && i + 2 < bytes.len()
            && !is_path_delimiter(bytes[i + 2])
        {
            return true;
        }
        // Unix absolute path: `/seg1/seg2...` (requires >= 2 segments).
        if bytes[i] == b'/' && path_start && i + 1 < bytes.len() && bytes[i + 1] != b'/' {
            let rest = &bytes[i..];
            let end = rest
                .iter()
                .position(|&b| is_path_delimiter(b))
                .unwrap_or(rest.len());
            if let Ok(candidate) = std::str::from_utf8(&rest[..end])
                && !candidate.contains("://")
            {
                let mut segs = candidate
                    .trim_matches('/')
                    .split('/')
                    .filter(|s| !s.is_empty());
                if let (Some(first), Some(_)) = (segs.next(), segs.next())
                    && first
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
                {
                    return true;
                }
            }
        }
    }
    false
}

fn is_email_local_char(b: u8) -> bool {
    b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'%' | b'+' | b'-')
}

fn is_email_domain_char(b: u8) -> bool {
    b.is_ascii_alphanumeric() || matches!(b, b'.' | b'-')
}

fn matches_email(text: &str) -> bool {
    let bytes = text.as_bytes();
    for (at, &b) in bytes.iter().enumerate() {
        if b != b'@' || at == 0 || at + 3 >= bytes.len() {
            continue;
        }
        let mut l = at;
        while l > 0 && is_email_local_char(bytes[l - 1]) {
            l -= 1;
        }
        let local = &bytes[l..at];
        if local.is_empty()
            || local.len() > 64
            || local[0] == b'.'
            || local[local.len() - 1] == b'.'
            || local.windows(2).any(|w| w == b"..")
        {
            continue;
        }
        if l > 0 && bytes[l - 1].is_ascii_alphanumeric() {
            continue;
        }
        let mut r = at + 1;
        while r < bytes.len() && is_email_domain_char(bytes[r]) {
            r += 1;
        }
        let domain = &bytes[at + 1..r];
        if domain.len() < 4
            || domain.len() > 253
            || !domain.contains(&b'.')
            || domain[0] == b'.'
            || domain[domain.len() - 1] == b'.'
            || domain.windows(2).any(|w| w == b"..")
        {
            continue;
        }
        // Exclude SSH Git URLs like `git@github.com:user/repo.git`.
        if r < bytes.len()
            && bytes[r] == b':'
            && r + 1 < bytes.len()
            && !bytes[r + 1].is_ascii_whitespace()
        {
            continue;
        }
        if r < bytes.len() && bytes[r].is_ascii_alphanumeric() {
            continue;
        }
        let Ok(domain_str) = std::str::from_utf8(domain) else {
            continue;
        };
        let mut count = 0usize;
        let mut valid_labels = true;
        let mut last_label = "";
        for lbl in domain_str.split('.') {
            if lbl.is_empty() || lbl.len() > 63 || lbl.starts_with('-') || lbl.ends_with('-') {
                valid_labels = false;
                break;
            }
            count += 1;
            last_label = lbl;
        }
        if valid_labels
            && count >= 2
            && (2..=24).contains(&last_label.len())
            && last_label.bytes().all(|c| c.is_ascii_alphabetic())
        {
            return true;
        }
    }
    false
}

fn matches_color(text: &str) -> bool {
    if hex_color(text).is_some() {
        return true;
    }
    let trimmed = text.trim();
    if trimmed.len() < 9 || trimmed.len() > 64 || !trimmed.ends_with(')') {
        return false;
    }
    let lower = trimmed.to_ascii_lowercase();
    let inner = lower
        .strip_prefix("rgba(")
        .or_else(|| lower.strip_prefix("rgb("))
        .or_else(|| lower.strip_prefix("hsla("))
        .or_else(|| lower.strip_prefix("hsl("))
        .and_then(|s| s.strip_suffix(')'));
    inner.is_some_and(|raw| {
        let inner = raw.trim();
        !inner.is_empty()
            && inner.bytes().any(|b| b.is_ascii_digit())
            && (inner.contains(',') || inner.contains(' '))
            && inner
                .bytes()
                .all(|b| b.is_ascii_digit() || b"., \t%/+-degratun".contains(&b))
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_commands_aliases_combinations_and_escapes() {
        let p = parse_query("/img");
        assert_eq!(p.kind, Some(KindFilter::Image));
        assert_eq!(p.keyword, "");

        let p = parse_query("/IMG 截图");
        assert_eq!(p.kind, Some(KindFilter::Image));
        assert_eq!(p.keyword, "截图");

        let p = parse_query("/fav /link github.com");
        assert_eq!(p.favorite, Some(true));
        assert_eq!(p.content_filters, vec![ContentFilter::Link]);
        assert_eq!(p.keyword, "github.com");

        let p = parse_query("/img /link");
        assert!(p.impossible);

        // Unrecognized slash tokens fall back to literal search.
        let p = parse_query("/api/v1/key");
        assert!(p.kind.is_none());
        assert!(p.content_filters.is_empty());
        assert_eq!(p.keyword, "/api/v1/key");

        let p = parse_query("/unknown foo");
        assert!(p.content_filters.is_empty());
        assert_eq!(p.keyword, "/unknown foo");

        // Double slash escapes command parsing.
        let p = parse_query("//img");
        assert!(p.kind.is_none());
        assert_eq!(p.keyword, "/img");

        let p = parse_query("/today //key");
        assert_eq!(p.date_ranges.len(), 1);
        assert!(p.content_filters.is_empty());
        assert_eq!(p.keyword, "/key");
    }

    #[test]
    fn parses_relative_and_absolute_date_ranges() {
        let p = parse_query("/today hello");
        assert_eq!(
            p.date_ranges,
            vec![DateRange {
                start: Some(DateBound::RelativeDay(0)),
                end: Some(DateBound::RelativeDay(1)),
            }]
        );
        assert_eq!(p.keyword, "hello");

        // Typo-tolerant `/yestoday` alias works identically to `/yesterday`.
        assert_eq!(parse_query("/yestoday"), parse_query("/yesterday"));

        let p = parse_query("/14d /link");
        assert_eq!(
            p.date_ranges,
            vec![DateRange {
                start: Some(DateBound::RelativeDay(-13)),
                end: Some(DateBound::RelativeDay(1)),
            }]
        );
        assert_eq!(p.content_filters, vec![ContentFilter::Link]);

        let p = parse_query("/2026-01to2026-12 发票");
        assert_eq!(
            p.date_ranges,
            vec![DateRange {
                start: Some(local_date(2026, 1, 1)),
                end: Some(local_date(2027, 1, 1)),
            }]
        );
        assert_eq!(p.keyword, "发票");

        let p = parse_query("/2026-01-15..2026-01-20");
        assert_eq!(
            p.date_ranges,
            vec![DateRange {
                start: Some(local_date(2026, 1, 15)),
                end: Some(local_date(2026, 1, 21)),
            }]
        );

        let p = parse_query("/2026-01to");
        assert_eq!(
            p.date_ranges,
            vec![DateRange {
                start: Some(local_date(2026, 1, 1)),
                end: None,
            }]
        );

        let p = parse_query("/to2026-06");
        assert_eq!(
            p.date_ranges,
            vec![DateRange {
                start: None,
                end: Some(local_date(2026, 7, 1)),
            }]
        );

        // Invalid calendar date falls back to normal search.
        let p = parse_query("/2026-02-29");
        assert!(p.date_ranges.is_empty());
        assert_eq!(p.keyword, "/2026-02-29");

        // Leap year date is accepted.
        let p = parse_query("/2024-02-29");
        assert_eq!(
            p.date_ranges,
            vec![DateRange {
                start: Some(local_date(2024, 2, 29)),
                end: Some(local_date(2024, 3, 1)),
            }]
        );
    }

    #[test]
    fn matches_keys_without_false_positives() {
        let samples = [
            concat!("sk-", "1234567890abcdef"),
            concat!("OPENAI_API_KEY=", "sk-proj-", "abcDEF1234567890"),
            concat!("sk-ant-", "api03-abcdef1234567890"),
            concat!("ghp_", "1234567890abcdef1234567890"),
            concat!("AKIA", "1234567890ABCDEF"),
            concat!(
                "Authorization: Bearer ",
                "eyJhbGciOiJIUz.eyJzdWIiOiIxIn.sig1234567890"
            ),
            concat!("-----BEGIN ", "OPENSSH PRIVATE KEY-----\n..."),
            concat!(
                "ssh-ed25519 ",
                "AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl",
                " user@host"
            ),
        ];
        for valid in samples {
            assert!(
                matches_content_filter(ContentFilter::Key, valid),
                "expected key match: {valid}"
            );
        }
        for invalid in [
            "task-1234567890abcdef",
            "disk-0123456789abcdef",
            "desk-manager-12345678",
            "sk-short",
            "sk---------",
            "AKIA1234",
            "plain normal text",
        ] {
            assert!(
                !matches_content_filter(ContentFilter::Key, invalid),
                "unexpected key match: {invalid}"
            );
        }
    }

    #[test]
    fn matches_links_git_ip_cmd_json_path_email_color() {
        use ContentFilter::*;
        let ok = |f, s| assert!(matches_content_filter(f, s));
        let no = |f, s| assert!(!matches_content_filter(f, s));

        ok(Link, "check https://github.com/BevalZ/clipkeep");
        ok(Link, "http://localhost:1420/");
        ok(Link, "www.example.com/docs");
        no(Link, "http:// invalid");

        ok(Git, "git checkout -b feat/search");
        ok(Git, "cd repo && git pull --rebase");
        ok(Git, "git@github.com:BevalZ/clipkeep.git");
        ok(Git, "https://github.com/BevalZ/clipkeep.git");
        ok(Git, "diff --git a/foo b/foo");
        no(Git, "digital marketing");

        ok(Ip, "192.168.1.100:45788");
        ok(Ip, "100.64.0.12");
        ok(Ip, "fe80::1");
        no(Ip, "v1.2.3.4");
        no(Ip, "12:34:56");
        no(Ip, "999.1.2.3");

        ok(Cmd, "docker compose up -d");
        ok(Cmd, "$ cargo test --locked");
        ok(Cmd, "curl -s https://example.com");
        no(Cmd, "make a cake today");
        no(Cmd, "find the right answer");

        ok(Json, r#"{"a": 1, "b": [true]}"#);
        ok(Json, "[1, 2, 3]");
        no(Json, "{not json}");

        ok(Path, r"C:\Users\alice\Desktop\a.png");
        ok(Path, r"%APPDATA%\com.clipkeep.clipboard");
        ok(Path, "/home/hyden/orca/clipkeep");
        ok(Path, "~/.config/clipkeep");
        no(Path, "/img");
        no(Path, "yes/no");

        ok(Email, "contact alice@example.com for info");
        no(Email, "git@github.com:BevalZ/clipkeep.git");

        ok(Color, "#2563eb");
        ok(Color, "rgba(37, 99, 235, 0.5)");
        no(Color, "color is #2563eb");
    }

    #[test]
    fn parses_clean_action_only_after_filter() {
        let q = parse_query("/img clean");
        assert_eq!(q.kind, Some(KindFilter::Image));
        assert!(q.clean);
        assert_eq!(q.keyword, "");

        let q = parse_query("/img /clean");
        assert_eq!(q.kind, Some(KindFilter::Image));
        assert!(q.clean);
        assert_eq!(q.keyword, "");

        let q = parse_query("/7d /link github clean");
        assert_eq!(q.content_filters, vec![ContentFilter::Link]);
        assert_eq!(q.date_ranges.len(), 1);
        assert!(q.clean);
        assert_eq!(q.keyword, "github");

        let q = parse_query("/img 截图 /clean");
        assert_eq!(q.kind, Some(KindFilter::Image));
        assert!(q.clean);
        assert_eq!(q.keyword, "截图");

        // Bare `clean` or `/clean` without a filter must stay a normal search.
        let q = parse_query("clean");
        assert!(!q.clean);
        assert_eq!(q.keyword, "clean");

        let q = parse_query("/clean");
        assert!(!q.clean);
        assert_eq!(q.keyword, "/clean");

        // Filename or escaped literal must not trigger clean.
        let q = parse_query("/img clean.png");
        assert!(!q.clean);
        assert_eq!(q.keyword, "clean.png");

        let q = parse_query("/img //clean");
        assert!(!q.clean);
        assert_eq!(q.keyword, "/clean");
    }
}
