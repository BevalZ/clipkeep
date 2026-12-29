//! Exercise the production receive path with temporary storage and a recording clipboard.
use super::*;
use crate::{db, images};
use std::io::Cursor;

fn receiver(path: &Path) -> Core {
    let lan = LanService::new(path);
    lan.set_copy_received(true).unwrap();
    Core {
        db: Mutex::new(db::open(Path::new(":memory:")).unwrap()),
        history: None,
        images: images::ImageStore::new(path).unwrap(),
        lan,
        settings: Default::default(),
        settings_file: crate::SettingsFile::new(path),
        position_dirty: Default::default(),
        data_dir: path.to_owned(),
        portable_data: false,
        next_expiry_check: Default::default(),
        pending_import: Default::default(),
        pending_import_revision: Default::default(),
    }
}

fn receiver_key(core: &Core) -> [u8; 32] {
    decode_key(&core.lan.config.lock().unwrap().receive_key).unwrap()
}

#[derive(Default)]
struct Effects {
    text: Vec<String>,
    images: Vec<String>,
    peers: usize,
    captures: usize,
}

impl Effects {
    fn record(&mut self, effect: Effect<'_>) {
        match effect {
            Effect::CopyText(text) => self.text.push(text.into()),
            Effect::CopyImage(img) => self.images.push(images::hash(img)),
            Effect::PeersChanged => self.peers += 1,
            Effect::Captured => self.captures += 1,
        }
    }

    fn send(&mut self, core: &Core, wire: &[u8], host: u8) -> Result<Vec<u8>, String> {
        let mut io = Cursor::new(wire.to_vec());
        let source = Ipv4Addr::new(192, 168, 1, host).into();
        let result = receive_into(&mut io, &receiver_key(core), core, source, |e| {
            self.record(e)
        });
        let mut bytes = io.into_inner();
        if result.is_err() {
            assert_eq!(bytes, wire, "a rejected request must not be acknowledged");
        }
        result.map(|()| bytes.split_off(wire.len()))
    }
}

fn chunked(key: &[u8; 32], id: [u8; 16], kind: &[u8; 4], data: &[u8]) -> Vec<u8> {
    let total = data.len().div_ceil(CHUNK_BYTES) as u32;
    let mut wire = Vec::new();
    for (i, bytes) in data.chunks(CHUNK_BYTES).enumerate() {
        wire.extend(
            encrypt_chunk(key, &id, kind, i as u32, total, data.len() as u64, bytes).unwrap(),
        );
    }
    wire
}

#[test]
fn old_frame_cannot_restore_pending_delete_but_fresh_copy_can() {
    let dir = tempfile::tempdir().unwrap();
    let core = receiver(dir.path());
    let mut effects = Effects::default();
    let key = receiver_key(&core);
    let wire = encrypt_frame(&key, "重复内容").unwrap();
    let ack = effects.send(&core, &wire, 2).unwrap();
    verify_ack(&key, &ack.try_into().unwrap()).unwrap();
    let state = || {
        core.conn()
            .unwrap()
            .query_row(
                "SELECT id, updated_at, use_count, delete_at FROM clips",
                [],
                |r| {
                    Ok((
                        r.get::<_, i64>(0)?,
                        r.get::<_, i64>(1)?,
                        r.get::<_, i64>(2)?,
                        r.get::<_, Option<i64>>(3)?,
                    ))
                },
            )
            .unwrap()
    };
    let id = state().0;
    db::batch_update(&core.conn().unwrap(), &[id], db::BatchAction::Delete, None).unwrap();
    let before = state();
    assert!(before.3.is_some());
    assert!(effects.send(&core, &wire, 2).is_err());
    assert!(effects.send(&core, &wire, 3).is_err());
    assert_eq!(state(), before);
    assert_eq!(effects.text, ["重复内容"]);
    assert_eq!(effects.captures, 1);

    let fresh = encrypt_frame(&key, "重复内容").unwrap();
    effects.send(&core, &fresh, 2).unwrap();
    assert_eq!(state().2, before.2 + 1);
    assert_eq!(state().3, None);
    assert_eq!(effects.text.len(), 2);
    assert_eq!(effects.captures, 2);
}

