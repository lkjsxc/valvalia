fn read(book: Vec<usize>) -> usize { book[0] }
fn main() {
    let book = vec![4usize];
    let other = book.clone();
    std::thread::scope(|scope| {
        let worker = scope.spawn(move || read(book));
        let local = (move || read(other))();
        assert_eq!(worker.join().unwrap() + local, 8);
    });
}
