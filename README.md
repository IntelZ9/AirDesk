# AirDesk

Control your Windows desktop with webcam gestures. AirDesk works alongside your mouse and keyboard and supports two monitors.

[Download AirDesk for Windows x64](https://github.com/IntelZ9/AirDesk/releases/latest/download/AirDesk.exe) · [Release notes and checksum](https://github.com/IntelZ9/AirDesk/releases/latest)

## Getting started

Run AirDesk.exe on Windows 11 with a webcam connected. **The camera starts automatically and gestures go live as soon as the first frame arrives.** Keep your hands out of view until you are ready.

Press **Ctrl + Alt + G** to pause or resume on a fresh install. Use **Map button** to choose a different key or mouse side button. The shortcut can still trigger its usual action in other apps.

Pause stops commands but leaves the camera running. Use **Stop camera** or quit to release it. To switch webcams, stop the camera, select another number and start it again. Hiding to the tray keeps controls active.

| Action | Gesture |
| --- | --- |
| Move pointer | Extend your index finger and move your hand |
| Click | Point, then briefly pinch thumb and index finger and release |
| Drag a window | Point at its title bar, hold a pinch until dragging starts, move and release |
| Scroll | Extend index and middle fingers, move up or down, then relax to stop |
| Change monitor | Swipe an open palm horizontally, then lower your hand |
| Resize | Focus a restored window, pinch with both hands and vary the distance between them |

AirDesk follows one active hand during single-hand gestures. Release a drag before starting a two-hand resize. Some apps restrict simulated input or resizing.

## Privacy and settings

Camera frames are processed locally using MediaPipe and OpenCV. AirDesk does not record or upload video. The optional facing-camera setting estimates head direction, not eye gaze. The camera stays active to detect when you turn back.

Camera selection, shortcut, motion sliders and the facing-camera preference are saved in `%LOCALAPPDATA%\Air Desk\settings.json`.

## Build from source

Use 64-bit Python 3.12 on Windows. From PowerShell in this directory run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm AirDesk.spec
```

The standalone application is written to `dist\Air Desk.exe`. To run directly from source, use `.\.venv\Scripts\python.exe airdesk.py`.
