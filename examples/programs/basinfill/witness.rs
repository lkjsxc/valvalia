mod comparison;
mod reference;
// Rust comparison for well-formed histories.
use std::io::{self, Read};

struct Grid {
    slots: usize,
    w: usize,
    h: usize,
    area: usize,
    z: Vec<u8>,
}

fn read(rows: &mut std::str::Lines) -> (String, Grid) {
    let mut words = rows.next().unwrap().split_whitespace();
    let mode = words.next().unwrap().to_owned();
    let mut number = || words.next().unwrap().parse::<usize>().unwrap();
    let (w, h, area) = (number(), number(), number());
    let slots = words.next().unwrap_or("1").parse().unwrap();
    let z = rows
        .by_ref()
        .take(h)
        .flat_map(|s| s.split_whitespace())
        .map(|v| v.parse::<u8>().unwrap())
        .collect();
    (
        mode,
        Grid {
            w,
            h,
            area,
            z,
            slots,
        },
    )
}

fn describe(g: &Grid, rows: std::str::Lines) {
    println!("map {} {} {}", g.w, g.h, g.area);
    for (r, row) in g.z.chunks_exact(g.w).enumerate() {
        println!("row {r} {row:?}");
    }
    for text in rows {
        let f: Vec<_> = text.split_whitespace().collect();
        let r = f[2].parse::<usize>().unwrap();
        let c = f[3].parse::<usize>().unwrap();
        let i = r * g.w + c;
        println!("at {} {r} {c} {i} {}", f[1], g.z[i]);
    }
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    for frame in input.split("\n.\n").filter(|s| !s.is_empty()) {
        let mut rows = frame.lines();
        let (mode, grid) = read(&mut rows);
        match mode.as_str() {
            "map" => describe(&grid, rows),
            "parallel" | "reverse" | "trace" | "edit" => comparison::play(&mode, &grid, rows),
            "rounds" => reference::profile(&grid, rows),
            _ => panic!("unknown request"),
        }
        println!(".");
    }
}
