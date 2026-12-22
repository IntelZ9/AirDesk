use crate::tracking::{
    Hand,
    Pose::{self, *},
};
use crate::windows::{geometry, Geometry};
use Action::*;

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Action {
    Idle,
    Cursor(f64, f64),
    Click,
    Down,
    Up,
    Wheel(i32),
    Move(i32),
    Size([i32; 4]),
}
pub type Response = (String, Action);
fn say(s: &str) -> Response {
    (s.into(), Idle)
}

#[derive(Default)]
pub struct Pointer {
    pub armed: bool,
    pub drag: bool,
    pin: Option<f64>,
    pos: (f64, f64),
    last: f64,
    begin: Option<f64>,
}
impl Pointer {
    fn step(&mut self, h: &[Hand], t: f64, gain: f64) -> Option<Response> {
        if h.len() != 1 || t - self.last > 0.22 {
            let drop = self.drag;
            *self = Self::default();
            if drop {
                return Some(("Released".into(), Up));
            }
            if h.len() != 1 {
                return None;
            }
        }
        let Hand {
            pose, x, y, gap, ..
        } = h[0];
        if let Some(pin) = self.pin {
            if gap > 0.54 {
                let drag = self.drag;
                *self = Self::default();
                return Some(if drag {
                    ("Dropped".into(), Up)
                } else if t - pin >= 0.055 && !matches!(pose, Palm | Two) {
                    ("Click".into(), Click)
                } else {
                    say("Released")
                });
            }
            self.last = t;
            if !self.drag {
                if t - pin < 0.36 {
                    return Some(say("Pinch   /   hold to drag"));
                }
                self.drag = true;
                self.pos = (x, y);
                return Some(("Dragging".into(), Down));
            }
        } else if pose == Pinch && self.armed {
            self.pin = Some(t);
            self.last = t;
            return Some(say("Pinch   /   release to click"));
        } else if pose == Point {
            self.last = t;
            let elapsed = t - *self.begin.get_or_insert(t);
            if elapsed < 0.12 || !self.armed {
                self.armed = elapsed >= 0.12;
                self.pos = (x, y);
                return Some(say("Pointing"));
            }
            if gap < 0.55 {
                return Some(say("Pinching"));
            }
        } else {
            if matches!(pose, Two | Palm) {
                *self = Self::default()
            }
            return None;
        }
        let (dx, dy) = (x - self.pos.0, y - self.pos.1);
        let r = dx.hypot(dy * 0.65);
        let label = if self.drag { "Dragging" } else { "Pointing" };
        if r < 0.0035 {
            return Some(say(label));
        }
        let alpha = (0.22 + r * 12.).min(0.88);
        self.pos.0 += alpha * dx;
        self.pos.1 += alpha * dy;
        let factor = alpha * gain * (0.55 + r * 48.).min(2.6);
        Some((label.into(), Cursor(dx * factor, dy * factor)))
    }
}

#[derive(Default)]
struct Scroll {
    target: isize,
    seen: f64,
    center: Option<f64>,
    previous: f64,
    direction: i32,
    due: f64,
    last_sent: f64,
    last_sign: i32,
}
impl Scroll {
    fn update(&mut self, y: f64, t: f64, speed: f64) -> Response {
        const WAIT: &str = "Two fingers   /   move up or down";
        self.seen = t;
        let Some(center) = self.center else {
            self.center = Some(y);
            return say(WAIT);
        };
        let offset = center - y;
        let last = std::mem::replace(&mut self.previous, offset);
        let sign = if offset > 0. { 1 } else { -1 };
        // Require two consistent samples to start or reverse.
        if self.direction != sign || offset.abs() < 0.032 || last == 0. {
            self.direction = 0;
            if offset.abs() < 0.052 || f64::from(sign) * last < 0.042 {
                return say(WAIT);
            }
            self.direction = sign;
            if sign != self.last_sign || t - self.last_sent > 0.35 {
                self.due = t
            }
        }
        let label = if sign > 0 { "Scroll up" } else { "Scroll down" };
        let rate = ((offset.abs().min(last.abs()) - 0.018) * 52. * speed).clamp(1.8, 12.);
        if self.due > t {
            self.due = self.due.min(self.last_sent + 1. / rate)
        }
        if t < self.due {
            return say(label);
        }
        self.last_sent = t;
        self.last_sign = sign;
        self.due = (t + 0.5 / rate).max(self.due + 1. / rate);
        (label.into(), Wheel(120 * sign))
    }
}

