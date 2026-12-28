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
