//! Read-only MCP policy, protocol and local transport for the desktop pilot.
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{HashMap, VecDeque};
#[cfg(unix)]
use std::io::{self, BufRead, Read};
#[cfg(unix)]
use std::os::unix::net::{UnixListener, UnixStream};
#[cfg(unix)]
use std::path::Path;
use std::time::{Duration, Instant};

pub const SUPPORTED: bool = cfg!(any(target_os = "linux", target_os = "macos"));
pub const AUDIT_CAPACITY: usize = 100;
pub const MAX_SELECTION: usize = 20;
pub const MAX_PAGE: usize = 10;
pub const MAX_TEXT_BYTES: usize = 8 * 1024;
pub const MAX_MESSAGE_BYTES: usize = 64 * 1024;
const CONFIRMATION_TTL: Duration = Duration::from_secs(60);

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuditDecision {
    Pending,
    Approved,
    Rejected,
    Revoked,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct AuditRecord {
    pub at_ms: i64,
    pub connection: String,
    pub tool: String,
    pub permission: String,
    pub decision: AuditDecision,
    pub result: &'static str,
}

#[derive(Default)]
pub struct AuditLog {
    records: VecDeque<AuditRecord>,
}

impl AuditLog {
    pub fn push(&mut self, record: AuditRecord) {
        if self.records.len() == AUDIT_CAPACITY {
            self.records.pop_front();
        }
        self.records.push_back(record);
    }

    pub fn records(&self) -> impl Iterator<Item = &AuditRecord> {
        self.records.iter()
    }
}

#[derive(Clone, Debug)]
pub struct Session {
    pub id: String,
    pub challenge: String,
    pub verified_owner: bool,
    authenticated: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SelectedText {
    pub id: i64,
    pub hash: String,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Prompt {
    pub request_id: String,
    pub count: usize,
}

/// Only take_resolution can release this single-use grant to the desktop reader.
#[derive(Debug, Eq, PartialEq)]
pub struct Confirmation {
    connection: String,
    pub items: Vec<SelectedText>,
    selection_revision: u64,
}

struct PendingConfirmation {
    confirmation: Confirmation,
    created: Instant,
    approved: bool,
}

#[derive(Default)]
pub struct Broker {
    enabled: bool,
    generation: u64,
    sessions: HashMap<String, Session>,
    desktop_selection: Option<Vec<SelectedText>>,
    pending: HashMap<String, PendingConfirmation>,
    audit: AuditLog,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum BrokerError {
    Disabled,
    Unauthenticated,
    UnverifiedClient,
    InvalidRequest,
    TooManyItems,
    EmptySelection,
    SelectionMissing,
    ConfirmationMissing,
    ConfirmationExpired,
    Revoked,
}

impl BrokerError {
    pub const fn public_code(self) -> &'static str {
        match self {
            Self::Disabled => "mcp_disabled",
            Self::Unauthenticated | Self::UnverifiedClient => "mcp_unavailable",
            Self::InvalidRequest | Self::TooManyItems | Self::EmptySelection => "invalid_request",
            Self::SelectionMissing => "selection_unavailable",
            Self::ConfirmationMissing | Self::ConfirmationExpired => "confirmation_unavailable",
            Self::Revoked => "mcp_unavailable",
        }
    }
}

impl Broker {
    pub fn enabled(&self) -> bool {
        self.enabled
    }

    pub fn audit(&self) -> &AuditLog {
        &self.audit
    }

    /// Enabling starts a new generation. No old session or selection survives a toggle.
    pub fn set_enabled(&mut self, enabled: bool, now_ms: i64) {
        if self.enabled == enabled {
            return;
        }
        self.enabled = enabled;
        self.generation = self.generation.wrapping_add(1);
        self.sessions.clear();
        self.desktop_selection = None;
        self.pending.clear();
        if !enabled {
            self.audit.push(AuditRecord {
                at_ms: now_ms,
                connection: "local".into(),
                tool: "mcp.disable".into(),
                permission: "mcp".into(),
                decision: AuditDecision::Revoked,
                result: "revoked",
            });
        }
    }

    /// The transport must set `verified_owner` only after checking the local peer identity.
    pub fn open_session(&mut self, verified_owner: bool) -> Result<(String, String), BrokerError> {
        if !self.enabled {
            return Err(BrokerError::Disabled);
        }
        let id = nonce("session");
        let challenge = nonce("challenge");
        self.sessions.insert(
            id.clone(),
            Session {
                id: id.clone(),
                challenge: challenge.clone(),
                verified_owner,
                authenticated: false,
            },
        );
        Ok((id, challenge))
    }

    /// Authentication is intentionally a separate step from transport identity verification.
    /// The bridge calls this only after the peer challenge has been checked locally.
    pub fn authenticate(&mut self, session_id: &str, challenge: &str) -> Result<(), BrokerError> {
        let session = self
            .sessions
            .get_mut(session_id)
            .ok_or(BrokerError::Unauthenticated)?;
        if !session.verified_owner {
            return Err(BrokerError::UnverifiedClient);
        }
        if session.challenge != challenge {
            return Err(BrokerError::Unauthenticated);
        }
        session.authenticated = true;
        Ok(())
    }

    pub fn revoke_session(&mut self, session_id: &str, now_ms: i64) {
        if self.sessions.remove(session_id).is_some() {
            self.pending
                .retain(|_, pending| pending.confirmation.connection != session_id);
            self.audit.push(AuditRecord {
                at_ms: now_ms,
                connection: "session".into(),
                tool: "mcp.revoke".into(),
                permission: "mcp".into(),
                decision: AuditDecision::Revoked,
                result: "revoked",
            });
        }
    }

    /// Replaces the only desktop-approved selection. The UI calls this after the user
    /// explicitly selects rows. No client receives access until its own request is confirmed.
    pub fn set_desktop_selection(&mut self, items: Vec<SelectedText>) -> Result<(), BrokerError> {
        if !self.enabled {
            return Err(BrokerError::Disabled);
        }
        if items.is_empty() {
            return Err(BrokerError::EmptySelection);
        }
        if items.len() > MAX_SELECTION || items.iter().any(|item| item.id <= 0) {
            return Err(BrokerError::TooManyItems);
        }
        self.generation = self.generation.wrapping_add(1);
        self.desktop_selection = Some(items);
        self.pending.clear();
        Ok(())
    }

    /// The UI receives a count and an opaque request ID, never a grant.
    pub fn request_history_list(
        &mut self,
        session_id: &str,
        limit: usize,
        now_ms: i64,
    ) -> Result<Prompt, BrokerError> {
        self.require_authenticated(session_id)?;
        if !(1..=MAX_PAGE).contains(&limit) {
            return Err(BrokerError::InvalidRequest);
        }
        let selection = self
            .desktop_selection
            .as_ref()
            .ok_or(BrokerError::SelectionMissing)?;
        let confirmation = Confirmation {
            connection: session_id.into(),
            items: selection.iter().take(limit).cloned().collect(),
            selection_revision: self.generation,
        };
        let prompt = Prompt {
            request_id: nonce("request"),
            count: confirmation.items.len(),
        };
        self.pending.insert(
            prompt.request_id.clone(),
            PendingConfirmation {
                confirmation,
                created: Instant::now(),
                approved: false,
            },
        );
        self.audit_read(now_ms, AuditDecision::Pending, "awaiting_confirmation");
        Ok(prompt)
    }

    fn audit_read(&mut self, now_ms: i64, decision: AuditDecision, result: &'static str) {
        self.audit.push(AuditRecord {
            at_ms: now_ms,
            connection: "session".into(),
            tool: "history_read_selected".into(),
            permission: "history.text".into(),
            decision,
            result,
        });
    }

    pub fn take_resolution(
        &mut self,
        request_id: &str,
        now_ms: i64,
    ) -> Option<Result<Confirmation, BrokerError>> {
        let Some(pending) = self.pending.get(request_id) else {
            return Some(Err(BrokerError::ConfirmationMissing));
        };
        if pending.created.elapsed() >= CONFIRMATION_TTL {
            self.pending.remove(request_id);
            self.audit_read(now_ms, AuditDecision::Rejected, "expired");
            return Some(Err(BrokerError::ConfirmationExpired));
        }
        if !pending.approved {
            return None;
        }
        let grant = self.pending.remove(request_id)?.confirmation;
        Some(self.check_confirmation(&grant).map(|_| grant))
    }

    pub fn check_confirmation(&self, confirmation: &Confirmation) -> Result<(), BrokerError> {
        self.require_authenticated(&confirmation.connection)?;
        if self.generation != confirmation.selection_revision {
            return Err(BrokerError::Revoked);
        }
        Ok(())
    }

    pub fn approve(&mut self, request_id: &str, now_ms: i64) -> Result<(), BrokerError> {
        let pending = self
            .pending
            .get_mut(request_id)
            .ok_or(BrokerError::ConfirmationMissing)?;
        if pending.created.elapsed() >= CONFIRMATION_TTL {
            self.pending.remove(request_id);
            self.audit_read(now_ms, AuditDecision::Rejected, "expired");
            return Err(BrokerError::ConfirmationExpired);
        }
        if pending.approved {
            return Err(BrokerError::ConfirmationMissing);
        }
        pending.approved = true;
        self.audit_read(now_ms, AuditDecision::Approved, "approved");
        Ok(())
    }

    pub fn reject(&mut self, request_id: &str, now_ms: i64) -> Result<(), BrokerError> {
        self.pending
            .remove(request_id)
            .ok_or(BrokerError::ConfirmationMissing)?;
        self.audit_read(now_ms, AuditDecision::Rejected, "rejected");
        Ok(())
    }

    pub(crate) fn require_authenticated(&self, session_id: &str) -> Result<(), BrokerError> {
        if !self.enabled {
            return Err(BrokerError::Disabled);
        }
        let session = self
            .sessions
            .get(session_id)
            .ok_or(BrokerError::Unauthenticated)?;
        if !session.verified_owner {
            return Err(BrokerError::UnverifiedClient);
        }
        if !session.authenticated {
            return Err(BrokerError::Unauthenticated);
        }
        Ok(())
    }
}

fn nonce(prefix: &str) -> String {
    let mut bytes = [0u8; 16];
    getrandom::fill(&mut bytes).expect("secure random source unavailable");
    let mut value = String::with_capacity(prefix.len() + 33);
    value.push_str(prefix);
    value.push('-');
    for byte in bytes {
        use std::fmt::Write as _;
        write!(&mut value, "{byte:02x}").expect("string formatting cannot fail");
    }
    value
}

pub const PROTOCOL_VERSION: &str = "2026-07-28";

#[cfg(unix)]
pub(crate) fn remove_local_socket(data_dir: &Path) -> io::Result<()> {
    use std::os::unix::fs::FileTypeExt;
    let path = data_dir.join("mcp").join("clipferry.sock");
    match std::fs::symlink_metadata(&path) {
        Ok(meta) if meta.file_type().is_socket() => std::fs::remove_file(path),
        Ok(_) => Err(io::ErrorKind::AlreadyExists.into()),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error),
    }
}

#[cfg(unix)]
pub fn bind_local_listener(data_dir: &Path) -> io::Result<UnixListener> {
    use std::os::unix::fs::{DirBuilderExt, MetadataExt, PermissionsExt};
    let run_dir = data_dir.join("mcp");
    match std::fs::DirBuilder::new().mode(0o700).create(&run_dir) {
        Ok(()) => {}
        Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
        Err(error) => return Err(error),
    }
    let meta = std::fs::symlink_metadata(&run_dir)?;
    // SAFETY: geteuid takes no arguments and cannot fail.
    if !meta.is_dir() || meta.uid() != unsafe { libc::geteuid() } {
        return Err(io::ErrorKind::PermissionDenied.into());
    }
    std::fs::set_permissions(&run_dir, std::fs::Permissions::from_mode(0o700))?;
    let path = run_dir.join("clipferry.sock");
    remove_local_socket(data_dir)?;
    let listener = UnixListener::bind(&path)?;
    std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600))?;
    Ok(listener)
}

