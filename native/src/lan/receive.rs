//! Receiver-side state for one local pairing key, independent of TCP connections.
use crate::lan_wire::{Message, assemble, encrypt_payload, make_ack, read_frame};
use std::collections::VecDeque;
use std::io::{Read, Write};
use std::sync::Mutex;

const CONTENT_LIMIT: usize = 4096;
const PAIR_LIMIT: usize = 256;

pub(super) enum Delivery {
    Text(String),
    Image(Vec<u8>),
    Pair(String),
}

#[derive(PartialEq)]
enum ContentId {
    Single([u8; 12]),
    Chunked([u8; 16]),
}

#[derive(Default)]
struct Seen {
    content: VecDeque<ContentId>,
    // Frequent clipboard traffic must not evict return-pairing requests.
    pairs: VecDeque<[u8; 12]>,
}

#[derive(Default)]
pub(super) struct ReceiveSession {
    seen: Mutex<Seen>,
}

fn deliver_once<T: PartialEq>(
    window: &mut VecDeque<T>,
    limit: usize,
    id: T,
    deliver: impl FnOnce() -> Result<(), String>,
) -> Result<(), String> {
    if window.contains(&id) {
        return Err("已处理过的局域网请求".into());
    }
    deliver()?;
    if window.len() == limit {
        window.pop_front();
    }
    window.push_back(id);
    Ok(())
}

impl ReceiveSession {
    /// Called only after the old worker has stopped and the new key is persisted.
    pub(super) fn reset(&self) {
        let mut seen = self.seen.lock().unwrap_or_else(|e| e.into_inner());
        *seen = Seen::default();
        self.seen.clear_poison();
    }

    /// Process one connection. A successful delivery commits the ID even if the
    /// peer disconnects before receiving the ACK. Probes never consume slots.
    pub(super) fn receive(
        &self,
        io: &mut (impl Read + Write),
        key: &[u8; 32],
        deliver: impl FnOnce(Delivery) -> Result<(), String>,
    ) -> Result<(), String> {
        let (first, nonce) = read_frame(io, key)?;
        let transfer = match &first {
            Message::Chunk { id, .. } => Some(*id),
            _ => None,
        };
        let delivery = match assemble(io, key, first)? {
            Message::Probe(challenge) => {
                let reply = encrypt_payload(key, b"CKR1", &challenge)?;
                return io.write_all(&reply).map_err(|e| e.to_string());
            }
            Message::CapabilityProbe(challenge) => {
                let mut response = [0; 33];
                response[..32].copy_from_slice(&challenge);
                response[32] = 1;
                let reply = encrypt_payload(key, b"CKR2", &response)?;
                return io.write_all(&reply).map_err(|e| e.to_string());
            }
            Message::Text(text) => Delivery::Text(text),
            Message::Image(png) => Delivery::Image(png),
            Message::Pair(json) => Delivery::Pair(json),
            _ => return Err("非预期的局域网消息".into()),
        };

        // Serialize the check and all local effects, never socket reads/writes.
        // Failed saves must neither reserve an ID nor evict a successful one.
        {
            let mut seen = self.seen.lock().map_err(|e| e.to_string())?;
            if matches!(delivery, Delivery::Pair(_)) {
                deliver_once(&mut seen.pairs, PAIR_LIMIT, nonce, || deliver(delivery))?;
            } else {
                let id = transfer.map_or(ContentId::Single(nonce), ContentId::Chunked);
                deliver_once(&mut seen.content, CONTENT_LIMIT, id, || deliver(delivery))?;
            }
        }

        let ack = match transfer {
            Some(id) => encrypt_payload(key, b"CKA2", &id)?,
            None => make_ack(key)?.to_vec(),
        };
        io.write_all(&ack).map_err(|e| e.to_string())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fifo_bounds_and_order_survive_rejection_and_failed_saves() {
        for limit in [PAIR_LIMIT, CONTENT_LIMIT] {
            let mut window = VecDeque::new();
            for id in 0..limit {
                deliver_once(&mut window, limit, id, || Ok(())).unwrap();
            }
            assert!(deliver_once(&mut window, limit, 0, || panic!()).is_err());
            assert!(deliver_once(&mut window, limit, limit, || Err("failed".into())).is_err());
            assert_eq!(window.len(), limit);
            assert_eq!(window.front(), Some(&0));
            deliver_once(&mut window, limit, limit, || Ok(())).unwrap();
            assert_eq!(window.len(), limit);
            assert_eq!(window.front(), Some(&1));
            deliver_once(&mut window, limit, 0, || Ok(())).unwrap();
            assert_eq!(window.len(), limit);
            assert_eq!(window.back(), Some(&0));
        }
    }
}
