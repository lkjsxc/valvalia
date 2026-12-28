mod analysis;
// Independent source model. Keep instructions as token strings.
use std::fmt::Write;
use std::io::{self, Read};

type Line = Vec<String>;
type Block = Vec<Line>;

struct Program {
    args: [i32; 2],
    blocks: Vec<Block>,
}

fn fail(line: usize, col: usize, what: &str) -> String {
    format!("error {line} {col} {what}\n")
}

fn parse(s: &str) -> Result<Vec<Program>, String> {
    let mut functions = vec![];
    let mut current: Option<Program> = None;
    let mut code: Option<Block> = None;
    let mut edges = vec![];
    let (mut start, mut label) = (0, 0);
    for (i, line) in s.lines().enumerate() {
        let n = i + 1;
        let mut tokens = line.split_ascii_whitespace();
        let Some(op) = tokens.next() else { continue };
        let args: Vec<_> = tokens.collect();
        let shape = match (&current, &code, op) {
            (None, _, "fn") => "ii",
            (None, _, _) => return Err(fail(n, 1, "fn")),
            (_, None, "block") => "l",
            (_, None, "end") => "",
            (_, None, _) => return Err(fail(n, 1, "block")),
            (_, _, "block" | "end") => return Err(fail(n, 1, "exit")),
            (_, _, "in") => "va",
            (_, _, "lit") => "vi",
            (_, _, "mov" | "ret") => "vv",
            (_, _, "go") => "b",
            (_, _, "br") => "vbb",
            (_, _, "add" | "sub" | "mul" | "lt" | "eq" | "div") => "vvv",
            _ => return Err(fail(n, 1, "opcode")),
        };
        if shape.len() != args.len() {
            return Err(fail(n, 1, "arity"));
        }
        let mut words = vec![op.to_owned()];
        for (k, kind) in shape.chars().enumerate() {
            let x = args[k]
                .parse::<i32>()
                .map_err(|_| fail(n, k + 2, "integer"))?;
            match kind {
                'v' if !(0..32).contains(&x) => return Err(fail(n, k + 2, "value")),
                'a' if !(0..2).contains(&x) => return Err(fail(n, k + 2, "input")),
                'b' if !(1..512).contains(&x) => return Err(fail(n, k + 2, "target")),
                'b' => edges.push((n, k + 2, x as usize)),
                'l' if x >= 512 || x as usize != current.as_ref().unwrap().blocks.len() => {
                    return Err(fail(n, k + 2, "label"))
                }
                _ => {}
            }
            words.push(x.to_string());
        }
        match op {
            "fn" => {
                start = n;
                current = Some(Program {
                    args: [args[0].parse().unwrap(), args[1].parse().unwrap()],
                    blocks: vec![],
                });
            }
            "block" => {
                label = n;
                code = Some(vec![]);
            }
            "end" => {
                let f = current.take().unwrap();
                if f.blocks.is_empty() {
                    return Err(fail(start, 1, "empty"));
                }
                for (row, col, dst) in edges.drain(..) {
                    if dst >= f.blocks.len() {
                        return Err(fail(row, col, "target"));
                    }
                }
                functions.push(f);
            }
            _ => {
                code.as_mut().unwrap().push(words);
                if matches!(op, "br" | "go" | "ret") {
                    current.as_mut().unwrap().blocks.push(code.take().unwrap());
                }
            }
        }
    }
    if code.is_some() {
        return Err(fail(label, 1, "exit"));
    }
    if let Some(f) = current {
        return Err(fail(
            start,
            1,
            if f.blocks.is_empty() { "empty" } else { "end" },
        ));
    }
    if functions.is_empty() {
        return Err(fail(1, 1, "fn"));
    }
    Ok(functions)
}

fn print_source(f: &Program, out: &mut String) {
    writeln!(out, "fn {} {}", f.args[0], f.args[1]).unwrap();
    for (i, block) in f.blocks.iter().enumerate() {
        writeln!(out, "block {i}").unwrap();
        for words in block {
            writeln!(out, "{}", words.join(" ")).unwrap();
        }
    }
    out.push_str("end\n");
}

fn reference(s: &str, stage: usize) -> String {
    let mut out = String::new();
    match parse(s) {
        Ok(fs) => {
            for f in fs {
                print_source(&f, &mut out);
                if stage >= 2 {
                    writeln!(out, "source {}", run(&f)).unwrap();
                    if stage >= 3 {
                        let g = graph(&f, &mut out);
                        if stage >= 4 {
                            dominators(&g, &mut out);
                        }
                    }
                }
            }
        }
        Err(e) => out.push_str(&e),
    }
    out
}

