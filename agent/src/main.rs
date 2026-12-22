//! One short-lived Freefall session per request. No network or model credentials.
use base64::{engine::general_purpose::STANDARD, Engine};
use freefall_client_core::{
    backend::{Accessibility, AxAction, Capture},
    privacy::{element_table, CapturePlan},
};
use freefall_windows::win::{self, ax::WinAx, capture::WinCapture, probe};
use serde_json::{json, Value};
use std::io::{self, Read};

#[repr(C)]
struct LastInput {
    size: u32,
    tick: u32,
}

#[link(name = "user32")]
extern "system" {
    fn GetLastInputInfo(info: *mut LastInput) -> i32;
    fn ShowWindowAsync(hwnd: isize, cmd: i32) -> i32;
    fn SetForegroundWindow(hwnd: isize) -> i32;
    fn SetWindowPos(hwnd: isize, after: isize, x: i32, y: i32, w: i32, h: i32, flags: u32) -> i32;
    fn IsZoomed(hwnd: isize) -> i32;
    fn GetAsyncKeyState(key: i32) -> i16;
}

fn ensure_idle(req: &Value) -> Result<(), String> {
    let mut last = LastInput { size: 8, tick: 0 };
    if unsafe { GetLastInputInfo(&mut last) } == 0 || req["input_tick"] != last.tick {
        return Err("User input interrupted the action. Ask again.".into());
    }
    if [1, 2, 16, 17, 18, 27, 91, 92]
        .iter()
        .any(|&k| unsafe { GetAsyncKeyState(k) < 0 })
    {
        return Err("Release mouse buttons and modifier keys first.".into());
    }
    Ok(())
}

