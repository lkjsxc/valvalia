// Rust witness keeps a complete pipeline image for every accepted change.
use super::Job;

struct Record {
    j: u32,
    launch: usize,
    snapshots: Vec<(usize, Vec<String>)>,
}

#[derive(Default)]
pub struct History {
    tty: u32,
    jobs: Vec<Record>,
}

impl History {
    pub fn observe(&mut self, jobs: &[Job], owner: u32, at: usize) {
        if owner != 0 {
            self.tty = owner;
        }
        for job in jobs {
            if job.serial as usize > self.jobs.len() {
                self.jobs.push(Record {
                    j: job.j,
                    launch: at,
                    snapshots: vec![],
                });
            }
            let r = &mut self.jobs[job.serial as usize - 1];
            let state = job.pipeline.iter().map(|(_, s)| s.clone()).collect();
            if r.snapshots.last().map(|p| &p.1) != Some(&state) {
                r.snapshots.push((at, state));
            }
        }
    }

    pub fn why(&self, line: &str, jobs: &[Job], tty: (u32, usize), at: usize) -> String {
        let w: Vec<_> = line.split_whitespace().collect();
        let (serial, until) = match w.as_slice() {
            ["why-interrupt"] => (self.tty, if tty.0 == 0 { tty.1 } else { at }),
            ["why-wait", j, s] => {
                let key = (j.parse::<u32>().ok(), s.parse::<u32>().ok());
                let job = jobs
                    .iter()
                    .find(|job| (Some(job.j), Some(job.serial)) == key);
                (job.map_or(0, |job| job.serial), at)
            }
            _ => return String::new(),
        };
        if serial == 0 {
            return " cause=none".into();
        }
        let r = &self.jobs[serial as usize - 1];
        let mut changes = vec![];
        let mut first = 0;
        let mut prior = &r.snapshots[0].1;
        let mut basis = vec![r.launch; prior.len()];
        for (t, states) in &r.snapshots {
            if *t > until || *t == r.launch {
                continue;
            }
            changes.push(*t);
            for (i, (old, new)) in prior.iter().zip(states).enumerate() {
                if old != new {
                    basis[i] = *t;
                }
            }
            prior = states;
            let code = |s: &String| match s.as_str() {
                "R" => 2,
                "S" => 1,
                _ => 0,
            };
            if first == 0 && code(states.last().unwrap()) != states.iter().map(code).max().unwrap()
            {
                first = *t;
            }
        }
        format!(
            " cause={}@{serial} launch={} changes={changes:?} diverged={first} basis={basis:?}",
            r.j, r.launch
        )
    }
}
