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

Camera frames are processed locally using MediaPipe and OpenCV. AirDesk does not stream webcam video to the assistant. Optional desktop screenshots can include the camera preview. The optional facing-camera setting estimates head direction, not eye gaze. The camera stays active to detect when you turn back.

Camera selection, shortcut, motion sliders and the facing-camera preference are saved in `%LOCALAPPDATA%\Air Desk\settings.json`.

## Hands-free voice and settings

Switch between **Assistant** and **Camera settings** in the main window. Save settings protects the model key and Fish Audio key with Windows DPAPI for your Windows user. Clear a field and save to remove its saved key. Changing the model URL clears its key.

Choose a vision model, enter your Fish Audio API key with realtime write access, set a phrase such as "Hey AirDesk", enable the wake phrase and save. Wait for **Mic on**, say the phrase alone, then wait for the purple **Listening** bubble before giving one task. Windows desktop speech recognition listens locally on the default microphone while idle, including in the tray. Detection pauses during settings, plan review and tasks. A wake phrase is not speaker identification. Others nearby can trigger tasks. Disable the option and save to stop listening.

For local transcription, select **Windows speech** in Assistant, save settings, and wait for the tone after your wake phrase. This skips Fish Audio entirely. The transcript still goes to your configured planner. For Fish Audio HTTP 402, check API credit and the key spending limit.

With Windows speech off, after activation a Fish Audio Duplex call streams microphone audio until a final utterance or timeout. This can incur Fish Audio charges. Only the committed transcript goes into the normal live task flow, which can share screenshots with your planning provider. Double Escape stops the current task. The Dictate button remains a local alternative for drafting a request.

## Live control

Open **Assistant** to set your vision model and endpoint. Save settings, or open **New task** directly from the main window. Describe your goal and press **Run task** or Ctrl+Enter. This starts input immediately. Double-tap **Esc** to stop. The panel hides during the task and returns when it ends.

The purple arrow and status bubble indicate an active task. The arrow returns to normal when the task ends. AirDesk checks named targets using Windows accessibility, uses Ctrl+Esc for Start, and inspects a close-up before unverified clicks. If input appears to have missed, it rechecks the area and blocks repeated clicks at the same spot.

Live control sends one native-resolution monitor or close-up per turn, starting with the main display. The planner can switch monitors as needed. All displays may therefore be shared with the configured endpoint, even when the single screenshot option is off. Close private windows and hide the camera preview first. Use a trusted model and supervise the task. Screen content can mislead models. Keep sensitive and irreversible tasks manual.

The model can move, click, double-click, right-click, drag, scroll, type single-line text and use common shortcuts. It can also use window operations when title sharing is on. Each action gets a fresh observation, up to 16 actions per request. An optional decision model reviews each proposed action separately. Each call can incur charges. A changed target, focus change, protected window or overlay missing from captures can prevent interaction.

## Optional Plan tab (Freefall integration)

Open **Assistant** in the top bar. Gestures still work independently. Stop the camera to use the assistant alone. Choose the **Plan** tab and press **Plan** to request a preview. **Go** approves the entire numbered sequence.

1. Enter an OpenAI-compatible API base URL (for example `http://127.0.0.1:11434/v1` or `https://your-server.example/v1`), the exact model ID and an optional bearer key. The server must implement non-streaming `POST /chat/completions`. The app accepts a full Chat Completions URL too. It does not install or start a model.
2. Type a request, or choose **Dictate** and speak once. Review the transcript. Dictation uses the default microphone and the first installed Windows desktop speech recognizer. It requires Windows PowerShell, System.Speech and a supported speech language. Raw audio stays local.
3. By default, Send shares the names and titles of visible desktop windows with your configured endpoint. Uncheck this to omit them. For a vision model you can independently enable a screenshot of all monitors. Review the visible content before sending.
4. Optionally point at a window with your hand or mouse and press **Ctrl+Shift+F8**. This turns on window sharing and adds the pointed window’s control labels, field values and pointer position. Use **Clear pointer** to remove that detail. Pointing gives the planner context while other windows remain available.
5. Press **Send** (Ctrl+Enter). Review the numbered actions, then press **Go** once. AirDesk runs them in order across windows. You can use **Stop** or double Escape to cancel remaining actions. An already delivered action or transmitted request cannot be recalled.

