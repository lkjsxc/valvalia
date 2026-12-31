// Search over complete stints. For short forecasts visit every legal strategy.
// For long ones cache suffixes starting at a compulsory service boundary.
mod model;
use model::Model;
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

fn consider(best: &mut Option<Plan>, plan: Plan) {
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
    model: &'a Model,
    cache: HashMap<(usize, u8, u8), Option<Plan>>,
}

impl Race<'_> {
    fn search(&mut self, start: usize, left: u8, used: u8) -> Option<Plan> {
        if start == self.model.weather.len() {
            return (left >= self.model.reserve && used == 3).then_some(Plan {
                time: 0,
                count: 1,
                laps: vec![],
            });
        }
        let cache = self.model.weather.len() > 4;
        let key = (start, left, used);
        if cache {
            if let Some(hit) = self.cache.get(&key) {
                return hit.clone();
            }
        }
        let mut best = None;
        let mut options = Vec::new();
        if start == 0 {
            let car = self.model.start;
            if car.tyre == 2 {
                options.extend([(false, left, 0, 0), (false, left, 1, 0)]);
            } else {
                options.push((false, left, car.tyre, car.age));
            }
        }
        if self.model.available[start] {
            for tyre in 0..=1 {
                for tank in left..=self.model.capacity {
                    options.push((true, tank, tyre, 0));
                }
            }
        }
        for (service_here, tank, tyre, age) in options {
            let mut stint = Vec::new();
            let mut time = 0;
            let mut fuel = tank;
            let mut wear = age;
            for end in start..self.model.weather.len() {
                let pit = service_here && end == start;
                let added = if pit { tank - left } else { 0 };
                let (burn, damage, base, slope, loss) = match (self.model.weather[end], tyre) {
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
        if cache {
            self.cache.insert(key, best.clone());
        }
        best
    }
}

fn solve(line: &[u8]) {
    let Some(mut model) = Model::read(line) else {
        println!("E");
        return;
    };
    if let Err((lap, reason)) = model.replay() {
        println!("I {lap} {reason}");
        return;
    }
    let initial = model.start;
    let mut race = Race {
        model: &model,
        cache: HashMap::new(),
    };
    let Some(plan) = race.search(0, initial.fuel, initial.mask) else {
        println!("N");
        return;
    };
    // Check the stint joins independently of the recursive search.
    let mut fuel = initial.fuel;
    let mut wear = initial.age;
    let mut seen = initial.mask;
    for (i, lap) in plan.laps.iter().enumerate() {
        assert!(lap.pit || (lap.added == 0 && (i == 0 || plan.laps[i - 1].tyre == lap.tyre)));
        assert!(!lap.pit || model.available[i]);
        fuel += lap.added;
        assert!(fuel <= model.capacity);
        fuel -= match model.weather[i] {
            b'C' => 1,
            b'G' => 2,
            _ => 3,
        };
        wear = if lap.pit { 0 } else { wear };
        wear += 1 + u8::from(model.weather[i] == b'H');
        assert_eq!((fuel, wear), (lap.fuel, lap.wear));
        assert!(wear <= 4 + 2 * lap.tyre);
        seen |= 1 << lap.tyre;
    }
    assert!(seen == 3 && fuel >= model.reserve);
    assert_eq!(plan.laps.len(), model.weather.len());
    assert_eq!(plan.time, plan.laps.iter().map(|l| l.elapsed).sum::<u32>());
    let tyre = plan.laps.last().map_or(initial.tyre, |l| l.tyre);
    let stops = plan.laps.iter().filter(|l| l.pit).count();
    println!(
        "F {} {} {} {} {} {stops}",
        plan.time + model.clock,
        plan.count,
        fuel,
        wear,
        tyre
    );
    let mut total = model.clock;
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
