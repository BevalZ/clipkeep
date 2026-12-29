//! Opt-in TCP interop with the original v0.15.0 Java sources, without starting an Android app.
use super::*;
use std::process::{Child, Command};
use std::time::Instant;

fn compile_legacy_peer(dir: &Path) {
    let android = std::env::var_os("ANDROID_JAR").expect("set ANDROID_JAR to SDK 35 android.jar");
    let mut javac = Command::new("javac");
    javac
        .args(["--release", "17", "-encoding", "UTF-8", "-cp"])
        .arg(android)
        .arg("-d")
        .arg(dir);
    for class in ["LanProtocol", "Transfer", "ClipStore", "Images"] {
        let path = format!("android/app/src/main/java/com/clipkeep/android/{class}.java");
        let source = Command::new("git")
            .args([
                "show",
                &format!("2eacb15be819c2812688a47f8658843aa6d1cd26:{path}"),
            ])
            .output()
            .unwrap();
        assert!(source.status.success(), "fetch v0.15.0 history first");
        let file = dir.join(format!("{class}.java"));
        std::fs::write(&file, source.stdout).unwrap();
        javac.arg(file);
    }
    assert!(
        javac
            .arg("tests/lan/LegacyPeer.java")
            .status()
            .unwrap()
            .success()
    );
}

struct PeerProcess(Child);

impl Drop for PeerProcess {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

impl PeerProcess {
    fn accept(&mut self, listener: &TcpListener) -> (TcpStream, SocketAddr) {
        let start = Instant::now();
        loop {
            match listener.accept() {
                Ok(connection) => return connection,
                Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => {
                    assert!(
                        self.0.try_wait().unwrap().is_none(),
                        "Java peer exited early"
                    );
                    assert!(
                        start.elapsed() < Duration::from_secs(20),
                        "Java peer timed out"
                    );
                    thread::sleep(Duration::from_millis(10));
                }
                Err(e) => panic!("{e}"),
            }
        }
    }
}

#[test]
#[ignore = "requires v0.15.0 git history, JDK 17+, ANDROID_JAR and free loopback port 45788"]
fn android_015_loopback() {
    let dir = tempfile::tempdir().unwrap();
    compile_legacy_peer(dir.path());
    let core = receiver(dir.path());
    let key = receiver_key(&core);
    let mut effects = Effects::default();
    std::fs::write(dir.path().join("into-rust"), key).unwrap();
    let png = |name: &str, width: u32, height: u32| {
        let mut pixels = vec![0u8; (width * height * 4) as usize];
        getrandom::fill(&mut pixels).unwrap();
        let mut out = Cursor::new(Vec::new());
        image::RgbaImage::from_raw(width, height, pixels)
            .unwrap()
            .write_to(&mut out, image::ImageFormat::Png)
            .unwrap();
        let bytes = out.into_inner();
        std::fs::write(dir.path().join(name), &bytes).unwrap();
        bytes
    };
    let small = png("small.png", 2, 2);
    let large = png("large.png", 512, 352);
    let server = TcpListener::bind((Ipv4Addr::new(127, 0, 0, 3), PORT)).unwrap();
    server.set_nonblocking(true).unwrap();
    let mut child = PeerProcess(
        Command::new("java")
            .arg("-cp")
            .arg(dir.path())
            .arg("com.clipkeep.android.LegacyPeer")
            .arg(dir.path())
            .spawn()
            .unwrap(),
    );
    for _ in 0..10 {
        let (mut stream, address) = child.accept(&server);
        assert!(address.ip().is_loopback());
        stream.set_nonblocking(false).unwrap();
        receive_into(
            &mut DeadlineIo::new(&mut stream),
            &key,
            &core,
            address.ip(),
            |e| effects.record(e),
        )
        .unwrap();
    }
    assert_eq!(effects.captures, 7);
    assert_eq!(
        effects.text,
        [
            "拾贴 🪟 Windows ↔ Android 0.15.0".to_string(),
            "t".repeat(CHUNK_BYTES),
            "f".repeat(CHUNK_BYTES + 1),
            "a".repeat(lan_wire::MAX_TEXT_BYTES)
        ]
    );
    for (i, png) in [&small, &large].into_iter().enumerate() {
        assert_eq!(
            effects.images[i],
            images::hash(&images::decode_png(png).unwrap())
        );
    }
    assert_eq!(effects.peers, 1);
    let code = URL_SAFE_NO_PAD.encode(std::fs::read(dir.path().join("into-java")).unwrap());
    assert_eq!(core.lan.config.lock().unwrap().peers[0].key, code);
    let peer = Peer {
        name: "v0.15.0".into(),
        address: "127.0.0.4:45788".into(),
        key: code,
    };
    for text in effects.text {
        peer.send_text(&text).unwrap();
    }
    peer.send_image(&small).unwrap();
    peer.send_image(&large).unwrap();
    assert!(child.0.wait().unwrap().success());
    assert_eq!(
        db::list(&core.conn().unwrap(), db::Scope::All, "")
            .unwrap()
            .len(),
        6
    );
}
