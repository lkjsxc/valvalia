//! Independent checks on emitted intermediate programs.
use std::collections::BTreeMap;

#[derive(Clone, Debug)]
struct Def {
    block: usize,
    op: String,
    args: Vec<usize>,
    literal: i32,
}

#[derive(Default)]
struct Body {
    defs: BTreeMap<usize, Def>,
    exits: Vec<Vec<usize>>,
    edges: Vec<Vec<usize>>,
}

fn parse(text: &str) -> Body {
    let mut f = Body::default();
    let mut block = 0;
    for line in text.lines() {
        let mut words = line.split_ascii_whitespace();
        let op = words.next().unwrap();
        let fields: Vec<_> = words.collect();
        let num = |i: usize| fields[i].parse::<usize>().unwrap();
        match op {
            "fn" | "end" => (),
            "block" => block = num(0),
            "go" => {
                f.exits.push(vec![]);
                f.edges.push(vec![num(0)]);
            }
            "br" => {
                f.exits.push(vec![num(0)]);
                f.edges.push(vec![num(1), num(2)]);
            }
            "ret" => {
                f.exits.push(vec![num(0), num(1)]);
                f.edges.push(vec![]);
            }
            _ => {
                let (args, literal) = match op {
                    "lit" | "in" => (vec![], fields[1].parse().unwrap()),
                    "phi" => ((2..fields.len()).step_by(2).map(num).collect(), 0),
                    _ => ((1..fields.len()).map(num).collect(), 0),
                };
                f.defs.insert(
                    num(0),
                    Def {
                        block,
                        op: op.into(),
                        args,
                        literal,
                    },
                );
            }
        }
    }
    f
}

fn binary(op: &str, a: i32, b: i32) -> Option<i32> {
    match op {
        "add" => Some(a.wrapping_add(b)),
        "sub" => Some(a.wrapping_sub(b)),
        "mul" => Some(a.wrapping_mul(b)),
        "div" if b != 0 => Some(a.wrapping_div(b)),
        "lt" => Some((a < b) as i32),
        "eq" => Some((a == b) as i32),
        _ => None,
    }
}

fn fold(f: &mut Body) {
    let mut constants = BTreeMap::from([(0, 0i32)]);
    let mut subst = BTreeMap::new();
    for (&id, d) in &mut f.defs {
        if d.op == "lit" {
            constants.insert(id, d.literal);
        }
        if d.op == "mov" {
            subst.insert(id, d.args[0]);
        }
        if d.op != "phi" && d.args.len() == 2 {
            let left = constants.get(&d.args[0]).copied();
            let right = constants.get(&d.args[1]).copied();
            if let Some(x) = left.zip(right).and_then(|(a, b)| binary(&d.op, a, b)) {
                d.op = "lit".into();
                d.args.clear();
                d.literal = x;
                constants.insert(id, x);
            } else if matches!(
                (d.op.as_str(), right),
                ("add" | "sub", Some(0)) | ("mul" | "div", Some(1))
            ) {
                subst.insert(id, d.args[0]);
            }
        }
        if let Some(&other) = subst.get(&id) {
            if let Some(&v) = constants.get(&other) {
                constants.insert(id, v);
            }
        }
    }
    replace(f, subst);
}

fn replace(f: &mut Body, subst: BTreeMap<usize, usize>) {
    for key in subst.keys() {
        f.defs.remove(key);
    }
    for arg in f
        .defs
        .values_mut()
        .flat_map(|d| &mut d.args)
        .chain(f.exits.iter_mut().flatten())
    {
        while let Some(&v) = subst.get(arg) {
            *arg = v;
        }
    }
}

pub fn counts(text: &str) {
    for program in text.split_terminator('%') {
        let mut f = parse(program);
        fold(&mut f);
        println!("{}", f.defs.len());
        common(&mut f);
        println!("{}", f.defs.len());
        dead(&mut f);
        println!("{}", f.defs.len());
    }
}

fn dominates(edges: &[Vec<usize>], a: usize, b: usize) -> bool {
    if a == b || a == 0 {
        return true;
    }
    let mut seen = vec![false; edges.len()];
    seen[a] = true;
    let mut q = vec![0];
    while let Some(n) = q.pop() {
        if seen[n] {
            continue;
        }
        if n == b {
            return false;
        }
        seen[n] = true;
        q.extend(&edges[n]);
    }
    true
}

fn common(f: &mut Body) {
    let mut aliases = BTreeMap::new();
    let mut table = BTreeMap::<_, Vec<(usize, usize)>>::new();
    for (&v, d) in &f.defs {
        if d.op == "phi" {
            continue;
        }
        let args: Vec<_> = d
            .args
            .iter()
            .map(|a| *aliases.get(a).unwrap_or(a))
            .collect();
        let entries = table.entry((d.op.clone(), args, d.literal)).or_default();
        if let Some((_, id)) = entries
            .iter()
            .find(|(b, _)| dominates(&f.edges, *b, d.block))
        {
            aliases.insert(v, *id);
        } else {
            entries.push((d.block, v));
        }
    }
    replace(f, aliases);
}

