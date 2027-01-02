//! Local transport for the desktop and its stdio bridge.
use std::io;
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::{Path, PathBuf};

pub type Stream = UnixStream;

pub struct Listener {
    socket: UnixListener,
    data_dir: PathBuf,
}

impl Listener {
    pub fn bind(data_dir: &Path) -> io::Result<Self> {
        let socket = bind_local_listener(data_dir)?;
        let listener = Self {
            socket,
            data_dir: data_dir.into(),
        };
        listener.socket.set_nonblocking(true)?;
        Ok(listener)
    }

    pub fn try_accept(&mut self) -> io::Result<Stream> {
        let (stream, _) = self.socket.accept()?;
        blocking_session(stream)
    }
}

fn blocking_session(stream: Stream) -> io::Result<Stream> {
    // macOS inherits O_NONBLOCK from the listener. Only accept should poll.
    stream.set_nonblocking(false)?;
    Ok(stream)
}

impl Drop for Listener {
    fn drop(&mut self) {
        let _ = remove_local_socket(&self.data_dir);
    }
}

pub fn connect(socket: &Path) -> io::Result<Stream> {
    let stream = UnixStream::connect(socket)?;
    if !peer_is_current_user(&stream) {
        return Err(io::ErrorKind::PermissionDenied.into());
    }
    Ok(stream)
}

fn remove_local_socket(data_dir: &Path) -> io::Result<()> {
    use std::os::unix::fs::FileTypeExt;
    let path = data_dir.join("mcp").join("clipferry.sock");
    match std::fs::symlink_metadata(&path) {
        Ok(meta) if meta.file_type().is_socket() => std::fs::remove_file(path),
        Ok(_) => Err(io::ErrorKind::AlreadyExists.into()),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error),
    }
}

fn bind_local_listener(data_dir: &Path) -> io::Result<UnixListener> {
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

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::fd::AsRawFd;

    fn nonblocking(stream: &Stream) -> bool {
        // SAFETY: the borrowed stream owns this descriptor for the call.
        let flags = unsafe { libc::fcntl(stream.as_raw_fd(), libc::F_GETFL) };
        assert!(flags >= 0);
        flags & libc::O_NONBLOCK != 0
    }

    #[test]
    fn session_clears_inherited_nonblocking_mode() {
        // Linux accepts blocking sockets even when the listener polls.
        let (_client, peer) = UnixStream::pair().unwrap();
        peer.set_nonblocking(true).unwrap();
        assert!(nonblocking(&peer));
        let session = blocking_session(peer).unwrap();
        assert!(!nonblocking(&session));
    }

    #[test]
    fn listener_polls_but_accepted_session_blocks() {
        let dir = tempfile::tempdir().unwrap();
        let mut listener = Listener::bind(dir.path()).unwrap();
        assert_eq!(
            listener.try_accept().unwrap_err().kind(),
            io::ErrorKind::WouldBlock
        );
        let _client = connect(&dir.path().join("mcp/clipferry.sock")).unwrap();
        let peer = listener.try_accept().unwrap();
        assert!(!nonblocking(&peer));
    }
}
