// An independent forward search. Expand an entire stint from each possible
// service point. Reaching the end of a shorter stint is a separate candidate.
mod count;
mod model;
mod pair;
mod replan;

use count::Ways;
use model::{Model, State};
use std::collections::BTreeMap;
use std::io::{self, BufRead};

#[derive(Clone, Debug, Eq, PartialEq, Ord, PartialOrd)]
struct Lap {
    pit: u8,
    tyre: u8,
    added: u8,
    fuel: u8,
    wear: u8,
    elapsed: u32,
    remaining: State,
}

#[derive(Clone, Debug)]
struct Plan {
    grid: u8,
    car: State,
    time: u32,
    count: Ways,
    laps: Vec<Lap>,
}

impl Plan {
    fn combine(&mut self, mut other: Plan) {
        if other.time < self.time {
            *self = other;
        } else if other.time == self.time {
            self.count.add(&other.count);
            if (other.grid, &other.laps) < (self.grid, &self.laps) {
                other.count = self.count.clone();
                *self = other;
            }
        }
    }

    fn events(&self) -> String {
        if self.laps.is_empty() {
            return "-".into();
        }
        self.laps
            .iter()
            .map(|lap| {
                char::from(match lap.pit {
                    0 => b'.',
                    1 => b'A' + 7 * lap.tyre + lap.added,
                    _ => b'O' + lap.added - 1,
                })
            })
            .collect()
    }

    fn print(&self) {
        let stops = self.laps.iter().filter(|lap| lap.pit != 0).count();
        println!(
            "F {} {} {} {} {} {stops}{}",
            self.time,
            self.count,
            self.car.fuel,
            self.car.age,
            self.car.tyre,
            self.car.inventory()
        );
        let mut total = self.time - self.laps.iter().map(|l| l.elapsed).sum::<u32>();
        for (i, lap) in self.laps.iter().enumerate() {
            total += lap.elapsed;
            println!(
                "{} {} {} {} {} {} {} {total}{}",
                i + 1,
                lap.pit,
                lap.tyre,
                lap.added,
                lap.fuel,
                lap.wear,
                lap.elapsed,
                lap.remaining.inventory()
            );
        }
    }
}

type Rows = BTreeMap<State, Plan>;

fn offer(layer: &mut Rows, plan: &Plan, limit: usize) -> Result<(), ()> {
    if let Some(old) = layer.get_mut(&plan.car) {
        if plan.time <= old.time {
            old.combine(plan.clone());
        }
    } else {
        if layer.len() == limit {
            return Err(());
        }
        layer.insert(plan.car, plan.clone());
    }
    Ok(())
}

fn forward(race: &Model) -> Result<Rows, ()> {
    measured(race, &mut Vec::new())
}

fn measured(race: &Model, sizes: &mut Vec<usize>) -> Result<Rows, ()> {
    let n = race.weather.len();
    let mut layers = vec![Rows::new(); n + 1];
    let initial = race.start;
    let grids = if initial.tyre == 2 {
        vec![0, 1]
    } else {
        vec![initial.tyre]
    };
    for tyre in grids {
        let car = State {
            tyre,
            mask: initial.mask | (1 << tyre),
            ..initial
        };
        let root = Plan {
            grid: tyre,
            car,
            time: race.clock,
            count: Ways::one(),
            laps: vec![],
        };
        offer(&mut layers[0], &root, race.limit)?;
    }
    for start in 0..n {
        sizes.push(layers[start].len());
        for parent in std::mem::take(&mut layers[start]).into_values() {
            let left = parent.car.fuel;
            let mut options = Vec::new();
            // Subsequent stints must start with service. Otherwise the
            // continuation was already visited in its parent's longer stint.
            if start == 0 {
                options.push((0, left, parent.car.tyre, parent.car.age));
            }
            if race.available[start] && race.stop_cap != Some(parent.car.stops) {
                for fill in left..=race.capacity {
                    for tyre in [0, 1] {
                        options.push((1, fill, tyre, 0));
                    }
                    if race.splash && fill > left {
                        options.push((2, fill, parent.car.tyre, parent.car.age));
                    }
                }
            }
            for (service, tank, tyre, mut wear) in options {
                let mut plan = parent.clone();
                if service == 1 && !plan.car.fit(tyre) {
                    continue;
                }
                if service != 0 {
                    plan.car.owed &= !race.window[start];
                    if race.stop_cap.is_some() {
                        plan.car.stops += 1;
                    }
                }
                let mut fuel = tank;
                for end in start..n {
                    if plan.car.owed & race.deadline[end] != 0 {
                        break;
                    }
                    let pit = if end == start { service } else { 0 };
                    let added = if pit != 0 { tank - left } else { 0 };
                    let (burn, damage, base, slope, loss) = match (race.weather[end], tyre) {
                        (b'C', _) => (1, 1, 130, 0, 6),
                        (b'G', 0) => (2, 1, 90, 2, 21),
                        (b'G', 1) => (2, 1, 94, 1, 21),
                        (b'H', 0) => (3, 2, 97, 2, 21),
                        (b'H', 1) => (3, 2, 96, 1, 21),
                        _ => unreachable!(),
                    };
                    if fuel < burn || wear + damage > [4, 6][tyre as usize] {
                        break;
                    }
                    let cost = match pit {
                        1 => loss + 2 * added,
                        2 => loss - 4 + 2 * added,
                        _ => 0,
                    };
                    let elapsed = u32::from(base + slope * wear + fuel + cost);
                    fuel -= burn;
                    wear += damage;
                    plan.time += elapsed;
                    plan.car = State {
                        fuel,
                        tyre,
                        age: wear,
                        mask: parent.car.mask | (1 << tyre),
                        ..plan.car
                    };
                    plan.laps.push(Lap {
                        pit,
                        tyre,
                        added,
                        fuel,
                        wear,
                        elapsed,
                        remaining: plan.car,
                    });
                    offer(&mut layers[end + 1], &plan, race.limit)?;
                }
            }
        }
    }
    sizes.push(layers[n].len());
    Ok(layers.pop().unwrap())
}

