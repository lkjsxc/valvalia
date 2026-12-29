mod benchmark;
// Independent implementation using a sorted dictionary of IDs.
use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, Read};

#[derive(Clone)]
struct Row<'a> {
    table: &'a str,
    fields: BTreeMap<&'a str, (&'a str, &'a str)>,
    edits: usize,
}

type Rows<'a> = BTreeMap<&'a str, Row<'a>>;
type Roots<'a> = BTreeSet<&'a str>;

fn ident(s: &str) -> bool {
    (1..=16).contains(&s.len())
        && !s.as_bytes()[0].is_ascii_digit()
        && s.bytes().all(|b| b == b'_' || b.is_ascii_alphanumeric())
}

fn parse(source: &str) -> Result<Rows<'_>, String> {
    let mut rows = Rows::new();
    let mut links = vec![];
    if source.is_empty() {
        return Ok(rows);
    }
    for (i, part) in source.split(';').enumerate() {
        let at = |j, why: &str| format!("error {} {j} {why}", i + 1);
        if i == 256 {
            return Err(at(0, "rows"));
        }
        let mut parts = part.split(',');
        let (table, id) = parts
            .next()
            .unwrap()
            .split_once(':')
            .ok_or_else(|| at(0, "row"))?;
        if !ident(table) {
            return Err(at(0, "table"));
        }
        if !ident(id) {
            return Err(at(0, "id"));
        }
        let mut fields = BTreeMap::new();
        for (j, field) in parts.enumerate() {
            let fail = |why| at(j + 1, why);
            if j >= 2 {
                return Err(fail("fields"));
            }
            let (name, spec) = field.split_once(':').ok_or_else(|| fail("field"))?;
            if !ident(name) {
                return Err(fail("name"));
            }
            let edge = if spec == "-" {
                ("-", "")
            } else {
                let (action, to) = spec.split_once(':').ok_or_else(|| fail("field"))?;
                if !matches!(action, "cascade" | "clear" | "block") {
                    return Err(fail("rule"));
                }
                if !ident(to) {
                    return Err(fail("target"));
                }
                links.push((i + 1, j + 1, to));
                (action, to)
            };
            if fields.insert(name, edge).is_some() {
                return Err(fail("duplicate-field"));
            }
        }
        if rows
            .insert(
                id,
                Row {
                    table,
                    fields,
                    edits: 0,
                },
            )
            .is_some()
        {
            return Err(at(0, "duplicate-id"));
        }
    }
    for (row, j, target) in links {
        if !rows.contains_key(target) {
            return Err(format!("error {row} {j} missing-target"));
        }
    }
    Ok(rows)
}

fn request<'a>(rows: &Rows<'_>, ids: &'a str) -> Result<Roots<'a>, String> {
    let mut roots = Roots::new();
    if !ids.is_empty() {
        for (i, id) in ids.split(',').enumerate() {
            let error = |why: &str| format!("error 0 {} {why}", i + 1);
            if !ident(id) {
                return Err(error("root"));
            }
            if !rows.contains_key(id) {
                return Err(error("unknown-root"));
            }
            if !roots.insert(id) {
                return Err(error("duplicate-root"));
            }
        }
    }
    Ok(roots)
}

// Queue each root once. For every popped parent, scan every original field.
fn distances<'a>(rows: &Rows<'a>, roots: &Roots<'a>) -> BTreeMap<&'a str, usize> {
    let mut todo: std::collections::VecDeque<_> = roots.iter().copied().collect();
    let mut found: BTreeMap<_, _> = roots.iter().map(|&id| (id, 0)).collect();
    while let Some(id) = todo.pop_front() {
        let depth = found[id] + 1;
        for (&child, row) in rows {
            if !found.contains_key(child)
                && row.fields.values().any(|edge| *edge == ("cascade", id))
            {
                found.insert(child, depth);
                todo.push_back(child);
            }
        }
    }
    found
}

