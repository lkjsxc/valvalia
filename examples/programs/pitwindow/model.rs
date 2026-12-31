// Parse complete records independently of the checked program.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd)]
pub struct State {
    pub fuel: u8,
    pub tyre: u8,
    pub age: u8,
    pub mask: u8,
    pub stops: u8,
    pub owed: u64,
    pub stock: Option<[u8; 2]>,
}

impl State {
    pub fn fit(&mut self, tyre: u8) -> bool {
        if let Some(stocks) = &mut self.stock {
            let n = &mut stocks[tyre as usize];
            if *n == 0 {
                return false;
            }
            if *n <= 64 {
                *n -= 1;
            }
        }
        true
    }

    pub fn inventory(self) -> String {
        match self.stock {
            None => String::new(),
            Some(counts) => {
                let [s, h] = counts.map(|n| if n == 65 { "-".into() } else { n.to_string() });
                format!(" {s} {h}")
            }
        }
    }
}

#[derive(Clone, Debug)]
pub struct Branch {
    pub cut: usize,
    pub weather: Vec<u8>,
    pub available: Vec<bool>,
}

#[derive(Clone, Debug)]
pub struct Revision {
    pub planned: Vec<u8>,
    pub measured: Vec<u8>,
    pub weather: Vec<u8>,
    pub available: Vec<bool>,
}

#[derive(Clone, Debug)]
pub struct Model {
    pub revision: Option<Revision>,
    pub pair: Option<Branch>,
    pub capacity: u8,
    pub limit: usize,
    pub splash: bool,
    pub alternatives: bool,
    pub profile: bool,
    pub stop_cap: Option<u8>,
    // Each service interval is represented by the bit for its final lap.
    pub window: Vec<u64>,
    pub deadline: Vec<u64>,
    pub reserve: u8,
    pub start: State,
    pub clock: u32,
    pub weather: Vec<u8>,
    pub available: Vec<bool>,
    pub script: Option<Vec<u8>>,
}

fn integer(field: &[u8], high: u32) -> Option<u32> {
    let text = std::str::from_utf8(field).ok()?;
    let value: u32 = text.parse().ok()?;
    (value.to_string() == text && value <= high).then_some(value)
}

fn stock(field: &[u8]) -> Option<u8> {
    if field == b"-" {
        return Some(65);
    }
    Some(integer(field, 64)? as u8)
}

fn sequence(field: &[u8], alphabet: &[u8]) -> Option<Vec<u8>> {
    if field == b"-" {
        return Some(vec![]);
    }
    ((1..=64).contains(&field.len()) && field.iter().all(|b| alphabet.contains(b)))
        .then(|| field.to_vec())
}