#[cfg(target_os = "linux")]
pub fn peer_is_current_user(stream: &UnixStream) -> bool {
    use std::mem::size_of;
    use std::os::fd::AsRawFd;
    let mut cred = libc::ucred {
        pid: 0,
        uid: 0,
        gid: 0,
    };
    let mut length = size_of::<libc::ucred>() as libc::socklen_t;
    // SAFETY: `cred` and `length` point to writable values of the size supplied to
    // getsockopt, and the descriptor belongs to the accepted Unix stream.
    let result = unsafe {
        libc::getsockopt(
            stream.as_raw_fd(),
            libc::SOL_SOCKET,
            libc::SO_PEERCRED,
            (&mut cred as *mut libc::ucred).cast(),
            &mut length,
        )
    };
    result == 0 && cred.uid == unsafe { libc::geteuid() }
}

#[cfg(target_os = "macos")]
pub fn peer_is_current_user(stream: &UnixStream) -> bool {
    use std::os::fd::AsRawFd;
    let mut uid = 0;
    let mut gid = 0;
    // SAFETY: both output pointers remain valid for the duration of the syscall.
    unsafe {
        libc::getpeereid(stream.as_raw_fd(), &mut uid, &mut gid) == 0 && uid == libc::geteuid()
    }
}

#[cfg(all(unix, not(any(target_os = "linux", target_os = "macos"))))]
pub fn peer_is_current_user(_stream: &UnixStream) -> bool {
    false
}