fn best(rows: Rows, reserve: u8) -> Option<Plan> {
    rows.into_values()
        .filter(|p| p.car.fuel >= reserve && p.car.mask == 3 && p.car.owed == 0)
        .reduce(|mut a, b| {
            a.combine(b);
            a
        })
}

fn alternatives(model: &Model, rows: Rows) {
    let mut table = BTreeMap::<(u8, u8), Plan>::new();
    for plan in rows.into_values() {
        if plan.car.mask != 3 || plan.car.owed != 0 {
            continue;
        }
        for r in model.reserve..=plan.car.fuel {
            table
                .entry((r, plan.car.stops))
                .and_modify(|old| old.combine(plan.clone()))
                .or_insert_with(|| plan.clone());
        }
    }
    if table.is_empty() {
        println!("N");
        return;
    }
    println!("A {}", table.len());
    for (&(r, k), plan) in &table {
        let dominated = table
            .range((r, 0)..(r, k))
            .any(|(_, p)| p.time <= plan.time);
        println!(
            "{r} {k} {} {} {} {} {} {} {} {}{}",
            u8::from(!dominated),
            plan.time,
            plan.count,
            plan.car.fuel,
            plan.car.age,
            plan.car.tyre,
            plan.grid,
            plan.events(),
            plan.car.inventory()
        );
    }
}

fn solve(line: &[u8]) {
    let Some(mut model) = Model::read(line) else {
        println!("E");
        return;
    };
    if let Some(second) = model.pair.take() {
        match pair::choose(model, second) {
            Err(()) => println!("B"),
            Ok(None) => println!("N"),
            Ok(Some(answer)) => answer.print(),
        }
        return;
    }
    if let Some(change) = model.revision.take() {
        if let Err((lap, reason)) = replan::apply(&mut model, change) {
            println!("I {lap} {reason}");
            return;
        }
    }
    if let Err((lap, reason)) = model.replay() {
        println!("I {lap} {reason}");
        return;
    }
    let mut sizes = Vec::new();
    let rows = measured(&model, &mut sizes);
    if model.profile && rows.is_ok() {
        let peak = sizes.iter().max().unwrap();
        let live = sizes.windows(2).map(|v| v[0] + v[1]).max().unwrap_or(*peak);
        // The checked solver reserves a packed path for the full 64 laps.
        let paths = live * 65_usize.div_ceil(12) * 8;
        print!(
            "M {} {} {peak} {live} {paths}",
            model.weather.len(),
            model.limit
        );
        for size in sizes {
            print!(" {size}");
        }
        println!();
    }
    match rows {
        Err(()) => println!("B"),
        Ok(rows) if model.alternatives => alternatives(&model, rows),
        Ok(rows) => match best(rows, model.reserve) {
            None => println!("N"),
            Some(plan) => plan.print(),
        },
    }
}

fn main() {
    for line in io::stdin().lock().split(b'\n') {
        solve(&line.unwrap());
    }
}
