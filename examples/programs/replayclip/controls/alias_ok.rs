fn encode(history: &mut u8) { *history += 1; }
fn main() {
    let mut a = 0u8;
    let mut b = 0u8;
    std::thread::scope(|scope| {
        scope.spawn(|| encode(&mut a));
        scope.spawn(|| encode(&mut b));
    });
    assert_eq!(a + b, 2);
}
