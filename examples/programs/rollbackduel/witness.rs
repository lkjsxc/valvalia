// A separate Rust implementation, using signed movement and clamping.
fn step((a,b): (i32,i32), x: i32, y: i32) -> (i32,i32) {
    let next = ((a+x).clamp(0,6), (b+y).clamp(0,6));
    if next.0 >= next.1 { (a,b) } else { next }
}

fn main() {
    for a in 0..7 {
        for b in a+1..7 {
            for x in [0,-1,1,0,0] {
                for y in [0,-1,1,0,0] {
                    let (l,r) = step((a,b), x, y);
                    println!("{l} {r}");
                }
            }
        }
    }
}