impl Model {
    pub fn read(line: &[u8]) -> Option<Self> {
        if let [tank @ b'1'..=b'6', fuel, reserve, weather @ ..] = line {
            let capacity = tank - b'0';
            if !(b'0'..=*tank).contains(fuel)
                || !(b'0'..=*tank).contains(reserve)
                || !(1..=16).contains(&weather.len())
                || !weather.iter().all(|c| b"GCH".contains(c))
            {
                return None;
            }
            return Some(Model {
                pair: None,
                revision: None,
                capacity,
                limit: 4096,
                splash: false,
                alternatives: false,
                profile: false,
                stop_cap: None,
                window: vec![0; weather.len()],
                deadline: vec![0; weather.len()],
                reserve: reserve - b'0',
                start: State {
                    fuel: fuel - b'0',
                    tyre: 2,
                    age: 0,
                    mask: 0,
                    stops: 0,
                    owed: 0,
                    stock: None,
                },
                clock: 0,
                weather: weather.to_vec(),
                script: None,
                available: (0..weather.len()).map(|i| i > 0).collect(),
            });
        }
        let fields: Vec<_> = line.split(|&b| b == b' ').collect();
        let [kind, cap, fuel, reserve, tyre, age, mask, clock, weather, open, tail @ ..] =
            fields.as_slice()
        else {
            return None;
        };
        let cap = integer(cap, 6)?;
        let fuel = integer(fuel, cap)? as u8;
        let reserve = integer(reserve, cap)? as u8;
        let tyre = integer(tyre, 2)? as u8;
        let age = integer(age, 6)? as u8;
        let mask = integer(mask, 3)? as u8;
        let clock = integer(clock, 1_000_000_000)?;
        let weather = sequence(weather, b"GCH")?;
        let open = sequence(open, b"01")?;
        if cap == 0 || weather.len() != open.len() {
            return None;
        }
        match (tyre, mask) {
            (2, 0) if age == 0 && clock == 0 && open.first() != Some(&b'1') => (),
            (0, 1 | 3) if age <= 4 => (),
            (1, 2 | 3) => (),
            _ => return None,
        }
        let mut start = State {
            fuel,
            tyre,
            age,
            mask,
            stops: 0,
            owed: 0,
            stock: None,
        };
        let extras = match *kind {
            b"P" | b"A" | b"M" => 0,
            b"R" => 2,
            b"T" => 3,
            b"D" => 5,
            _ => return None,
        };
        let (settings, tail) = tail.split_at(tail.len().checked_sub(extras)?);
        let n = weather.len();
        let mut window = vec![0; n];
        let mut deadline = vec![0; n];
        let mut stop_cap = None;
        let mut splash = false;
        let limit = match settings {
            [] => 4096,
            [field] => integer(field, 4096)? as usize,
            [field, tags, max, extra @ ..] => {
                match extra {
                    [] => (),
                    [soft, hard, on] => {
                        start.stock = Some([stock(soft)?, stock(hard)?]);
                        splash = integer(on, 1)? == 1;
                    }
                    _ => return None,
                }
                let labels = sequence(tags, b"012")?;
                if labels.len() != n {
                    return None;
                }
                let k = integer(max, 64)? as u8;
                stop_cap = (usize::from(k) < n).then_some(k);
                let mut offset = 0;
                for run in labels.chunk_by(|a, b| a == b) {
                    let end = offset + run.len() - 1;
                    if run[0] != b'0' {
                        let bit = 1u64 << end;
                        window[offset..=end].fill(bit);
                        deadline[end] = bit;
                        start.owed |= bit;
                    }
                    offset = end + 1;
                }
                integer(field, 4096)? as usize
            }
            _ => return None,
        };
        if limit == 0 {
            return None;
        }
        let alternatives = *kind == b"A";
        if alternatives {
            stop_cap = Some(stop_cap.unwrap_or(n as u8));
        }
        let mut pair = None;
        let mut revision = None;
        let script = match (*kind, tail) {
            (b"T", [announcement, other, access]) => {
                let cut = (integer(announcement, n as u32 + 1)? as usize).checked_sub(1)?;
                let other = sequence(other, b"GCH")?;
                let alt = sequence(access, b"01")?;
                if other.len() != n
                    || alt.len() != n
                    || other[..cut] != weather[..cut]
                    || alt[..cut] != open[..cut]
                    || tyre == 2 && alt.first() == Some(&b'1')
                {
                    return None;
                }
                pair = Some(Branch {
                    cut,
                    weather: other,
                    available: alt.iter().map(|&v| v == b'1').collect(),
                });
                None
            }
            (b"P" | b"A" | b"M", []) => None,
            (b"R" | b"D", [grid, moves, more @ ..]) => {
                if tyre == 2 {
                    start.tyre = integer(grid, 1)? as u8;
                    start.mask = 1 << start.tyre;
                } else if *grid != b"-" {
                    return None;
                }
                let letters: &[u8] = if splash {
                    b".ABCDEFGHIJKLMNOPQRST"
                } else {
                    b".ABCDEFGHIJKLMN"
                };
                let actions = sequence(moves, letters)?;
                if actions.len() > weather.len() {
                    return None;
                }
                if let [measured, flags, access] = more {
                    let measured = sequence(measured, letters)?;
                    let flags = sequence(flags, b"GCH")?;
                    let access = sequence(access, b"01")?;
                    if measured.len() > n
                        || actions.len() != n
                        || flags.len() != n
                        || access.len() != n
                        || tyre == 2 && access.first() == Some(&b'1')
                    {
                        return None;
                    }
                    revision = Some(Revision {
                        planned: actions,
                        measured,
                        weather: flags,
                        available: access.iter().map(|&v| v == b'1').collect(),
                    });
                    None
                } else {
                    Some(actions)
                }
            }
            _ => return None,
        };
        Some(Model {
            revision,
            pair,
            capacity: cap as u8,
            limit,
            splash,
            alternatives,
            profile: *kind == b"M",
            window,
            deadline,
            stop_cap,
            reserve,
            clock,
            start,
            script,
            weather,
            available: open.iter().map(|&b| b == b'1').collect(),
        })
    }

    pub fn replay(&mut self) -> Result<(), (usize, &'static str)> {
        let Some(actions) = self.script.take() else {
            return Ok(());
        };
        self.consume(&actions)?;
        let car = self.start;
        println!(
            "R {} {} {} {} {} {} {}{}",
            actions.len(),
            car.fuel,
            car.age,
            car.tyre,
            car.mask,
            self.clock,
            car.stops,
            car.inventory()
        );
        Ok(())
    }

    pub fn consume(&mut self, actions: &[u8]) -> Result<(), (usize, &'static str)> {
        let mut car = self.start;
        for (i, &action) in actions.iter().enumerate() {
            let flag = self.weather[i];
            if action != b'.' {
                if !self.available[i] {
                    return Err((i + 1, "closed"));
                }
                if self.stop_cap == Some(car.stops) {
                    return Err((i + 1, "stops"));
                }
                car.stops += 1;
                car.owed &= !self.window[i];
                let refuel = action >= b'O';
                let amount = if refuel {
                    action - b'O' + 1
                } else {
                    (action - b'A') % 7
                };
                if car.fuel + amount > self.capacity {
                    return Err((i + 1, "tank"));
                }
                car.fuel += amount;
                self.clock += if flag == b'C' { 6 } else { 21 };
                if refuel {
                    self.clock -= 4;
                } else {
                    car.tyre = u8::from(action >= b'H');
                    if !car.fit(car.tyre) {
                        return Err((i + 1, "stock"));
                    }
                    car.mask |= 1 << car.tyre;
                    car.age = 0;
                }
                self.clock += 2 * u32::from(amount);
            }
            let (fuel, wear, pace) = match flag {
                b'G' => (2, 1, [90 + 2 * car.age, 94 + car.age]),
                b'H' => (3, 2, [97 + 2 * car.age, 96 + car.age]),
                _ => (1, 1, [130, 130]),
            };
            self.clock += u32::from(pace[car.tyre as usize] + car.fuel);
            car.fuel = car.fuel.checked_sub(fuel).ok_or((i + 1, "fuel"))?;
            car.age += wear;
            if car.age > [4, 6][car.tyre as usize] {
                return Err((i + 1, "wear"));
            }
            if car.owed & self.deadline[i] != 0 {
                return Err((i + 1, "window"));
            }
        }
        self.remove_prefix(actions.len());
        self.start = car;
        Ok(())
    }

    pub fn remove_prefix(&mut self, cut: usize) {
        self.window.drain(..cut);
        self.deadline.drain(..cut);
        self.weather.drain(..cut);
        self.available.drain(..cut);
    }
}
