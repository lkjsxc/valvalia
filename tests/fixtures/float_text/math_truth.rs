// Emits a velvalia program measuring ln, exp and atan2 against this host's libm.
// Usage: math_truth SEED; the program prints count, identical and maximum ulp error.
fn main() {
    let mut seed: u64 = std::env::args().nth(1).unwrap().parse().unwrap();
    let mut next = || { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; seed };
    let mut unit = || (next() >> 11) as f64 / (1u64 << 53) as f64;
    let mut ln = vec![1.0f64, 2.0, 0.5, 10.0, f64::MAX, f64::MIN_POSITIVE, 5e-324, 1e-310, 1.0000000001, 0.9999999999, f64::INFINITY, 0.0, -0.0, -1.0, f64::NAN];
    let mut ex = vec![0.0f64, -0.0, 1.0, -1.0, 0.5, 709.78, 709.79, -745.13, -745.14, -708.5, 1e-300, -1e-20, 100.0, f64::INFINITY, f64::NEG_INFINITY, f64::NAN];
    let mut at = vec![(0.0f64, -0.0f64), (-0.0, -0.0), (1.0, 0.0), (-1.0, 0.0), (0.0, -1.0), (-0.0, -1.0), (1.0, 1.0), (1.0, -1.0), (f64::INFINITY, f64::INFINITY), (f64::INFINITY, -f64::INFINITY), (-f64::INFINITY, -f64::INFINITY), (1.0, f64::INFINITY), (1.0, -f64::INFINITY), (1e300, 1e-300), (-1e-300, -1e300), (3.0, 4.0), (f64::NAN, 1.0)];
    for _ in 0..3000 {
        let e = (unit() * 1400.0 - 700.0) as i32;
        ln.push(unit() * 2f64.powi(e.clamp(-1022, 1023)));
        ln.push(0.5 + unit());
        ex.push(unit() * 1400.0 - 700.0);
        ex.push(unit() * 4.0 - 2.0);
        let s = |u: f64| if u < 0.5 { -1.0 } else { 1.0 };
        let (a, b, c, d) = (unit(), unit(), unit(), unit());
        at.push((s(a) * b * 10f64.powi((c * 20.0 - 10.0) as i32), s(d) * unit() * 10f64.powi((unit() * 20.0 - 10.0) as i32)));
    }
    let mut out = String::from("fn ulps(got: f64, want: u64) -> u64 {\n    let wanted = f64::from_bits(want);\n    if got.is_nan() || wanted.is_nan() { return if got.is_nan() && wanted.is_nan() { 0 } else { 1u64 << 60 }; }\n    let a = got.to_bits() as i64; let b = want as i64;\n    let a = if a < 0 { i64::MIN - a } else { a }; let b = if b < 0 { i64::MIN - b } else { b };\n    if a > b { (a - b) as u64 } else { (b - a) as u64 }\n}\nfn record(stats: &mut [u64; 9], index: usize, error: u64) {\n    stats[index * 3] += 1; if error == 0 { stats[index * 3 + 1] += 1; } if error > stats[index * 3 + 2] { stats[index * 3 + 2] = error; }\n}\nfn main(mut world: World) {\n    let mut stats = [0u64; 9];\n");
    for x in &ln { out += &format!("    record(&mut stats, 0, ulps(f64::from_bits({:#x}).ln(), {:#x}));\n", x.to_bits(), x.ln().to_bits()); }
    for x in &ex { out += &format!("    record(&mut stats, 1, ulps(f64::from_bits({:#x}).exp(), {:#x}));\n", x.to_bits(), x.exp().to_bits()); }
    for (y, x) in &at { out += &format!("    record(&mut stats, 2, ulps(f64::from_bits({:#x}).atan2(f64::from_bits({:#x})), {:#x}));\n", y.to_bits(), x.to_bits(), y.atan2(*x).to_bits()); }
    out += "    let text = format!(\"ln {} {} {}\\nexp {} {} {}\\natan2 {} {} {}\\n\", stats[0], stats[1], stats[2], stats[3], stats[4], stats[5], stats[6], stats[7], stats[8]);\n    let mut stdout = world.stdout();\n    stdout.write(text.as_bytes());\n}\n";
    print!("{}", out);
}