fn solve(line: &str) -> Result<String, String> {
    if line.len() > 131072 {
        return Err("error 0 0 record".into());
    }
    let parts: Vec<_> = line.split('|').collect();
    let [mode, source, ids, rest @ ..] = parts.as_slice() else {
        return Err("error 0 0 syntax".into());
    };
    let prefixed = mode
        .strip_prefix("jobs:")
        .or_else(|| mode.strip_prefix("reverse:"));
    let mode = prefixed.unwrap_or(mode);
    let extra = matches!(mode, "verify" | "again")
        || mode.starts_with("cancel:")
        || mode.starts_with("replace:");
    if rest.len() != usize::from(extra) {
        return Err("error 0 0 syntax".into());
    }
    let rows = parse(source)?;
    let roots = request(&rows, ids)?;
    if prefixed.is_some()
        && !["groups:", "split:", "retry:", "cancel:", "replace:"]
            .iter()
            .any(|s| mode.starts_with(s))
    {
        return Err("error 0 0 mode".into());
    }
    match mode {
        m if m.starts_with("split:") => Ok(grouped(&rows, &roots, width(&m[6..])?)),
        m if m.starts_with("groups:") => Ok(grouped(&rows, &roots, width(&m[7..])?)),
        m if m.starts_with("rounds:") => Ok(rehearsal(
            &rows,
            source,
            &causes(&rows, &roots),
            width(&m[7..])?,
        )),
        m if m.starts_with("retry:") => retry(&rows, &roots, &m[6..]),
        m if m.starts_with("cancel:") => {
            let second = request(&rows, rest[0])?;
            width(&m[7..])?;
            let mut reply = effects(&rows, &causes(&rows, &roots)) + "\ncancelled";
            let unchanged = trial(&mut rows.clone(), &Causes::new());
            reply += unchanged.strip_prefix("plan\nallowed").unwrap();
            Ok(reply + "\nnext\n" + &refreshed(&rows, &second))
        }
        m if m.starts_with("replace:") => {
            request(&parse(rest[0])?, ids)?;
            width(&m[8..])?;
            Ok("reject export\nretry\n".to_string() + &refreshed(&rows, &roots))
        }
        "validate" => Ok(format!("valid {} {}", rows.len(), roots.len())),
        "verify" => {
            let expected = trial(&mut rows.clone(), &causes(&rows, &roots));
            Ok(if rest[0] == expected.replace('\n', "/") {
                "verified"
            } else {
                "invalid"
            }
            .into())
        }
        "again" => {
            let second = request(&rows, rest[0])?;
            let mut work = rows.clone();
            let first = trial(&mut work, &causes(&rows, &roots));
            if !first.contains("\nblocked") {
                return Err("error 0 0 first-allowed".into());
            }
            let next = causes(&work, &second);
            Ok(first + "\nnext\n" + &trial(&mut work, &next))
        }
        "preview" => Ok(trial(&mut rows.clone(), &causes(&rows, &roots))),
        "effects" => Ok(effects(&rows, &causes(&rows, &roots))),
        "reasons" => Ok(reasons(&causes(&rows, &roots), None)),
        m if m.starts_with("why:") => {
            if !rows.contains_key(&m[4..]) {
                return Err("error 0 0 unknown-row".into());
            }
            Ok(reasons(&causes(&rows, &roots), Some(&m[4..])))
        }
        "cascade" => {
            let gone = distances(&rows, &roots);
            Ok(gone.keys().fold("delete".to_owned(), |s, id| s + " " + id))
        }
        "index" => {
            let mut result = String::from("index");
            for (id, row) in &rows {
                result += &format!("\n{}:{id}", row.table);
                for (child, src) in &rows {
                    for (field, (_, target)) in &src.fields {
                        if target == id {
                            result += &format!(" {child}.{field}");
                        }
                    }
                }
            }
            Ok(result)
        }
        _ => Err("error 0 0 mode".into()),
    }
}

