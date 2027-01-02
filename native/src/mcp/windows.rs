//! One local pipe per desktop profile and enable cycle. Both ends check the
//! kernel-reported peer before exchanging the MCP challenge.
use std::cell::{Cell, RefCell};
use std::ffi::OsString;
use std::fs::{File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::windows::ffi::{OsStrExt, OsStringExt};
use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
use std::path::{Path, PathBuf, Prefix};
use std::ptr::null_mut;
use std::sync::Arc;
use std::time::Duration;

use sha2::{Digest, Sha256};
use tokio::io::{AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt};
use tokio::net::windows::named_pipe::{ClientOptions, NamedPipeServer, ServerOptions};
use tokio::runtime::{Builder, Runtime};
use windows_sys::Win32::Foundation::{HANDLE, LocalFree};
use windows_sys::Win32::Security::Authorization::{
    ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW, SDDL_REVISION_1,
};
use windows_sys::Win32::Security::{
    GetTokenInformation, SECURITY_ATTRIBUTES, TOKEN_GROUPS, TOKEN_INFORMATION_CLASS, TOKEN_QUERY,
    TOKEN_USER, TokenLogonSid, TokenSessionId, TokenUser,
};
use windows_sys::Win32::Storage::FileSystem::{
    FILE_ATTRIBUTE_REPARSE_POINT, FILE_FLAG_DELETE_ON_CLOSE, FILE_FLAG_OPEN_REPARSE_POINT,
    FILE_SHARE_DELETE, FILE_SHARE_READ, GetDriveTypeW, SECURITY_IDENTIFICATION,
};
use windows_sys::Win32::System::Pipes::{
    GetNamedPipeClientProcessId, GetNamedPipeClientSessionId, GetNamedPipeServerProcessId,
    GetNamedPipeServerSessionId,
};
use windows_sys::Win32::System::Threading::{
    GetCurrentProcess, OpenProcess, OpenProcessToken, PROCESS_QUERY_LIMITED_INFORMATION,
    QueryFullProcessImageNameW,
};
use windows_sys::Win32::System::WindowsProgramming::{DRIVE_FIXED, DRIVE_RAMDISK, DRIVE_REMOVABLE};

fn denied() -> io::Error {
    io::ErrorKind::PermissionDenied.into()
}

fn check(ok: i32) -> io::Result<()> {
    if ok == 0 {
        Err(io::Error::last_os_error())
    } else {
        Ok(())
    }
}

#[derive(PartialEq, Eq)]
struct Identity {
    user: String,
    logon: String,
    session: u32,
}

impl Identity {
    fn current() -> io::Result<Self> {
        // SAFETY: the current-process pseudo handle is valid and not owned.
        Self::from_process(unsafe { GetCurrentProcess() })
    }

    fn from_process(process: HANDLE) -> io::Result<Self> {
        let mut raw = null_mut();
        // SAFETY: process is live and raw receives a new handle only on success.
        let token = unsafe {
            check(OpenProcessToken(process, TOKEN_QUERY, &mut raw))?;
            OwnedHandle::from_raw_handle(raw)
        };
        let mut session = 0u32;
        let mut len = 0;
        // SAFETY: TokenSessionId returns one DWORD.
        unsafe {
            check(GetTokenInformation(
                token.as_raw_handle(),
                TokenSessionId,
                (&mut session as *mut u32).cast(),
                size_of::<u32>() as u32,
                &mut len,
            ))?;
        }
        Ok(Self {
            user: sid(&token, TokenUser)?,
            logon: sid(&token, TokenLogonSid)?,
            session,
        })
    }
}

fn sid(token: &OwnedHandle, class: TOKEN_INFORMATION_CLASS) -> io::Result<String> {
    // Only one SID is returned for TokenUser and TokenLogonSid. Use an aligned
    // buffer and reject a missing or unexpectedly large response.
    let mut buf = [0usize; 128];
    let mut len = 0;
    let mut text = null_mut();
    // SAFETY: the token and its result buffer live through conversion. The
    // converted, NUL-terminated string is allocated by the OS for LocalFree.
    unsafe {
        check(GetTokenInformation(
            token.as_raw_handle(),
            class,
            buf.as_mut_ptr().cast(),
            size_of_val(&buf) as u32,
            &mut len,
        ))?;
        let id = if class == TokenUser {
            (*buf.as_ptr().cast::<TOKEN_USER>()).User.Sid
        } else if class == TokenLogonSid {
            let groups = &*buf.as_ptr().cast::<TOKEN_GROUPS>();
            if groups.GroupCount != 1 {
                return Err(denied());
            }
            groups.Groups[0].Sid
        } else {
            return Err(denied());
        };
        check(ConvertSidToStringSidW(id, &mut text))?;
        let mut n = 0;
        while *text.add(n) != 0 {
            n += 1;
        }
        let result = String::from_utf16(std::slice::from_raw_parts(text, n));
        LocalFree(text.cast());
        result.map_err(|_| denied())
    }
}

fn local_dir(path: &Path) -> io::Result<PathBuf> {
    fn check_drive(path: &Path) -> io::Result<()> {
        let Some(std::path::Component::Prefix(prefix)) = path.components().next() else {
            return Err(denied());
        };
        let (Prefix::Disk(letter) | Prefix::VerbatimDisk(letter)) = prefix.kind() else {
            return Err(denied());
        };
        let root = [letter as u16, b':' as u16, 92, 0];
        // SAFETY: root is an absolute, NUL-terminated drive root.
        if !path.is_absolute()
            || !matches!(
                unsafe { GetDriveTypeW(root.as_ptr()) },
                DRIVE_FIXED | DRIVE_RAMDISK | DRIVE_REMOVABLE
            )
        {
            return Err(denied());
        }
        Ok(())
    }
    check_drive(path)?;
    let full = path.canonicalize()?;
    check_drive(&full)?;
    Ok(full)
}

fn program_dir(exe: &Path) -> io::Result<PathBuf> {
    local_dir(exe.parent().ok_or_else(denied)?)
}

fn verify_peer(pipe: HANDLE, server: bool) -> io::Result<()> {
    verify_identity(pipe, server, &Identity::current()?)
}

fn verify_identity(pipe: HANDLE, server: bool, me: &Identity) -> io::Result<()> {
    let mut pid = 0;
    let mut session = 0;
    // SAFETY: pipe is held for both queries, which write one DWORD each.
    unsafe {
        if server {
            check(GetNamedPipeClientProcessId(pipe, &mut pid))?;
            check(GetNamedPipeClientSessionId(pipe, &mut session))?;
        } else {
            check(GetNamedPipeServerProcessId(pipe, &mut pid))?;
            check(GetNamedPipeServerSessionId(pipe, &mut session))?;
        }
    }
    if pid == 0 || session != me.session {
        return Err(denied());
    }
    // SAFETY: the returned handle is non-null on success and then owned here.
    let process = unsafe {
        let raw = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
        if raw.is_null() {
            return Err(io::Error::last_os_error());
        }
        OwnedHandle::from_raw_handle(raw)
    };
    if Identity::from_process(process.as_raw_handle())? != *me {
        return Err(denied());
    }
    let mut path = vec![0u16; 32768];
    let mut len = path.len() as u32;
    // SAFETY: len counts writable UTF-16 units and is updated on success.
    unsafe {
        check(QueryFullProcessImageNameW(
            process.as_raw_handle(),
            0,
            path.as_mut_ptr(),
            &mut len,
        ))?;
    }
    let exe = PathBuf::from(OsString::from_wide(&path[..len as usize]));
    if server
        && pid != std::process::id()
        && !exe
            .file_name()
            .is_some_and(|name| name.eq_ignore_ascii_case("clipferry-mcp.exe"))
    {
        return Err(denied());
    }
    if program_dir(&exe)? != program_dir(&std::env::current_exe()?)? {
        return Err(denied());
    }
    Ok(())
}

// The marker contains only a fresh public routing suffix. Binding it to both
// directories and the login prevents a copied marker from routing another profile.
struct Scope {
    marker: PathBuf,
    key: String,
    identity: Identity,
}

impl Scope {
    fn new(profile: &Path) -> io::Result<Self> {
        let profile = local_dir(profile)?;
        let program = program_dir(&std::env::current_exe()?)?;
        let identity = Identity::current()?;
        let mut hash = Sha256::new();
        for path in [&program, &profile] {
            for word in path.as_os_str().encode_wide().chain(Some(0)) {
                hash.update(word.to_le_bytes());
            }
        }
        hash.update(identity.user.as_bytes());
        hash.update(identity.logon.as_bytes());
        hash.update(identity.session.to_le_bytes());
        let key = format!("{:x}", hash.finalize());
        let marker = profile.join(format!(".clipferry-mcp-{key}"));
        Ok(Self {
            marker,
            key,
            identity,
        })
    }

    fn name(&self, suffix: [u8; 16]) -> String {
        format!(
            r"\\.\pipe\ClipFerry-{}-{:032x}",
            self.key,
            u128::from_le_bytes(suffix)
        )
    }
}

fn runtime() -> io::Result<Arc<Runtime>> {
    Builder::new_multi_thread()
        .worker_threads(1)
        .enable_io()
        .enable_time()
        .build()
        .map(Arc::new)
}

fn instance(name: &str, logon: &str, first: bool) -> io::Result<NamedPipeServer> {
    // Restrict even the initial open to this logon. A medium-integrity local
    // bridge may request access to the elevated desktop, never a remote client.
    let sddl: Vec<_> = format!("D:P(A;;GA;;;{logon})S:(ML;;NW;;;ME)")
        .encode_utf16()
        .chain(Some(0))
        .collect();
    let mut descriptor = null_mut();
    // SAFETY: both the descriptor and the non-inheritable attributes stay live
    // through CreateNamedPipeW. The descriptor belongs to LocalFree.
    unsafe {
        check(ConvertStringSecurityDescriptorToSecurityDescriptorW(
            sddl.as_ptr(),
            SDDL_REVISION_1,
            &mut descriptor,
            null_mut(),
        ))?;
        let mut attrs = SECURITY_ATTRIBUTES {
            nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
            lpSecurityDescriptor: descriptor,
            bInheritHandle: 0,
        };
        let result = ServerOptions::new()
            .first_pipe_instance(first)
            .reject_remote_clients(true)
            .create_with_security_attributes_raw(
                name,
                (&mut attrs as *mut SECURITY_ATTRIBUTES).cast(),
            );
        LocalFree(descriptor);
        result
    }
}

pub struct Listener {
    server: NamedPipeServer,
    name: String,
    logon: String,
    _marker: File,
    runtime: Arc<Runtime>,
}

impl Listener {
    pub fn bind(profile: &Path) -> io::Result<Self> {
        let scope = Scope::new(profile)?;
        let mut suffix = [0; 16];
        getrandom::fill(&mut suffix).map_err(|_| denied())?;
        let name = scope.name(suffix);
        let runtime = runtime()?;
        let server = {
            let _entered = runtime.enter();
            instance(&name, &scope.identity.logon, true)?
        };
        // Never replace an existing file or follow an existing link. Windows
        // deletes the marker on last close, including on abrupt desktop exit.
        let mut marker = OpenOptions::new()
            .create_new(true)
            .write(true)
            .share_mode(FILE_SHARE_READ | FILE_SHARE_DELETE)
            .custom_flags(FILE_FLAG_DELETE_ON_CLOSE)
            .open(scope.marker)?;
        marker.write_all(&suffix)?;
        Ok(Self {
            server,
            name,
            logon: scope.identity.logon,
            _marker: marker,
            runtime,
        })
    }

    pub fn try_accept(&mut self) -> io::Result<Stream> {
        let result = self
            .runtime
            .block_on(async {
                tokio::time::timeout(Duration::from_millis(30), self.server.connect()).await
            })
            .map_err(|_| io::ErrorKind::WouldBlock)?;
        let _entered = self.runtime.enter();
        let next = instance(&self.name, &self.logon, false)?;
        let connected = std::mem::replace(&mut self.server, next);
        // A client may leave before connect finishes. Keep listening.
        if result.is_err() {
            return Err(io::ErrorKind::WouldBlock.into());
        }
        Ok(Stream::new(connected, self.runtime.clone()))
    }
}

pub fn connect() -> io::Result<Stream> {
    let exe = std::env::current_exe()?;
    let base = dirs::data_dir()
        .ok_or_else(denied)?
        .join("com.clipkeep.clipboard");
    let (profile, _) = crate::storage_paths(&exe, &base);
    connect_profile(&profile)
}

pub(crate) fn connect_profile(profile: &Path) -> io::Result<Stream> {
    let scope = Scope::new(profile)?;
    let mut marker = OpenOptions::new()
        .read(true)
        .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT)
        .open(&scope.marker)?;
    let meta = marker.metadata()?;
    let mut suffix = [0; 16];
    if !meta.is_file()
        || meta.len() != suffix.len() as u64
        || meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0
    {
        return Err(denied());
    }
    marker.read_exact(&mut suffix)?;
    drop(marker);
    let name = scope.name(suffix);
    let runtime = runtime()?;
    let pipe = {
        let _entered = runtime.enter();
        ClientOptions::new()
            .security_qos_flags(SECURITY_IDENTIFICATION)
            .open(&name)?
    };
    verify_peer(pipe.as_raw_handle(), false)?;
    Ok(Stream::new(pipe, runtime))
}

