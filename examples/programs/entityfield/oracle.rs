use std::collections::BTreeMap;
use std::io::{self, BufRead};

#[derive(Default)]
struct Field {
    generations: Vec<i32>,
    alive: BTreeMap<i32, i32>,
    mass: BTreeMap<i32, i32>,
    free: Vec<i32>,
    rows: [Vec<i32>; 2],
    values: [BTreeMap<i32, (i32, i32)>; 2],
}

impl Field {
    fn allocate(&mut self) -> Option<i32> {
        let index = self.free.pop().unwrap_or_else(|| {
            self.generations.push(0);
            self.generations.len() as i32 - 1
        });
        if index == 256 {
            self.generations.pop();
            return None;
        }
        let id = 256 * self.generations[index as usize] + index;
        self.alive.insert(id, index);
        Some(id)
    }

    fn release(&mut self, id: i32) -> bool {
        let Some(i) = self.alive.remove(&id) else { return false };
        self.mass.remove(&id);
        for col in 0..2 { self.erase(col, id); }
        let generation = &mut self.generations[i as usize];
        if *generation < 2 {
            *generation += 1;
            self.free.push(i);
        }
        true
    }

    fn erase(&mut self, col: usize, id: i32) {
        if self.values[col].remove(&id).is_some() {
            let row = self.rows[col].iter().position(|&x| x == id).unwrap();
            self.rows[col].swap_remove(row);
        }
    }

    fn inspect(&self, id: i32) {
        for (col, tag) in ["p", "v"].iter().enumerate() {
            match self.values[col].get(&id) {
                Some((x, y)) => println!("{tag} {id} {x} {y}"),
                None => println!("{tag} {id} -"),
            }
        }
    }

    fn execute(&mut self, op: &str, a: &[i32]) {
        match op {
            "new" => match self.allocate() {
                Some(id) => println!("new {id}"),
                None => println!("full"),
            },
            "has" => println!("has {} {}", a[0], self.alive.contains_key(&a[0])),
            "del" => println!("del {} {}", a[0], self.release(a[0])),
            "p" | "v" | "unpos" | "unvel" => {
                let id = a[0];
                let col = usize::from(op.contains('v'));
                if !self.alive.contains_key(&id) {
                    println!("stale {id}");
                } else if op.starts_with("un") {
                    self.erase(col, id);
                } else if self.values[col].insert(id, (a[1], a[2])).is_none() {
                    self.rows[col].push(id);
                }
            }
            "inspect" => self.inspect(a[0]),
            "audit" => {
                for (i, g) in self.generations.iter().enumerate() {
                    self.inspect(256 * g + i as i32);
                }
                for (col, tag) in ["P", "V"].iter().enumerate() {
                    for (i, key) in self.rows[col].iter().enumerate() {
                        println!("{tag} {i} {key}");
                    }
                }
            }
            "mass" => {
                if self.alive.contains_key(&a[0]) { self.mass.insert(a[0], a[1]); }
                else { println!("stale {}", a[0]); }
            }
            "join" => {
                for (key, (x, y)) in &self.values[0] {
                    if let Some((dx, dy)) = self.values[1].get(key) {
                        let m = self.mass.get(key).map_or("-".to_string(), |m| m.to_string());
                        println!("row {key} {x} {y} {dx} {dy} {m}");
                    }
                }
                println!("end");
            }
            _ => panic!("{op}"),
        }
    }
}

fn main() {
    let mut world = Field::default();
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut words = line.split_whitespace();
        let Some(op) = words.next() else { continue };
        let a = words.map(|x| x.parse().unwrap()).collect::<Vec<_>>();
        match op {
            "reset" => world = Field::default(),
            _ => world.execute(op, &a),
        }
    }
}