fn main() {
    let mut bytes = Vec::new();
    io::stdin().take(524289).read_to_end(&mut bytes).unwrap();
    if bytes.len() > 524288 {
        return println!("error 0 0 input");
    }
    let Ok(input) = String::from_utf8(bytes) else {
        return println!("error 0 0 encoding");
    };
    if std::env::args().nth(1).as_deref() == Some("timed") {
        return benchmark::run(&input);
    }
    let mut result = String::new();
    for (i, line) in input.lines().enumerate() {
        if i == 2048 {
            return println!("error 0 0 batch");
        }
        let body = solve(line).unwrap_or_else(|e| e);
        result += &body;
        result += "\n.\n";
        if result.len() > 1048576 {
            return println!("error 0 0 output");
        }
    }
    print!("{result}");
}
type Causes<'a> = BTreeMap<&'a str, (usize, &'a str, &'a str)>;

fn causes<'a>(rows: &Rows<'a>, roots: &Roots<'a>) -> Causes<'a> {
    let found = distances(rows, roots);
    found
        .iter()
        .map(|(&id, &d)| {
            let (parent, key) = if d == 0 {
                ("-", "-")
            } else {
                rows[id]
                    .fields
                    .iter()
                    .filter_map(|(&field, &(rule, p))| {
                        (rule == "cascade" && found.get(p) == Some(&(d - 1))).then_some((p, field))
                    })
                    .min()
                    .unwrap()
            };
            (id, (d, parent, key))
        })
        .collect()
}

fn reasons(plan: &Causes, target: Option<&str>) -> String {
    let line = |name: &str| {
        let (d, p, k) = plan[name];
        format!("\ndelete {name} {d} {p} {k}")
    };
    if let Some(mut id) = target {
        if !plan.contains_key(id) {
            return format!("survives {id}");
        }
        let mut s = "path".to_string();
        while id != "-" {
            s += &line(id);
            id = plan[id].1;
        }
        return s;
    }
    let mut ids: Vec<_> = plan.keys().copied().collect();
    ids.sort_by_key(|id| (plan[id].0, *id));
    ids.iter().fold("plan".to_string(), |s, id| s + &line(id))
}

fn effects(rows: &Rows, plan: &Causes) -> String {
    let mut result = reasons(plan, None);
    let mut blocked = false;
    for rule in ["clear", "block"] {
        for (&id, row) in rows {
            if plan.contains_key(id) {
                continue;
            }
            for (key, &(kind, target)) in &row.fields {
                if kind == rule && plan.contains_key(target) {
                    result += &format!("\n{rule} {id} {key} {target}");
                    blocked |= rule == "block";
                }
            }
        }
    }
    result + if blocked { "\nblocked" } else { "\nallowed" }
}

fn trial<'a>(rows: &mut Rows<'a>, plan: &Causes<'a>) -> String {
    let mut text = effects(rows, plan);
    if text.ends_with("\nallowed") {
        let mut removed: Vec<_> = plan.iter().map(|(&id, &(d, _, _))| (d, id)).collect();
        removed.sort_unstable();
        for (_, id) in removed {
            let row = rows.remove(id).unwrap();
            text += &format!("\nremoved {} {id}", row.table);
        }
        for row in rows.values_mut() {
            for edge in row.fields.values_mut() {
                if plan.contains_key(edge.1) {
                    assert_eq!(edge.0, "clear");
                    *edge = ("-", "");
                    row.edits += 1;
                }
            }
        }
    }
    for (id, row) in rows.iter() {
        text += &format!("\nrow {} {id} {}", row.table, row.edits);
        for (key, (rule, target)) in &row.fields {
            text += &format!(" {key}:{rule}");
            if !target.is_empty() {
                assert!(rows.contains_key(target));
                text += &format!(":{target}");
            }
        }
    }
    text
}

fn width(s: &str) -> Result<usize, String> {
    match s {
        "1" | "2" | "3" | "4" => Ok(s.parse().unwrap()),
        _ => Err("error 0 0 slots".into()),
    }
}