fn session(req: Value) -> Result<Value, String> {
    win::init()?;
    if req["op"] == "test" {
        return Ok(json!("ready"));
    }
    if req["op"] == "desktop" {
        let mut apps = Vec::new();
        for (hwnd, info) in probe::windows() {
            let target = info.owner;
            if !info.on_screen || target.pid == req["caller"].as_u64().unwrap_or(0) as u32 {
                continue;
            }
            let title = probe::title(hwnd);
            if title.trim().is_empty()
                || matches!(
                    probe::class_name(probe::hwnd(hwnd)).as_str(),
                    "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd"
                )
            {
                continue;
            }
            let Some(name) = probe::image_path(target.pid) else {
                continue;
            };
            let app = name.rsplit('\\').next().unwrap_or("");
            apps.push(json!({"pid":target.pid,"start":target.start_time,"hwnd":hwnd,"app":app,"title":title}));
        }
        return Ok(json!(apps));
    }
    let hwnd = req["hwnd"].as_i64().ok_or("Missing window")? as isize;
    let info = probe::windows()
        .into_iter()
        .find(|(h, w)| *h == hwnd && w.on_screen)
        .ok_or("Select a visible app window again.")?
        .1;
    let target = info.owner;
    let name = probe::image_path(target.pid).ok_or("Cannot identify app")?;
    let app = name.rsplit('\\').next().unwrap_or("");
    if target.pid == req["caller"].as_u64().unwrap_or(0) as u32
        || matches!(
            probe::class_name(probe::hwnd(hwnd)).as_str(),
            "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd"
        )
    {
        return Err("Point at another app, outside AirDesk.".into());
    }
    let identity = json!({"pid":target.pid,"start":target.start_time,"hwnd":hwnd,"app":app,"title":probe::title(hwnd)});
    if req["op"] == "pick" {
        return Ok(identity);
    }
    if identity != req["target"] {
        return Err("The app or title changed. Select it again.".into());
    }
    let [x, y, w, h] = info.rect;
    if w < 1. || h < 1. || w > 16384. || h > 16384. {
        return Err("Invalid window size".into());
    }
    let mut size = [w as u32, h as u32];
    let mut image = Value::Null;
    if req["op"] == "inspect" && req["image"] == true {
        let mut cap = WinCapture::new(Some(target))?;
        // Never fall back to desktop capture. Restrict private capture to the selected rectangle.
        let plan = CapturePlan {
            region: info.rect,
            keep: Some(vec![info.rect]),
            windows: Some(1),
        };
        let frame = cap.grab(0, &plan)?;
        if frame.owner != Some(target) {
            return Err("Unexpected frame owner".into());
        }
        size = [frame.width, frame.height];
        image = json!(STANDARD.encode(frame.jpeg));
    }
    if req["op"] == "act" {
        if req["rect"] != json!(info.rect) {
            return Err("Window moved. Refresh the request.".into());
        }
        size = serde_json::from_value(req["size"].clone()).map_err(|_| "Invalid frame")?;
    }
    let mut ax = None;
    let mut elements = Vec::new();
    if req["op"] == "inspect" || req["verb"] == "press" || req["verb"] == "insert" {
        let mut backend = WinAx::new(true)?;
        let roots = backend.tree(target, info.rect, size)?;
        elements = element_table(&roots, target, size).0;
        ax = Some(backend);
    }
    if req["op"] == "geometry" {
        return Ok(json!({"rect":info.rect,"size":size}));
    }
    if req["op"] == "inspect" {
        let px = req["point"][0].as_f64().ok_or("Missing point")?;
        let py = req["point"][1].as_f64().ok_or("Missing point")?;
        return Ok(
            json!({"rect":info.rect,"size":size,"image":image,"elements":elements,
 "pointer":[((px-x)*size[0] as f64/w) as i32,((py-y)*size[1] as f64/h) as i32]}),
        );
    }
    if req["op"] != "act" {
        return Err("Unknown request".into());
    }
    ensure_idle(&req)?;
    if probe::start_time(target.pid) != Some(target.start_time)
        || probe::owner_of(probe::hwnd(hwnd)).0 != target.pid
        || probe::title(hwnd) != identity["title"]
    {
        return Err("Target changed".into());
    }
    let verb = req["verb"].as_str().ok_or("Missing action")?;
    let result = match verb {
        "press" | "insert" => {
            let el = elements
                .iter()
                .find(|e| json!(e) == req["element"] && e.enabled != Some(false))
                .ok_or("Control changed or disabled. Ask again.")?;
            let action = if verb == "press" {
                AxAction::Press
            } else {
                let text = req["text"].as_str().ok_or("Missing text")?;
                if text.is_empty() || text.len() > 2000 || text.chars().any(char::is_control) {
                    return Err("Invalid text".into());
                }
                AxAction::Insert(text.into())
            };
            ensure_idle(&req)?;
            return ax
                .ok_or("Accessibility unavailable")?
                .act(target, el, &action)
                .map(|s| json!(s));
        }
        "focus" => unsafe { SetForegroundWindow(hwnd) },
        "maximize" | "minimize" | "restore" => unsafe {
            ShowWindowAsync(
                hwnd,
                match verb {
                    "maximize" => 3,
                    "minimize" => 6,
                    _ => 9,
                },
            )
        },
        "move_left" | "move_right" => {
            if unsafe { IsZoomed(hwnd) } != 0 {
                return Err("Restore the window before moving it.".into());
            }
            let cap = WinCapture::new(Some(target))?;
            let monitors = cap.displays();
            let cx = x + w / 2.;
            let cy = y + h / 2.;
            let current = monitors
                .iter()
                .find(|d| {
                    cx >= d.origin[0]
                        && cx < d.origin[0] + d.width_pt
                        && cy >= d.origin[1]
                        && cy < d.origin[1] + d.height_pt
                })
                .ok_or("Window is off screen")?;
            let dir = if verb == "move_left" { -1. } else { 1. };
            let dest = monitors
                .iter()
                .filter(|d| (d.origin[0] - current.origin[0]) * dir > 0.)
                .min_by_key(|d| (d.origin[0] - current.origin[0]).abs() as i32)
                .ok_or("No monitor in that direction")?;
            ensure_idle(&req)?;
            unsafe {
                SetWindowPos(
                    hwnd,
                    0,
                    (dest.origin[0]
                        + (x - current.origin[0]).clamp(0., (dest.width_pt - w).max(0.)))
                        as i32,
                    (dest.origin[1]
                        + (y - current.origin[1]).clamp(0., (dest.height_pt - h).max(0.)))
                        as i32,
                    0,
                    0,
                    0x4015,
                )
            }
        }
        _ => return Err("Action not allowed".into()),
    };
    if result == 0 {
        return Err("Windows refused the action".into());
    }
    Ok(json!(verb))
}

fn main() {
    let parsed = serde_json::from_reader(io::stdin().take(4_000_000)).map_err(|e| e.to_string());
    let response = match parsed.and_then(session) {
        Ok(val) => json!({"ok":val}),
        Err(err) => json!({"error":err}),
    };
    println!("{response}");
}
