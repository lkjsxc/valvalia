use super::{array, bulk, decimal, Args, Bytes};
use std::collections::HashMap;
use std::io::Write;

const INTEGER: &str = "ERR invalid integer";
const OVERFLOW: &str = "ERR integer overflow";
const WRONG: &str = "WRONGTYPE incompatible value";
const ARITY: &str = "ERR wrong number of arguments";
type Answer = Result<(), &'static str>;

fn number(b: &[u8]) -> Result<i64, &'static str> {
    decimal(b).ok_or(INTEGER)
}

enum Value {
    Text(Bytes),
    Sorted(HashMap<Bytes, i64>),
    Hash(Args, HashMap<Bytes, Bytes>),
    List(std::collections::VecDeque<Bytes>),
}

#[derive(Default)]
pub struct Database {
    now: i64,
    expiry: HashMap<Bytes, i64>,
    order: Args,
    trace: Vec<(i64, Bytes, Bytes)>,
    values: HashMap<Bytes, Value>,
}

impl Database {
    fn expire(&mut self, k: &Bytes, how: &[u8]) -> bool {
        if self.expiry.get(k).is_some_and(|&t| t <= self.now) {
            self.values.remove(k);
            self.expiry.remove(k);
            self.trace.push((self.now, how.to_vec(), k.clone()));
            true
        } else {
            false
        }
    }