#[cfg(not(unix))]
pub fn peer_is_current_user() -> bool {
    false
}

/// Limit the allocation before parsing, including while waiting for a newline.
#[cfg(unix)]
pub fn read_frame(reader: &mut impl BufRead, line: &mut Vec<u8>) -> io::Result<bool> {
    line.clear();
    let size = reader
        .take((MAX_MESSAGE_BYTES + 1) as u64)
        .read_until(b'\n', line)?;
    if size == 0 {
        return Ok(false);
    }
    if !line.ends_with(b"\n") {
        return Err(io::ErrorKind::InvalidData.into());
    }
    Ok(true)
}

#[derive(Debug, Eq, PartialEq)]
pub enum RpcMethod {
    Initialize,
    ListTools,
    ReadSelected(usize),
}

#[derive(Debug)]
pub struct RpcRequest {
    pub id: Value,
    pub method: RpcMethod,
}

// Serde can also decode structs from positional arrays. MCP only accepts objects.
fn object<'de, D, T>(deserializer: D) -> Result<T, D::Error>
where
    D: serde::Deserializer<'de>,
    T: Deserialize<'de>,
{
    struct Object<T>(std::marker::PhantomData<T>);
    impl<'de, T: Deserialize<'de>> serde::de::Visitor<'de> for Object<T> {
        type Value = T;

        fn expecting(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
            f.write_str("a JSON object")
        }

        fn visit_map<M: serde::de::MapAccess<'de>>(self, map: M) -> Result<T, M::Error> {
            T::deserialize(serde::de::value::MapAccessDeserializer::new(map))
        }
    }
    deserializer.deserialize_map(Object(std::marker::PhantomData))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WireRequest {
    jsonrpc: String,
    id: Value,
    method: String,
    #[serde(default, deserialize_with = "object")]
    params: Params,
}