fn main() {
    let mut source = String::new();
    io::stdin().read_to_string(&mut source).unwrap();
    if std::env::args().nth(1).as_deref() == Some("speed") {
        return analysis::speed(&source);
    }
    if std::env::args().nth(1).as_deref() == Some("intervals") {
        return analysis::intervals(&source);
    }
    if std::env::args().nth(1).as_deref() == Some("counts") {
        return analysis::counts(&source);
    }
    let (n, s) = source.split_once('\n').unwrap();
    for p in s.split('%') {
        print!("{}%\n", reference(p, n.parse().unwrap()));
    }
}

fn run(f: &Program) -> String {
    let mut regs = [0i32; 32];
    let mut pc = 0;
    for _ in 0..10000 {
        for w in &f.blocks[pc] {
            let arg = |i: usize| w[i].parse::<usize>().unwrap();
            let val = |i| regs[arg(i)];
            let dest = arg(1);
            regs[dest] = match w[0].as_str() {
                "go" => {
                    pc = dest;
                    break;
                }
                "br" => {
                    pc = arg(if val(1) != 0 { 2 } else { 3 });
                    break;
                }
                "ret" => return format!("{} {}", val(1), val(2)),
                "in" => f.args[arg(2)],
                "lit" => w[2].parse().unwrap(),
                "mov" => val(2),
                "add" => val(2).wrapping_add(val(3)),
                "sub" => val(2).wrapping_sub(val(3)),
                "mul" => val(2).wrapping_mul(val(3)),
                "eq" => (val(2) == val(3)) as i32,
                "lt" => (val(2) < val(3)) as i32,
                "div" if val(3) == 0 => return "division-by-zero".into(),
                "div" => val(2).wrapping_div(val(3)),
                _ => unreachable!(),
            };
        }
    }
    "fuel".into()
}

struct Graph {
    succ: Vec<Vec<usize>>,
    pred: Vec<Vec<usize>>,
    order: Vec<usize>,
}

fn fmt_ids(ids: &[usize]) -> String {
    ids.iter().map(|n| format!(" {n}")).collect()
}

fn graph(f: &Program, out: &mut String) -> Graph {
    let edges: Vec<Vec<usize>> = f
        .blocks
        .iter()
        .map(|b| {
            let w = b.last().unwrap();
            let v = |i: usize| w[i].parse().unwrap();
            match w[0].as_str() {
                "go" => vec![v(1)],
                "br" if w[2] == w[3] => vec![v(2)],
                "br" => vec![v(2), v(3)],
                _ => vec![],
            }
        })
        .collect();
    let mut stack = vec![(0, false)];
    let mut marked = std::collections::BTreeSet::new();
    let mut order = vec![];
    while let Some((id, done)) = stack.pop() {
        if done {
            order.push(id);
        } else if marked.insert(id) {
            stack.push((id, true));
            stack.extend(edges[id].iter().rev().map(|&t| (t, false)));
        }
    }
    let rank = |id: &usize| marked.iter().position(|x| x == id).unwrap();
    let succ: Vec<Vec<_>> = marked
        .iter()
        .map(|&i| edges[i].iter().map(rank).collect())
        .collect();
    let pred: Vec<Vec<_>> = (0..succ.len())
        .map(|i| (0..succ.len()).filter(|&p| succ[p].contains(&i)).collect())
        .collect();
    let order: Vec<_> = order.iter().rev().map(rank).collect();
    writeln!(out, "rpo{}", fmt_ids(&order)).unwrap();
    for i in 0..succ.len() {
        writeln!(
            out,
            "node {i} to{} from{}",
            fmt_ids(&succ[i]),
            fmt_ids(&pred[i])
        )
        .unwrap();
    }
    Graph { succ, pred, order }
}

// Remove each candidate in turn. Nodes that disappear are dominated by it.
fn dominators(g: &Graph, out: &mut String) {
    let n = g.succ.len();
    let dominates: Vec<Vec<bool>> = (0..n)
        .map(|missing| {
            let mut lost = vec![true; n];
            let mut todo = vec![0];
            while let Some(b) = todo.pop() {
                if b != missing && lost[b] {
                    lost[b] = false;
                    todo.extend(&g.succ[b]);
                }
            }
            lost
        })
        .collect();
    for b in 0..n {
        let idom = (0..n)
            .find(|&d| {
                d != b
                    && dominates[d][b]
                    && (0..n).all(|x| x == b || !dominates[x][b] || dominates[x][d])
            })
            .unwrap_or(0);
        let frontier: Vec<_> = (0..n)
            .filter(|&j| (b == j || !dominates[b][j]) && g.pred[j].iter().any(|&p| dominates[b][p]))
            .collect();
        writeln!(out, "dom {b} {idom} df{}", fmt_ids(&frontier)).unwrap();
    }
}
