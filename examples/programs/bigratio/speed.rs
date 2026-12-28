// Compile the arithmetic source unchanged for a same-algorithm comparison.
#![allow(dead_code)]
#[path = "limbs.vva"] mod limbs;
#[path = "product.vva"] mod product;
#[path = "division.vva"] mod division;
#[path = "text.vva"] mod text;
#[path = "series.vva"] mod series;

use std::time::Instant;

fn main() {
    let words = std::io::read_to_string(std::io::stdin()).unwrap();
    let mut it = words.split_whitespace();
    let a = text::parse(it.next().unwrap()).ok().unwrap();
    let b = text::parse(it.next().unwrap()).ok().unwrap();
    let c = text::parse(it.next().unwrap()).ok().unwrap();

    let start = Instant::now();
    let ab = product::multiply(&a, &b);
    let mul = start.elapsed().as_nanos();

    let start = Instant::now();
    let (q, r) = division::div_rem(&a, &c);
    let div = start.elapsed().as_nanos();

    let start = Instant::now();
    let digits = series::pi(2000);
    let pi = start.elapsed().as_nanos();

    println!("{mul} {div} {pi}");
    println!("{}\n{}\n{}\n{digits}",
             text::decimal(&ab), text::decimal(&q), text::decimal(&r));
}
