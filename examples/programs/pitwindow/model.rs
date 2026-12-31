// Parse complete records independently of the checked program.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd)]
pub struct State {
    pub fuel: u8,
    pub tyre: u8,
    pub age: u8,
    pub mask: u8,
}

#[derive(Clone, Debug)]
pub struct Model {
    pub capacity: u8,
    pub reserve: u8,
    pub start: State,
    pub clock: u32,
    pub weather: Vec<u8>,
    pub available: Vec<bool>,
}

fn integer(field: &[u8], high: u32) -> Option<u32> {
    let text = std::str::from_utf8(field).ok()?;
    let value: u32 = text.parse().ok()?;
    (value.to_string() == text && value <= high).then_some(value)
}

fn sequence(field: &[u8], alphabet: &[u8]) -> Option<Vec<u8>> {
    if field == b"-" {
        return Some(vec![]);
    }
    ((1..=16).contains(&field.len()) && field.iter().all(|b| alphabet.contains(b)))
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
                capacity,
                reserve: reserve - b'0',
                start: State {
                    fuel: fuel - b'0',
                    tyre: 2,
                    age: 0,
                    mask: 0,
                },
                clock: 0,
                weather: weather.to_vec(),
                available: (0..weather.len()).map(|i| i > 0).collect(),
            });
        }
        let fields: Vec<_> = line.split(|&b| b == b' ').collect();
        let [b"P", cap, fuel, reserve, tyre, age, mask, clock, weather, open] = fields.as_slice()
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
        Some(Model {
            capacity: cap as u8,
            reserve,
            clock,
            start: State {
                fuel,
                tyre,
                age,
                mask,
            },
            weather,
            available: open.iter().map(|&b| b == b'1').collect(),
        })
    }
}
