use crate::model::{Model, Revision, State};

fn actions(bytes: &[u8]) -> &str {
    if bytes.is_empty() {
        "-"
    } else {
        std::str::from_utf8(bytes).unwrap()
    }
}

fn state(label: &str, car: State, time: u32, active: u64) {
    println!(
        "{label} {time} {} {} {} {} {} {}{}",
        car.fuel,
        car.age,
        car.tyre,
        car.mask,
        car.stops,
        u8::from(car.owed & active != 0),
        car.inventory()
    );
}

pub fn apply(race: &mut Model, change: Revision) -> Result<(), (usize, String)> {
    let cut = change.measured.len();
    let grid = race.start.tyre;
    let mut old = race.clone();
    let active = if cut == 0 { 0 } else { race.window[cut - 1] };
    old.consume(&change.planned[..cut])
        .map_err(|(i, e)| (i, format!("planned-{e}")))?;
    let p = old.start;
    let clock = old.clock;
    old.consume(&change.planned[cut..])
        .map_err(|(i, e)| (cut + i, format!("planned-{e}")))?;
    if old.start.mask != 3 || old.start.owed != 0 || old.start.fuel < old.reserve {
        return Err((change.planned.len(), "planned-finish".into()));
    }
    race.weather = change.weather;
    race.available = change.available;
    race.consume(&change.measured)
        .map_err(|(i, e)| (i, e.to_owned()))?;
    let a = race.start;
    println!(
        "D {cut} {grid} {} {} {}",
        old.clock,
        actions(&change.planned),
        actions(&change.measured)
    );
    state("P", p, clock, active);
    state("R", a, race.clock, active);
    let diff = |x: u8, y: u8| i16::from(x) - i16::from(y);
    print!(
        "X {} {} {} {}",
        i64::from(race.clock) - i64::from(clock),
        diff(a.fuel, p.fuel),
        diff(a.age, p.age),
        diff(a.stops, p.stops)
    );
    if let (Some(actual), Some(planned)) = (a.stock, p.stock) {
        for (x, y) in actual.into_iter().zip(planned) {
            if x == 65 {
                print!(" -");
            } else {
                print!(" {}", diff(x, y));
            }
        }
    }
    println!();
    Ok(())
}
