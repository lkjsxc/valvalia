fn main() {
    std::thread::scope(|scope| {
        let worker = scope.spawn(|| 3usize);
        let here = 3usize;
        let first = worker.join().unwrap();
        let second = worker.join().unwrap();
        assert_eq!(first + second, 6);
    });
}