    pub fn run(&mut self, id: usize, a: Args, out: &mut Bytes) {
        if let Err(e) = self.apply(id, &a, out) {
            write!(out, "-{e}\r\n").unwrap();
        }
    }
    fn apply(&mut self, _id: usize, a: &Args, out: &mut Bytes) -> Answer {
        let op = a[0].as_slice();
        let arity = match op {
            b"ZADD" if a.len() >= 4 && a.len() % 2 == 0 => a.len(),
            b"ZADD" => return Err(ARITY),
            b"ZRANGE" | b"ZRANGEBYSCORE" => 4,
            b"ZRANK" | b"ZSCORE" => 3,
            b"HSET" | b"HINCRBY" => 4,
            b"HGET" | b"HDEL" => 3,
            b"HGETALL" => 2,
            b"LRANGE" | b"LTRIM" => 4,
            b"LPUSH" | b"RPUSH" => 3,
            b"LPOP" | b"RPOP" => 2,
            b"TRACE" | b"SWEEP" => 1,
            b"TIME" | b"TTL" | b"DEL" | b"GET" | b"INCR" | b"DECR" => 2,
            b"EXPIRE" | b"SET" | b"APPEND" | b"INCRBY" | b"DECRBY" => 3,
            _ => return Err("ERR unknown command"),
        };
        if a.len() != arity {
            return Err(ARITY);
        }
        match op {
            b"TIME" => {
                let t = number(&a[1])?;
                if t < 0 {
                    return Err(INTEGER);
                }
                self.now = t;
                out.extend(b"+OK\r\n");
                return Ok(());
            }
            b"SWEEP" => {
                let n = self
                    .order
                    .clone()
                    .iter()
                    .filter(|k| self.expire(k, b"sweep"))
                    .count();
                write!(out, ":{n}\r\n").unwrap();
                return Ok(());
            }
            b"TRACE" => {
                write!(out, "*{}\r\n", self.trace.len()).unwrap();
                for (t, what, key) in self.trace.drain(..) {
                    write!(out, "*3\r\n:{t}\r\n").unwrap();
                    bulk(out, &what);
                    bulk(out, &key);
                }
                return Ok(());
            }
            _ => {}
        }
        let k = &a[1];
        if !self.order.contains(k) {
            self.order.push(k.clone());
        }
        self.expire(k, b"lazy");
        if matches!(op, b"TTL" | b"EXPIRE" | b"DEL") {
            let exists = self.values.contains_key(k);
            let value = if op == b"TTL" {
                if !exists {
                    -2
                } else {
                    self.expiry.get(k).map_or(-1, |t| t - self.now)
                }
            } else {
                let time = if op == b"DEL" { 0 } else { number(&a[2])? };
                if exists {
                    if time <= 0 {
                        self.expiry.remove(k);
                        self.values.remove(k);
                    } else {
                        self.expiry
                            .insert(k.clone(), self.now.checked_add(time).ok_or(OVERFLOW)?);
                    }
                }
                exists as i64
            };
            write!(out, ":{value}\r\n").unwrap();
            return Ok(());
        }
        if op == b"SET" {
            self.expiry.remove(k);
            self.values.insert(k.clone(), Value::Text(a[2].clone()));
            out.extend(b"+OK\r\n");
            return Ok(());
        }
        if matches!(op[0], b'L' | b'R') {
            let mut list = match self.values.get(k) {
                Some(Value::List(q)) => q.clone(),
                None => Default::default(),
                _ => return Err(WRONG),
            };
            match op {
                b"LPUSH" | b"RPUSH" => {
                    if op == b"LPUSH" {
                        list.push_front(a[2].clone())
                    } else {
                        list.push_back(a[2].clone())
                    }
                    write!(out, ":{}\r\n", list.len()).unwrap();
                }
                b"LPOP" | b"RPOP" => {
                    let v = if op == b"LPOP" {
                        list.pop_front()
                    } else {
                        list.pop_back()
                    };
                    if let Some(b) = v {
                        bulk(out, &b)
                    } else {
                        out.extend(b"$-1\r\n")
                    }
                }
                _ => {
                    let bounds = indices(a, list.len())?;
                    let selected: Args = list
                        .into_iter()
                        .enumerate()
                        .filter(|(i, _)| bounds.contains(&(*i as i64)))
                        .map(|(_, x)| x)
                        .collect();
                    if op == b"LRANGE" {
                        array(out, &selected);
                        return Ok(());
                    }
                    list = selected.into();
                    out.extend(b"+OK\r\n");
                }
            }
            if list.is_empty() {
                self.values.remove(k);
                self.expiry.remove(k);
            } else {
                self.values.insert(k.clone(), Value::List(list));
            }
            return Ok(());
        }
        if op[0] == b'H' {
            let (mut names, mut fields) = match self.values.get(k) {
                Some(Value::Hash(names, map)) => (names.clone(), map.clone()),
                None => (vec![], HashMap::new()),
                _ => return Err(WRONG),
            };
            if op == b"HGETALL" {
                let pairs = names
                    .iter()
                    .flat_map(|f| [f.clone(), fields[f].clone()])
                    .collect();
                array(out, &pairs);
                return Ok(());
            }
            let f = &a[2];
            let exists = fields.contains_key(f);
            match op {
                b"HGET" => {
                    if exists {
                        bulk(out, &fields[f])
                    } else {
                        out.extend(b"$-1\r\n")
                    }
                    return Ok(());
                }
                b"HDEL" => {
                    names.retain(|key| key != f);
                    fields.remove(f);
                    write!(out, ":{}\r\n", exists as u8).unwrap();
                }
                _ => {
                    if !exists {
                        names.push(f.clone())
                    }
                    let value = if op == b"HSET" {
                        write!(out, ":{}\r\n", !exists as u8).unwrap();
                        a[3].clone()
                    } else {
                        let n = fields.get(f).map(|b| number(b)).transpose()?.unwrap_or(0);
                        let sum = n.checked_add(number(&a[3])?).ok_or(OVERFLOW)?;
                        write!(out, ":{sum}\r\n").unwrap();
                        sum.to_string().into_bytes()
                    };
                    fields.insert(f.clone(), value);
                }
            }
            if fields.is_empty() {
                self.values.remove(k);
                self.expiry.remove(k);
            } else {
                self.values.insert(k.clone(), Value::Hash(names, fields));
            }
            return Ok(());
        }
        if op[0] == b'Z' {
            let mut scores = match self.values.get(k) {
                Some(Value::Sorted(map)) => map.clone(),
                None => HashMap::new(),
                _ => return Err(WRONG),
            };
            if op == b"ZADD" {
                let old = scores.len();
                for pair in a[2..].chunks_exact(2) {
                    scores.insert(pair[1].clone(), number(&pair[0])?);
                }
                write!(out, ":{}\r\n", scores.len() - old).unwrap();
                self.values.insert(k.clone(), Value::Sorted(scores));
                return Ok(());
            }
            let mut items: Vec<_> = scores.iter().map(|(k, v)| (*v, k)).collect();
            items.sort();
            if matches!(op, b"ZRANK" | b"ZSCORE") {
                if let Some(score) = scores.get(&a[2]) {
                    let result = if op == b"ZSCORE" {
                        *score
                    } else {
                        items.iter().position(|(_, k)| *k == &a[2]).unwrap() as i64
                    };
                    write!(out, ":{result}\r\n").unwrap();
                } else {
                    out.extend(b"$-1\r\n")
                }
            } else {
                let by_rank = op == b"ZRANGE";
                let bounds = if by_rank {
                    indices(a, items.len())?
                } else {
                    number(&a[2])?..=number(&a[3])?
                };
                let selected = items
                    .into_iter()
                    .enumerate()
                    .filter_map(|(i, (score, k))| {
                        let x = if by_rank { i as i64 } else { score };
                        bounds.contains(&x).then(|| k.clone())
                    })
                    .collect();
                array(out, &selected);
            }
            return Ok(());
        }
        let current = match self.values.get(k) {
            Some(Value::Text(v)) => Some(v),
            None => None,
            _ => return Err(WRONG),
        };
        match op {
            b"GET" => {
                if let Some(v) = current {
                    bulk(out, v)
                } else {
                    out.extend(b"$-1\r\n")
                }
            }
            b"APPEND" => {
                let mut new = current.cloned().unwrap_or_default();
                new.extend(&a[2]);
                write!(out, ":{}\r\n", new.len()).unwrap();
                self.values.insert(k.clone(), Value::Text(new));
            }
            _ => {
                let old = current.map(|v| number(v)).transpose()?.unwrap_or(0);
                let step = if a.len() == 3 { number(&a[2])? } else { 1 };
                let sum = old as i128
                    + if op.starts_with(b"D") {
                        -(step as i128)
                    } else {
                        step as i128
                    };
                let n = i64::try_from(sum).map_err(|_| OVERFLOW)?;
                self.values
                    .insert(k.clone(), Value::Text(n.to_string().into_bytes()));
                write!(out, ":{n}\r\n").unwrap();
            }
        }
        Ok(())
    }
}

fn indices(a: &Args, n: usize) -> Result<std::ops::RangeInclusive<i64>, &'static str> {
    let index = |i: i64| if i >= 0 { i } else { i + n as i64 };
    Ok(index(number(&a[2])?)..=index(number(&a[3])?))
}
