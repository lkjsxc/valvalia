use super::{search, Winner};
use std::fmt::Write;
use std::time::Instant;

type ResultPixel = (usize, usize, usize, usize);

fn sort(history: &[Vec<Option<u8>>], h: [usize; 13]) -> Vec<ResultPixel> {
    let mut pixels = Vec::with_capacity(h[1] * h[2] * h[6]);
    for i in 0..h[6] {
        let window = &history[(i + 1).saturating_sub(h[4])..=i];
        for k in 0..h[1] * h[2] {
            let mut samples: Vec<_> = window.iter().filter_map(|layer| layer[k]).collect();
            samples.sort();
            if samples.is_empty() {
                pixels.push((0, 0, 0, 0));
                continue;
            }
            let m = samples[(samples.len() - 1) / 2];
            let n = samples.len();
            samples.retain(|v| v.abs_diff(m) as usize <= h[5]);
            pixels.push((
                m as usize,
                n,
                samples.len(),
                samples.iter().map(|&v| v as usize).sum(),
            ));
        }
    }
    pixels
}

fn roll(history: &[Vec<Option<u8>>], h: [usize; 13]) -> Vec<ResultPixel> {
    let mut hist = vec![[0u8; 256]; h[1] * h[2]];
    let mut pixels = Vec::with_capacity(hist.len() * h[6]);
    for i in 0..h[6] {
        for (k, bins) in hist.iter_mut().enumerate() {
            if i >= h[4] {
                if let Some(v) = history[i - h[4]][k] {
                    bins[v as usize] -= 1;
                }
            }
            if let Some(v) = history[i][k] {
                bins[v as usize] += 1;
            }
            let n: usize = bins.iter().map(|&b| b as usize).sum();
            if n == 0 {
                pixels.push((0, 0, 0, 0));
                continue;
            }
            let mut cum = 0;
            let mid = bins
                .iter()
                .position(|&b| {
                    cum += b as usize;
                    2 * cum >= n
                })
                .unwrap();
            let mut kept = 0;
            let mut sum = 0;
            for v in mid.saturating_sub(h[5])..=(mid + h[5]).min(255) {
                kept += bins[v] as usize;
                sum += v * bins[v] as usize;
            }
            pixels.push((mid, n, kept, sum));
        }
    }
    pixels
}

pub fn time(h: [usize; 13], signal: &[Vec<u8>]) -> String {
    let now = Instant::now();
    let winners: Vec<Winner> = signal
        .iter()
        .enumerate()
        .map(|(i, image)| {
            if i == 0 {
                (0, 0, 0, 0)
            } else {
                search(&h, &signal[0], image).into_iter().min().unwrap()
            }
        })
        .collect();
    let alignment = now.elapsed().as_nanos();

    let [_, w, height, r, window, _, count, ..] = h;
    let area = w * height;
    let mut layers = vec![vec![None; area]; count];
    for (i, &(_, _, dy, dx)) in winners.iter().enumerate() {
        for k in 0..area {
            let x = (k % w) as i32 - dx;
            let y = (k / w) as i32 - dy;
            if x >= 0 && y >= 0 && x < w as i32 && y < height as i32 {
                layers[i][y as usize * w + x as usize] = Some(signal[i][k]);
            }
        }
    }

    let begin = Instant::now();
    let by_sort = sort(&layers, h);
    let sorting = begin.elapsed().as_nanos();
    let next = Instant::now();
    let by_hist = roll(&layers, h);
    let rolling = next.elapsed().as_nanos();
    assert_eq!(by_sort, by_hist);

    let terms = (count - 1) * (w - 2 * r) * (height - 2 * r) * (2 * r + 1).pow(2);
    let mut peak = 0;
    let mut evidence = 0;
    for i in 0..count {
        let active = &layers[(i + 1).saturating_sub(window)..=i];
        let samples = active.iter().flatten().flatten().count();
        peak = peak.max(samples);
        evidence = evidence.max(active.len() * (area + 24) + samples * 11);
    }
    // Report the target's logical footprint for the same input.
    let mut out = format!("work {terms} {peak} {} {evidence}\n", area * 296);
    for (i, (score, _, dy, dx)) in winners.iter().enumerate() {
        writeln!(out, "shift {i} {dx} {dy} {score}").unwrap();
        for (mid, present, kept, sum) in &by_hist[i * area..(i + 1) * area] {
            writeln!(out, "sample {mid} {present} {kept} {sum}").unwrap();
        }
    }
    writeln!(out, "ns {alignment} {sorting} {rolling}").unwrap();
    out
}
