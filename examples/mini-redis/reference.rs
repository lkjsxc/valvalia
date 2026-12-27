// Added as a test module in a disposable copy of mini-redis's db.rs.
// Keep the real command parser, database, purge operation and reply writer.
use super::*;
use crate::{Command, Connection, Frame, Shutdown};
use std::io::Cursor;
use tokio::io::AsyncReadExt;
use tokio::net::{TcpListener, TcpStream};

#[tokio::test(start_paused = true)]
async fn expiration_reference() {
    // Suppress Tokio's automatic jumps to the next timer during socket I/O.
    let running = tokio::spawn(async {
        loop {
            tokio::task::yield_now().await
        }
    });
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let mut client = TcpStream::connect(listener.local_addr().unwrap())
        .await
        .unwrap();
    let (peer, _) = listener.accept().await.unwrap();
    peer.set_nodelay(true).unwrap();
    let mut output = Connection::new(peer);
    let (_tx, rx) = broadcast::channel(1);
    let mut shutdown = Shutdown::new(rx);
    let mut transcript = Vec::new();
    let mut expected_time = Instant::now();

    // Upper case writes last one second. A dot advances one second, a
    // minus advances 999 ms, and a plus advances the remaining millisecond.
    let mut traces = vec!["Ab.g".to_owned(), "AB-g+g".to_owned()];
    for length in 0..=4 {
        for n in 0..6usize.pow(length) {
            let word: String = (0..length)
                .rev()
                .map(|i| b"AbBag."[n / 6usize.pow(i) % 6] as char)
                .collect();
            traces.push(word);
        }
    }
    assert_eq!(traces.len(), 1557);
    for word in traces {
        let guard = DbDropGuard::new();
        let db = guard.db();
        transcript.extend_from_slice(word.as_bytes());
        transcript.push(b'|');
        for event in word.bytes() {
            let request: &[u8] = match event {
                b'A' => b"*5\r\n$3\r\nSET\r\n$1\r\nk\r\n$1\r\nA\r\n+EX\r\n:1\r\n",
                b'B' => b"*5\r\n+set\r\n+k\r\n+B\r\n$2\r\npx\r\n$4\r\n1000\r\n",
                b'a' => b"*3\r\n+SET\r\n+k\r\n+A\r\n",
                b'b' => b"*3\r\n+SET\r\n+k\r\n+B\r\n",
                b'g' => b"*2\r\n$3\r\nGET\r\n$1\r\nk\r\n",
                _ => {
                    let ms = match event {
                        b'.' => 1000,
                        b'-' => 999,
                        b'+' => 1,
                        _ => unreachable!(),
                    };
                    let delta = Duration::from_millis(ms);
                    expected_time += delta;
                    time::advance(delta).await;
                    db.shared.purge_expired_keys();
                    continue;
                }
            };
            assert_eq!(Instant::now(), expected_time);
            for end in 0..request.len() {
                assert!(matches!(
                    Frame::check(&mut Cursor::new(&request[..end])),
                    Err(crate::frame::Error::Incomplete)
                ));
            }
            let mut input = Cursor::new(request);
            Frame::check(&mut input).unwrap();
            assert_eq!(input.position(), request.len() as u64);
            input.set_position(0);
            let cmd = Command::from_frame(Frame::parse(&mut input).unwrap()).unwrap();
            cmd.apply(&db, &mut output, &mut shutdown).await.unwrap();
            let start = transcript.len();
            loop {
                transcript.push(client.read_u8().await.unwrap());
                match Frame::check(&mut Cursor::new(&transcript[start..])) {
                    Ok(()) => break,
                    Err(crate::frame::Error::Incomplete) => (),
                    Err(e) => panic!("{:?}", e),
                }
            }
        }
        transcript.push(b'\n');
    }
    output
        .write_frame(&Frame::Simple("END".into()))
        .await
        .unwrap();
    drop(output);
    let mut tail = Vec::new();
    client.read_to_end(&mut tail).await.unwrap();
    assert_eq!(tail, b"+END\r\n");
    assert_eq!(Instant::now(), expected_time);
    running.abort();
    std::fs::write("expected.resp", transcript).unwrap();
}
