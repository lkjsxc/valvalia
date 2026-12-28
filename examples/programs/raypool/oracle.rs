use std::io::{self, Read};
type V = [f64; 3];
fn add(a: V, b: V) -> V {
    std::array::from_fn(|i| a[i] + b[i])
}
fn mul(a: V, k: f64) -> V {
    a.map(|x| x * k)
}
fn dot(a: V, b: V) -> f64 {
    (0..3).map(|i| a[i] * b[i]).sum()
}
fn unit(a: V) -> V {
    let n = dot(a, a).sqrt();
    if n == 0. {
        a
    } else {
        mul(a, 1. / n)
    }
}
fn show(a: V) -> String {
    format!("{} {} {}", a[0], a[1], a[2])
}
fn vectors() {
    let b = [2., -3., 5.];
    for a in [[1., 0., 0.], [0.; 3], [-2., 3., -4.]] {
        for label in ["owned", "borrow"] {
            println!(
                "{} {} {} {} {}",
                label,
                show(add(a, b)),
                show(mul(a, -1.5)),
                dot(a, b),
                show(unit(a))
            );
        }
    }
}
fn sub(a: V, b: V) -> V {
    add(a, mul(b, -1.))
}
fn cross(a: V, b: V) -> V {
    std::array::from_fn(|i| a[(i + 1) % 3] * b[(i + 2) % 3] - b[(i + 1) % 3] * a[(i + 2) % 3])
}
#[derive(Clone, Copy)]
struct Camera {
    w: usize,
    h: usize,
    eye: V,
    f: V,
    r: V,
    u: V,
    size: f64,
}
impl Camera {
    fn ray(&self, x: usize, y: usize, dx: f64, dy: f64) -> V {
        let scale = self.size / self.h as f64;
        let r = mul(self.r, (2. * (x as f64 + dx) - self.w as f64) * scale);
        let u = mul(self.u, (self.h as f64 - 2. * (y as f64 + dy)) * scale);
        unit(add(add(self.f, r), u))
    }
}
struct Args<'a>(std::str::SplitWhitespace<'a>);
impl Args<'_> {
    fn num(&mut self) -> f64 {
        self.0.next().unwrap().parse().unwrap()
    }
    fn id(&mut self) -> usize {
        self.0.next().unwrap().parse().unwrap()
    }
    fn vec(&mut self) -> V {
        [self.num(), self.num(), self.num()]
    }
}

#[derive(Clone, Copy)]
struct Ray {
    o: V,
    d: V,
    lo: f64,
    hi: f64,
}
#[derive(Clone, Copy)]
struct Hit {
    t: f64,
    id: usize,
    m: usize,
    n: V,
}
enum Shape {
    Ball(V, f64),
    Face(V, V, V),
}
#[derive(Default)]
struct World {
    sky: V,
    lamps: Vec<(V, V)>,
    colors: std::collections::HashMap<usize, (V, f64)>,
    objects: std::collections::BTreeMap<usize, (usize, Shape)>,
}
impl Args<'_> {
    fn ray(&mut self) -> Ray {
        Ray {
            o: self.vec(),
            d: unit(self.vec()),
            lo: self.num(),
            hi: self.num(),
        }
    }
}
impl World {
    fn hit(&self, r: Ray) -> Option<Hit> {
        let mut best = None;
        for (&id, &(m, ref shape)) in &self.objects {
            let (t, n) = match *shape {
                Shape::Face(a, b, c) => {
                    let n = cross(sub(b, a), sub(c, a));
                    let denom = dot(n, r.d);
                    if denom.abs() < 1e-12 {
                        continue;
                    }
                    let t = dot(sub(a, r.o), n) / denom;
                    if t < r.lo || t > r.hi {
                        continue;
                    }
                    let p = add(r.o, mul(r.d, t));
                    if [(a, b), (b, c), (c, a)]
                        .iter()
                        .any(|&(u, v)| dot(n, cross(sub(v, u), sub(p, u))) < -1e-12 * dot(n, n))
                    {
                        continue;
                    }
                    (t, unit(n))
                }
                Shape::Ball(c, radius) => {
                    let q = sub(c, r.o);
                    let mid = dot(q, r.d) / dot(r.d, r.d);
                    let perp = sub(q, mul(r.d, mid));
                    let square = (radius * radius - dot(perp, perp)) / dot(r.d, r.d);
                    if square < 0. {
                        continue;
                    }
                    let Some(t) = [mid - square.sqrt(), mid + square.sqrt()]
                        .into_iter()
                        .find(|t| *t >= r.lo && *t <= r.hi)
                    else {
                        continue;
                    };
                    (t, unit(sub(mul(r.d, t), q)))
                }
            };
            if best.is_none_or(|h: Hit| t < h.t) {
                best = Some(Hit { t, id, m, n })
            }
        }
        best
    }
}