While the plan runs, AirDesk temporarily suspends gesture commands and keeps the camera preview live. Gesture control resumes afterward if it was enabled. A hand in view cannot cancel the plan.

### Optional decision model

Use **Load models** to fetch IDs from the configured endpoint's `GET /models` route with your optional key. No prompt or app content is sent by this button. Both dropdowns remain editable for providers without model discovery. Check the decision model first if a request fails before planning. An HTTP error shows which call failed and any returned JSON error message. Access can vary by account.

Enter the main model ID in **Planning model**. Leave **Decision model** blank for the original one-call workflow. Both IDs are saved on Send and share the same OpenAI-compatible URL and optional key. Existing settings keep their planning model.

With a decision model, each Send first checks whether the request is clear. Only the planner receives screenshots and the full control table. The decision model reviews the complete proposed sequence once, including window titles, operation descriptions and text to append. A block, malformed decision or decision service error prevents approval. There are no additional model calls or confirmation dialogs between approved steps.

On NanoGPT, **Load models** reads the decision-only catalog separately. Choose a decision model such as `typesafe/jev-1.14` for the decision field. The app sends typed choice questions to `/decisions` for NanoGPT and Jev IDs. The planner uses `/chat/completions`. Other endpoints retain the structured chat fallback for non-Jev IDs. Only the planner needs vision when screenshots are enabled. A normal answer takes two calls and a proposed action takes three, which may increase latency or usage charges.

### Privacy and limits

The URL and model persist in `%LOCALAPPDATA%\Air Desk\assistant.json`. The keys are stored in the same file with Windows user encryption. Keep secrets out of the URL. Use HTTPS for remote providers. Plain HTTP is unencrypted and bearer keys are restricted to HTTPS or loopback.

Screenshots are off by default. They can include sensitive content from any monitor, including other applications and AirDesk itself. Password controls are excluded from the accessibility table. Treat model responses as untrusted.

AirDesk validates the whole plan before enabling Go. During execution, each window is checked against its original process, start time and handle. The assistant looks up controls again before using them. If a target is missing or ambiguous, the sequence stops and identifies the failed step. Already completed steps are not undone. A new task needs its own plan.

The helper uses [Freefall's Windows libraries](https://github.com/walidboulanouar/freefall/tree/67d375713405aab12cea4bc5eadab121d822af71/clients/windows) under the [MIT license](Freefall-LICENSE.txt). Supported steps include pressing named accessible controls, appending text to editable fields, focusing, minimizing, maximizing, restoring and moving visible windows between horizontal monitors. HTTP and HTTPS links open through the default browser, which controls tab behavior. Custom-rendered, elevated and protected apps can refuse access. The planner can target visible windows identified at planning time and controls that appear within them. It cannot run arbitrary scripts or extend the plan after approval.

## Build from source

Use 64-bit Python 3.12 and stable Rust for Windows x64 with a matching linker. For the default MSVC toolchain, install the Visual Studio C++ Build Tools and Windows SDK. From PowerShell in this directory run

```powershell
cargo test
cargo build --release
cargo build --release --locked --manifest-path agent/Cargo.toml
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest test_assistant test_go test_live_control test_voice
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm AirDesk.spec
```

The standalone application is written to `dist\Air Desk.exe`. To run directly from source, use `.\.venv\Scripts\python.exe airdesk.py`.

Rebuild with `cargo build --release` after editing Rust. The Python bridge loads `target\release\airdesk_core.dll` directly and PyInstaller includes it in the executable. Run `.\.venv\Scripts\python.exe airdesk.py --self-test` to check the UI, model loading and native bridge without opening a webcam. Check `report.txt` for settings or a traceback.

## Architecture

Tkinter, tray menus, preferences and the OpenCV/MediaPipe adapters run in Python. Rust handles landmark classification, hand selection, facing checks, gesture timing, shortcut polling and Windows input. The camera thread owns the tracker. The UI thread owns the input engine and resets it on pause, loss of attention or shutdown. When the window is hidden, tracking continues without preparing preview images.
