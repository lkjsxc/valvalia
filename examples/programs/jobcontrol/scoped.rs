// Compare scoped proposals with the Rust reader after every event. This is
// deliberately a different partition implementation from the valvalia one.
use super::Job;
use std::collections::{BTreeMap, VecDeque};
use std::thread;

#[derive(Clone, Copy)]
pub struct Plan {
    width: usize,
    reverse: bool,
}

impl Plan {
    pub fn from_header(line: &str) -> Option<Self> {
        let name = line.strip_prefix('@')?;
        let number = name.strip_suffix('r').unwrap_or(name);
        if !matches!(number, "1" | "2" | "3" | "4") {
            return None;
        }
        Some(Self {
            width: number.parse().unwrap(),
            reverse: number != name,
        })
    }
}

#[derive(Clone, Copy)]
struct Event {
    position: usize,
    job: u32,
    serial: u32,
    id: u32,
    action: u32,
    value: u32,
}

fn report(position: usize, text: &str) -> Option<Event> {
    if text.len() > 256 || !text.bytes().all(|ch| (32..=126).contains(&ch)) {
        return None;
    }
    let words: Vec<_> = text.split_whitespace().collect();
    let action = match words.as_slice() {
        ["stop", _, _, _] => 2,
        ["continue", _, _, _] => 3,
        ["exit", _, _, _, _] => 4,
        _ => return None,
    };
    if !words[1..]
        .iter()
        .all(|word| word.bytes().all(|ch| ch.is_ascii_digit()))
    {
        return None;
    }
    let job = words[1].parse().ok()?;
    let serial = words[2].parse().ok()?;
    let id = words[3].parse().ok()?;
    let value = if action == 4 {
        words[4].parse().ok()?
    } else {
        0
    };
    if !(1..=999).contains(&job)
        || !(1..=999).contains(&id)
        || !(1..=64).contains(&serial)
        || value > 255
    {
        return None;
    }
    Some(Event {
        position,
        job,
        serial,
        id,
        action,
        value,
    })
}

type States = BTreeMap<(u32, u32), String>;

struct Work {
    slot: usize,
    batch: usize,
    states: States,
    events: Vec<Event>,
}

struct Answer {
    slot: usize,
    batch: usize,
    states: States,
    replies: Vec<(Event, String)>,
}

fn run(mut w: Work, launches: &BTreeMap<u32, u32>) -> Answer {
    let mut replies = Vec::new();
    for e in w.events {
        let message = match launches.get(&e.job) {
            None => "unknown".into(),
            Some(&s) if s != e.serial => "stale".into(),
            _ => {
                if let Some(value) = w.states.get_mut(&(e.serial, e.id)) {
                    let next = match (e.action, value.as_str()) {
                        (2, "R") => Some("S".into()),
                        (3, "S") => Some("R".into()),
                        (4, "R" | "S") => Some(e.value.to_string()),
                        _ => None,
                    };
                    if let Some(next) = next {
                        *value = next;
                        format!("report {} {}@{} {}", e.action, e.job, e.serial, e.id)
                    } else {
                        "transition".into()
                    }
                } else {
                    "member".into()
                }
            }
        };
        replies.push((e, message));
    }
    Answer {
        slot: w.slot,
        batch: w.batch,
        states: w.states,
        replies,
    }
}

fn project(jobs: &[Job]) -> States {
    let mut table = BTreeMap::new();
    for job in jobs {
        for (id, state) in &job.pipeline {
            table.insert((job.serial, *id), state.clone());
        }
    }
    table
}

#[derive(Default)]
pub struct Checker {
    batch: usize,
    queue: VecDeque<(Event, String)>,
    end: States,
}

impl Checker {
    pub fn prepare(&mut self, mode: Option<Plan>, jobs: &[Job], lines: &[&str], start: usize) {
        let Some(plan) = mode else {
            return;
        };
        if !self.queue.is_empty() || report(start, lines[start]).is_none() {
            return;
        }
        self.batch += 1;
        let mut requests: Vec<_> = (0..plan.width)
            .map(|slot| Work {
                slot,
                batch: self.batch,
                states: States::new(),
                events: vec![],
            })
            .collect();
        let directory = jobs.iter().map(|j| (j.j, j.serial)).collect();
        for ((s, id), value) in project(jobs) {
            requests[id as usize % plan.width]
                .states
                .insert((s, id), value);
        }
        let mut count = 0;
        for (pos, line) in lines.iter().enumerate().skip(start) {
            let Some(e) = report(pos, line) else {
                break;
            };
            requests[e.id as usize % plan.width].events.push(e);
            count += 1;
        }
        let mut answers = thread::scope(|scope| {
            let directory = &directory;
            let mut iter = requests.into_iter();
            let local = iter.next().unwrap();
            let handles: Vec<_> = iter
                .map(|w| scope.spawn(move || run(w, directory)))
                .collect();
            let mut answers = vec![run(local, directory)];
            answers.extend(handles.into_iter().map(|h| h.join().unwrap()));
            answers
        });
        if plan.reverse {
            answers.reverse();
        }
        let mut ordered = BTreeMap::new();
        let mut seen = vec![false; plan.width];
        let mut next = States::new();
        for answer in answers {
            assert_eq!(answer.batch, self.batch);
            assert!(!seen[answer.slot]);
            seen[answer.slot] = true;
            for (e, message) in answer.replies {
                assert_eq!(e.id as usize % plan.width, answer.slot);
                assert!(ordered.insert(e.position, (e, message)).is_none());
            }
            for (key, state) in answer.states {
                assert_eq!(key.1 as usize % plan.width, answer.slot);
                assert!(next.insert(key, state).is_none());
            }
        }
        assert!(seen.iter().all(|s| *s));
        assert_eq!(ordered.len(), count);
        self.queue = ordered.into_values().collect();
        self.end = next;
    }

    pub fn verify(&mut self, index: usize, result: &str, jobs: &[Job]) {
        if let Some((event, proposed)) = self.queue.pop_front() {
            assert_eq!(index, event.position);
            assert_eq!(result, proposed);
            if self.queue.is_empty() {
                assert_eq!(self.end, project(jobs));
            }
        }
    }
}
