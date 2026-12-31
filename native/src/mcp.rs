//! Security state for the local MCP read-only pilot.
#![allow(dead_code)] // The policy core is wired into the desktop in the following MCP steps.
//!
//! This module deliberately contains no database, clipboard, filesystem, or network access.
//! It is the in-process policy boundary used by the desktop and the future stdio bridge.
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{HashMap, VecDeque};
#[cfg(unix)]
use std::io;
#[cfg(unix)]
use std::os::unix::net::{UnixListener, UnixStream};
#[cfg(unix)]
use std::path::Path;
use std::time::{Duration, Instant};

pub const AUDIT_CAPACITY: usize = 100;
pub const MAX_SELECTION: usize = 20;
pub const MAX_PAGE: usize = 10;
pub const MAX_TEXT_BYTES: usize = 8 * 1024;
pub const MAX_MESSAGE_BYTES: usize = 64 * 1024;
const CONFIRMATION_TTL: Duration = Duration::from_secs(60);

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AuditDecision {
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

    pub fn len(&self) -> usize {
        self.records.len()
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
pub struct Selection {
    pub item_ids: Vec<i64>,
    pub revision: u64,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Confirmation {
    pub request_id: String,
    pub connection: String,
    pub item_ids: Vec<i64>,
    pub selection_revision: u64,
}

struct PendingConfirmation {
    confirmation: Confirmation,
    created: Instant,
}

#[derive(Default)]
pub struct Broker {
    enabled: bool,
    generation: u64,
    sessions: HashMap<String, Session>,
    selections: HashMap<String, Selection>,
    desktop_selection: Option<Selection>,
    pending: HashMap<String, PendingConfirmation>,
    resolutions: HashMap<String, Result<Confirmation, BrokerError>>,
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
        self.selections.clear();
        self.desktop_selection = None;
        self.pending.clear();
        self.resolutions.clear();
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
            self.selections.remove(session_id);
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
    pub fn set_desktop_selection(
        &mut self,
        item_ids: Vec<i64>,
        revision: u64,
    ) -> Result<(), BrokerError> {
        if !self.enabled {
            return Err(BrokerError::Disabled);
        }
        if item_ids.is_empty() {
            return Err(BrokerError::EmptySelection);
        }
        if item_ids.len() > MAX_SELECTION || item_ids.iter().any(|id| *id <= 0) {
            return Err(BrokerError::TooManyItems);
        }
        self.desktop_selection = Some(Selection { item_ids, revision });
        Ok(())
    }

    pub fn set_selection(
        &mut self,
        session_id: &str,
        item_ids: Vec<i64>,
        revision: u64,
    ) -> Result<(), BrokerError> {
        self.require_authenticated(session_id)?;
        if item_ids.is_empty() {
            return Err(BrokerError::EmptySelection);
        }
        if item_ids.len() > MAX_SELECTION || item_ids.iter().any(|id| *id <= 0) {
            return Err(BrokerError::TooManyItems);
        }
        self.selections
            .insert(session_id.into(), Selection { item_ids, revision });
        Ok(())
    }

    /// Creates a confirmation request. No text or database record is retained here.
    pub fn request_history_list(
        &mut self,
        session_id: &str,
        limit: usize,
        now_ms: i64,
    ) -> Result<Confirmation, BrokerError> {
        self.require_authenticated(session_id)?;
        if !(1..=MAX_PAGE).contains(&limit) {
            return Err(BrokerError::InvalidRequest);
        }
        let selection = self
            .desktop_selection
            .clone()
            .ok_or(BrokerError::SelectionMissing)?;
        let confirmation = Confirmation {
            request_id: nonce("request"),
            connection: session_id.into(),
            item_ids: selection.item_ids.into_iter().take(limit).collect(),
            selection_revision: selection.revision,
        };
        self.pending.insert(
            confirmation.request_id.clone(),
            PendingConfirmation {
                confirmation: confirmation.clone(),
                created: Instant::now(),
            },
        );
        self.audit.push(AuditRecord {
            at_ms: now_ms,
            connection: "session".into(),
            tool: "history_read_selected".into(),
            permission: "history.text".into(),
            decision: AuditDecision::Rejected,
            result: "awaiting_confirmation",
        });
        Ok(confirmation)
    }

    pub fn take_resolution(
        &mut self,
        request_id: &str,
    ) -> Option<Result<Confirmation, BrokerError>> {
        self.resolutions.remove(request_id)
    }

    pub fn approve(&mut self, request_id: &str, now_ms: i64) -> Result<Confirmation, BrokerError> {
        let pending = self
            .pending
            .remove(request_id)
            .ok_or(BrokerError::ConfirmationMissing)?;
        let result = if pending.created.elapsed() > CONFIRMATION_TTL {
            Err(BrokerError::ConfirmationExpired)
        } else {
            self.require_authenticated(&pending.confirmation.connection)?;
            self.audit.push(AuditRecord {
                at_ms: now_ms,
                connection: "session".into(),
                tool: "history_read_selected".into(),
                permission: "history.text".into(),
                decision: AuditDecision::Approved,
                result: "approved",
            });
            Ok(pending.confirmation)
        };
        self.resolutions.insert(request_id.into(), result.clone());
        result
    }

    pub fn reject(&mut self, request_id: &str, now_ms: i64) -> Result<(), BrokerError> {
        let _pending = self
            .pending
            .remove(request_id)
            .ok_or(BrokerError::ConfirmationMissing)?;
        self.audit.push(AuditRecord {
            at_ms: now_ms,
            connection: "session".into(),
            tool: "history_read_selected".into(),
            permission: "history.text".into(),
            decision: AuditDecision::Rejected,
            result: "rejected",
        });
        self.resolutions
            .insert(request_id.into(), Err(BrokerError::Revoked));
        Ok(())
    }

    fn require_authenticated(&self, session_id: &str) -> Result<(), BrokerError> {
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
pub fn bind_local_listener(data_dir: &Path) -> io::Result<UnixListener> {
    let run_dir = data_dir.join("mcp");
    std::fs::create_dir_all(&run_dir)?;
    use std::os::unix::fs::PermissionsExt;
    std::fs::set_permissions(&run_dir, std::fs::Permissions::from_mode(0o700))?;
    let path = run_dir.join("clipferry.sock");
    match std::fs::remove_file(&path) {
        Ok(()) | Err(e) if e.kind() == io::ErrorKind::NotFound => {}
        Err(e) => return Err(e),
    }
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

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RpcRequest {
    pub jsonrpc: String,
    pub id: Value,
    pub method: String,
    #[serde(default)]
    pub params: Option<Value>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ToolCallParams {
    pub name: String,
    #[serde(default)]
    pub arguments: Option<Value>,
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
    let request: RpcRequest = serde_json::from_slice(line).map_err(|_| "invalid_request")?;
    if request.jsonrpc != "2.0" || request.id.is_null() || request.method.is_empty() {
        return Err("invalid_request");
    }
    match request.method.as_str() {
        "initialize" | "tools/list" => {
            if request.params.is_some() && request.params != Some(Value::Object(Default::default()))
            {
                return Err("invalid_request");
            }
        }
        "tools/call" => {
            let params = request.params.as_ref().ok_or("invalid_request")?;
            let call = serde_json::from_value::<ToolCallParams>(params.clone())
                .map_err(|_| "invalid_request")?;
            if call.name != "history_read_selected" {
                return Err("invalid_request");
            }
        }
        _ => return Err("method_not_found"),
    }
    Ok(request)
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
        broker.set_selection(&session, vec![7, 9], 3).unwrap();
        let pending = broker.request_history_list(&session, 2, 4).unwrap();
        assert_eq!(pending.item_ids, vec![7, 9]);
        assert_eq!(
            broker.approve(&pending.request_id, 5).unwrap().item_ids,
            vec![7, 9]
        );
        assert_eq!(
            broker
                .request_history_list(&session, 1, 6)
                .unwrap()
                .item_ids,
            vec![7]
        );
    }

    #[test]
    fn revoke_invalidates_selection_and_pending_request() {
        let mut broker = Broker::default();
        broker.set_enabled(true, 1);
        let (session, challenge) = broker.open_session(true).unwrap();
        broker.authenticate(&session, &challenge).unwrap();
        broker.set_selection(&session, vec![4], 1).unwrap();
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
        assert_eq!(log.len(), AUDIT_CAPACITY);
        assert_eq!(log.records().next().unwrap().at_ms, 7);
    }

    #[test]
    fn protocol_rejects_unknown_fields_and_unapproved_tools() {
        assert_eq!(
            parse_rpc_request(br#"{"jsonrpc":"2.0","id":1,"method":"tools/list","extra":1}"#),
            Err("invalid_request")
        );
        assert_eq!(parse_rpc_request(br#"{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"clipboard_write_text"}}"#), Err("invalid_request"));
        let response = serde_json::to_string(&advertised_tools()).unwrap();
        assert!(response.contains("history_read_selected"));
        assert!(!response.contains("clipboard_write_text"));
    }

    #[test]
    fn protocol_rejects_oversize_and_malformed_messages() {
        assert_eq!(
            parse_rpc_request(&vec![b' '; MAX_MESSAGE_BYTES + 1]),
            Err("message_too_large")
        );
        assert_eq!(
            parse_rpc_request(br#"{"jsonrpc":"1.0","id":1,"method":"tools/list"}"#),
            Err("invalid_request")
        );
        assert_eq!(
            parse_rpc_request(br#"{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{}}"#),
            Err("invalid_request")
        );
    }
}
