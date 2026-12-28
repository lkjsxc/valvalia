use std::io::{self, Read};
type V = [f64;3];
fn add(a: V,b: V)->V { std::array::from_fn(|i|a[i]+b[i]) }
fn mul(a: V,k: f64)->V { a.map(|x| x*k) }
fn dot(a: V,b: V)->f64 { (0..3).map(|i|a[i]*b[i]).sum() }
fn unit(a: V)->V { let n=dot(a,a).sqrt(); if n==0. { a } else {mul(a,1./n)} }
fn show(a: V)->String { format!("{} {} {}",a[0],a[1],a[2]) }
fn vectors(){
    let b=[2.,-3.,5.];
    for a in [[1.,0.,0.],[0.;3],[-2.,3.,-4.]] {
        for label in ["owned","borrow"] {
            println!("{} {} {} {} {}",label,show(add(a,b)),show(mul(a,-1.5)),dot(a,b),show(unit(a)));
        }
    }
}
fn main(){
    let mut input=String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    for line in input.lines(){
        match line {
            "vectors"=>vectors(),
            _=>panic!("{}",line)
        }
    }
}
