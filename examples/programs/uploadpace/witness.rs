mod timing;
mod threaded;
use std::collections::VecDeque;
use std::fmt::Write;
use std::io::{self, Read};
type Check<T> = Result<T, (&'static str, usize)>;

struct Tokens<'a> {
    words: std::str::SplitWhitespace<'a>,
    offset: usize,
}

impl<'a> Tokens<'a> {
    fn take(&mut self) -> Check<&'a str> {
        self.offset += 1;
        self.words.next().ok_or(("missing", self.offset))
    }

    fn integer(&mut self, min: usize, max: usize) -> Check<usize> {
        let word = self.take()?;
        let mut value = 0;
        for c in word.chars() {
            let digit = c.to_digit(10).ok_or(("number", self.offset))?;
            value = 10 * value + digit as usize;
            if value > max {
                return Err(("range", self.offset));
            }
        }
        if value < min {
            return Err(("range", self.offset));
        }
        Ok(value)
    }

    fn pair(&mut self) -> Check<(usize, usize)> {
        Ok((self.integer(0, 1_000_000)?, self.integer(0, 1_000_000)?))
    }

    fn label(&mut self) -> Check<&'a str> {
        let name = self.take()?;
        if name.len() > 24 || !name.bytes().all(|b| b == b'_' || b.is_ascii_alphanumeric()) {
            return Err(("name", self.offset));
        }
        Ok(name)
    }
}

struct Job<'a> {
    client: usize,
    name: &'a str,
    size: usize,
}

#[derive(Clone, Copy)]
enum Event {
    Add(usize),
    Edit(usize, (usize, usize)),
    Remove(usize, usize),
}

fn simulate(mut link: (usize, usize), mut clients: Vec<(usize, usize)>,
            jobs: &[Job], calendar: &[Vec<Event>], mode: &str, team: Option<&threaded::Team>) -> Check<String> {
    let mut stats = timing::Stats::default();
    let timing = matches!(mode, "byte" | "rounds");
    let details = mode != "send" && mode != "inspect";
    let mut circle: VecDeque<_> = (0..clients.len()).collect();
    let mut ready = vec![VecDeque::new(); clients.len()];
    let mut credit = vec![0; clients.len()];
    let mut remaining = jobs.iter().map(|j| j.size).collect::<Vec<_>>();
    let n = clients.len();
    let mut last = vec![0; jobs.len()];
    let mut cancelled = vec![None; jobs.len()];
    let mut shared = 0;
    let mut output = String::new();
    for (t, events) in calendar.iter().enumerate() {
        let mut open = credit.clone();
        open.push(shared);
        for &event in events {
            match event {
                Event::Add(id) => ready[jobs[id].client].push_back(id),
                Event::Edit(i, limit) if i == clients.len() => {
                    link = limit;
                    shared = shared.min(limit.0);
                }
                Event::Edit(i, limit) => {
                    clients[i] = limit;
                    credit[i] = credit[i].min(limit.0);
                }
                Event::Remove(id, pos) => {
                    let q = &mut ready[jobs[id].client];
                    let index = q.iter().position(|&x| x == id).ok_or(("closed", pos))?;
                    q.remove(index);
                    cancelled[id] = Some(t);
                }
            }
        }
        let mut retained = credit.clone();
        retained.push(shared);
        shared = link.0.min(shared + link.1);
        for (c, (cap, rate)) in credit.iter_mut().zip(&clients) {
            *c = (*cap).min(*c + rate);
        }
        let mut full = credit.clone();
        full.push(shared);
        let timed = timing.then(|| stats.measure(jobs, &ready, &remaining, &credit, shared,
                                                 circle.clone(), mode == "rounds"));
        let mut sends: Vec<(usize, usize, usize)> = vec![];
        if let Some(workers) = team {
            sends = workers.decide(jobs, &mut ready, &mut credit, &mut remaining, &mut circle, &mut shared);
        }
        while team.is_none() && shared > 0 {
            let Some(skip) = circle.iter().position(|&i| !ready[i].is_empty() && credit[i] > 0)
                else { break; };
            circle.rotate_left(skip);
            let winner = circle[0];
            circle.rotate_left(1);
            let job = *ready[winner].front().unwrap();
            if let Some(last) = sends.last_mut().filter(|r| r.0 == job) {
                last.2 += 1;
            } else {
                sends.push((job, jobs[job].size - remaining[job], 1));
            }
            shared -= 1;
            credit[winner] -= 1;
            remaining[job] -= 1;
            if remaining[job] == 0 {
                ready[winner].pop_front();
            }
        }
        if let Some(answer) = timed {
            answer.verify(circle[0], &sends);
        }
        for (id, start, len) in sends {
            last[id] = t;
            writeln!(output, "send {t} {} {start} {len}", jobs[id].name).unwrap();
        }
        if details {
            for i in std::iter::once(n).chain(0..n) {
                let (close, rate) = if i == n { (shared, link.1) } else { (credit[i], clients[i].1) };
                let cut = open[i] - retained[i];
                let loss = retained[i] + rate - full[i];
                let debit = full[i] - close;
                writeln!(output, "meter {t} {i} {} {rate} {cut} {loss} {debit} {close}", open[i]).unwrap();
                if let Some(q) = ready.get(i) {
                    for &id in q {
                        let left = remaining[id];
                        writeln!(output, "queue {t} {i} {} {} {left}", jobs[id].name, jobs[id].size-left).unwrap();
                    }
                }
            }
            writeln!(output, "next {t} {}", circle[0]).unwrap();
        }
    }
    if details {
        let (mut sent, mut removed, mut pending) = (0, 0, 0);
        for (id, job) in jobs.iter().enumerate() {
            let left = remaining[id];
            let done = job.size - left;
            sent += done;
            let name = job.name;
            if let Some(t) = cancelled[id] {
                removed += left;
                writeln!(output, "cancelled {name} {t} {done} {left}").unwrap();
            } else if left == 0 {
                writeln!(output, "done {name} {} {done}", last[id]).unwrap();
            } else {
                pending += left;
                writeln!(output, "pending {name} {done} {left}").unwrap();
            }
        }
        writeln!(output, "total {sent} {removed} {pending}").unwrap();
    }
    if timing { output.insert_str(0, &stats.header()); }
    Ok(output)
}

