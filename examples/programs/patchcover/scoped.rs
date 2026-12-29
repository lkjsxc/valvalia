//! Whole-file control for the two-line retry fixture. A scoped thread
//! returns a Result by value, and handles are consumed in request order.
use crate::{parse, Error, Report};
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;
use std::thread;

type Active = BTreeMap<String, (usize, Report)>;

fn show(active: &Active) {
    let (mut mentions, mut hits, mut known, mut covered) = (0, 0, 0, 0);
    let mut missed = vec![];
    for n in 4..=5 {
        let mut by_name = BTreeMap::new();
        let mut count = 0;
        for (_, rows) in active.values() {
            for r in rows.iter().filter(|r| r.path == "f") {
                if let Some(&value) = r.rows.get(&n) {
                    count += 1;
                    if value > 0 {
                        *by_name.entry(&r.name).or_insert(0u64) += value;
                    }
                }
            }
        }
        let sum: u64 = by_name.values().sum();
        let state = if count == 0 {
            "unknown"
        } else {
            known += 1;
            if sum > 0 {
                covered += 1;
                "hit"
            } else {
                missed.push(n - 3);
                "miss"
            }
        };
        print!("f {n} {state} {count} {sum}");
        for (name, value) in &by_name {
            print!(" {name}={value}");
        }
        if by_name.len() == 1 {
            print!(" sole {}", by_name.keys().next().unwrap());
        }
        println!();
        mentions += count;
        hits += sum;
    }
    let total = format!("{covered}/{known} {} {mentions} {hits}", 2 - known);
    let decision = if known == 0 {
        "no-data"
    } else if known == covered {
        "pass"
    } else {
        "fail"
    };
    println!("file f {total}\ntotal {total} {decision}");
    print!("misses {}", missed.len());
    for k in missed {
        print!(" {k}");
    }
    println!();
}

fn publish(active: &mut Active, id: String, version: usize, parsed: Result<Report, Error>) {
    print!("{id} {version} ");
    if active.get(&id).is_some_and(|(n, _)| *n > version) {
        println!("older");
    } else {
        match parsed {
            Err((n, e)) => println!("reject {n} {e}"),
            Ok(report) => {
                if let Some((n, old)) = active.get(&id).filter(|(n, _)| *n == version) {
                    assert_eq!(*n, version);
                    println!(
                        "{}",
                        if *old == report {
                            "repeat"
                        } else {
                            "reject 0 conflict"
                        }
                    );
                } else {
                    active.insert(id, (version, report));
                    println!("accepted");
                }
            }
        }
    }
    show(active)
}

pub(super) fn check(root: &Path) {
    let mut active = BTreeMap::new();
    let text = fs::read_to_string(root.join("steps.plan")).unwrap();
    for wave in text.split("\n-\n") {
        let mut requests = Vec::new();
        for line in wave.lines() {
            let mut words = line.split_whitespace();
            let id = words.next().unwrap();
            let attempt = words.next().unwrap().parse::<usize>().unwrap();
            let data = fs::read_to_string(root.join(words.next().unwrap())).unwrap();
            requests.push((id, attempt, data));
        }
        let replies = thread::scope(|scope| {
            let handles: Vec<_> = requests
                .iter()
                .map(|(id, attempt, text)| {
                    scope.spawn(move || ((*id).to_string(), *attempt, parse(text, id)))
                })
                .collect();
            handles
                .into_iter()
                .map(|h| h.join().unwrap())
                .collect::<Vec<_>>()
        });
        for (id, version, report) in replies {
            publish(&mut active, id, version, report);
        }
    }
}
