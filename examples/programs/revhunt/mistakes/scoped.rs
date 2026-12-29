// Rust's scoped handle cannot outlive its scope. Store the already-joined
// result in a non-Copy wrapper to express the same single-use operation.
struct Job<T>(T);

impl<T> Job<T> {
    fn join(self) -> T {
        self.0
    }
}

fn spawn<T: Send, U>(worker: impl FnOnce() -> T + Send, local: impl FnOnce() -> U) -> (Job<T>, U) {
    std::thread::scope(|scope| {
        let task = scope.spawn(worker);
        let answer = local();
        (Job(task.join().unwrap()), answer)
    })
}