fn dead(f: &mut Body) {
    let mut live: std::collections::BTreeSet<_> = f.exits.iter().flatten().copied().collect();
    loop {
        let old = live.len();
        for (&v, d) in f.defs.iter().rev() {
            if d.op == "div" || live.contains(&v) {
                live.insert(v);
                live.extend(&d.args);
            }
        }
        if live.len() == old {
            break;
        }
    }
    f.defs.retain(|id, _| live.contains(id));
}

// Recompute liveness at each instruction with ordered sets, without block
// gen/kill summaries. Record each definition even when no later use exists.
pub fn intervals(text: &str) {
    use std::collections::BTreeSet;
    for program in text.split_terminator('%') {
        let f = parse(program);
        let mut blocks: Vec<Vec<(usize, Vec<usize>)>> = vec![];
        for row in program.lines() {
            let mut fields = row.split_ascii_whitespace();
            let op = fields.next().unwrap();
            match op {
                "fn" | "end" => continue,
                "block" => blocks.push(vec![]),
                "go" | "br" | "ret" => {
                    let args = f.exits[blocks.len() - 1].clone();
                    blocks.last_mut().unwrap().push((0, args));
                }
                _ => {
                    let dst = fields.next().unwrap().parse().unwrap();
                    let args = if matches!(op, "lit" | "in") {
                        vec![]
                    } else {
                        fields.map(|x| x.parse().unwrap()).collect()
                    };
                    blocks.last_mut().unwrap().push((dst, args));
                }
            }
        }
        let mut entry = vec![BTreeSet::new(); blocks.len()];
        let mut ranges = BTreeMap::new();
        loop {
            let old = entry.clone();
            let mut point = 0;
            for (b, body) in blocks.iter().enumerate() {
                let mut live: BTreeSet<usize> = f.edges[b]
                    .iter()
                    .flat_map(|&t| old[t].iter().copied())
                    .collect();
                for (j, (def, args)) in body.iter().enumerate().rev() {
                    let pos = point + j;
                    live.insert(*def);
                    live.extend(args);
                    live.remove(&0);
                    for &v in &live {
                        let pair = ranges.entry(v).or_insert((pos, pos));
                        pair.0 = pair.0.min(pos);
                        pair.1 = pair.1.max(pos);
                    }
                    live.remove(def);
                }
                entry[b] = live;
                point += body.len();
            }
            if old == entry {
                break;
            }
        }
        println!("ranges");
        for (v, (lo, hi)) in ranges {
            println!("live {v} {lo} {hi}");
        }
        println!("stop");
    }
}

// Timed single-block subset. This generator has only inputs and additions,
// no joins, no edge copies, and no register pressure above three.
pub fn speed(source: &str) {
    let start = std::time::Instant::now();
    let mut programs = super::parse(source).unwrap();
    let program = programs.pop().unwrap();
    let mut scratch = String::new();
    let g = super::graph(&program, &mut scratch);
    super::dominators(&g, &mut scratch);
    assert_eq!(g.order, vec![0]);
    let mut f = Body::default();
    let mut names = [0usize; 32];
    for w in &program.blocks[0] {
        let field = |i: usize| w[i].parse::<usize>().unwrap();
        let dst = field(1);
        if w[0] == "ret" {
            f.exits.push(vec![names[dst], names[field(2)]]);
            break;
        }
        let id = f.defs.len() + 1;
        let (args, literal) = match w[0].as_str() {
            "in" => (vec![], field(2) as i32),
            "add" => (vec![names[field(2)], names[field(3)]], 0),
            _ => unreachable!(),
        };
        f.defs.insert(
            id,
            Def {
                block: 0,
                op: w[0].clone(),
                args,
                literal,
            },
        );
        names[dst] = id;
    }
    f.edges.push(vec![]);
    fold(&mut f);
    common(&mut f);
    dead(&mut f);
    let mut ends = BTreeMap::new();
    for (&id, d) in &f.defs {
        ends.insert(id, id);
        for &v in &d.args {
            ends.insert(v, id);
        }
    }
    for &v in &f.exits[0] {
        ends.insert(v, usize::MAX);
    }
    let mut active = [0; 4];
    let mut places = BTreeMap::new();
    let mut words = vec![];
    for (&id, d) in &f.defs {
        let reg = active.iter().position(|&end| end < id).unwrap();
        active[reg] = ends[&id];
        places.insert(id, reg);
        let args: Vec<_> = d.args.iter().map(|v| places[v]).collect();
        words.push((reg, args, d.literal));
    }
    let mut regs = [0i32; 4];
    for (reg, args, imm) in words {
        regs[reg] = if args.is_empty() {
            program.args[imm as usize]
        } else {
            regs[args[0]].wrapping_add(regs[args[1]])
        };
    }
    let x = regs[places[&f.exits[0][0]]];
    let y = regs[places[&f.exits[0][1]]];
    println!("total {}", start.elapsed().as_nanos());
    println!("output {x} {y}");
}
