"""Short-lived local speech and Freefall helpers. No interpolated commands."""
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import subprocess
import sys
import time

base = Path(__file__).resolve().parent
helper = (base if getattr(sys, 'frozen', False) else base / 'agent/target/release') / 'airdesk-agent.exe'
u = c.windll.user32
u.WindowFromPoint.argtypes = [w.POINT]
u.WindowFromPoint.restype = w.HWND
u.GetAncestor.argtypes = [w.HWND, w.UINT]
u.GetAncestor.restype = w.HWND


def input_tick():
    info = (w.DWORD * 2)(8, 0)
    if not u.GetLastInputInfo(c.byref(info)):
        raise ValueError('Unable to verify idle input.')
    return info[1]


def pointed():
    p = w.POINT()
    if not u.GetCursorPos(c.byref(p)):
        raise ValueError('Pointer unavailable.')
    hwnd = u.GetAncestor(u.WindowFromPoint(p), 2)
    if not hwnd:
        raise ValueError('Point at a visible app window.')
    return hwnd, [p.x, p.y]


def run(args, data, cancel, timeout):
    if cancel.is_set():
        raise InterruptedError
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW) as child:
        end = time.monotonic() + timeout
        try:
            while not cancel.is_set():
                try:
                    output, _ = child.communicate(data, timeout=.1)
                    if child.returncode:
                        raise ValueError('Local helper could not complete the request.')
                    return output.decode('utf-8-sig').strip()
                except subprocess.TimeoutExpired:
                    data = None
                    if time.monotonic() > end:
                        raise ValueError('Local helper timed out.')
            raise InterruptedError
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()


def freefall(op, cancel, **kw):
    data = json.dumps(dict(op=op, caller=os.getpid(), **kw)).encode()
    response = json.loads(run([str(helper)], data, cancel, 20))
    if 'error' in response:
        raise ValueError(response['error'])
    return response['ok']


# Windows desktop speech recognition, one utterance. Raw audio stays local.
SPEECH = """
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$installed=[System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
if (!$installed.Count) { exit 2 }
$recognizer=[System.Speech.Recognition.SpeechRecognitionEngine]::new($installed[0])
try {
    $recognizer.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
    $recognizer.SetInputToDefaultAudioDevice()
    $phrase=$recognizer.Recognize([TimeSpan]::FromSeconds(10))
    if ($phrase) { [Console]::Write($phrase.Text) }
} finally { $recognizer.Dispose() }
"""


def dictate(cancel):
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    try:
        phrase = run([str(shell), '-NoProfile', '-NonInteractive', '-Command', SPEECH],
                     b'', cancel, 30)
    except ValueError:
        raise ValueError('Check microphone access and install a Windows desktop speech language.') from None
    if not phrase:
        raise ValueError('No speech detected. Try again.')
    return phrase
