// Reference for a unit square at 8 units/em. Recompute the overlap with
// both cells independently. Cache the same two phases in the reused run.
use std::hint::black_box;
use std::io::{Read, Write};
use std::time::Instant;

fn dot(size: i32, phase: i32) -> [u8; 2] {
    let side = size * 8;
    [0, 64].map(|x| {
        let span = (x + 64).min(phase + side) - x.max(phase);
        ((255 * side * span.max(0) + 2048) / 4096) as u8
    })
}
fn main() {
    let mut data = Vec::new();
    std::io::stdin().read_to_end(&mut data).unwrap();
    let count = u32::from_le_bytes(data[..4].try_into().unwrap()) as usize;
    assert_eq!(
        &data[5..],
        b"GS1\x01\x0a\0\x0c\0\x1c\0.\0\x02\x0d\0\0\0\0\x01\x01\0\x01\x01\x01\x01\0\x01\x03"
    );
    for size in [4, 6, 8] {
        let count = if data[4] == 0 {
            count
        } else {
            let index = (size as usize - 4) / 2;
            (count + 2 - index) / 3
        };
        for reuse in [false, true] {
            let mut pixels = vec![0; 2 * count];
            let start = Instant::now();
            if reuse {
                let pattern = [dot(size, 0), dot(size, 8)].concat();
                let mut used = pixels.len().min(4);
                pixels[..used].copy_from_slice(&pattern[..used]);
                while used < pixels.len() {
                    let n = used.min(pixels.len() - used);
                    pixels.copy_within(0..n, used);
                    used += n;
                }
            } else {
                for (i, p) in pixels.chunks_exact_mut(2).enumerate() {
                    p.copy_from_slice(&dot(size, black_box((i % 2) as i32 * 8)));
                }
            }
            let ns = start.elapsed().as_nanos();
            println!("{size} {reuse} {count} {ns}");
            std::io::stdout().write_all(&pixels).unwrap();
        }
    }
}