fn rgb(v: V) -> String {
    let [r, g, b] = v.map(|x| (x.clamp(0., 1.) * 255.).round() as u32);
    format!("{r} {g} {b}")
}
impl World {
    fn lit(&self, ray: Ray, h: Hit, (light, power): (V, V)) -> (usize, V) {
        let p = add(ray.o, mul(ray.d, h.t));
        let n = if dot(ray.d, h.n) > 0. {
            mul(h.n, -1.)
        } else {
            h.n
        };
        let delta = sub(light, p);
        let d = unit(delta);
        let amount = dot(n, d);
        let hi = dot(delta, delta).sqrt();
        if amount <= 0. || hi <= 1e-6 {
            return (0, [0.; 3]);
        }
        if let Some(blocker) = self.hit(Ray {
            o: p,
            d,
            lo: 1e-6,
            hi,
        }) {
            return (blocker.id, [0.; 3]);
        }
        let paint = self.colors.get(&h.m).map_or([1.; 3], |x| x.0);
        (0, std::array::from_fn(|i| power[i] * paint[i] * amount))
    }
}

impl World {
    fn trace(&self, r: Ray, depth: usize, ids: &mut Vec<usize>) -> V {
        let Some(h) = self.hit(r) else {
            return self.sky;
        };
        ids.push(h.id);
        let mirror = self.colors.get(&h.m).map_or(0., |x| x.1);
        let direct = self
            .lamps
            .iter()
            .map(|&lamp| self.lit(r, h, lamp).1)
            .fold([0.; 3], add);
        let local = mul(direct, 1. - mirror);
        if depth == 0 || mirror == 0. {
            return local;
        }
        let next = Ray {
            o: add(r.o, mul(r.d, h.t)),
            d: unit(sub(r.d, mul(h.n, 2. * dot(h.n, r.d)))),
            lo: 1e-6,
            hi: 1e8,
        };
        add(local, mul(self.trace(next, depth - 1, ids), mirror))
    }
}

fn offset(p: usize, i: usize, seed: usize) -> (u32, u32) {
    let mut h = ((p << 4 | i) ^ seed) as u32;
    for (shift, factor) in [(16, 0x7feb352d), (15, 0x846ca68b)] {
        h = (h ^ (h >> shift)).wrapping_mul(factor);
    }
    h ^= h >> 16;
    (h % 65536, h / 65536)
}
impl World {
    fn sample(
        &self,
        cam: Camera,
        x: usize,
        y: usize,
        depth: usize,
        count: usize,
        seed: usize,
    ) -> String {
        let total = (0..count)
            .map(|i| {
                let (u, v) = offset(y * cam.w + x, i, seed);
                let d = cam.ray(x, y, (u as f64 + 0.5) / 65536., (v as f64 + 0.5) / 65536.);
                self.trace(
                    Ray {
                        o: cam.eye,
                        d,
                        lo: 1e-6,
                        hi: 1e8,
                    },
                    depth,
                    &mut vec![],
                )
            })
            .fold([0.; 3], add);
        rgb(mul(total, 1. / count as f64))
    }
}

impl World {
    fn render(&self, cam: Camera, side: usize, depth: usize, count: usize, seed: usize) {
        let cols = cam.w.div_ceil(side);
        let jobs = cols * cam.h.div_ceil(side);
        println!("frame {} {} {side} {jobs}", cam.w, cam.h);
        for i in 0..jobs {
            println!("job {i} 1")
        }
        for y in 0..cam.h {
            for x in 0..cam.w {
                let job = y / side * cols + x / side;
                let pixel = y * cam.w + x;
                let color = self.sample(cam, x, y, depth, count, seed);
                println!("pixel {pixel} {job} 1 {color}");
            }
        }
    }
}

impl World {
    fn script(&self, cam: Camera, a: &mut Args) {
        let (cap, side, d, n, seed) = (a.id(), a.id(), a.id(), a.id(), a.id());
        let mut queue = std::collections::VecDeque::new();
        let mut closed = false;
        let mut accepted = 0;
        let run = |job: usize| {
            let mut count = 0;
            let mut sum = [0usize; 3];
            for y in 0..cam.h {
                for x in 0..cam.w {
                    if y / side * cam.w.div_ceil(side) + x / side != job {
                        continue;
                    }
                    count += 1;
                    let color = self.sample(cam, x, y, d, n, seed);
                    for (i, c) in color.split_whitespace().enumerate() {
                        sum[i] += c.parse::<usize>().unwrap();
                    }
                }
            }
            println!("done {job} {count} {} {} {}", sum[0], sum[1], sum[2]);
        };
        for _ in 0..a.id() {
            match a.0.next().unwrap() {
                "offer" => {
                    let job = a.id();
                    let status = if closed {
                        "closed"
                    } else if queue.len() == cap {
                        "full"
                    } else {
                        queue.push_back(job);
                        accepted += 1;
                        "accepted"
                    };
                    println!("{status} {job}");
                }
                "close" => {
                    closed = true;
                    println!("close {}", queue.len());
                }
                "take" => {
                    if let Some(id) = queue.pop_front() {
                        run(id)
                    } else if closed {
                        println!("drained")
                    } else {
                        println!("empty")
                    }
                }
                _ => unreachable!(),
            }
        }
        for job in queue {
            run(job)
        }
        println!("counts {accepted} {accepted}");
    }
}