fn rehearsal(rows: &Rows, source: &str, plan: &Causes, width: usize) -> String {
    let order: Vec<_> = source
        .split(';')
        .filter(|s| !s.is_empty())
        .map(|s| s.split(',').next().unwrap().split_once(':').unwrap().1)
        .collect();
    let mut log = String::new();
    if let Some(depth) = plan.values().map(|v| v.0).max() {
        for d in 0..=depth {
            log += &format!("depth {d}");
            std::thread::scope(|scope| {
                let mut handles = vec![];
                for slot in 0..width {
                    let order = &order;
                    handles.push(scope.spawn(move || {
                        let mut n = 0;
                        for &child in order.iter().skip(slot).step_by(width) {
                            if plan.get(child).is_some_and(|v| v.0 == d + 1) {
                                for &(rule, target) in rows[child].fields.values() {
                                    if rule == "cascade"
                                        && plan.get(target).is_some_and(|v| v.0 == d)
                                    {
                                        n += 1;
                                    }
                                }
                            }
                        }
                        n
                    }));
                }
                for job in handles {
                    log += &format!(" {}", job.join().unwrap());
                }
            });
            log.push('\n');
        }
    }
    log + &reasons(plan, None)
}

fn grouped(rows: &Rows, roots: &Roots, width: usize) -> String {
    let plan = causes(rows, roots);
    let mut actions = std::thread::scope(|scope| {
        let mut jobs = vec![];
        for slot in 0..width {
            let plan = &plan;
            jobs.push(scope.spawn(move || {
                let mut todo = vec![];
                for (&id, row) in rows.iter().skip(slot).step_by(width) {
                    if plan.contains_key(id) {
                        continue;
                    }
                    for (&key, &(kind, target)) in &row.fields {
                        if plan.contains_key(target) {
                            assert_ne!(kind, "cascade");
                            todo.push((kind == "block", id, key, target));
                        }
                    }
                }
                todo
            }));
        }
        jobs.into_iter()
            .flat_map(|job| job.join().unwrap())
            .collect::<Vec<_>>()
    });
    actions.sort_unstable();
    let result = trial(&mut rows.clone(), &plan);
    let claimed: Vec<_> = result
        .lines()
        .filter(|s| s.starts_with("block ") || s.starts_with("clear "))
        .collect();
    let expected: Vec<_> = actions
        .iter()
        .map(|(block, id, key, target)| {
            format!(
                "{} {id} {key} {target}",
                if *block { "block" } else { "clear" }
            )
        })
        .collect();
    assert_eq!(expected, claimed);
    result
}

fn refreshed(rows: &Rows, roots: &Roots) -> String {
    let mut result = trial(&mut rows.clone(), &causes(rows, roots));
    if result.lines().any(|s| s == "allowed") {
        result += "\nrefreshed";
    }
    result
}

fn retry(rows: &Rows, roots: &Roots, options: &str) -> Result<String, String> {
    let (count, issue) = options.split_once(':').ok_or("error 0 0 fault")?;
    width(count)?;
    if issue == "late" {
        if !distances(rows, roots).values().any(|&d| d == 1) {
            return Err("error 0 0 no-next-depth".into());
        }
        return Ok(format!("reject depth\nretry\n{}", refreshed(rows, roots)));
    }
    let name = issue.strip_prefix("step-").unwrap_or(issue);
    if matches!(name, "omit" | "repeat" | "redirect") {
        let step = issue != name;
        if step && roots.is_empty() {
            return Err("error 0 0 no-depth".into());
        }
        let depths = distances(rows, roots);
        let available = rows.iter().any(|(child, row)| {
            row.fields.values().any(|(rule, parent)| {
                if step {
                    !roots.contains(child) && *rule == "cascade" && roots.contains(parent)
                } else {
                    !depths.contains_key(child) && depths.contains_key(parent)
                }
            })
        });
        if !available {
            return Err("error 0 0 no-payload".into());
        }
        let code = match name {
            "omit" => "missing-field",
            "repeat" => "repeated-field",
            _ if step => "source",
            _ => "bad-edit",
        };
        return Ok(format!("reject {code}\nretry\n{}", refreshed(rows, roots)));
    }
    if !matches!(
        name,
        "missing" | "duplicate" | "depth" | "export" | "request" | "phase" | "progress" | "slot"
    ) {
        return Err("error 0 0 fault".into());
    }
    if issue != name && roots.is_empty() {
        return Err("error 0 0 no-depth".into());
    }
    Ok(format!("reject {name}\nretry\n{}", refreshed(rows, roots)))
}
