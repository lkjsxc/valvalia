// SEED writes 17-byte input records. SEED OUTPUT checks each resulting
// binary64 word against Rust on this host, independently of both engines.
use std::io::{self, Write};

fn main() {
    use std::f64::consts::{FRAC_PI_2, FRAC_PI_4, PI};
    let mut seed: u64 = std::env::args().nth(1).unwrap().parse().unwrap();
    let mut next = || {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        seed
    };
    let mut unit = || (next() >> 11) as f64 / (1u64 << 53) as f64;
    let mut ln = vec![
        1.0f64,
        2.0,
        0.5,
        10.0,
        f64::MAX,
        f64::MIN_POSITIVE,
        5e-324,
        1e-310,
        1.0000000001,
        0.9999999999,
        f64::INFINITY,
        0.0,
        -0.0,
        -1.0,
        f64::NAN,
    ];
    let mut ex = vec![
        0.0f64,
        -0.0,
        1.0,
        -1.0,
        0.5,
        709.78,
        709.79,
        -745.13,
        -745.14,
        -708.5,
        1e-300,
        -1e-20,
        100.0,
        f64::INFINITY,
        f64::NEG_INFINITY,
        f64::NAN,
    ];
    let mut at = vec![
        (0.0f64, -0.0f64),
        (-0.0, -0.0),
        (1.0, 0.0),
        (-1.0, 0.0),
        (0.0, -1.0),
        (-0.0, -1.0),
        (1.0, 1.0),
        (1.0, -1.0),
        (f64::INFINITY, f64::INFINITY),
        (f64::INFINITY, -f64::INFINITY),
        (-f64::INFINITY, -f64::INFINITY),
        (1.0, f64::INFINITY),
        (1.0, -f64::INFINITY),
        (1e300, 1e-300),
        (-1e-300, -1e300),
        (3.0, 4.0),
        (f64::NAN, 1.0),
    ];
    for _ in 0..3000 {
        let e = (unit() * 1400.0 - 700.0) as i32;
        ln.push(unit() * 2f64.powi(e.clamp(-1022, 1023)));
        ln.push(0.5 + unit());
        ex.push(unit() * 1400.0 - 700.0);
        ex.push(unit() * 4.0 - 2.0);
        let s = |u: f64| if u < 0.5 { -1.0 } else { 1.0 };
        let (a, b, c, d) = (unit(), unit(), unit(), unit());
        at.push((
            s(a) * b * 10f64.powi((c * 20.0 - 10.0) as i32),
            s(d) * unit() * 10f64.powi((unit() * 20.0 - 10.0) as i32),
        ));
    }
    let edges = [
        0.0,
        -0.0,
        1.0,
        -1.0,
        f64::MAX,
        f64::MIN,
        f64::MIN_POSITIVE,
        f64::from_bits(1),
        -f64::from_bits(1),
        f64::MIN_POSITIVE.next_down(),
        f64::INFINITY,
        f64::NEG_INFINITY,
        f64::NAN,
        f64::from_bits(0xfff0000000000001),
    ];
    let mut trig = edges.to_vec();
    for x in [
        FRAC_PI_4,
        FRAC_PI_2,
        PI,
        3.0 * FRAC_PI_2,
        2.0 * PI,
        1e20,
        1e100,
        1e300,
    ]
    .into_iter()
    .chain((0..=1023).map(|k| FRAC_PI_2 * 2f64.powi(k)))
    {
        trig.extend([
            x.next_down(),
            x,
            x.next_up(),
            -x.next_down(),
            -x,
            -x.next_up(),
        ]);
    }
    let mut inverse = edges.to_vec();
    for x in [0.5f64, 0.975, 1.0] {
        inverse.extend([
            x.next_down(),
            x,
            x.next_up(),
            -x.next_down(),
            -x,
            -x.next_up(),
        ]);
    }
    let mut logs = edges.to_vec();
    logs.extend(ln.iter().copied());
    // Double rounding or a lost reduction residual can cost two ulps.
    logs.extend([1.6784513207206553, 1.314678603402672, 1.3293901570301176]);
    for k in -323..=308 {
        let x: f64 = format!("1e{k}").parse().unwrap();
        logs.extend([x.next_down(), x, x.next_up()]);
    }
    let mut rem = vec![
        (f64::from_bits(5), f64::from_bits(3)),
        (5.5, -2.0),
        (-6.0, 3.0),
    ];
    for x in edges {
        for y in edges {
            rem.push((x, y));
        }
    }
    for _ in 0..3000 {
        trig.push(unit() * 64.0 - 32.0);
        inverse.push(unit() * 2.0 - 1.0);
    }
    for _ in 0..3000 {
        let x = f64::from_bits(next());
        let y = f64::from_bits(next());
        trig.push(x);
        logs.push(x.abs());
        rem.push((x, y));
    }
    let unary = |xs: &[f64]| xs.iter().map(|&x| (x, 0.0)).collect::<Vec<_>>();
    let trig = unary(&trig);
    let inverse = unary(&inverse);
    let ops: [(&str, &[(f64, f64)], fn(f64, f64) -> f64); 9] = [
        ("ln", &unary(&ln), |x, _| x.ln()),
        ("exp", &unary(&ex), |x, _| x.exp()),
        ("atan2", &at, f64::atan2),
        ("sin", &trig, |x, _| x.sin()),
        ("cos", &trig, |x, _| x.cos()),
        ("asin", &inverse, |x, _| x.asin()),
        ("acos", &inverse, |x, _| x.acos()),
        ("log10", &unary(&logs), |x, _| x.log10()),
        ("%", &rem, |x, y| x % y),
    ];
    let Some(path) = std::env::args().nth(2) else {
        let mut out = io::BufWriter::new(io::stdout().lock());
        for (id, (_, cases, _)) in ops.iter().enumerate() {
            for &(x, y) in *cases {
                out.write_all(&[id as u8]).unwrap();
                out.write_all(&x.to_le_bytes()).unwrap();
                out.write_all(&y.to_le_bytes()).unwrap();
            }
        }
        out.flush().unwrap();
        return;
    };
    let results = std::fs::read(path).unwrap();
    let count: usize = ops.iter().map(|(_, cases, _)| cases.len()).sum();
    assert_eq!(
        results.len(),
        8 * count,
        "incomplete or extra engine output"
    );
    let mut words = results.chunks_exact(8);
    for (name, cases, reference) in ops {
        assert!(!cases.is_empty());
        let mut same = 0;
        let mut maximum = 0;
        for &(x, y) in cases {
            let want = reference(x, y);
            let expected = if want.is_nan() {
                0x7ff8000000000000
            } else {
                want.to_bits()
            };
            let bits = u64::from_le_bytes(words.next().unwrap().try_into().unwrap());
            let got = f64::from_bits(bits);
            let error = bits.abs_diff(expected);
            // One ulp must never excuse a sign, zero, infinity or NaN mismatch.
            let exact =
                name == "%" || !want.is_finite() || !got.is_finite() || want == 0.0 || got == 0.0;
            // The library uses Rust's log10 formula, which is up to 1.6 ulp off. A last-bit
            // difference in the ln inside it can then leave the two results two apart.
            let allowed = if name == "log10" { 2 } else { 1 };
            assert!(error == 0 || (!exact && error <= allowed),
                "{name}({x:?}, {y:?}): got {bits:#018x}, expected {expected:#018x}, error {error} ulp");
            same += usize::from(error == 0);
            maximum = maximum.max(error);
        }
        println!("{name} {same}/{} identical, max {maximum} ulp", cases.len());
    }
    println!("{count} results checked");
}
