// A separate Rust implementation, using signed movement and clamping.
fn step((a, b): (i32, i32), x: i32, y: i32) -> (i32, i32) {
    let next = ((a + x).clamp(0, 6), (b + y).clamp(0, 6));
    if next.0 >= next.1 {
        (a, b)
    } else {
        next
    }
}

fn table() {
    for a in 0..7 {
        for b in a + 1..7 {
            for x in [0, -1, 1, 0, 0] {
                for y in [0, -1, 1, 0, 0] {
                    let (l, r) = step((a, b), x, y);
                    println!("{l} {r}");
                }
            }
        }
    }
}

#[derive(Clone, Copy, Default, PartialEq, Debug)]
struct State {
    a: u16,
    b: u16,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Act {
    Idle,
    Hit,
    Guard,
}

fn score(s: State, m: [Act; 2]) -> State {
    State {
        a: s.a + u16::from(m[0] == Act::Hit && m[1] != Act::Guard),
        b: s.b + u16::from(m[1] == Act::Hit && m[0] != Act::Guard),
    }
}

#[derive(Clone, Debug)]
struct Row {
    before: State,
    after: State,
    pair: [Act; 2],
    known: bool,
}

struct Request {
    id: usize,
    own: Option<Act>,
    foreign: Vec<(usize, Act)>,
    through: usize,
}

struct Reply {
    id: usize,
    first: usize,
    side: usize,
    rows: Vec<Row>,
}

impl Reply {
    fn encode(&self, base: usize) -> Vec<u8> {
        fn push(v: &mut Vec<u8>, state: State) {
            v.extend([2, 3]);
            v.extend(state.a.to_le_bytes());
            v.extend(state.b.to_le_bytes());
        }
        let mut bytes = self.id.to_le_bytes().to_vec();
        bytes.push(self.side as u8);
        bytes.extend((self.first as u16).to_le_bytes());
        bytes.extend((self.rows.len() as u16).to_le_bytes());
        for (i, r) in self.rows.iter().enumerate() {
            bytes.extend(((base + i + 1) as u16).to_le_bytes());
            push(&mut bytes, r.before);
            let code = |a| match a {
                Act::Idle => 0,
                Act::Hit => 3,
                Act::Guard => 4,
            };
            bytes.extend([code(r.pair[0]), code(r.pair[1]), r.known as u8]);
            push(&mut bytes, r.after);
            bytes.push((r.after.a != r.before.a) as u8 + 2 * (r.after.b != r.before.b) as u8);
        }
        bytes
    }
}

struct Client {
    side: usize,
    full: bool,
    own: Vec<Act>,
    remote: Vec<Option<Act>>,
    rows: Vec<Row>,
    base: usize,
    initial: State,
    seed: Act,
    simulated: usize,
    corrections: usize,
    peak: usize,
}

impl Client {
    fn new(side: usize, full: bool) -> Self {
        Self {
            side,
            full,
            own: vec![],
            remote: vec![],
            rows: vec![],
            base: 0,
            initial: State::default(),
            seed: Act::Idle,
            simulated: 0,
            corrections: 0,
            peak: 0,
        }
    }

    fn request(&mut self, req: Request) -> Reply {
        let other = 1 - self.side;
        let mut start = None;
        let mut first = 0;
        if let Some(action) = req.own {
            start = Some(self.own.len());
            self.own.push(action);
            self.remote.push(None);
        }
        for (t, action) in req.foreign {
            let i = t - 1 - self.base;
            self.remote[i] = Some(action);
            self.rows[i].known = true;
            if self.rows[i].pair[other] != action {
                start = Some(start.map_or(i, |j| j.min(i)));
            }
        }
        if let Some(i) = start {
            if req.own.is_none() {
                first = i + self.base + 1;
                self.corrections += 1;
            }
            let from = if self.full { 0 } else { i };
            self.rows.truncate(from);
            let mut state = self.rows.last().map_or(self.initial, |r| r.after);
            let mut last = self.rows.last().map_or(self.seed, |r| r.pair[other]);
            for j in from..self.own.len() {
                last = self.remote[j].unwrap_or(last);
                let mut pair = [last; 2];
                pair[self.side] = self.own[j];
                let before = state;
                state = score(state, pair);
                self.rows.push(Row {
                    pair,
                    before,
                    after: state,
                    known: self.remote[j].is_some(),
                });
                self.simulated += 1;
            }
            self.peak = self.peak.max(self.rows.len());
        }
        Reply {
            id: req.id,
            first,
            side: self.side,
            rows: self.rows[req.through - self.base..].to_vec(),
        }
    }

    fn retire(&mut self, tick: usize) {
        if !self.full {
            let end = self.rows.last().unwrap();
            self.initial = end.after;
            self.seed = end.pair[1 - self.side];
            self.own.clear();
            self.remote.clear();
            self.rows.clear();
            self.base = tick;
        }
    }
}

fn trial(mode: &str, schedule: &str) {
    let full = mode == "history";
    let mut a = Client::new(0, full);
    let mut b = Client::new(1, full);
    let mut plays = Vec::new();
    let mut through = 0;
    let mut id = 0;
    let mut bytes = 0;
    let mut state = State::default();
    for i in 0..96 {
        use Act::*;
        let pair = match schedule {
            "immediate" if i % 2 == 0 => [Hit, Hit],
            "immediate" | "burst" => [Idle, Idle],
            "wrong" if i / 8 % 2 == 0 => [Hit, Guard],
            "wrong" => [Idle, Hit],
            _ => panic!(),
        };
        plays.push(pair);
        let due = schedule == "immediate" || i % 8 == 7;
        for delivery in [false, true] {
            if delivery && !due {
                continue;
            }
            id += 1;
            let request = |side: usize| Request {
                id,
                through,
                own: (!delivery).then_some(pair[side]),
                foreign: if delivery {
                    (through..=i).map(|j| (j + 1, plays[j][1 - side])).collect()
                } else {
                    vec![]
                },
            };
            let r1 = request(0);
            let r2 = request(1);
            let (l, r) = std::thread::scope(|s| {
                let left = s.spawn(|| a.request(r1));
                let right = s.spawn(|| b.request(r2));
                (left.join().unwrap(), right.join().unwrap())
            });
            assert_eq!((l.id, r.id), (id, id));
            bytes += l.encode(through).len() + r.encode(through).len();
            if delivery {
                for (x, y) in l.rows.iter().zip(r.rows.iter()) {
                    assert!(x.known && y.known);
                    assert_eq!(x.pair, plays[through]);
                    assert_eq!(y.pair, x.pair);
                    state = score(state, x.pair);
                    assert_eq!(state, x.after);
                    assert_eq!(state, y.after);
                    through += 1;
                }
                a.retire(through);
                b.retire(through);
            }
        }
    }
    assert_eq!(through, 96);
    println!(
        "speed {} {} {} {bytes} {id} {} {}",
        a.simulated + b.simulated,
        a.peak + b.peak,
        a.corrections + b.corrections,
        state.a,
        state.b
    );
}

fn main() {
    let args: Vec<_> = std::env::args().collect();
    if args.len() == 1 {
        table()
    } else {
        trial(&args[1], &args[2])
    }
}