#[derive(Deserialize)]
#[serde(untagged, deny_unknown_fields)]
enum Params {
    Empty {},
    Call {
        name: String,
        #[serde(default, deserialize_with = "object")]
        arguments: HistoryArgs,
    },
}

impl Default for Params {
    fn default() -> Self {
        Self::Empty {}
    }
}

#[derive(Deserialize)]
#[serde(default, deny_unknown_fields)]
struct HistoryArgs {
    limit: usize,
}

impl Default for HistoryArgs {
    fn default() -> Self {
        Self { limit: MAX_PAGE }
    }
}

#[derive(Debug, Serialize)]
pub struct RpcResponse {
    pub jsonrpc: &'static str,
    pub id: Value,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub result: Option<Value>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<RpcError>,
}

#[derive(Debug, Serialize)]
pub struct RpcError {
    pub code: i32,
    pub message: &'static str,
}

pub fn parse_rpc_request(line: &[u8]) -> Result<RpcRequest, &'static str> {
    if line.len() > MAX_MESSAGE_BYTES {
        return Err("message_too_large");
    }
    let mut decoder = serde_json::Deserializer::from_slice(line);
    let request: WireRequest = object(&mut decoder).map_err(|_| "invalid_request")?;
    decoder.end().map_err(|_| "invalid_request")?;
    let id = request.id;
    if request.jsonrpc != "2.0" || !(id.is_string() || id.is_i64() || id.is_u64()) {
        return Err("invalid_request");
    }
    let method = match (request.method.as_str(), request.params) {
        ("initialize", Params::Empty {}) => RpcMethod::Initialize,
        ("tools/list", Params::Empty {}) => RpcMethod::ListTools,
        ("tools/call", Params::Call { name, arguments })
            if name == "history_read_selected" && (1..=MAX_PAGE).contains(&arguments.limit) =>
        {
            RpcMethod::ReadSelected(arguments.limit)
        }
        ("" | "initialize" | "tools/list" | "tools/call", _) => return Err("invalid_request"),
        _ => return Err("method_not_found"),
    };
    Ok(RpcRequest { id, method })
}

