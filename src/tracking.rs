use Pose::*;

#[derive(Clone, Copy, PartialEq, Debug, Default)]
#[repr(u32)]
pub enum Pose {
    #[default]
    Rest,
    Point,
    Two,
    Palm,
    Pinch,
    Resize,
}

#[derive(Default, Copy, Clone, Debug)]
#[repr(C)]
pub struct Hand {
    pub pose: Pose,
    pub side: i32,
    pub x: f64,
    pub y: f64,
    pub gap: f64,
}

pub fn facing(p: &[[f64; 2]; 4], forward: bool) -> bool {
    let [[x, y], [b, c], nose, mouth] = *p;
    let (dx, dy) = (b - x, c - y);
    let n = dx * dx + dy * dy;
    if n < 484. {
        return false;
    }
    let relative = |[u, v]: [f64; 2]| {
        let (a, b) = (u - (x + dx * 0.5), v - (y + dy * 0.5));
        ((a * dx + b * dy) / n, (b * dx - a * dy) / n)
    };
    let (yaw, rise) = relative(nose);
    let height = relative(mouth).1;
    let pitch = rise / height;
    let slack = if forward { 0.025 } else { 0. };
    height > 0.2 && yaw.abs() <= 0.18 + slack && pitch > 0.29 - slack && pitch < 0.80 + slack
}

fn describe(points: &[[f64; 2]; 21], aspect: f64, side: i32) -> Hand {
    let p = points.map(|[x, y]| [x, y / aspect]);
    let d = |a: usize, b: usize| (p[a][0] - p[b][0]).hypot(p[a][1] - p[b][1]);
    let fingers = [8, 12, 16, 20].map(|i| d(i, 0) > 1.24 * d(i - 2, 0));
    let gap = d(4, 8) / d(0, 9).max(0.001);
    let extended = |i: usize| {
        d(i - 3, i) > 0.91 * (d(i - 3, i - 2) + d(i - 2, i - 1) + d(i - 1, i))
            && d(i, 0) > 1.10 * d(i - 2, 0)
    };
    let pose = if extended(8) && extended(12) && !fingers[2] && !fingers[3] && gap > 0.40 {
        Two
    } else if fingers.iter().filter(|&&b| b).count() >= 3 && gap > 0.48 {
        Palm
    } else if gap < 0.37 {
        Pinch
    } else {
        match fingers {
            [true, false, false, false] => Point,
            [true, true, false, false] => Two,
            _ => Rest,
        }
    };
    let sum = |k: usize| [5, 9, 13, 17].iter().map(|&i| p[i][k]).sum::<f64>();
    Hand {
        pose,
        side,
        x: sum(0) / 4.,
        y: sum(1) * aspect / 4.,
        gap,
    }
}

#[derive(Default)]
pub struct Tracker {
    owner: Option<Hand>,
    active: f64,
    last: f64,
    pair_since: Option<f64>,
    pinching: bool,
    other_pinched: bool,
    owns_click: bool,
}
impl Tracker {
    pub fn track(
        &mut self,
        points: &[[[f64; 2]; 21]; 2],
        sides: [i32; 2],
        aspect: f64,
        out: &mut [Hand],
        t: f64,
        flags: u32,
    ) -> u32 {
        for (i, h) in out.iter_mut().enumerate() {
            *h = describe(&points[i], aspect, sides[i]);
        }
        self.choose(out, t, flags & 1 != 0, flags & 2 != 0)
    }
    // Bit positions correspond to the original MediaPipe detection order.
    fn choose(&mut self, h: &[Hand], t: f64, drag: bool, armed: bool) -> u32 {
        if t - self.active > 0.24 && !drag {
            *self = Self::default()
        }
        let all = (1 << h.len()) - 1;
        if h.len() != 2 || !h.iter().all(|a| a.pose == Pinch) {
            self.pair_since = None
        } else if !drag && !self.owns_click {
            if armed && self.other_pinched && !self.pinching {
                self.owns_click = true
            } else {
                let start = *self.pair_since.get_or_insert(t);
                if !armed || t - start >= 0.14 {
                    *self = Self::default();
                    return all;
                }
            }
        }
        let i = if let Some(prev) = self.owner {
            let mut best = None;
            let mut min = f64::INFINITY;
            for (i, a) in h.iter().enumerate() {
                if prev.side != 0 && a.side != 0 && prev.side != a.side {
                    continue;
                }
                let d = (prev.x - a.x).hypot(prev.y - a.y);
                let limit = if a.pose == Palm { 0.18 } else { 0.11 };
                if d < min && d <= (limit + 1.25 * (t - self.last)).min(0.34) {
                    best = Some(i);
                    min = d
                }
            }
            let Some(i) = best else { return 0 };
            i
        } else {
            let mut choice = None;
            for pose in [Two, Point, Palm, Pinch] {
                let mut matches = h.iter().enumerate().filter(|(_, a)| a.pose == pose);
                if let Some((i, _)) = matches.next() {
                    if matches.next().is_some() {
                        return all;
                    }
                    choice = Some(i);
                    break;
                }
            }
            let Some(i) = choice else { return all };
            i
        };
        let a = h[i];
        self.owner = Some(Hand {
            side: self.owner.map_or(a.side, |o| o.side),
            ..a
        });
        self.last = t;
        self.pinching = a.pose == Pinch || (self.pinching && a.gap < 0.54 && a.pose == Rest);
        if !self.pinching {
            self.owns_click = false;
            self.other_pinched = h.iter().enumerate().any(|(j, b)| j != i && b.pose == Pinch)
        }
        if matches!(a.pose, Point | Two | Palm) || self.pinching {
            self.active = t
        }
        1 << i
    }
}

#[test]
fn owner_survives_reordering_and_second_hand_pinch() {
    let mut tracker = Tracker::default();
    let owner = Hand {
        pose: Point,
        side: 1,
        x: 0.3,
        ..Default::default()
    };
    let other = Hand {
        pose: Pinch,
        side: 2,
        x: 0.7,
        ..Default::default()
    };
    assert_eq!(tracker.choose(&[owner, other], 1., false, false), 1);
    assert_eq!(tracker.choose(&[other, owner], 1.15, false, true), 2);
    let pinch = Hand {
        pose: Pinch,
        ..owner
    };
    assert_eq!(tracker.choose(&[other, pinch], 1.2, false, true), 2);
    assert_eq!(tracker.choose(&[other, pinch], 1.4, false, true), 2);
    assert_eq!(tracker.choose(&[other], 1.5, true, true), 0);
}