#[derive(Default)]
pub struct Gestures {
    pub pointer: Pointer,
    scroll: Option<Scroll>,
    mode: Option<(Pose, isize)>,
    cool: f64,
    path: Vec<(f64, f64, f64, isize)>,
    locked: bool,
    last_palm: f64,
    pair_seen: f64,
    start: f64,
    last: f64,
    anchor: f64,
    smooth: f64,
    geo: Option<Geometry>,
}
impl Gestures {
    pub fn step(
        &mut self,
        h: &[Hand],
        t: f64,
        window: isize,
        practice: bool,
        speed: f64,
        gain: f64,
        distance: f64,
    ) -> Response {
        let continuing = self.mode == Some((Resize, window)) && t - self.pair_seen < 0.15;
        let pair = h.len() == 2
            && h.iter()
                .all(|a| a.pose == Pinch || (continuing && a.gap < 0.49));
        if continuing && !pair {
            return say("Resize paused");
        }
        let two = h.len() == 1 && h[0].pose == Two;
        if let Some(s) = &mut self.scroll {
            if s.target != window || t - s.seen > 0.24 || h.len() > 1 {
                self.scroll = None
            } else if !two {
                s.previous = 0.;
                s.direction = 0;
                return say("Scroll paused");
            }
        }
        if t - self.last_palm > 0.22 {
            self.path.clear();
            self.locked = false
        }
        if h.len() == 1 && h[0].pose == Palm {
            self.last_palm = t
        }
        if let Some(result) = self.pointer.step(h, t, gain) {
            self.mode = None;
            self.path.clear();
            return result;
        }
        if t < self.cool {
            return say("Release gesture");
        }
        if two {
            self.mode = None;
            self.path.clear();
            return self
                .scroll
                .get_or_insert_with(|| Scroll {
                    target: window,
                    due: t,
                    ..Default::default()
                })
                .update(h[0].y, t, speed);
        }
        let (mode, v) = if pair {
            self.pair_seen = t;
            (Resize, (h[0].x - h[1].x).abs())
        } else if h.len() == 1 {
            (h[0].pose, h[0].x)
        } else {
            (Rest, 0.)
        };
        if self.mode != Some((mode, window)) {
            self.mode = Some((mode, window));
            self.start = t;
            self.last = t;
            self.anchor = v;
            self.smooth = v;
            self.geo = if mode == Resize && !practice {
                geometry(window)
            } else {
                None
            }
        }
        self.smooth = 0.5 * v + 0.5 * self.smooth;
        match mode {
            Palm => {
                if self.locked {
                    return say("Lower hand to reset swipe");
                }
                let (x, y) = (v, h[0].y);
                self.path
                    .retain(|&(stamp, _, _, w)| t - stamp < 1.05 && w == window);
                self.path.push((t, x, y, window));
                let mut progress = 0f64;
                for &(stamp, sx, sy, _) in &self.path {
                    let dx = x - sx;
                    if dx.abs() < 1.55 * (y - sy).abs() {
                        continue;
                    }
                    progress = progress.max(dx.abs() / distance);
                    if self.path.len() >= 3 && t - stamp >= 0.075 && dx.abs() >= distance {
                        self.locked = true;
                        self.cool = t + 0.55;
                        return if dx > 0. {
                            ("Move right".into(), Move(1))
                        } else {
                            ("Move left".into(), Move(-1))
                        };
                    }
                }
                (
                    format!("Swipe   /   {}%", ((progress * 100.) as u32).min(100)),
                    Idle,
                )
            }
            Resize => {
                if self.anchor < 0.12 {
                    return say("Release and start farther apart");
                }
                let scale = (self.smooth / self.anchor).clamp(0.4, 2.5);
                let label = format!("Resize   /   {:.0}%", scale * 100.);
                if practice {
                    return (label, Idle);
                }
                let Some(geo) = &self.geo else {
                    return say("Use a restored, resizable window");
                };
                if t - self.start > 0.22 && t - self.last > 0.06 {
                    self.last = t;
                    return (label, Size(geo.resized(scale)));
                }
                (label, Idle)
            }
            Pinch => say("Pinch with both hands"),
            _ => say("Ready"),
        }
    }
}
