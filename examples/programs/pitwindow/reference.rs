// Search over complete stints. For short forecasts visit every legal strategy.
// For long ones cache suffixes starting at a compulsory service boundary.
use std::collections::HashMap;
use std::io::{self, BufRead};

#[derive(Clone, Eq, PartialEq, Ord, PartialOrd)]
struct Lap {
    pit: bool,
    tyre: u8,
    added: u8,
    fuel: u8,
    wear: u8,
    elapsed: u32,
}

#[derive(Clone)]
struct Plan {
    time: u32,
    count: u64,
    laps: Vec<Lap>,
}

fn consider(best: &mut Option<Plan>, mut plan: Plan) {
    if let Some(old) = best {
        if plan.time > old.time {
            return;
        }
        if plan.time == old.time {
            old.count += plan.count;
            // At the first different decision, pit, tyre and added decide.
            // Identical decisions from the grid imply identical resources.
            if plan.laps < old.laps {
                old.laps = plan.laps;
            }
            return;
        }
    }
    *best = Some(plan);
}

struct Race<'a> {
    flags: &'a [u8],
    tank: u8,
    reserve: u8,
    cache: HashMap<(usize, u8, u8), Option<Plan>>,
}

impl Race<'_> {
    fn search(&mut self, start: usize, left: u8, used: u8) -> Option<Plan> {
        if start == self.flags.len() {
            return (left >= self.reserve && used == 3).then_some(Plan {
                time: 0,
                count: 1,
                laps: vec![],
            });
        }
        let cache = self.flags.len() > 4;
        let key = (start, left, used);
        if cache {
            if let Some(hit) = self.cache.get(&key) {
                return hit.clone();
            }
        }
        let mut best = None;
        let max = if start == 0 { left } else { self.tank };
        for tank in left..=max {
            for tyre in [0, 1] {
                let mut stint = Vec::new();
                let mut time = 0;
                let mut fuel = tank;
                let mut wear = 0;
                for end in start..self.flags.len() {
                    let pit = start > 0 && end == start;
                    let added = if pit { tank - left } else { 0 };
                    let (burn, damage, base, slope, loss) = match (self.flags[end], tyre) {
                        (b'C', _) => (1, 1, 130, 0, 6),
                        (b'G', 0) => (2, 1, 90, 2, 21),
                        (b'G', 1) => (2, 1, 94, 1, 21),
                        (b'H', 0) => (3, 2, 97, 2, 21),
                        (b'H', 1) => (3, 2, 96, 1, 21),
                        _ => unreachable!(),
                    };
                    if burn > fuel || damage + wear > [4, 6][tyre as usize] {
                        break;
                    }
                    let service = if pit { loss + 2 * added } else { 0 };
                    let elapsed = u32::from(base + slope * wear + fuel + service);
                    time += elapsed;
                    wear += damage;
                    fuel -= burn;
                    stint.push(Lap {
                        pit,
                        tyre,
                        added,
                        fuel,
                        wear,
                        elapsed,
                    });
                    if let Some(suffix) = self.search(end + 1, fuel, used | (1 << tyre)) {
                        let mut laps = stint.clone();
                        laps.extend(suffix.laps);
                        consider(
                            &mut best,
                            Plan {
                                time: time + suffix.time,
                                count: suffix.count,
                                laps,
                            },
                        );
                    }
                }
            }
        }
        if cache {
            self.cache.insert(key, best.clone());
        }
        best
    }
}

fn solve(line: &[u8]) {
    if !(4..=19).contains(&line.len())
        || !(b'1'..=b'6').contains(&line[0])
        || !line[1..3].iter().all(|d| (b'0'..=line[0]).contains(d))
        || !line[3..].iter().all(|c| b"GCH".contains(c))
    {
        println!("E");
        return;
    }
    let mut race = Race {
        flags: &line[3..],
        tank: line[0] - b'0',
        reserve: line[2] - b'0',
        cache: HashMap::new(),
    };
    let Some(plan) = race.search(0, line[1] - b'0', 0) else {
        println!("N");
        return;
    };
    // Check the stint joins independently of the recursive search.
    let mut fuel = line[1] - b'0';
    let mut wear = 0;
    let mut seen = 0;
    for (i, lap) in plan.laps.iter().enumerate() {
        assert!(lap.pit || (lap.added == 0 && (i == 0 || plan.laps[i - 1].tyre == lap.tyre)));
        assert!(!lap.pit || i > 0);
        fuel += lap.added;
        assert!(fuel <= race.tank);
        fuel -= match race.flags[i] {
            b'C' => 1,
            b'G' => 2,
            _ => 3,
        };
        wear = if lap.pit { 0 } else { wear };
        wear += 1 + u8::from(race.flags[i] == b'H');
        assert_eq!((fuel, wear), (lap.fuel, lap.wear));
        assert!(wear <= 4 + 2 * lap.tyre);
        seen |= 1 << lap.tyre;
    }
    assert!(seen == 3 && fuel >= race.reserve);
    assert_eq!(plan.laps.len(), race.flags.len());
    assert_eq!(plan.time, plan.laps.iter().map(|l| l.elapsed).sum::<u32>());
    let last = plan.laps.last().unwrap();
    let stops = plan.laps.iter().filter(|l| l.pit).count();
    println!(
        "F {} {} {} {} {} {stops}",
        plan.time, plan.count, last.fuel, last.wear, last.tyre
    );
    let mut total = 0;
    for (i, lap) in plan.laps.iter().enumerate() {
        total += lap.elapsed;
        println!(
            "{} {} {} {} {} {} {} {total}",
            i + 1,
            u8::from(lap.pit),
            lap.tyre,
            lap.added,
            lap.fuel,
            lap.wear,
            lap.elapsed
        );
    }
}

fn main() {
    for line in io::stdin().lock().split(b'\n') {
        solve(&line.unwrap());
    }
}
