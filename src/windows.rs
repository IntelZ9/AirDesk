use crate::gestures::Action::{self, *};

#[derive(Default, Copy, Clone)]
#[repr(C)]
struct Rect {
    left: i32,
    top: i32,
    right: i32,
    bottom: i32,
}
#[derive(Default)]
#[repr(C)]
struct Monitor {
    size: u32,
    bounds: Rect,
    work: Rect,
    flags: u32,
}
#[derive(Default, Copy, Clone)]
#[repr(C)]
struct Point {
    x: i32,
    y: i32,
}

#[link(name = "user32")]
extern "system" {
    fn SetProcessDpiAwarenessContext(ctx: isize) -> i32;
    fn GetForegroundWindow() -> isize;
    fn GetClassNameW(h: isize, name: *mut u16, len: i32) -> i32;
    fn GetWindowThreadProcessId(h: isize, pid: *mut u32) -> u32;
    fn IsZoomed(h: isize) -> i32;
    fn GetWindowLongW(h: isize, index: i32) -> i32;
    fn GetWindowRect(h: isize, rect: *mut Rect) -> i32;
    fn MonitorFromWindow(h: isize, flags: u32) -> isize;
    fn GetMonitorInfoW(m: isize, info: *mut Monitor) -> i32;
    fn GetAsyncKeyState(key: i32) -> i16;
    fn mouse_event(flags: u32, x: u32, y: u32, data: u32, extra: usize);
    fn keybd_event(vk: u8, scan: u8, flags: u32, extra: usize);
    fn SetWindowPos(h: isize, after: isize, x: i32, y: i32, w: i32, height: i32, flags: u32)
        -> i32;
    fn GetCursorPos(p: *mut Point) -> i32;
    fn SetCursorPos(x: i32, y: i32) -> i32;
    fn GetSystemMetrics(i: i32) -> i32;
}
#[no_mangle]
pub extern "C" fn air_init() {
    unsafe {
        SetProcessDpiAwarenessContext(-4);
    }
}
#[no_mangle]
pub extern "C" fn air_pressed(key: i32) -> bool {
    unsafe { GetAsyncKeyState(key) < 0 }
}
#[no_mangle]
pub extern "C" fn air_shortcut(key: i32, mods: u32) -> bool {
    air_pressed(key)
        && [17, 18, 16]
            .iter()
            .enumerate()
            .all(|(i, &k)| air_pressed(k) == (mods & (1 << i) != 0))
}
pub fn target() -> isize {
    unsafe {
        let h = GetForegroundWindow();
        let mut name = [0u16; 128];
        let mut pid = 0;
        let n = GetClassNameW(h, name.as_mut_ptr(), 128);
        GetWindowThreadProcessId(h, &mut pid);
        if n <= 0
            || pid == 0
            || pid == std::process::id()
            || [
                "WorkerW",
                "Progman",
                "Shell_TrayWnd",
                "Shell_SecondaryTrayWnd",
            ]
            .iter()
            .any(|s| s.encode_utf16().eq(name[..n as usize].iter().copied()))
        {
            0
        } else {
            h
        }
    }
}
pub struct Geometry(Rect, Rect);
pub fn geometry(h: isize) -> Option<Geometry> {
    let mut r = Rect::default();
    let mut m = Monitor {
        size: std::mem::size_of::<Monitor>() as u32,
        ..Default::default()
    };
    unsafe {
        if h == 0
            || IsZoomed(h) != 0
            || GetWindowLongW(h, -16) & 0x40000 == 0
            || GetWindowRect(h, &mut r) == 0
            || GetMonitorInfoW(MonitorFromWindow(h, 2), &mut m) == 0
        {
            return None;
        }
    }
    Some(Geometry(r, m.work))
}
impl Geometry {
    pub fn resized(&self, scale: f64) -> [i32; 4] {
        let Self(r, a) = self;
        let w = ((f64::from(r.right - r.left) * scale).round_ties_even() as i32)
            .max(300)
            .min(a.right - a.left);
        let h = ((f64::from(r.bottom - r.top) * scale).round_ties_even() as i32)
            .max(180)
            .min(a.bottom - a.top);
        let x = (r.left + r.right - w)
            .div_euclid(2)
            .min(a.right - w)
            .max(a.left);
        // Preserve AirDesk's original vertical offset on resize.
        let y = (r.top + r.bottom - h - h)
            .div_euclid(2)
            .min(a.bottom - h)
            .max(a.top);
        [x, y, w, h]
    }
}