pub fn rpc_error(id: Value, code: i32, message: &'static str) -> RpcResponse {
    RpcResponse {
        jsonrpc: "2.0",
        id,
        result: None,
        error: Some(RpcError { code, message }),
    }
}

pub fn rpc_result(id: Value, result: Value) -> RpcResponse {
    RpcResponse {
        jsonrpc: "2.0",
        id,
        result: Some(result),
        error: None,
    }
}

pub fn item_ref() -> String {
    nonce("item")
}

pub fn advertised_tools() -> Value {
    serde_json::json!({
        "tools": [{
            "name": "history_read_selected",
            "description": "读取用户在 ClipFerry 中明确手选的文本记录。每次读取需要本机确认。",
            "inputSchema": {
                "type": "object",
                "additionalProperties": false,
                "properties": { "limit": { "type": "integer", "minimum": 1, "maximum": MAX_PAGE } }
            }
        }]
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn selected(id: i64) -> SelectedText {
        SelectedText {
            id,
            hash: format!("test-{id}"),
        }
    }

    #[test]
    fn disabled_by_default_and_unverified_clients_never_authenticate() {
        let mut broker = Broker::default();
        assert!(!broker.enabled());
        assert_eq!(broker.open_session(true), Err(BrokerError::Disabled));
        broker.set_enabled(true, 1);
        let (session, challenge) = broker.open_session(false).unwrap();
        assert_eq!(
            broker.authenticate(&session, &challenge),
            Err(BrokerError::UnverifiedClient)
        );
        assert_eq!(
            broker.request_history_list(&session, 1, 2),
            Err(BrokerError::UnverifiedClient)
        );
    }

    #[test]
    fn every_read_requires_selection_and_confirmation() {
        let mut broker = Broker::default();
        broker.set_enabled(true, 1);
        let (session, challenge) = broker.open_session(true).unwrap();
        broker.authenticate(&session, &challenge).unwrap();
        assert_eq!(
            broker.request_history_list(&session, 1, 2),
            Err(BrokerError::SelectionMissing)
        );
        broker
            .set_desktop_selection(vec![selected(7), selected(9)])
            .unwrap();
        let pending = broker.request_history_list(&session, 2, 4).unwrap();
        assert_eq!(pending.count, 2);
        assert!(broker.take_resolution(&pending.request_id, 4).is_none());
        broker.approve(&pending.request_id, 5).unwrap();
        assert!(broker.approve(&pending.request_id, 5).is_err());
        let grant = broker
            .take_resolution(&pending.request_id, 5)
            .unwrap()
            .unwrap();
        assert_eq!(grant.items, vec![selected(7), selected(9)]);
        assert_eq!(
            broker.take_resolution(&pending.request_id, 5),
            Some(Err(BrokerError::ConfirmationMissing))
        );
        let next = broker.request_history_list(&session, 1, 6).unwrap();
        assert_eq!(next.count, 1);
        assert!(broker.take_resolution(&next.request_id, 6).is_none());
        broker.pending.get_mut(&next.request_id).unwrap().created -= CONFIRMATION_TTL;
        assert_eq!(
            broker.take_resolution(&next.request_id, 7),
            Some(Err(BrokerError::ConfirmationExpired))
        );
        assert!(broker.approve(&next.request_id, 8).is_err());
    }

    #[test]
    fn revoke_invalidates_selection_and_pending_request() {
        let mut broker = Broker::default();
        broker.set_enabled(true, 1);
        let (session, challenge) = broker.open_session(true).unwrap();
        broker.authenticate(&session, &challenge).unwrap();
        broker.set_desktop_selection(vec![selected(4)]).unwrap();
        let pending = broker.request_history_list(&session, 1, 2).unwrap();
        broker.revoke_session(&session, 3);
        assert_eq!(
            broker.approve(&pending.request_id, 4),
            Err(BrokerError::ConfirmationMissing)
        );
        assert_eq!(
            broker.request_history_list(&session, 1, 5),
            Err(BrokerError::Unauthenticated)
        );
        assert_eq!(
            broker
                .audit()
                .records()
                .filter(|r| r.decision == AuditDecision::Revoked)
                .count(),
            1
        );
    }

    #[test]
    fn audit_is_bounded_and_contains_no_payload() {
        let mut log = AuditLog::default();
        for index in 0..(AUDIT_CAPACITY + 7) {
            log.push(AuditRecord {
                at_ms: index as i64,
                connection: "session".into(),
                tool: "history_list".into(),
                permission: "history.list".into(),
                decision: AuditDecision::Rejected,
                result: "rejected",
            });
        }
        assert_eq!(log.records().count(), AUDIT_CAPACITY);
        assert_eq!(log.records().next().unwrap().at_ms, 7);
    }

    #[test]
    fn protocol_rejects_unknown_fields_and_unapproved_tools() {
        for line in [
            r#"{"jsonrpc":"2.0","id":1,"method":"tools/list","extra":1}"#,
            r#"{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"clipboard_write_text"}}"#,
        ] {
            assert_eq!(
                parse_rpc_request(line.as_bytes()).unwrap_err(),
                "invalid_request"
            );
        }
        let response = serde_json::to_string(&advertised_tools()).unwrap();
        assert!(response.contains("history_read_selected"));
        assert!(!response.contains("clipboard_write_text"));
    }

    #[test]
    fn protocol_accepts_only_the_advertised_read_arguments() {
        for (params, limit) in [
            (r#"{"name":"history_read_selected"}"#, MAX_PAGE),
            (
                r#"{"name":"history_read_selected","arguments":{"limit":1}}"#,
                1,
            ),
        ] {
            let line =
                format!(r#"{{"jsonrpc":"2.0","id":"r","method":"tools/call","params":{params}}}"#);
            assert_eq!(
                parse_rpc_request(line.as_bytes()).unwrap().method,
                RpcMethod::ReadSelected(limit)
            );
        }
        for args in [
            r#"{"limit":0}"#,
            r#"{"limit":11}"#,
            r#"{"limit":null}"#,
            r#"{"limit":1,"limit":2}"#,
            r#"{"itemIds":[1]}"#,
            r#"{"approved":true}"#,
            "null",
            "[]",
        ] {
            let line = format!(
                r#"{{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{{"name":"history_read_selected","arguments":{args}}}}}"#
            );
            assert!(parse_rpc_request(line.as_bytes()).is_err(), "{args}");
        }
        for name in [
            "history_search",
            "get_clip_text",
            "copy_clip",
            "clipboard_write_text",
            "history_set_pinned",
            "history_set_group",
            "groups_list",
        ] {
            let line = serde_json::json!({"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name}});
            assert!(parse_rpc_request(&serde_json::to_vec(&line).unwrap()).is_err());
        }
    }

    #[cfg(unix)]
    #[test]
    fn frames_require_a_terminator_and_never_buffer_an_unbounded_line() {
        let mut line = Vec::new();
        let input = vec![b'a'; MAX_MESSAGE_BYTES * 2];
        assert!(read_frame(&mut input.as_slice(), &mut line).is_err());
        assert_eq!(line.len(), MAX_MESSAGE_BYTES + 1);
        assert!(read_frame(&mut &b"partial"[..], &mut line).is_err());
        assert!(!read_frame(&mut &b""[..], &mut line).unwrap());
    }

    #[test]
    fn protocol_rejects_oversize_and_malformed_messages() {
        assert_eq!(
            parse_rpc_request(&vec![b' '; MAX_MESSAGE_BYTES + 1]).unwrap_err(),
            "message_too_large"
        );
        for line in [
            r#"["2.0",1,"tools/list",{}]"#,
            r#"{"jsonrpc":"2.0","id":1,"method":"tools/list","params":[]}"#,
            r#"{"jsonrpc":"2.0","id":1,"method":"tools/list"} {}"#,
            r#"{"jsonrpc":"2.0","id":true,"method":"tools/list"}"#,
            r#"{"jsonrpc":"1.0","id":1,"method":"tools/list"}"#,
            r#"{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{}}"#,
        ] {
            assert_eq!(
                parse_rpc_request(line.as_bytes()).unwrap_err(),
                "invalid_request"
            );
        }
    }
}
