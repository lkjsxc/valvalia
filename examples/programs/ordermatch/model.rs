use std::fmt::Write;
use std::io::{self, Read};

#[derive(Clone, Copy)]
struct Command {
    n: usize,
    op: char,
    sym: char,
    id: char,
    side: char,
    price: usize,
    qty: usize,
}

struct Feed {
    mode: usize,
    symbols: Vec<char>,
    slots: usize,
    span: usize,
    reverse: bool,
    fault: usize,
    request: String,
    moves: Vec<(usize, char, usize)>,
    commands: Vec<Command>,
}

type Error = (usize, &'static str);

fn parse(line: &str) -> Result<Feed, Error> {
    let mut records = line.split('|');
    let h: Vec<_> = records.next().unwrap().split_whitespace().collect();
    if !(6..=7).contains(&h.len()) {
        return Err((0, "syntax"));
    }
    let value = |s: &str, n, lo, hi| {
        s.parse::<usize>()
            .ok()
            .filter(|v| (lo..=hi).contains(v) && s.bytes().all(|c| c.is_ascii_digit()))
            .ok_or((n, "range"))
    };
    let mode = value(h[0], 0, 1, 13)?;
    let mut symbols = Vec::new();
    for s in h[1].chars() {
        if !s.is_ascii_uppercase() || symbols.contains(&s) || symbols.len() == 4 {
            return Err((0, "symbols"));
        }
        symbols.push(s);
    }
    let slots = value(h[2], 0, 1, 4)?;
    let span = value(h[3], 0, 1, 128)?;
    let reverse = value(h[4], 0, 0, 1)? == 1;
    let fault = value(h[5], 0, 0, 25)?;
    let mut commands = Vec::new();
    let mut moves = Vec::new();
    let mut owners: Vec<_> = (0..symbols.len()).map(|i| i % slots).collect();
    for record in records {
        let n = commands.len() + 1;
        if n > 128 {
            return Err((n, "count"));
        }
        let fields: Vec<_> = record.split_whitespace().collect();
        if fields.first() == Some(&"M") {
            let after = n - 1;
            if mode < 10
                || fields.len() != 3
                || after == 0
                || after % span != 0
                || moves.len() >= 128
            {
                return Err((n, "boundary"));
            }
            let sym = fields[1].chars().next().unwrap();
            let i = symbols
                .iter()
                .position(|&s| s == sym && fields[1].len() == 1)
                .ok_or((n, "symbol"))?;
            let to = value(fields[2], n, 0, slots - 1).map_err(|_| (n, "destination"))?;
            if fields[2].len() != 1 {
                return Err((n, "destination"));
            }
            if owners[i] == to {
                return Err((n, "unchanged"));
            }
            owners[i] = to;
            moves.push((after, sym, to));
            continue;
        }
        if fields.len() < 4 {
            return Err((n, "syntax"));
        }
        if value(fields[0], n, 1, 128)? != n {
            return Err((n, "sequence"));
        }
        let letter = |s: &str| {
            s.chars()
                .next()
                .filter(|c| s.len() == 1 && c.is_ascii_uppercase())
                .ok_or((n, "letter"))
        };
        let op = letter(fields[1])?;
        let sym = letter(fields[2])?;
        if !symbols.contains(&sym) {
            return Err((n, "symbol"));
        }
        let id = letter(fields[3])?;
        let (side, price, qty) = match (op, &fields[4..]) {
            ('N', [side, p, q]) => {
                let side = letter(side)?;
                if !matches!(side, 'B' | 'S') {
                    return Err((n, "side"));
                }
                (side, value(p, n, 1, 10000)?, value(q, n, 1, 1000)?)
            }
            ('U', [p, q]) => ('-', value(p, n, 1, 10000)?, value(q, n, 1, 1000)?),
            ('C', []) => ('-', 0, 0),
            _ => return Err((n, "syntax")),
        };
        commands.push(Command {
            n,
            op,
            sym,
            id,
            side,
            price,
            qty,
        });
    }
    if moves.last().is_some_and(|m| m.0 == commands.len()) {
        return Err((commands.len() + 1, "boundary"));
    }
    let request = h.get(6).unwrap_or(&"").to_string();
    if !request.is_empty()
        && (request.len() != 2
            || !symbols.contains(&request.chars().next().unwrap())
            || !request.as_bytes()[1].is_ascii_uppercase())
    {
        return Err((0, "query"));
    }
    Ok(Feed {
        mode,
        symbols,
        slots,
        span,
        reverse,
        fault,
        request,
        moves,
        commands,
    })
}

mod perf;
mod scan;

fn replay(f: Feed) -> String {
    if f.mode != 1 {
        return scan::simulate(f);
    }
    let mut out = String::new();
    for s in f.symbols {
        writeln!(out, "symbol {s}").unwrap();
    }
    for c in f.commands {
        writeln!(
            out,
            "cmd {} {} {} {} {} {} {}",
            c.n, c.op, c.sym, c.id, c.side, c.price, c.qty
        )
        .unwrap();
    }
    out
}

fn main() {
    let mut bytes = Vec::new();
    io::stdin().read_to_end(&mut bytes).unwrap();
    if std::env::args().nth(1).as_deref() == Some("--bench") {
        for line in std::str::from_utf8(&bytes).unwrap().lines() {
            perf::profile(&parse(line).unwrap());
        }
        return;
    }
    let mut total = 0;
    for (i, row) in bytes.split_inclusive(|&b| b == 10).enumerate() {
        if i == 2048 {
            println!("error 0 histories");
            break;
        }
        let row = row.strip_suffix(b"\n").unwrap_or(row);
        let reply = if row.len() > 4096 {
            "error 0 length\n".into()
        } else if row.iter().any(|b| !(32..=126).contains(b)) {
            "error 0 ascii\n".into()
        } else {
            match parse(std::str::from_utf8(row).unwrap()) {
                Ok(f) => replay(f),
                Err((n, why)) => format!("error {n} {why}\n"),
            }
        };
        total += reply.len() + 2;
        if total > 16777216 {
            println!("error 0 output");
            break;
        }
        print!("{reply}.\n");
    }
}
