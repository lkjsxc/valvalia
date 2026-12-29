use super::{Route, Point};
use super::geometry::{spans, tick, Time, q};

struct Visit {
    start: Time,
    end: Time,
    cause: &'static str,
}

fn duration(a: Time, b: Time) -> Time {
    q(b.0*a.1-a.0*b.1, a.1*b.1)
}

fn visits(r: &Route, zone: usize, points: &[Point]) -> Vec<Visit> {
    let mut v: Vec<Visit> = vec![];
    for p in points.windows(2) {
        if p[1][0]-p[0][0] > r.gap {
            if let Some(last) = v.last_mut().filter(|z| z.end == tick(p[0][0])) {
                last.cause = "gap";
            }
            continue;
        }
        for (start, end) in spans(&r.yards[zone],p[0],p[1]) {
            if let Some(last) = v.last_mut().filter(|z| z.end == start) {
                last.end = end;
            } else {
                v.push(Visit { start, end, cause: "left" });
            }
        }
    }
    if let (Some(p), Some(last)) = (points.last(), v.last_mut()) {
        if last.end == tick(p[0]) { last.cause = "finish"; }
    }
    v
}

pub fn trace(r: &Route, points: &[Point]) -> String {
    let mut out = vec![];
    let mut events = vec![];
    for w in points.windows(2).filter(|w| w[1][0]-w[0][0]>r.gap) {
        out.push(format!("gap {} {}", w[0][0], w[1][0]));
    }
    for (i,yard) in r.yards.iter().enumerate() {
        for v in visits(r,i,points) {
            if r.mode != "visits" {
                events.push((v.start, &yard.name, 0));
                let hit = Time(v.start.0+i128::from(r.dwell)*v.start.1,v.start.1);
                if hit <= v.end { events.push((hit,&yard.name,1)); }
                events.push((v.end, &yard.name, 2));
            }
            out.push(format!("visit {} {} {} {} {}",yard.name,v.start,v.end,duration(v.start,v.end),v.cause));
        }
    }
    events.sort();
    for (t, name, kind) in events {
        out.push(format!("event {t} {name} {}",["entry","threshold","exit"][kind]));
    }
    if out.is_empty() { "empty".into() } else { out.join("|") }
}
