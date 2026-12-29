use std::io::{self, Read};

type Error = (usize, &'static str);

fn process(line: &str) -> Result<String, Error> {
    let mut fields = line.split_whitespace();
    let name = fields.next().ok_or((1, "missing"))?;
    if !matches!(name, "plan" | "replay") {
        return Err((1, "mode"));
    }
    let mut values = [0usize; 5];
    for (i, limit) in [1_000_000_000, 1024, 8, 64, 128].into_iter().enumerate() {
        let pos = i + 2;
        let word = fields.next().ok_or((pos, "missing"))?;
        for b in word.bytes() {
            if !b.is_ascii_digit() {
                return Err((pos, "decimal"));
            }
            values[i] = 10 * values[i] + usize::from(b - b'0');
            if values[i] > limit {
                return Err((pos, "limit"));
            }
        }
        if values[i] == 0 {
            return Err((pos, "zero"));
        }
    }
    let [id, pages, copies, section, tray] = values;
    let keys = pages.div_ceil(4) * copies;
    if keys > 512 {
        return Err((4, "sheets"));
    }
    if fields.next().is_some() {
        return Err((7, "extra"));
    }
    let mut out = format!("job {id} {name} {pages} {copies} {section} {tray} {keys}\n");
    if name == "plan" {
        run_plan(&mut out, pages, copies, section, tray);
    }
    Ok(out)
}

fn main() {
    let mut data = String::new();
    io::stdin().read_to_string(&mut data).unwrap();
    for (i, line) in data.lines().enumerate() {
        match process(line) {
            Ok(text) => print!("{text}"),
            Err((pos, why)) => println!("error {} {pos} {why}", i + 1),
        }
    }
}

#[derive(Debug, Clone, Copy, Default)]
struct Leaf {
    key: [usize; 3],
    front: [usize; 2],
    back: [usize; 2],
}

fn section(c: usize, s: usize, base: usize, size: usize, pages: usize) -> Vec<Leaf> {
    let number = |i: usize| if i <= pages { i } else { 0 };
    (0..size)
        .map(|i| {
            let low = base + 1 + 2 * i;
            let high = base + 4 * size - 2 * i;
            Leaf {
                key: [c, s, i + 1],
                front: [number(high), number(low)],
                back: [number(low + 1), number(high - 1)],
            }
        })
        .collect()
}

fn prepare(pages: usize, copies: usize, limit: usize) -> Vec<Leaf> {
    let mut specs = Vec::new();
    for copy in 1..=copies {
        for (s, base) in (0..pages).step_by(4 * limit).enumerate() {
            specs.push((copy, s + 1, base, limit.min((pages - base).div_ceil(4))));
        }
    }
    // Contiguous chunks retain section order when the handles are joined.
    let work = |part: &[(usize, usize, usize, usize)]| {
        part.iter()
            .flat_map(|&(c, s, b, n)| section(c, s, b, n, pages))
            .collect::<Vec<_>>()
    };
    std::thread::scope(|scope| {
        let (l, r) = specs.split_at(specs.len() / 2);
        let first = scope.spawn(|| work(l));
        let mut tail = work(r);
        let mut result = first.join().unwrap();
        result.append(&mut tail);
        result
    })
}

fn feed(out: &mut String, serial: usize, leaf: Leaf, back: bool) {
    use std::fmt::Write;
    let [c, s, d] = leaf.key;
    let (face, [l, r]) = if back {
        ('B', leaf.back)
    } else {
        ('F', leaf.front)
    };
    writeln!(out, "ok {serial} {c} {s} {d} {face} {l} {r}").unwrap();
}

fn run_plan(out: &mut String, pages: usize, copies: usize, limit: usize, tray: usize) {
    use std::fmt::Write;
    let book = prepare(pages, copies, limit);
    let mut output = vec![Leaf::default(); book.len()];
    let mut serial = 0;
    for batch in book.chunks(tray) {
        let mut stack = Vec::new();
        for &leaf in batch {
            serial += 1;
            feed(out, serial, leaf, false);
            stack.push((
                serial,
                Leaf {
                    back: [0; 2],
                    ..leaf
                },
            ));
        }
        for request in batch.iter().rev() {
            let (id, mut paper) = stack.pop().unwrap();
            paper.back = request.back;
            feed(out, id, paper, true);
            output[id - 1] = paper;
        }
    }
    writeln!(out, "paper {serial} 0 {serial} 0").unwrap();
    for (i, copy) in output.chunks(pages.div_ceil(4)).enumerate() {
        write!(out, "read {}", i + 1).unwrap();
        for part in copy.chunks(limit) {
            for leaf in part {
                write!(out, " {} {}", leaf.front[1], leaf.back[0]).unwrap();
            }
            for leaf in part.iter().rev() {
                write!(out, " {} {}", leaf.back[1], leaf.front[0]).unwrap();
            }
        }
        out.push('\n');
    }
    out.push_str("fold ok\n");
}
