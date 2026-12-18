// Emits a velvalia program that checks float text against this Rust build.
// Usage: truth SEED INPUTS; the program prints each mismatch, then "done".
use std::io::Read;
fn lit(s: &str) -> String { format!("{:?}", s) }
fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mut seed: u64 = args[1].parse().unwrap();
    let mut next = || { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; seed };
    let mut inputs = String::new();
    std::fs::File::open(&args[2]).unwrap().read_to_string(&mut inputs).unwrap();
    let mut out = String::new();
    out += "fn same(bad: &mut String, what: &str, got: String, want: &str) {\n    if got.as_str() != want { bad.push_str(what); bad.push_str(\" => got \"); bad.push_str(got.as_str()); bad.push_str(\" want \"); bad.push_str(want); bad.push('\\n'); }\n}\n";
    let mut f64s = vec![0u64, 1u64 << 63, 1, 0x7ff0000000000000, 0xfff0000000000000, 0x7ff8000000000000, 0x7fefffffffffffff,
        0x0010000000000000, 0x000fffffffffffff, 0x3ff0000000000000, 0x3fb999999999999a, 0x4340000000000000, 0x433fffffffffffff];
    for _ in 0..400 {
        let r = next();
        let bits = match r % 4 { 0 => r, 1 => (r & 0x800fffffffffffff) | ((0x3c0 + (next() % 0x80)) << 52), 2 => next() & 0x801fffffffffffff, _ => r & 0xffff000000000000 };
        f64s.push(bits);
    }
    let mut f32s = vec![0u32, 0x80000000, 1, 0x7f800000, 0xff800000, 0x7fc00000, 0x7f7fffff, 0x00800000, 0x007fffff, 0x3f800000, 0x3dcccccd, 0x4b800000];
    for _ in 0..200 { let r = next() as u32; f32s.push(if r % 3 == 0 { r } else { (r & 0x807fffff) | ((100 + (r >> 8) % 60) << 23) }); }
    out += "fn formats(bad: &mut String) {\n";
    for b in &f64s {
        let x = f64::from_bits(*b);
        out += &format!("    let x = f64::from_bits({b:#x});\n");
        for (spec, want) in [("{}", format!("{}", x)), ("{:?}", format!("{:?}", x)), ("{:.0}", format!("{:.0}", x)),
            ("{:.1}", format!("{:.1}", x)), ("{:.3}", format!("{:.3}", x)), ("{:.17}", format!("{:.17}", x)), ("{:+12.5}", format!("{:+12.5}", x)), ("{:<9?}", format!("{:<9?}", x))] {
            if want.len() > 400 { continue; }
            out += &format!("    same(bad, {}, format!(\"{spec}\", x), {});\n", lit(&format!("{b:#x} {spec}")), lit(&want));
        }
    }
    for b in &f32s {
        let x = f32::from_bits(*b);
        out += &format!("    let y = f32::from_bits({b:#x});\n");
        for (spec, want) in [("{}", format!("{}", x)), ("{:?}", format!("{:?}", x)), ("{:.2}", format!("{:.2}", x)), ("{:.9}", format!("{:.9}", x))] {
            out += &format!("    same(bad, {}, format!(\"{spec}\", y), {});\n", lit(&format!("{b:#x} {spec}")), lit(&want));
        }
    }
    out += "}\nfn parses(bad: &mut String) {\n";
    for line in inputs.lines() {
        let r64 = line.parse::<f64>().map(|v| format!("Ok({:#x})", v.to_bits())).unwrap_or_else(|e| format!("Err({})", lit(&e.to_string())));
        let r32 = line.parse::<f32>().map(|v| format!("Ok({:#x})", v.to_bits())).unwrap_or_else(|e| format!("Err({})", lit(&e.to_string())));
        out += &format!("    same(bad, {0}, match {0}.parse::<f64>() {{ Ok(v) => format!(\"Ok({{:#x}})\", v.to_bits()), Err(e) => format!(\"Err({{:?}})\", format!(\"{{}}\", e)) }}, {1});\n", lit(line), lit(&r64));
        out += &format!("    same(bad, {0}, match {0}.parse::<f32>() {{ Ok(v) => format!(\"Ok({{:#x}})\", v.to_bits()), Err(e) => format!(\"Err({{:?}})\", format!(\"{{}}\", e)) }}, {1});\n", lit(line), lit(&r32));
    }
    out += "}\nfn main(mut world: World) {\n    let mut bad = String::new();\n    formats(&mut bad);\n    parses(&mut bad);\n    bad.push_str(\"done\\n\");\n    let mut out = world.stdout();\n    out.write(bad.as_bytes());\n}\n";
    print!("{}", out);
}
