fn spend(free: &mut usize) -> usize {
    *free -= 1;
    *free
}

fn main() {
    let mut left = 2;
    let mut right = 2;
    std::thread::scope(|scope| {
        let a = scope.spawn(|| spend(&mut left));
        #[cfg(bad)]
        let b = scope.spawn(|| spend(&mut left));
        #[cfg(not(bad))]
        let b = scope.spawn(|| spend(&mut right));
        assert_eq!(a.join().unwrap() + b.join().unwrap(), 2);
    });
}
