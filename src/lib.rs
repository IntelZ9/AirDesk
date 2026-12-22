mod gestures;
#[cfg(test)]
mod tests;
mod tracking;
mod windows;
use gestures::{Action, Gestures};
use tracking::{Hand, Tracker};
use windows::Mouse;

// One tracker per capture thread. Only Tk's thread owns the input engine.
// The Python bridge passes live handles and fixed-size buffers for each call.
// No references to Python memory survive a call.
#[derive(Default)]
struct Engine {
    gestures: Gestures,
    mouse: Mouse,
    hold: f64,
}

#[no_mangle]
extern "C" fn air_tracker() -> *mut Tracker {
    Box::into_raw(Box::default())
}
#[no_mangle]
unsafe extern "C" fn air_free_tracker(p: *mut Tracker) {
    drop(Box::from_raw(p))
}
#[no_mangle]
extern "C" fn air_engine() -> *mut Engine {
    Box::into_raw(Box::default())
}
#[no_mangle]
unsafe extern "C" fn air_free_engine(p: *mut Engine) {
    drop(Box::from_raw(p))
}
#[no_mangle]
extern "C" fn air_reset(e: &mut Engine) {
    e.mouse.release();
    e.gestures = Gestures::default();
    e.hold = 0.;
}
#[no_mangle]
extern "C" fn air_facing(points: &[[f64; 2]; 4], forward: bool) -> bool {
    tracking::facing(points, forward)
}

#[no_mangle]
extern "C" fn air_track(
    tracker: &mut Tracker,
    points: &[[[f64; 2]; 21]; 2],
    sides: &[i32; 2],
    aspect: f64,
    count: u32,
    t: f64,
    flags: u32,
    out: &mut [Hand; 2],
) -> u32 {
    tracker.track(
        points,
        *sides,
        aspect,
        &mut out[..count.min(2) as usize],
        t,
        flags,
    )
}

#[no_mangle]
extern "C" fn air_step(
    e: &mut Engine,
    hands: &[Hand; 2],
    count: u32,
    t: f64,
    now: f64,
    speed: f64,
    gain: f64,
    distance: f64,
    status: &mut [u8; 128],
) -> u32 {
    let h = windows::target();
    let (mut label, action) = e.gestures.step(
        &hands[..count.min(2) as usize],
        t,
        h,
        false,
        speed,
        gain,
        distance,
    );
    if count != 1 {
        e.mouse.forget()
    }
    if action != Action::Idle {
        if let Some(reason) = e.mouse.send(action, h, now) {
            if matches!(action, Action::Down | Action::Cursor(..) | Action::Click) {
                e.gestures.pointer = Default::default()
            }
            label = reason.into();
        }
        e.hold = now
            + if matches!(action, Action::Click | Action::Move(_) | Action::Up) {
                0.45
            } else {
                0.
            };
    }
    status[0] = 0;
    if action != Action::Idle || now >= e.hold {
        let len = label.len().min(127);
        status[..len].copy_from_slice(&label.as_bytes()[..len]);
        status[len] = 0;
    }
    let p = &e.gestures.pointer;
    u32::from(p.drag) | (u32::from(p.armed) << 1)
}