fn request(line: &str) -> Check<String> {
    if line.len() > 4096 {
        return Err(("line", 0));
    }
    let mut input = Tokens { words: line.split_whitespace(), offset: 0 };
    let mode = input.take()?;
    let team = if mode == "team" { Some(threaded::Team::parse(&mut input)?) } else { None };
    let ticks = input.integer(1, 128)?;
    let n = input.integer(1, 16)?;
    let link = input.pair()?;
    let mut clients = Vec::new();
    for i in 0..n {
        input.integer(i, i)?;
        clients.push(input.pair()?);
    }
    let mut jobs: Vec<Job> = vec![];
    let mut calendar = vec![vec![]; ticks];
    let (mut tick, mut total, mut events) = (0, 0, 0);
    let mut cancellation = false;
    while input.words.clone().next().is_some() {
        if events == 64 {
            return Err(("events", input.offset + 1));
        }
        tick = input.integer(tick, ticks - 1)?;
        events += 1;
        match input.take()? {
            "link" => {
                calendar[tick].push(Event::Edit(n, input.pair()?));
                continue;
            }
            "client" => {
                let i = input.integer(0, n - 1)?;
                calendar[tick].push(Event::Edit(i, input.pair()?));
                continue;
            }
            "cancel" => {
                let name = input.label()?;
                let id = jobs.iter().position(|j| j.name == name).ok_or(("unknown", input.offset))?;
                calendar[tick].push(Event::Remove(id, input.offset));
                cancellation = true;
                continue;
            }
            "start" => {}
            _ => return Err(("event", input.offset)),
        }
        let client = input.integer(0, n - 1)?;
        let name = input.label()?;
        if jobs.iter().any(|j| j.name == name) {
            return Err(("duplicate", input.offset));
        }
        let size = input.integer(1, 65536)?;
        total += size;
        if total > 65536 {
            return Err(("trace", input.offset));
        }
        calendar[tick].push(Event::Add(jobs.len()));
        jobs.push(Job { client, name, size });
    }
    match mode {
        "send" | "ledger" | "offer" | "retry" | "fast" | "loan" | "copy" | "byte" | "rounds" | "team" =>
            simulate(link, clients, &jobs, &calendar, mode, team.as_ref()),
        "inspect" => {
            if cancellation {
                simulate(link, clients, &jobs, &calendar, mode, team.as_ref())?;
            }
            Ok(format!("valid {ticks} {n} {events} {total}\n"))
        }
        _ => Err(("mode", 1)),
    }
}

fn main() {
    let mut text = String::new();
    if io::stdin().read_to_string(&mut text).is_err() {
        println!("error utf8 0\n.");
        return;
    }
    for line in text.lines() {
        match request(line) {
            Ok(result) => print!("{result}"),
            Err((kind, at)) => println!("error {kind} {at}"),
        }
        println!(".");
    }
}