#[derive(Default)]
pub struct Mouse {
    held: bool,
    previous: Option<Point>,
    until: f64,
}
impl Mouse {
    pub fn forget(&mut self) {
        self.previous = None
    }
    pub fn release(&mut self) {
        if self.held {
            unsafe { mouse_event(4, 0, 0, 0, 0) }
        }
        self.held = false;
        self.forget();
    }
    pub fn send(&mut self, action: Action, h: isize, now: f64) -> Option<&'static str> {
        let busy = || [2, 16, 17, 18, 91, 92].into_iter().any(|k| air_pressed(k));
        if action == Up {
            self.release();
            return None;
        }
        if !matches!(action, Cursor(..) | Down | Click) {
            self.release();
            if h == 0 || target() != h {
                return Some("Focus an app first");
            }
            if air_pressed(1) || busy() {
                return Some("Waiting for mouse or keys");
            }
            unsafe {
                match action {
                    Wheel(delta) => mouse_event(0x800, 0, 0, delta as u32, 0),
                    Move(dir) => {
                        let keys = [91, 16, if dir > 0 { 39 } else { 37 }];
                        for k in keys {
                            keybd_event(k, 0, 0, 0)
                        }
                        for k in keys.into_iter().rev() {
                            keybd_event(k, 0, 2, 0)
                        }
                    }
                    Size([x, y, w, height]) => {
                        if SetWindowPos(h, 0, x, y, w, height, 0x4014) == 0 {
                            return Some("Resize blocked");
                        }
                    }
                    _ => {}
                }
            }
            return None;
        }
        let mut p = Point::default();
        unsafe {
            if GetCursorPos(&mut p) == 0 {
                self.release();
                return Some("Cursor unavailable");
            }
            let moved = self
                .previous
                .is_some_and(|q| f64::from(q.x - p.x).hypot(f64::from(q.y - p.y)) > 6.);
            if moved || busy() || (!self.held && air_pressed(1)) {
                self.release();
                self.until = now + 0.65
            }
            if now < self.until {
                return Some("Mouse or keyboard in use");
            }
            match action {
                Cursor(dx, dy) => {
                    let x = p.x + (dx * f64::from(GetSystemMetrics(0))).round_ties_even() as i32;
                    let y = p.y + (dy * f64::from(GetSystemMetrics(1))).round_ties_even() as i32;
                    SetCursorPos(x, y);
                    GetCursorPos(&mut p);
                    self.previous = Some(p)
                }
                Click => {
                    mouse_event(6, 0, 0, 0, 0);
                    self.forget()
                }
                Down => {
                    self.held = true;
                    mouse_event(2, 0, 0, 0, 0)
                }
                _ => {}
            }
        }
        None
    }
}
impl Drop for Mouse {
    fn drop(&mut self) {
        self.release()
    }
}

#[test]
fn resize_on_left_monitor_preserves_vertical_offset_and_work_area() {
    let window = Rect {
        left: -1500,
        top: 400,
        right: -900,
        bottom: 800,
    };
    let work = Rect {
        left: -1920,
        top: 0,
        right: 0,
        bottom: 1040,
    };
    let geo = Geometry(window, work);
    assert_eq!(geo.resized(1.), [-1500, 200, 600, 400]);
    assert_eq!(geo.resized(0.4), [-1350, 420, 300, 180]);
    assert_eq!(geo.resized(2.5), [-1920, 0, 1500, 1000]);
}
