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
    values: HashMap<Bytes, Value>,
}

impl Database {
    pub fn run(&mut self, id: usize, a: Args, out: &mut Bytes) {
        if let Err(e) = self.apply(id, &a, out) {
            write!(out, "-{e}\r\n").unwrap();
        }
    }
    fn apply(&mut self, _id: usize, a: &Args, out: &mut Bytes) -> Answer {
        let op = a[0].as_slice();
        let arity = match op {
            b"GET" | b"INCR" | b"DECR" => 2,
            b"SET" | b"APPEND" | b"INCRBY" | b"DECRBY" => 3,
            _ => return Err("ERR unknown command"),
        };
        if a.len() != arity {
            return Err(ARITY);
        }
        let k = &a[1];
        if op == b"SET" {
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
