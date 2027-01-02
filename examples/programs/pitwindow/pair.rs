use crate::model::{Branch, Model};
use crate::{best, forward, Plan, Ways};
use std::cmp::Ordering;

pub struct Policy {
    branches: [Plan; 2],
    ways: Ways,
}

impl Policy {
    fn cost(&self) -> (u32, u32) {
        let [a, b] = &self.branches;
        (a.time.max(b.time), a.time + b.time)
    }

    fn combine(&mut self, other: Self) {
        match other.cost().cmp(&self.cost()) {
            Ordering::Greater => (),
            Ordering::Less => *self = other,
            Ordering::Equal => {
                self.ways.add(&other.ways);
                let [a, b] = &self.branches;
                let [c, d] = &other.branches;
                if (c.grid, &c.laps, &d.laps) < (a.grid, &a.laps, &b.laps) {
                    self.branches = other.branches;
                }
            }
        }
    }

    pub fn print(&self) {
        let (worst, total) = self.cost();
        println!("T {worst} {total} {} {}", self.ways, self.branches[0].grid);
        for (index, p) in self.branches.iter().enumerate() {
            let stops = p.laps.iter().filter(|lap| lap.pit != 0).count();
            println!(
                "{} {} {} {} {} {stops} {}{}",
                index + 1,
                p.time,
                p.car.fuel,
                p.car.age,
                p.car.tyre,
                p.events(),
                p.car.inventory()
            );
        }
    }
}

fn finish(race: &mut Model, prefix: &Plan) -> Result<Option<Plan>, ()> {
    race.start = prefix.car;
    race.clock = prefix.time;
    let tails = forward(race)?;
    Ok(best(tails, race.reserve).map(|mut tail| {
        tail.grid = prefix.grid;
        tail.laps.splice(..0, prefix.laps.iter().cloned());
        tail
    }))
}

pub fn choose(mut race: Model, alternative: Branch) -> Result<Option<Policy>, ()> {
    if race.weather == alternative.weather && race.available == alternative.available {
        return Ok(best(forward(&race)?, race.reserve).map(|plan| Policy {
            ways: plan.count.clone(),
            branches: [plan.clone(), plan],
        }));
    }
    let mut shared = race.clone();
    shared.weather.truncate(alternative.cut);
    let mut other = race.clone();
    other.weather = alternative.weather;
    other.available = alternative.available;
    race.remove_prefix(alternative.cut);
    other.remove_prefix(alternative.cut);
    let mut chosen: Option<Policy> = None;
    for prefix in forward(&shared)?.into_values() {
        let first = finish(&mut race, &prefix)?;
        let second = finish(&mut other, &prefix)?;
        if let (Some(a), Some(b)) = (first, second) {
            let next = Policy {
                ways: prefix.count.product(&a.count).product(&b.count),
                branches: [a, b],
            };
            match &mut chosen {
                Some(winner) => winner.combine(next),
                None => chosen = Some(next),
            }
        }
    }
    Ok(chosen)
}
