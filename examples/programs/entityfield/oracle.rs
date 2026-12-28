use std::collections::BTreeMap;
use std::io::{self, BufRead};

#[derive(Default)]
struct Field {
    generations: Vec<i32>,
    alive: BTreeMap<i32, i32>,
    free: Vec<i32>,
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
        let generation = &mut self.generations[i as usize];
        if *generation < 2 {
            *generation += 1;
            self.free.push(i);
        }
        true
    }

    fn execute(&mut self, op: &str, a: &[i32]) {
        match op {
            "new" => match self.allocate() {
                Some(id) => println!("new {id}"),
                None => println!("full"),
            },
            "has" => println!("has {} {}", a[0], self.alive.contains_key(&a[0])),
            "del" => println!("del {} {}", a[0], self.release(a[0])),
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