fn main() {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    let mut world = World::default();
    let mut cam = Camera {
        w: 1,
        h: 1,
        eye: [0.; 3],
        f: [0., 0., 1.],
        r: [1., 0., 0.],
        u: [0., 1., 0.],
        size: 1.,
    };
    for (n, line) in input.lines().enumerate() {
        let mut a = Args(line.split_whitespace());
        let error = |reason: &str| println!("error {} {}", n + 1, reason);
        if line.len() > 512 {
            error("length");
            continue;
        }
        match a.0.next().unwrap_or("") {
            "vectors" => vectors(),
            "camera" => {
                let (w, h, eye, target, up, size) =
                    (a.id(), a.id(), a.vec(), a.vec(), a.vec(), a.num());
                let f = unit(sub(target, eye));
                let r = unit(cross(up, f));
                if w == 0 || h == 0 || w > 128 || h > 128 || size <= 0. {
                    error("range")
                } else if dot(r, r) < 0.01 {
                    error("pose")
                } else {
                    cam = Camera {
                        w,
                        h,
                        eye,
                        f,
                        r,
                        u: cross(f, r),
                        size,
                    }
                }
            }
            "ray" => {
                let p: Vec<_> = a.0.collect();
                if p.len() != 2 {
                    error("count");
                    continue;
                }
                if let (Ok(x), Ok(y)) = (p[0].parse(), p[1].parse()) {
                    if x >= cam.w || y >= cam.h {
                        error("range")
                    } else {
                        println!("ray {}", show(cam.ray(x, y, 0.5, 0.5)))
                    }
                } else {
                    error("number")
                }
            }
            "reset" => world = World::default(),
            "triangle" => {
                world
                    .objects
                    .insert(a.id(), (a.id(), Shape::Face(a.vec(), a.vec(), a.vec())));
            }
            "sphere" => {
                world
                    .objects
                    .insert(a.id(), (a.id(), Shape::Ball(a.vec(), a.num())));
            }
            "hit" => match world.hit(a.ray()) {
                Some(h) => println!("hit {} {}", h.id, h.t),
                None => println!("miss"),
            },
            "scan" => {
                let count = a.id();
                let mut seed = a.id();
                let mut draw = |radius: usize| {
                    seed = seed * 48271 % 2147483647;
                    (seed % (2 * radius + 1)) as f64 - radius as f64
                };
                for i in 0..count {
                    let o = [draw(6), draw(5), 0.];
                    let d = unit([
                        if i % 3 == 0 { 0. } else { draw(4) },
                        if i % 5 == 0 { 0. } else { draw(4) },
                        9.,
                    ]);
                    match world.hit(Ray {
                        o,
                        d,
                        lo: 0.,
                        hi: 50.,
                    }) {
                        Some(h) => println!("beam {} {}", h.id, h.t * 1e9),
                        None => println!("miss"),
                    }
                }
            }
            "material" => {
                world.colors.insert(a.id(), (a.vec(), a.num()));
            }
            "light" => world.lamps.push((a.vec(), a.vec())),
            "sky" => world.sky = a.vec(),
            "diffuse" => {
                let r = a.ray();
                if let Some(h) = world.hit(r) {
                    for &lamp in &world.lamps {
                        let (b, c) = world.lit(r, h, lamp);
                        println!("light {} {} {}", h.id, b, rgb(c));
                    }
                } else {
                    println!("miss")
                }
            }
            "trace" => {
                let depth = a.id();
                let mut ids = Vec::new();
                let c = world.trace(a.ray(), depth, &mut ids);
                print!("path {} {}", rgb(c), ids.len());
                for id in ids {
                    print!(" {id}")
                }
                println!();
            }
            "sample" => {
                let (x, y, depth, count, seed) = (a.id(), a.id(), a.id(), a.id(), a.id());
                let p = y * cam.w + x;
                for i in 0..count {
                    let (dx, dy) = offset(p, i, seed);
                    println!("offset {p} {i} {dx} {dy}");
                }
                println!("sample {p} {}", world.sample(cam, x, y, depth, count, seed));
            }
            "render" => world.render(cam, a.id(), a.id(), a.id(), a.id()),
            "queue" => world.script(cam, &mut a),
            "bench" => world.render(cam, a.id(), a.id(), a.id(), a.id()),
            "pool" => {
                let (side, depth, samples, n) = (a.id(), a.id(), a.id(), a.id());
                let (mut even, mut odd, mut area) = (0, 0, 0);
                for _ in 0..n {
                    let (w, h, seed) = (a.id(), a.id(), a.id());
                    let jobs = w.div_ceil(side) * h.div_ceil(side);
                    area += w * h;
                    even += jobs.div_ceil(2);
                    odd += jobs / 2;
                    world.render(Camera { w, h, ..cam }, side, depth, samples, seed);
                }
                println!("joined {n} {even} {odd} {} {area}", even + odd);
            }
            _ => error("command"),
        }
    }
}
