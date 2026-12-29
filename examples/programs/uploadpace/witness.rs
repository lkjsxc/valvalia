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
    tick: usize,
    client: usize,
    name: &'a str,
    size: usize,
}

fn simulate(ticks: usize, link: (usize, usize), clients: &[(usize, usize)],
            jobs: &[Job]) -> Check<String> {
    let mut circle: VecDeque<_> = (0..clients.len()).collect();
    let mut ready = vec![VecDeque::new(); clients.len()];
    let mut credit = vec![0; clients.len()];
    let mut remaining = jobs.iter().map(|j| j.size).collect::<Vec<_>>();
    let mut shared = 0;
    let mut output = String::new();
    for t in 0..ticks {
        for (id, j) in jobs.iter().enumerate().filter(|(_, j)| j.tick == t) {
            ready[j.client].push_back(id);
        }
        shared = link.0.min(shared + link.1);
        for (c, (cap, rate)) in credit.iter_mut().zip(clients) {
            *c = (*cap).min(*c + rate);
        }
        let mut sends: Vec<(usize, usize, usize)> = vec![];
        while shared > 0 {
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
        for (id, start, len) in sends {
            writeln!(output, "send {t} {} {start} {len}", jobs[id].name).unwrap();
        }
    }
    Ok(output)
}

fn request(line: &str) -> Check<String> {
    if line.len() > 4096 {
        return Err(("line", 0));
    }
    let mut input = Tokens { words: line.split_whitespace(), offset: 0 };
    let mode = input.take()?;
    let ticks = input.integer(1, 128)?;
    let n = input.integer(1, 16)?;
    let link = input.pair()?;
    let mut clients = Vec::new();
    for i in 0..n {
        input.integer(i, i)?;
        clients.push(input.pair()?);
    }
    let mut jobs: Vec<Job> = vec![];
    let (mut tick, mut total) = (0, 0);
    while input.words.clone().next().is_some() {
        if jobs.len() == 64 {
            return Err(("events", input.offset + 1));
        }
        tick = input.integer(tick, ticks - 1)?;
        if input.take()? != "start" {
            return Err(("event", input.offset));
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
        jobs.push(Job { tick, client, name, size });
    }
    match mode {
        "send" => simulate(ticks, link, &clients, &jobs),
        "inspect" => Ok(format!("valid {ticks} {n} {} {total}\n", jobs.len())),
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
