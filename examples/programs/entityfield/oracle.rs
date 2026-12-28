use std::collections::BTreeMap;
use std::io::{self, BufRead};

#[derive(Default)]
struct Field {
    generations: Vec<i32>,
    alive: BTreeMap<i32, i32>,
    mass: BTreeMap<i32, i32>,
    clock: i32,
    health: BTreeMap<i32, i32>,
    life: BTreeMap<i32, i32>,
    pending: Vec<(&'static str, Vec<i32>)>,
    events: Vec<(i32, i32, i32)>,
    thresholds: [i32; 2],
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
        self.life.remove(&id);
        self.health.remove(&id);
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

    fn advance(&mut self) {
        fn bounce(mut x: i32, mut v: i32) -> (i32, i32) {
            x += v;
            while !(-100..=100).contains(&x) {
                x = if x > 100 { 200 - x } else { -200 - x };
                v = -v;
            }
            if x == 100 { v = -v.abs(); }
            if x == -100 { v = v.abs(); }
            (x, v)
        }
        let [pos, vel] = &mut self.values;
        for (key, (x, y)) in pos {
            if let Some((vx, vy)) = vel.get_mut(key) {
                let old = (*vx, *vy);
                (*x, *vx) = bounce(*x, *vx);
                (*y, *vy) = bounce(*y, *vy);
                if old != (*vx, *vy) {
                    println!("wall {key} {}", self.mass.get(key).unwrap_or(&1));
                }
            }
        }
    }

    fn contacts(&self) -> Vec<(i32, i32)> {
        let mut result = Vec::new();
        for (&a, &(x, y)) in &self.values[0] {
            for (&b, &(u, v)) in self.values[0].range(a+1..) {
                if (x-u).pow(2) + (y-v).pow(2) <= 16 { result.push((a, b)); }
            }
        }
        result
    }

    fn resolve(&mut self) {
        for (a, b) in self.contacts() {
            let [p, v] = &mut self.values;
            let (Some(&u), Some(&w)) = (v.get(&a), v.get(&b)) else { continue };
            let (x, y) = p[&a];
            let (i, j) = p[&b];
            if (x-i).abs() >= (y-j).abs() {
                v.insert(a, (w.0, u.1));
                v.insert(b, (u.0, w.1));
                println!("hit {a} {b} x");
            } else {
                v.insert(a, (u.0, w.1));
                v.insert(b, (w.0, u.1));
                println!("hit {a} {b} y");
            }
        }
    }

    fn state(&self) {
        println!("state {}", self.clock);
        for key in self.alive.keys() {
            print!("entity {key}");
            for values in &self.values {
                match values.get(key) {
                    Some((x,y)) => print!(" {x} {y}"),
                    None => print!(" - -"),
                }
            }
            for values in [&self.mass, &self.health, &self.life] {
                match values.get(key) {
                    Some(x) => print!(" {x}"),
                    None => print!(" -"),
                }
            }
            println!();
        }
        println!("end");
    }

    fn tick(&mut self) {
        self.clock += 1;
        println!("tick {}", self.clock);
        self.advance();
        self.resolve();
        self.deliver();
        for (&key, life) in &mut self.life {
            *life -= 1;
            if *life == 0 { self.pending.push(("expire", vec![key])); }
        }
        for (reason, args) in std::mem::take(&mut self.pending) {
            if reason == "spawn" {
                let Some(key) = self.allocate() else { println!("full"); continue };
                println!("spawn {key}");
                self.execute("p", &[key, args[0], args[1]]);
                self.execute("v", &[key, args[2], args[3]]);
                self.mass.insert(key, args[4]);
                self.health.insert(key, args[5]);
                self.life.insert(key, args[6]);
            } else {
                let key = args[0];
                if !self.alive.contains_key(&key) {
                    println!("stale {reason} {key}");
                    continue;
                }
                println!("{reason} {key}");
                let parts = [self.life.contains_key(&key), self.health.contains_key(&key),
                    self.mass.contains_key(&key), self.values[1].contains_key(&key),
                    self.values[0].contains_key(&key)];
                self.release(key);
                for (tag, present) in "lhmvp".chars().zip(parts) {
                    if present { println!("drop {key} {tag}"); }
                }
            }
        }
        self.state();
    }

    fn deliver(&mut self) {
        for (due, id, delta) in std::mem::take(&mut self.events) {
            if due > self.clock {
                self.events.push((due, id, delta));
                continue;
            }
            let tag = if delta < 0 { "damage" } else { "heal" };
            if delta.abs() < self.thresholds[usize::from(delta > 0)] {
                println!("filtered {tag} {id}");
            } else if let Some(hp) = self.health.get_mut(&id) {
                *hp = (*hp + delta).clamp(0, 1000);
                println!("{tag} {id} {delta} {hp}");
            } else {
                println!("miss {tag} {id}");
            }
        }
        for (&id, &hp) in &self.health {
            if hp == 0 { self.pending.push(("death", vec![id])); }
        }
    }

    fn save(&self) {
        let mut data = vec![1, self.clock, self.thresholds[0].max(1), self.thresholds[1].max(1),
            self.generations.len() as i32];
        for (i, &generation) in self.generations.iter().enumerate() {
            let slot = i as i32;
            data.push(if self.alive.contains_key(&(slot + generation*256)) { generation }
                else if self.free.contains(&slot) { -generation } else { -3 });
        }
        data.push(self.free.len() as i32);
        data.extend(&self.free);
        for col in 0..2 {
            data.push(self.rows[col].len() as i32);
            for &key in &self.rows[col] {
                let (x, y) = self.values[col][&key];
                data.extend([key, x, y]);
            }
        }
        for values in [&self.mass, &self.health, &self.life] {
            data.push(values.len() as i32);
            for (&id, &value) in values { data.extend([id, value]); }
        }
        data.push(self.pending.len() as i32);
        for (name, args) in &self.pending {
            data.push(i32::from(*name == "spawn"));
            data.extend(args);
        }
        data.push(self.events.len() as i32);
        for &(time, key, delta) in &self.events {
            data.extend([key, delta, time - self.clock - 1]);
        }
        print!("load");
        for n in data { print!(" {n}"); }
        println!();
    }

    // The reference reader consumes only model-generated valid images.
    fn load(words: &[i32]) -> Self {
        let mut stream = words.iter().copied();
        let mut next = || stream.next().unwrap();
        assert_eq!(next(), 1);
        let mut world = Field::default();
        world.clock = next();
        world.thresholds = [next(), next()];
        for index in 0..next() {
            let status = next();
            world.generations.push(status.abs().min(2));
            if status >= 0 { world.alive.insert(index + 256*status, index); }
        }
        for _ in 0..next() { world.free.push(next()); }
        for tag in ["p", "v"] {
            for _ in 0..next() { world.execute(tag, &[next(), next(), next()]); }
        }
        for map in [&mut world.mass, &mut world.health, &mut world.life] {
            for _ in 0..next() { map.insert(next(), next()); }
        }
        for _ in 0..next() {
            if next() == 1 {
                world.pending.push(("spawn", (0..7).map(|_| next()).collect()));
            } else {
                world.pending.push(("remove", vec![next()]));
            }
        }
        for _ in 0..next() {
            let id = next();
            let delta = next();
            world.events.push((world.clock + 1 + next(), id, delta));
        }
        assert_eq!(stream.next(), None);
        world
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
            "move" => {
                self.advance();
                self.execute("join", &[]);
            }
            "plan" => {
                let names = ["motion", "contacts", "events", "age", "commit"];
                let mut indegree = [0; 5];
                for edge in a.chunks_exact(2) { indegree[edge[1] as usize] += 1; }
                let mut order = Vec::new();
                while let Some(i) = indegree.iter().position(|&n| n == 0) {
                    indegree[i] = -1;
                    order.push(names[i]);
                    for edge in a.chunks_exact(2).filter(|e| e[0] == i as i32) {
                        indegree[edge[1] as usize] -= 1;
                    }
                }
                if order.len() < 5 { println!("cycle"); }
                else { for name in order { println!("run {name}"); } }
            }
            "pairs" => {
                for (a, b) in self.contacts() { println!("pair {a} {b}"); }
                println!("end");
            }
            "collide" => {
                self.resolve();
                self.execute("join", &[]);
            }
            "spawn" => self.pending.push(("spawn", a.to_vec())),
            "remove" => self.pending.push(("remove", a.to_vec())),
            "tick" => self.tick(),
            "state" => self.state(),
            "damage" | "heal" => {
                let delta = if op == "damage" { -a[1] } else { a[1] };
                self.events.push((self.clock + 1 + a[2], a[0], delta));
            }
            "filter" => self.thresholds = [a[0], a[1]],
            "save" => self.save(),
            "load" => *self = Self::load(a),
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