pub(crate) fn peer_is_current_user(stream: &Stream) -> bool {
    verify_peer(stream.pipe.borrow().as_raw_handle(), true).is_ok()
}

// The shared, line-oriented session runs on a blocking thread. Use overlapped
// pipe I/O so the handshake and writes keep the Unix transport's time limits.
trait Pipe: AsyncRead + AsyncWrite + Unpin + AsRawHandle + Send {}
impl<T: AsyncRead + AsyncWrite + Unpin + AsRawHandle + Send> Pipe for T {}

pub struct Stream {
    pipe: RefCell<Box<dyn Pipe>>,
    read_timeout: Cell<Option<Duration>>,
    write_timeout: Cell<Option<Duration>>,
    runtime: Arc<Runtime>,
}

impl Stream {
    fn new(pipe: impl Pipe + 'static, runtime: Arc<Runtime>) -> Self {
        Self {
            pipe: RefCell::new(Box::new(pipe)),
            read_timeout: Cell::new(None),
            write_timeout: Cell::new(None),
            runtime,
        }
    }

    pub fn set_read_timeout(&self, timeout: Option<Duration>) -> io::Result<()> {
        if timeout == Some(Duration::ZERO) {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        self.read_timeout.set(timeout);
        Ok(())
    }

    pub fn set_write_timeout(&self, timeout: Option<Duration>) -> io::Result<()> {
        if timeout == Some(Duration::ZERO) {
            return Err(io::ErrorKind::InvalidInput.into());
        }
        self.write_timeout.set(timeout);
        Ok(())
    }

    fn wait<T>(
        &self,
        timeout: Option<Duration>,
        io: impl Future<Output = io::Result<T>>,
    ) -> io::Result<T> {
        self.runtime.block_on(async {
            if let Some(limit) = timeout {
                tokio::time::timeout(limit, io)
                    .await
                    .map_err(|_| io::ErrorKind::TimedOut)?
            } else {
                io.await
            }
        })
    }
}

impl Read for &Stream {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        self.wait(self.read_timeout.get(), self.pipe.borrow_mut().read(buf))
    }
}

