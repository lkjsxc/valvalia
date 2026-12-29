// Independent dense index. Use the same work and clock boundaries as workload.vva.
use std::time::Instant;

struct Job {
    file: String,
    rows: Vec<(usize, usize)>,
}

fn generate(shared: bool, j: usize, version: usize) -> Job {
    let file = if shared { usize::from(j == 7) } else { j };
    Job {
        file: format!("f{file}"),
        rows: (1..=64).map(|i| (i, (i + 3 * j + version) % 5)).collect(),
    }
}

type Matrix = Vec<Vec<(usize, usize)>>;

fn add(index: &mut Matrix, job: &Job, j: usize, paths: &[String]) -> usize {
    let f = paths.binary_search(&job.file).unwrap();
    for &(n, hits) in &job.rows {
        index[f * 64 + n - 1].push((j, hits));
    }
    job.rows.len()
}

fn measure(shared: bool, rebuild: bool) {
    let files = if shared { 2 } else { 8 };
    let paths: Vec<_> = (0..files).map(|i| format!("f{i}")).collect();
    let mut jobs: Vec<_> = (0..8).map(|j| generate(shared, j, 1)).collect();
    let mut index = vec![vec![]; files * 64];
    for (j, job) in jobs.iter().enumerate() {
        add(&mut index, job, j, &paths);
    }
    let mut elapsed = 0;
    let mut examined = 0;
    let mut peak = 0;
    let mut checks = String::new();
    for step in 0..16 {
        let j = step % 8;
        let candidate = generate(shared, j, step / 8 + 2);
        peak = peak.max(16 + candidate.file.len() + 16 * candidate.rows.len());
        let now = Instant::now();
        if rebuild {
            jobs[j] = candidate;
            index = vec![vec![]; files * 64];
            for (k, r) in jobs.iter().enumerate() {
                examined += add(&mut index, r, k, &paths);
            }
        } else {
            let base = paths.binary_search(&jobs[j].file).unwrap() * 64;
            for &(n, _) in &jobs[j].rows {
                index[base + n - 1].retain(|&(k, _)| k != j);
            }
            examined += add(&mut index, &candidate, j, &paths);
            jobs[j] = candidate;
        }
        elapsed += now.elapsed().as_nanos();
        let sum: usize = index
            .iter()
            .enumerate()
            .map(|(i, c)| (i + 1) * c.iter().map(|&(_, v)| 31 + v).sum::<usize>())
            .sum();
        checks += &format!(" {sum}");
    }
    println!(
        "{} {} {examined} {peak}{checks} {elapsed}",
        if shared { "shared" } else { "disjoint" },
        if rebuild { "rebuild" } else { "update" }
    );
}

fn main() {
    for shared in [true, false] {
        for rebuild in [true, false] {
            measure(shared, rebuild);
        }
    }
}
