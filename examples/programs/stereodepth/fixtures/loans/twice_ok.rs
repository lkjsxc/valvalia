fn main() {
    std::thread::scope(|scope| {
        let worker = scope.spawn(|| 3usize);
        let here = 3usize;
        let first = worker.join().unwrap();
        let second = here;
        assert_eq!(first + second, 6);
    });
}