impl Write for &Stream {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.wait(self.write_timeout.get(), self.pipe.borrow_mut().write(buf))
    }
    fn flush(&mut self) -> io::Result<()> {
        self.wait(self.write_timeout.get(), self.pipe.borrow_mut().flush())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn simultaneous_profiles_route_independently_in_the_same_logon() {
        let first = tempfile::tempdir().unwrap();
        let second = tempfile::tempdir().unwrap();
        let mut a = Listener::bind(first.path()).unwrap();
        let mut b = Listener::bind(second.path()).unwrap();
        let marker = Scope::new(second.path()).unwrap().marker;
        let route = std::fs::read(&marker).unwrap();

        // Connect in reverse order, with both listeners live and the same
        // user, logon, session and program directory on each end.
        let client_b = connect_profile(second.path()).unwrap();
        let client_a = connect_profile(first.path()).unwrap();
        let peer_a = a.try_accept().unwrap();
        let peer_b = b.try_accept().unwrap();
        for peer in [&peer_a, &peer_b] {
            assert!(peer_is_current_user(peer));
            peer.set_read_timeout(Some(Duration::from_secs(2))).unwrap();
        }
        (&client_a).write_all(b"A").unwrap();
        (&client_b).write_all(b"B").unwrap();
        let mut byte = [0];
        (&peer_a).read_exact(&mut byte).unwrap();
        assert_eq!(&byte, b"A");
        (&peer_b).read_exact(&mut byte).unwrap();
        assert_eq!(&byte, b"B");

        drop(a);
        assert!(connect_profile(first.path()).is_err());
        assert_eq!(std::fs::read(&marker).unwrap(), route);
        (&client_b).write_all(b"C").unwrap();
        (&peer_b).read_exact(&mut byte).unwrap();
        assert_eq!(&byte, b"C");
        let _new_client = connect_profile(second.path()).unwrap();
        assert!(peer_is_current_user(&b.try_accept().unwrap()));
        drop(b);
        assert!(!marker.exists());
    }

    #[test]
    fn profiles_are_isolated_and_reenable_replaces_the_route() {
        let first = tempfile::tempdir().unwrap();
        let second = tempfile::tempdir().unwrap();
        let a = Scope::new(first.path()).unwrap();
        let b = Scope::new(second.path()).unwrap();
        assert_ne!(a.name([0; 16]), b.name([0; 16]));
        assert!(connect_profile(first.path()).is_err());
        let mut listener = Listener::bind(first.path()).unwrap();
        assert!(Listener::bind(first.path()).is_err());
        let route = std::fs::read(&a.marker).unwrap();
        assert_eq!(route.len(), 16);
        std::fs::write(&b.marker, &route).unwrap();
        assert!(connect_profile(second.path()).is_err());
        assert!(Listener::bind(second.path()).is_err());
        assert_eq!(std::fs::read(&b.marker).unwrap(), route);
        let client = connect_profile(first.path()).unwrap();
        let peer = listener.try_accept().unwrap();
        assert!(peer_is_current_user(&peer));
        drop(listener);
        assert!(!a.marker.exists());
        assert!(connect_profile(first.path()).is_err());
        let mut listener = Listener::bind(first.path()).unwrap();
        assert_ne!(std::fs::read(&a.marker).unwrap(), route);
        let fresh = connect_profile(first.path()).unwrap();
        let new_peer = listener.try_accept().unwrap();
        (&client).write_all(b"old").unwrap();
        (&fresh).write_all(b"new").unwrap();
        let mut data = [0; 3];
        new_peer
            .set_read_timeout(Some(Duration::from_secs(2)))
            .unwrap();
        (&new_peer).read_exact(&mut data).unwrap();
        assert_eq!(&data, b"new");
        peer.set_read_timeout(Some(Duration::from_millis(100)))
            .unwrap();
        (&peer).read_exact(&mut data).unwrap();
        assert_eq!(&data, b"old");
        assert_eq!(
            (&peer).read(&mut data).unwrap_err().kind(),
            io::ErrorKind::TimedOut
        );
    }

    #[test]
    fn both_ends_reject_other_users_logons_and_sessions_before_the_challenge() {
        let dir = tempfile::tempdir().unwrap();
        let mut listener = Listener::bind(dir.path()).unwrap();
        let client = connect_profile(dir.path()).unwrap();
        let peer = listener.try_accept().unwrap();
        for (pipe, server) in [(&client, false), (&peer, true)] {
            let handle = pipe.pipe.borrow().as_raw_handle();
            let mut expected = Identity::current().unwrap();
            let rejected = |identity: &Identity| {
                assert_eq!(
                    verify_identity(handle, server, identity)
                        .unwrap_err()
                        .kind(),
                    io::ErrorKind::PermissionDenied
                );
            };
            verify_identity(handle, server, &expected).unwrap();
            expected.user.push('0');
            rejected(&expected);
            expected.user.pop();
            expected.logon.push('0');
            rejected(&expected);
            expected.logon.pop();
            expected.session ^= 1;
            rejected(&expected);
            verify_identity(handle, server, &Identity::current().unwrap()).unwrap();
        }
    }

    #[test]
    fn route_is_local_and_bound_to_the_login() {
        for path in [r"relative", r"\\host\share\profile", r"\\.\pipe\invalid"] {
            assert!(local_dir(Path::new(path)).is_err());
        }
        let temp = tempfile::tempdir().unwrap();
        let scope = Scope::new(temp.path()).unwrap();
        let name = scope.name([1; 16]);
        assert!(name.starts_with(r"\\.\pipe\ClipFerry-"));
        assert!(!name.contains(&scope.identity.user));
        assert!(!name.contains(&scope.identity.logon));
    }
}
