// Short domains are exhaustively enumerated. On wide segments solve the
// inequalities for an integer displacement using exact signed arithmetic.
use super::{locate, Markers};

fn intersect(m: &Markers, low: i128, high: i128) -> Option<(u64, u64)> {
    let (&begin, _) = m.first_key_value()?;
    let (&end, _) = m.last_key_value()?;
    if end - begin <= 128 {
        let samples: Vec<_> = (begin..=end)
            .filter(|&s| (low..=high).contains(&locate(m, s).unwrap().0))
            .collect();
        let (x, y) = (*samples.first()?, *samples.last()?);
        assert_eq!(samples.len() as u64, y - x + 1);
        return Some((x, y));
    }
    let mut first = None;
    let mut last = None;
    for ((&a, &(t, _)), (&b, &(u, _))) in m.iter().zip(m.iter().skip(1)) {
        // low - 1/2 <= t + dx*(u-t)/(b-a) < high + 1/2.
        // The numerator magnitude is bounded by (16e18+1)*(2^63-1).
        let width = i128::from(b - a);
        let den = 2 * (u - t);
        let ceil = |n: i128| -(-n).div_euclid(den);
        let x = ceil((2 * (low - t) - 1) * width).max(0);
        let y = (ceil((2 * (high - t) + 1) * width) - 1).min(width);
        if x <= y {
            let x = a + u64::try_from(x).unwrap();
            let y = a + u64::try_from(y).unwrap();
            if let Some(prev) = last {
                assert!(x == prev || x == prev + 1);
            }
            first.get_or_insert(x);
            last = Some(y);
        }
    }
    first.zip(last)
}

pub fn answer(index: Option<&Markers>, low: i128, high: i128) -> Result<(u64, u64), &'static str> {
    if low > high {
        return Err("order");
    }
    let markers = index.ok_or("epoch")?;
    let (&start, _) = markers.first_key_value().ok_or("unanchored")?;
    let (&end, _) = markers.last_key_value().unwrap();
    let (x, y) = intersect(markers, low, high).ok_or("empty")?;
    let tick = |sample| locate(markers, sample).unwrap().0;
    assert!(start <= x && x <= y && y <= end);
    assert!((low..=high).contains(&tick(x)) && (low..=high).contains(&tick(y)));
    assert!(x == start || tick(x - 1) < low);
    assert!(y == end || tick(y + 1) > high);
    Ok((x, y))
}
