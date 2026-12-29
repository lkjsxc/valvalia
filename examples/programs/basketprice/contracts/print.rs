fn main() {
    std::thread::scope(|scope| {
        let price = scope.spawn(|| {
            #[cfg(bad)]
            println!("price");
            60
        });
        assert_eq!(price.join().unwrap() + 75, 135);
    });
    #[cfg(not(bad))]
    println!("price");
}