#[test]
fn single_and_chunked_png_only_write_once_per_request() {
    let dir = tempfile::tempdir().unwrap();
    let core = receiver(dir.path());
    let mut effects = Effects::default();
    let key = receiver_key(&core);
    let mut png = Cursor::new(Vec::new());
    image::RgbaImage::from_pixel(2, 1, image::Rgba([1, 2, 3, 255]))
        .write_to(&mut png, image::ImageFormat::Png)
        .unwrap();
    let png = png.into_inner();
    let hash = images::hash(&images::decode_png(&png).unwrap());
    let single = encrypt_payload(&key, b"CKI1", &png).unwrap();
    let chunk = chunked(&key, [7; 16], b"CKI1", &png);
    for (n, wire) in [&single, &chunk].into_iter().enumerate() {
        let ack = effects.send(&core, wire, 2).unwrap();
        if n == 0 {
            verify_ack(&key, &ack.try_into().unwrap()).unwrap();
        } else {
            assert_eq!(
                read_message(&mut ack.as_slice(), &key).unwrap(),
                Message::ChunkReceipt([7; 16])
            );
        }
        assert_eq!(effects.images.last(), Some(&hash));
        let file = images::ImageStore::file_name(&hash);
        assert!(core.images.original_file_path(&file).is_some());
        let id = db::list(&core.conn().unwrap(), db::Scope::All, "").unwrap()[0].id;
        let files = db::delete(&core.conn().unwrap(), id).unwrap();
        core.drop_files(&files);
        assert!(core.images.original_file_path(&file).is_none());
        assert!(effects.send(&core, wire, 3).is_err());
        assert!(core.images.original_file_path(&file).is_none());
        assert!(
            db::list(&core.conn().unwrap(), db::Scope::All, "")
                .unwrap()
                .is_empty()
        );
        assert_eq!((effects.images.len(), effects.captures), (n + 1, n + 1));
    }
}

#[test]
fn return_pairing_stays_removed_even_from_another_address() {
    let dir = tempfile::tempdir().unwrap();
    let core = receiver(dir.path());
    let mut effects = Effects::default();
    let key = receiver_key(&core);
    let pair = serde_json::json!({"name":"phone","key":URL_SAFE_NO_PAD.encode([3;32])}).to_string();
    let wire = encrypt_payload(&key, b"CKP1", pair.as_bytes()).unwrap();
    // A busy receiver must neither block worker shutdown nor consume the request.
    let guard = core.lan.operation.lock().unwrap();
    assert!(effects.send(&core, &wire, 2).is_err());
    drop(guard);
    let ack = effects.send(&core, &wire, 2).unwrap();
    verify_ack(&key, &ack.try_into().unwrap()).unwrap();
    assert!(core.lan.peer("192.168.1.2:45788").is_ok());
    core.lan.remove_peer("192.168.1.2:45788").unwrap();
    let config = std::fs::read(&core.lan.path).unwrap();
    for host in [2, 3] {
        assert!(effects.send(&core, &wire, host).is_err());
    }
    assert_eq!(std::fs::read(&core.lan.path).unwrap(), config);
    assert!(core.lan.state().unwrap().peers.is_empty());
    assert_eq!((effects.peers, effects.captures), (1, 1));
    assert!(effects.text.is_empty());
}

#[test]
fn failed_storage_can_retry_but_lost_ack_cannot_trigger_another_copy() {
    let dir = tempfile::tempdir().unwrap();
    let core = receiver(dir.path());
    let mut effects = Effects::default();
    let key = receiver_key(&core);
    let wire = encrypt_frame(&key, "一次").unwrap();
    core.conn()
        .unwrap()
        .execute_batch("PRAGMA query_only=ON")
        .unwrap();
    assert!(effects.send(&core, &wire, 2).is_err());
    core.conn()
        .unwrap()
        .execute_batch("PRAGMA query_only=OFF")
        .unwrap();
    assert_eq!(effects.captures, 0);
    assert!(effects.text.is_empty());

    // This fixed-size buffer accepts the request but has no space for the reply.
    let mut buffer = wire.clone();
    let mut io = Cursor::new(buffer.as_mut_slice());
    let ip = Ipv4Addr::LOCALHOST.into();
    assert!(receive_into(&mut io, &key, &core, ip, |e| effects.record(e)).is_err());
    assert!(effects.send(&core, &wire, 2).is_err());
    assert_eq!(effects.text, ["一次"]);
    assert_eq!(effects.captures, 1);
    assert_eq!(
        db::list(&core.conn().unwrap(), db::Scope::All, "")
            .unwrap()
            .len(),
        1
    );
}

#[test]
fn incomplete_or_invalid_chunks_do_not_consume_a_transfer_id() {
    let dir = tempfile::tempdir().unwrap();
    let core = receiver(dir.path());
    let mut effects = Effects::default();
    let key = receiver_key(&core);
    let text = "中".repeat(CHUNK_BYTES / 3 + 2);
    let build = |id| chunked(&key, [id; 16], b"CKL1", text.as_bytes());
    let wire = build(1);
    let mut corrupt = wire.clone();
    *corrupt.last_mut().unwrap() ^= 1;
    assert!(effects.send(&core, &corrupt, 2).is_err());
    assert!(effects.send(&core, &wire[..wire.len() - 1], 2).is_err());
    assert_eq!(effects.captures, 0);
    let ack = effects.send(&core, &wire, 2).unwrap();
    assert_eq!(
        read_message(&mut ack.as_slice(), &key).unwrap(),
        Message::ChunkReceipt([1; 16])
    );
    assert!(effects.send(&core, &wire, 3).is_err());
    // Changing only the per-frame nonces doesn't make a new transfer.
    assert!(effects.send(&core, &build(1), 2).is_err());
    assert_eq!(effects.text, [text.as_str()]);
    effects.send(&core, &build(2), 2).unwrap();
    assert_eq!((effects.captures, effects.text.len()), (2, 2));
}

