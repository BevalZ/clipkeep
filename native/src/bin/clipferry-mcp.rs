#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[cfg(unix)]
fn main() {
    use clipkeep_lib::mcp::{
        RpcMethod, parse_rpc_request, peer_is_current_user, protocol_error, read_frame,
    };
    use serde::Deserialize;
    use std::env;
    use std::io::{self, BufReader, Write};
    use std::os::unix::net::UnixStream;
    use std::path::PathBuf;

    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Challenge {
        kind: String,
        challenge: String,
    }
    #[derive(serde::Serialize)]
    struct Auth<'a> {
        kind: &'static str,
        challenge: &'a str,
    }
    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Ready {
        kind: String,
        ok: bool,
    }

    let mut args = env::args().skip(1);
    let mut socket = None;
    while let Some(arg) = args.next() {
        if arg == "--socket" {
            socket = args.next().map(PathBuf::from);
        } else if arg != "--stdio" {
            eprintln!("clipferry-mcp: unsupported argument");
            std::process::exit(2);
        }
    }
    let socket = socket.or_else(|| env::var_os("CLIPFERRY_MCP_SOCKET").map(PathBuf::from));
    let Some(socket) = socket else {
        eprintln!("clipferry-mcp: --socket is required");
        std::process::exit(2);
    };
    let stream = UnixStream::connect(socket).unwrap_or_else(|_| {
        eprintln!("clipferry-mcp: ClipFerry MCP is unavailable");
        std::process::exit(3);
    });
    if !peer_is_current_user(&stream) {
        eprintln!("clipferry-mcp: ClipFerry MCP is unavailable");
        std::process::exit(3);
    }
    let mut writer = &stream;
    let mut reader = BufReader::new(&stream);
    let mut line = Vec::new();
    if !matches!(read_frame(&mut reader, &mut line), Ok(true)) {
        eprintln!("clipferry-mcp: invalid local handshake");
        std::process::exit(3);
    }
    let challenge: Challenge = serde_json::from_slice(&line).unwrap_or_else(|_| {
        eprintln!("clipferry-mcp: invalid local handshake");
        std::process::exit(3);
    });
    if challenge.kind != "challenge" {
        eprintln!("clipferry-mcp: invalid local handshake");
        std::process::exit(3);
    }
    let mut auth = serde_json::to_vec(&Auth {
        kind: "auth",
        challenge: &challenge.challenge,
    })
    .unwrap();
    auth.push(b'\n');
    writer.write_all(&auth).unwrap_or_else(|_| {
        eprintln!("clipferry-mcp: authentication failed");
        std::process::exit(3);
    });
    if !matches!(read_frame(&mut reader, &mut line), Ok(true)) {
        eprintln!("clipferry-mcp: authentication failed");
        std::process::exit(3);
    }
    let ready: Ready = serde_json::from_slice(&line).unwrap_or_else(|_| {
        eprintln!("clipferry-mcp: authentication failed");
        std::process::exit(3);
    });
    if ready.kind != "ready" || !ready.ok {
        eprintln!("clipferry-mcp: authentication failed");
        std::process::exit(3);
    }

    let mut stdin = io::stdin().lock();
    let mut stdout = io::stdout().lock();
    let mut standard = false;
    loop {
        match read_frame(&mut stdin, &mut line) {
            Ok(false) => break,
            Ok(true) => {}
            Err(_) => invalid_message(),
        }
        let body = &line[..line.len() - 1];
        let Ok(request) = parse_rpc_request(body) else {
            let Some(error) = protocol_error(body) else {
                continue;
            };
            // A discovery probe can precede initialize. Let newer clients
            // fall back to the supported handshake on this same stream.
            if !standard && !is_handshake_probe(body) {
                invalid_message();
            }
            line = serde_json::to_vec(&error).unwrap();
            line.push(b'\n');
            output(&mut stdout, &line);
            continue;
        };
        standard |= matches!(request.method, RpcMethod::Initialize(Some(_)));
        if writer.write_all(&line).is_err() {
            disconnected();
        }
        if request.method == RpcMethod::Initialized {
            continue;
        }
        if !matches!(read_frame(&mut reader, &mut line), Ok(true)) {
            disconnected();
        }
        output(&mut stdout, &line);
    }

    fn output(stdout: &mut impl Write, line: &[u8]) {
        if stdout.write_all(line).and_then(|_| stdout.flush()).is_err() {
            std::process::exit(3);
        }
    }

    fn invalid_message() -> ! {
        eprintln!("clipferry-mcp: invalid message");
        std::process::exit(2);
    }

    fn disconnected() -> ! {
        eprintln!("clipferry-mcp: local service disconnected");
        std::process::exit(3);
    }

    fn is_handshake_probe(body: &[u8]) -> bool {
        serde_json::from_slice::<serde_json::Value>(body).is_ok_and(|request| {
            matches!(
                request["method"].as_str(),
                Some("server/discover" | "initialize")
            )
        })
    }
}

#[cfg(not(unix))]
fn main() {
    eprintln!("clipferry-mcp: local stdio bridge is not available on this platform yet");
    std::process::exit(3);
}
