use super::*;

// Each scoped Rust worker takes ownership of its group and returns the
// complete group, including idle books, and one depth picture per change.
type Group = Vec<(char, Book)>;

struct Step {
    command: Command,
    transcript: String,
    depth: String,
}

struct Proposal {
    round: usize,
    slot: usize,
    group: Group,
    steps: Vec<Step>,
}

fn worker(
    round: usize,
    slot: usize,
    mut group: Group,
    batch: Vec<Command>,
    fault: usize,
) -> Proposal {
    let mut steps = Vec::new();
    for command in batch {
        let book = &mut group.iter_mut().find(|(s, _)| *s == command.sym).unwrap().1;
        let mut transcript = String::new();
        let mut depth = String::new();
        book.apply(command, 13, fault, &mut transcript);
        book.show(command.sym, &mut depth);
        steps.push(Step {
            command,
            transcript,
            depth,
        });
    }
    Proposal {
        round,
        slot,
        group,
        steps,
    }
}

fn owner(groups: &[Group], symbol: char) -> usize {
    groups
        .iter()
        .position(|group| group.iter().any(|(s, _)| *s == symbol))
        .unwrap()
}

pub(super) fn play(f: &Feed, out: &mut String) -> Vec<Book> {
    let mut groups = vec![Group::new(); f.slots];
    let mut depth = Vec::new();
    for (i, &sym) in f.symbols.iter().enumerate() {
        let mut text = String::new();
        let book = Book::default();
        book.show(sym, &mut text);
        groups[i % f.slots].push((sym, book));
        depth.push(text);
    }
    for (round, commands) in f.commands.chunks(f.span).enumerate() {
        let mut moved = false;
        for &(after, sym, to) in &f.moves {
            if after != round * f.span {
                continue;
            }
            let from = owner(&groups, sym);
            let i = groups[from].iter().position(|(s, _)| *s == sym).unwrap();
            let item = groups[from].remove(i);
            groups[to].push(item);
            moved = true;
        }
        if f.fault == 25 && round == 1 {
            writeln!(out, "reject 2 past").unwrap();
        }
        if moved && f.fault == 11 {
            writeln!(out, "reject {} assignment", round + 1).unwrap();
        }
        let mut batches = vec![vec![]; f.slots];
        for &c in commands {
            batches[owner(&groups, c.sym)].push(c);
        }
        let mut replies = std::thread::scope(|scope| {
            let jobs: Vec<_> = groups
                .drain(..)
                .zip(batches)
                .enumerate()
                .map(|(slot, (group, batch))| {
                    scope.spawn(move || worker(round, slot, group, batch, f.fault))
                })
                .collect();
            jobs.into_iter()
                .map(|j| j.join().unwrap())
                .collect::<Vec<_>>()
        });
        if f.reverse {
            replies.reverse();
        }
        let mut steps = Vec::new();
        groups = vec![Group::new(); f.slots];
        for r in replies {
            assert_eq!(r.round, round);
            groups[r.slot] = r.group;
            steps.extend(r.steps);
        }
        steps.sort_by_key(|s| s.command.n);
        assert_eq!(steps.len(), commands.len());
        for (s, c) in steps.into_iter().zip(commands) {
            assert_eq!((s.command.n, s.command.sym), (c.n, c.sym));
            out.push_str(&s.transcript);
            let i = f.symbols.iter().position(|&v| v == c.sym).unwrap();
            depth[i] = s.depth;
            for picture in &depth {
                out.push_str(picture);
            }
        }
    }
    f.symbols
        .iter()
        .map(|&sym| {
            let slot = owner(&groups, sym);
            let i = groups[slot].iter().position(|(s, _)| *s == sym).unwrap();
            groups[slot].remove(i).1
        })
        .collect()
}