#[test]
fn malformed_frames_and_probes_never_deliver_or_poison_the_window() {
    let session = ReceiveSession::default();
    let key = [13; 32];
    let wire = encrypt_frame(&key, "消息").unwrap();
    let mut broken = wire.clone();
    *broken.last_mut().unwrap() ^= 1;
    for bad in [
        broken,
        encrypt_payload(&key, b"CKR1", &[6; 32]).unwrap(),
        encrypt_payload(&key, b"CKA2", &[7; 16]).unwrap(),
    ] {
        assert!(
            session
                .receive(&mut Cursor::new(bad), &key, |_| panic!())
                .is_err()
        );
    }
    for request in [b"CKH1", b"CKH2"] {
        let probe = encrypt_payload(&key, request, &[8; 32]).unwrap();
        for _ in 0..2 {
            let mut io = Cursor::new(probe.clone());
            session.receive(&mut io, &key, |_| panic!()).unwrap();
            let response = read_message(&mut &io.get_ref()[probe.len()..], &key).unwrap();
            let mut expected = [8; 33];
            expected[32] = 1;
            assert_eq!(
                response,
                if request == b"CKH1" {
                    Message::ProbeReply([8; 32])
                } else {
                    Message::CapabilityReply(expected)
                }
            );
        }
    }
    session
        .receive(&mut Cursor::new(wire.clone()), &key, |_| Ok(()))
        .unwrap();
    assert!(
        session
            .receive(&mut Cursor::new(wire), &key, |_| panic!())
            .is_err()
    );
}

#[test]
fn concurrent_duplicate_has_one_delivery_and_one_receipt() {
    let key = [14; 32];
    let session = ReceiveSession::default();
    let wire = encrypt_frame(&key, "并发").unwrap();
    let barrier = std::sync::Barrier::new(8);
    let deliveries = std::sync::atomic::AtomicUsize::new(0);
    let attempt = || {
        let mut io = Cursor::new(wire.clone());
        barrier.wait();
        let result = session.receive(&mut io, &key, |_| {
            deliveries.fetch_add(1, Ordering::Relaxed);
            Ok(())
        });
        assert_eq!(
            io.get_ref().len(),
            wire.len() + if result.is_ok() { 30 } else { 0 }
        );
        result.is_ok()
    };
    let successes = thread::scope(|s| {
        let workers: Vec<_> = (0..8).map(|_| s.spawn(attempt)).collect();
        workers
            .into_iter()
            .map(|w| w.join().unwrap())
            .filter(|&ok| ok)
            .count()
    });
    assert_eq!(successes, 1);
    assert_eq!(deliveries.load(Ordering::Relaxed), 1);
}

#[test]
fn only_a_persisted_key_rotation_starts_a_new_session() {
    let dir = tempfile::tempdir().unwrap();
    let core = receiver(dir.path());
    let mut effects = Effects::default();
    let first = receiver_key(&core);
    let next = [33; 32];
    let frame = |key| chunked(key, [42; 16], b"CKL1", b"hello");
    let old = frame(&first);
    let new = frame(&next);
    core.lan.set_copy_received(false).unwrap();
    effects.send(&core, &old, 2).unwrap();
    core.lan.set_copy_received(true).unwrap();
    assert!(effects.send(&core, &old, 2).is_err());
    let _rotation = core.lan.operation.lock().unwrap();
    // A directory at the destination forces the atomic rename to fail on all platforms.
    let path = &core.lan.path;
    let saved = path.with_extension("previous");
    std::fs::rename(path, &saved).unwrap();
    std::fs::create_dir(path).unwrap();
    assert!(core.lan.replace_receive_key(next).is_err());
    std::fs::remove_dir(path).unwrap();
    std::fs::rename(saved, path).unwrap();
    assert_eq!(receiver_key(&core), first);
    assert!(effects.send(&core, &old, 2).is_err());
    assert!(effects.send(&core, &new, 2).is_err());
    assert!(effects.text.is_empty());
    core.lan.replace_receive_key(next).unwrap();
    let saved: Config = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
    assert_eq!(decode_key(&saved.receive_key).unwrap(), next);
    assert!(effects.send(&core, &old, 2).is_err());
    effects.send(&core, &new, 2).unwrap();
    assert!(effects.send(&core, &new, 2).is_err());
    assert_eq!(effects.text, ["hello"]);
    assert_eq!(effects.captures, 2);
}

#[path = "../../tests/lan/android.rs"]
mod android;
