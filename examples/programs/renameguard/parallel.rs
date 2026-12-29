// Independent Rust comparison. Both arms walk lists of bindings from
// the selected AST scope. The main thread owns all formatting and state.
use crate::{Answer, Tree};

#[derive(PartialEq)]
struct Row {
    token: usize,
    old: String,
    new: String,
    before: String,
    after: String,
}

struct Reply {
    tag: String,
    slot: usize,
    rows: Vec<Row>,
    changed: Vec<usize>,
    global: Vec<usize>,
}

fn row(old: &Tree, new: &Tree, i: usize) -> Row {
    Row {
        token: i,
        old: old.identity(i),
        new: new.identity(i),
        before: old.address(i).1,
        after: new.address(i).1,
    }
}

// Assigned by top-level function position. Module code and names of
// top-level functions are the third group.
fn parts(tree: &Tree) -> [Vec<usize>; 3] {
    let mut groups: [Vec<usize>; 3] = Default::default();
    let mut function = 0;
    for (j, &start) in tree.top.iter().enumerate() {
        let end = tree.top.get(j + 1).copied().unwrap_or(tree.t.len());
        for i in start..end {
            if tree.t[i].name() {
                let group = if tree.at[i] == 0 { 2 } else { function % 2 };
                groups[group].push(i);
            }
        }
        if tree.t[start].w == "def" {
            function += 1
        }
    }
    groups
}

fn resolve(old: &Tree, new: &Tree, tag: &str, slot: usize, positions: &[usize]) -> Reply {
    let rows = positions
        .iter()
        .map(|&i| row(old, new, i))
        .collect::<Vec<_>>();
    let changed = rows
        .iter()
        .filter(|r| r.old != r.new)
        .map(|r| r.token)
        .collect();
    let global = rows
        .iter()
        .filter(|r| r.after.ends_with("/0"))
        .map(|r| r.token)
        .collect();
    Reply {
        global,
        slot,
        tag: tag.to_string(),
        rows,
        changed,
    }
}

#[derive(Default)]
pub struct Workers {
    pub schedule: String,
    pub fault: String,
    rejected: Option<Reply>,
    pub explanation: String,
}

fn context(tree: &Tree, i: usize) -> String {
    let owner = match tree.address(i).0 {
        0 => String::from("external\n"),
        n => tree.row(n - 1),
    };
    format!("{}owner {}", tree.row(i), owner)
}

impl Workers {
    pub fn compare(&mut self, old: &Tree, new: &Tree, tag: &str) -> Answer<()> {
        let groups = parts(old);
        let worker = |slot: usize| resolve(old, new, tag, slot, &groups[slot]);
        let (mut a, b) = if self.schedule == "serial" {
            (worker(0), worker(1))
        } else {
            std::thread::scope(|scope| {
                let h = scope.spawn(|| worker(0));
                let other = worker(1);
                (h.join().unwrap(), other)
            })
        };
        match std::mem::take(&mut self.fault).as_str() {
            "stale" => a = self.rejected.take().ok_or("error replay\n")?,
            "duplicate" => a.slot = b.slot,
            "route" => a
                .rows
                .first_mut()
                .ok_or("error inject\n")?
                .after
                .push_str("/0"),
            "dependency" => {
                a.global.pop().ok_or("error inject\n")?;
            }
            "content" => a.changed.push(0),
            _ => {}
        }
        if a.slot == b.slot {
            return Err("error reply-slot\n".into());
        }
        let order = if self.schedule == "reverse" {
            [&b, &a]
        } else {
            [&a, &b]
        };
        let module = worker(2);
        let mut changes = module.changed;
        for reply in order {
            if reply.tag != tag {
                return Err("error reply-stale\n".into());
            }
            let expected = worker(reply.slot);
            if reply.rows != expected.rows
                || reply.changed != expected.changed
                || reply.global != expected.global
            {
                return Err("error reply-content\n".into());
            }
            changes.extend_from_slice(&reply.changed);
        }
        changes.sort_unstable();
        if let Some(&first) = changes.first() {
            let mut message = String::new();
            self.explanation = format!("conflicts {tag} {}\n", changes.len());
            for i in changes {
                let r = row(old, new, i);
                let t = &old.t[i];
                let line = format!(
                    "conflict {} {} {} {} {} {} {} {}\n",
                    i + 1,
                    t.row,
                    t.col,
                    t.w,
                    r.old,
                    r.before,
                    r.new,
                    r.after
                );
                if i == first {
                    message = line.clone();
                }
                self.explanation.push_str(&line);
            }
            self.explanation.push_str(&format!(
                "old {}new {}",
                context(old, first),
                context(new, first)
            ));
            self.rejected = Some(a);
            return Err(message);
        }
        Ok(())
    }
}
