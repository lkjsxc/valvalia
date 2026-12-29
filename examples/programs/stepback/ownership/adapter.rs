mod task {
    pub struct Join<T>(T);
    impl<T> Join<T> {
        pub fn join(self) -> T {
            self.0
        }
    }
    pub fn spawn<T: Send, U>(
        worker: impl FnOnce() -> T + Send,
        local: impl FnOnce() -> U,
    ) -> (Join<T>, U) {
        std::thread::scope(|scope| {
            let task = scope.spawn(worker);
            let result = local();
            (Join(task.join().unwrap()), result)
        })
    }
}
