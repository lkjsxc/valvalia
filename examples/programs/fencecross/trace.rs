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
    let mut summaries = vec![];
    for w in points.windows(2).filter(|w| w[1][0]-w[0][0]>r.gap) {
        out.push(format!("gap {} {}", w[0][0], w[1][0]));
    }
    for (i,yard) in r.yards.iter().enumerate() {
        let rows=visits(r,i,points);
        if r.mode=="scan" || r.mode=="index" {
            let durations: Vec<_>=rows.iter().map(|v|duration(v.start,v.end)).collect();
            let mut counts=vec![0;r.bins.len()+1];
            for &d in &durations {counts[r.bins.partition_point(|b|tick(*b)<=d)]+=1;}
            let count=durations.iter().filter(|d|**d>=tick(r.dwell)).count();
            let longest=durations.iter().enumerate().rev().max_by_key(|(_,d)|*d)
                .map(|(j,t)|format!("{} {t}",rows[j].start)).unwrap_or_else(||"- -".into());
            let bins=counts.iter().map(ToString::to_string).collect::<Vec<_>>().join(" ");
            summaries.push(format!("total {} {} {count} {longest} {bins}",yard.name,super::sum::sum(&durations)));
        }
        for v in rows {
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
    out.extend(summaries);
    if out.is_empty() { "empty".into() } else { out.join("|") }
}
