// Scope-local work. The durable state is a per-candidate table, independent
// of the valvalia implementation's next-position and earliest-failure slots.
use super::Plan;
use std::fmt::Write;

#[derive(Clone, Copy)]
struct Policy {
    width: usize,
    budget: usize,
    reverse: bool,
}

#[derive(Clone)]
struct Progress {
    rows: Vec<Option<bool>>,
    round: usize,
}

struct Reply {
    producer: usize,
    round: usize,
    results: Vec<(usize, bool)>,
}

impl Progress {
    fn new(plan: &Plan) -> Self {
        Self {
            rows: vec![None; plan.points.len()],
            round: 0,
        }
    }

    fn final_count(&self) -> Option<Option<usize>> {
        for (i, value) in self.rows.iter().enumerate() {
            if !*value.as_ref()? {
                return Some(Some(i));
            }
        }
        Some(None)
    }

    fn checked(&self) -> usize {
        self.rows.iter().flatten().count()
    }

    fn one(&mut self, plan: &Plan, p: Policy, out: &mut String) {
        let assignments: Vec<Vec<usize>> = (0..p.width)
            .map(|id| {
                (id..self.rows.len())
                    .step_by(p.width)
                    .filter(|&i| self.rows[i].is_none())
                    .take(p.budget)
                    .collect()
            })
            .collect();
        let round = self.round;
        let mut replies = std::thread::scope(|scope| {
            let workers: Vec<_> = assignments
                .iter()
                .enumerate()
                .map(|(producer, work)| {
                    let positions = work.clone();
                    scope.spawn(move || {
                        let results = positions
                            .into_iter()
                            .map(|i| (i, plan.test(plan.points[i], false).0))
                            .collect();
                        Reply {
                            producer,
                            round,
                            results,
                        }
                    })
                })
                .collect();
            workers
                .into_iter()
                .map(|h| h.join().unwrap())
                .collect::<Vec<_>>()
        });
        if p.reverse {
            replies.reverse();
        }
        for reply in replies {
            let id = reply.producer;
            assert_eq!(reply.round, round);
            assert_eq!(reply.results.len(), assignments[id].len());
            write!(out, "round {round} slot {id}").unwrap();
            for ((pos, ok), sent) in reply.results.into_iter().zip(&assignments[id]) {
                assert_eq!(pos, *sent);
                assert!(self.rows[pos].replace(ok).is_none());
                write!(
                    out,
                    " {pos}={}{}",
                    plan.points[pos],
                    if ok { "+" } else { "-" }
                )
                .unwrap();
            }
            let lane = (id..self.rows.len()).step_by(p.width);
            let next = id + lane.clone().take_while(|&i| self.rows[i].is_some()).count() * p.width;
            let first = lane.into_iter().find(|&i| self.rows[i] == Some(false));
            writeln!(
                out,
                " next {next} {} first {}",
                if next < self.rows.len() {
                    "more"
                } else {
                    "end"
                },
                first.map_or_else(|| "-".to_owned(), |x| x.to_string())
            )
            .unwrap();
            match self.final_count() {
                Some(Some(i)) => writeln!(out, "proved {}", plan.points[i]).unwrap(),
                Some(None) => writeln!(out, "proved pass").unwrap(),
                None => {
                    if let Some(i) = self.rows.iter().position(|&r| r == Some(false)) {
                        writeln!(out, "pending {}", plan.points[i]).unwrap();
                    }
                }
            }
        }
        self.round += 1;
    }

    fn finish(&mut self, plan: &Plan, p: Policy, verbose: bool, out: &mut String) {
        while self.final_count().is_none() {
            if verbose {
                self.one(plan, p, out);
            } else {
                self.one(plan, p, &mut String::new());
            }
        }
        let n = self.final_count().unwrap().map(|i| plan.points[i]);
        write!(
            out,
            "{} {}/{} {}",
            if verbose { "checked" } else { "preview" },
            self.checked(),
            self.rows.len(),
            plan.verdict(n)
        )
        .unwrap();
    }
}

pub fn answer(command: &str, source: &str, translations: &[&str]) -> String {
    let fields: Vec<_> = command.split_whitespace().collect();
    let limit = fields[1].parse().unwrap();
    let p = Policy {
        width: fields[2].parse().unwrap(),
        budget: fields[3].parse().unwrap(),
        reverse: fields[4] == "reverse",
    };
    let mut out = String::new();
    let mut active: Option<Progress> = None;
    let mut old = None;
    let mut version = 0;
    let mut late = Vec::new();
    for (index, &text) in translations.iter().enumerate() {
        let plan = Plan::new(source, text, limit);
        if fields[0] == "parallel" {
            out.push_str("fr K\n");
            Progress::new(&plan).finish(&plan, p, true, &mut out);
            break;
        }
        let revision = index + 1;
        if Some(text) != old {
            version = revision;
            active = Some(Progress::new(&plan));
            old = Some(text);
        }
        let state = active.as_mut().unwrap();
        writeln!(
            out,
            "revision {revision} fr\nK v{version} resume {}",
            state.checked()
        )
        .unwrap();
        for &v in &late {
            if v != version {
                writeln!(out, "reject v{v} version").unwrap();
            }
        }
        if state.final_count().is_none() {
            state.one(&plan, p, &mut out);
        }
        state.clone().finish(&plan, p, false, &mut out);
        if state.final_count().is_none() {
            late.push(version);
        }
    }
    out
}
