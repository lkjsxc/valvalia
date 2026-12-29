fn main() {
    let strip = vec![3usize, 5];
    let other = strip.clone();
    std::thread::scope(|scope| {
        let worker = scope.spawn(move || strip[0]);
        let local = scope.spawn(move || strip[1]);
        assert_eq!(worker.join().unwrap() + local.join().unwrap(), 8);
    });
}
