//! Single, cancellable WAL reader for the history panel. Writes and maintenance
//! stay on the original connection and cannot be interrupted by UI messages.
use rusqlite::{Connection, OpenFlags};
use std::collections::VecDeque;
use std::path::Path;
use std::sync::{Arc, Mutex};

pub struct HistoryReader {
    conn: Mutex<Connection>,
    // An invalidation can overtake its request while Tauri queues blocking
    // workers. Keep only recent, short request IDs, never query text or rows.
    cancelled: Arc<Mutex<VecDeque<String>>>,
}

impl HistoryReader {
    pub fn open(path: &Path) -> rusqlite::Result<Self> {
        let conn = Connection::open_with_flags(
            path,
            OpenFlags::SQLITE_OPEN_READ_ONLY | OpenFlags::SQLITE_OPEN_NO_MUTEX,
        )?;
        conn.execute_batch(
            "PRAGMA query_only=ON; PRAGMA cache_size=-2048; PRAGMA mmap_size=0; PRAGMA temp_store=FILE;",
        )?;
        // Check database access now so startup can fall back to the writer on
        // filesystems that cannot open the WAL from a second read-only handle.
        let mode: String = conn.query_row("PRAGMA journal_mode", [], |row| row.get(0))?;
        if !mode.eq_ignore_ascii_case("wal") {
            return Err(rusqlite::Error::InvalidQuery);
        }
        conn.set_prepared_statement_cache_capacity(8);
        Ok(Self {
            conn: Mutex::new(conn),
            cancelled: Arc::default(),
        })
    }

    pub fn cancel(&self, request: String) {
        if request.len() <= 64
            && let Ok(mut cancelled) = self.cancelled.lock()
        {
            if cancelled.len() >= 16 {
                cancelled.pop_front();
            }
            cancelled.push_back(request);
        }
    }

    pub fn read<T>(
        &self,
        request: Option<String>,
        work: impl FnOnce(&Connection) -> rusqlite::Result<T>,
    ) -> rusqlite::Result<T> {
        let mut conn = self
            .conn
            .lock()
            .map_err(|_| rusqlite::Error::InvalidQuery)?;
        // One consistent snapshot for rank + page or cleanup preview + list.
        let tx = conn.transaction()?;
        if let Some(id) = request {
            let ids = Arc::clone(&self.cancelled);
            let cancelled = move || ids.lock().is_ok_and(|ids| ids.contains(&id));
            if cancelled() {
                return Err(rusqlite::Error::SqliteFailure(
                    rusqlite::ffi::Error::new(rusqlite::ffi::SQLITE_INTERRUPT),
                    None,
                ));
            }
            tx.progress_handler(1500, Some(cancelled))?;
        }
        let result = work(&tx);
        // Always clear the handler before finishing or reusing the connection.
        tx.progress_handler(0, None::<fn() -> bool>)?;
        let result = result?;
        tx.commit()?;
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use rusqlite::ErrorCode;
    use std::sync::mpsc;
    use std::thread;

    #[test]
    fn reads_have_a_stable_snapshot_and_see_later_commits() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("history.db");
        let writer = crate::db::open(&path).unwrap();
        let reader = HistoryReader::open(&path).unwrap();
        let count =
            |c: &Connection| c.query_row("SELECT count(*) FROM clips", [], |r| r.get::<_, i64>(0));
        reader
            .read(None, |r| {
                assert_eq!(count(r)?, 0);
                writer.execute(
                    "INSERT INTO clips(kind,content,hash,created_at,updated_at)
                     VALUES('text','text','a',1,1)",
                    [],
                )?;
                assert_eq!(count(r)?, 0);
                Ok(())
            })
            .unwrap();
        assert_eq!(reader.read(None, count).unwrap(), 1);
        assert!(
            reader
                .read(None, |r| r.execute("DELETE FROM clips", []))
                .is_err()
        );
        assert_eq!(count(&writer).unwrap(), 1);
    }

    #[test]
    fn cancel_only_the_requested_read_even_when_queued() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("history.db");
        let writer = crate::db::open(&path).unwrap();
        let reader = Arc::new(HistoryReader::open(&path).unwrap());
        let (tx, rx) = mpsc::channel();
        let started = Arc::clone(&reader);
        let job = thread::spawn(move || {
            started.read(Some("old".into()), |conn| {
                tx.send(()).unwrap();
                conn.query_row(
                    "WITH RECURSIVE seq(n) AS (
                       VALUES(0) UNION ALL SELECT n+1 FROM seq WHERE n<100000000
                     ) SELECT sum(n) FROM seq",
                    [],
                    |r| r.get::<_, i64>(0),
                )
            })
        });
        rx.recv().unwrap();
        reader.cancel("old".into());
        assert_eq!(
            job.join().unwrap().unwrap_err().sqlite_error_code(),
            Some(ErrorCode::OperationInterrupted)
        );
        reader.cancel("queued".into());
        assert!(
            reader
                .read(Some("queued".into()), |_| -> rusqlite::Result<()> {
                    panic!("stale job started")
                })
                .is_err()
        );
        reader.cancel("old".into());
        crate::db::create_group(&writer, "new").unwrap();
        assert_eq!(
            reader
                .read(Some("new".into()), crate::db::list_groups)
                .unwrap()
                .len(),
            1
        );
    }
}
