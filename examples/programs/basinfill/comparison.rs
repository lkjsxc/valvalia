// Compare every committed height with a plain sweep, before printing
// or looking for routes. A refused edit does not advance the revision.
use crate::reference::{show_route, strips};
use crate::Grid;

fn volume(g: &Grid, levels: &[usize]) -> usize {
    (levels.iter().sum::<usize>() - g.z.iter().map(|&z| z as usize).sum::<usize>()) * g.area
}

fn snapshot(g: &Grid, levels: &[usize]) {
    let depth: Vec<_> = levels
        .iter()
        .zip(&g.z)
        .map(|(s, z)| s - *z as usize)
        .collect();
    for row in levels.chunks(g.w) {
        println!("spill {row:?}");
    }
    for row in depth.chunks(g.w) {
        println!("depth {row:?}");
    }
    let max = depth.iter().max().unwrap();
    let first = depth.iter().position(|d| d == max).unwrap();
    println!("volume {} deepest {first}", volume(g, levels));
}

fn solve(
    g: &Grid,
    open: &[bool],
    old: &[usize],
    added: Option<usize>,
    mode: &str,
    version: usize,
) -> Vec<usize> {
    let answer = g.sweep(open);
    if mode == "edit" {
        return answer;
    }
    let mut result = old.to_vec();
    let (_, log) = strips(g, open, g.slots, &mut result, added, mode == "reverse");
    assert_eq!(answer, result);
    if mode == "trace" {
        for (round, sizes) in log.iter().enumerate() {
            println!("round {version} {round} {sizes:?}");
        }
    }
    result
}

pub fn play(mode: &str, g: &Grid, rows: std::str::Lines) {
    let edge = g.boundary();
    let mut open = edge.clone();
    let mut version = 0;
    let mut levels = solve(g, &open, &vec![256; g.z.len()], None, mode, version);
    snapshot(g, &levels);
    for (index, line) in rows.enumerate() {
        let f: Vec<_> = line.split_whitespace().collect();
        let cell = f[f.len() - 2].parse::<usize>().unwrap() * g.w
            + f.last().unwrap().parse::<usize>().unwrap();
        if f[0] == "ask" {
            let cost = levels[cell];
            show_route(f[1], cost, &g.escape(&open, cell, cost));
            continue;
        }
        let adding = f[0] == "open";
        if edge[cell] || open[cell] == adding {
            let label = if edge[cell] {
                "edge"
            } else if adding {
                "already"
            } else {
                "absent"
            };
            println!("refused {} {label}", g.h + index + 2);
            continue;
        }
        open[cell] = adding;
        version += 1;
        let new = solve(g, &open, &levels, adding.then_some(cell), mode, version);
        let changed: Vec<_> = (0..levels.len()).filter(|&i| levels[i] != new[i]).collect();
        println!(
            "{} {version} {cell} {} {} {changed:?}",
            f[0],
            volume(g, &levels),
            volume(g, &new)
        );
        levels = new;
        snapshot(g, &levels);
    }
}
