"""Windows wake phrase detection and protected settings."""
import base64
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time


class Blob(c.Structure):
    _fields_ = [('size', w.DWORD), ('data', c.c_void_p)]


def protect(value, service, decrypt=False):
    if not value:
        return ''
    raw = base64.b64decode(value,validate=True) if decrypt else value.encode()
    salt = ('AirDesk.v1/'+service).encode()
    src = Blob(len(raw),c.cast(c.c_char_p(raw),c.c_void_p))
    entropy = Blob(len(salt),c.cast(c.c_char_p(salt),c.c_void_p))
    dst = Blob()
    api = c.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(c.byref(src),None,c.byref(entropy),None,None,1,c.byref(dst)):
        raise ValueError('Windows could not unlock or protect this API key. Enter it again.')
    try:
        result = c.string_at(dst.data,dst.size)
        return result.decode() if decrypt else base64.b64encode(result).decode('ascii')
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(dst.data))


def save(file,base,model,decision,share,key,phrase,enabled,language,replies):
    data = dict(base=base,model=model,decision_model=decision,share=share,
                key_dpapi=protect(key,'planner/'+base),
                phrase=phrase,voice=enabled,voice_language=language,spoken_replies=replies)
    # Preserve the older build's encrypted field without unlocking it.
    if file.exists():
        try:
            old = json.loads(file.read_text('utf8'))
            if isinstance(old,dict) and old.get('fish_dpapi'):
                data['fish_dpapi'] = old['fish_dpapi']
        except (ValueError,OSError):
            pass
    file.parent.mkdir(parents=True,exist_ok=True)
    tmp = file.with_suffix('.tmp')
    tmp.write_text(json.dumps(data),'utf8')
    tmp.replace(file)


GRAMMAR = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$rec=[System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()
if (!$rec.Count) { exit 2 }
$engine=[System.Speech.Recognition.SpeechRecognitionEngine]::new($rec[0])
try {
    $b=[System.Speech.Recognition.GrammarBuilder]::new()
    $b.Culture=$rec[0].Culture
    $b.Append($env:AIRDESK_WAKE)
    $engine.LoadGrammar([System.Speech.Recognition.Grammar]::new($b))
    $engine.SetInputToDefaultAudioDevice()
    [Console]::WriteLine('ready')
    while ($true) {
        $p=$engine.Recognize([TimeSpan]::FromSeconds(5))
        if ($p -and $p.Confidence -ge 0.80 -and $p.Text -eq $env:AIRDESK_WAKE) {break}
    }
} finally { $engine.Dispose() }
[Console]::WriteLine('wake')
"""


class Listener:
    def __init__(self):
        self.events = queue.SimpleQueue()
        self.process = None
        self.retry_after = 0

    def stop(self):
        p,self.process = self.process,None
        if p and p.poll() is None:
            try:
                p.terminate()
            except OSError:
                pass

    def poll(self,phrase):
        while not self.events.empty():
            p,event = self.events.get()
            if p is self.process:
                if event!='ready':
                    self.process = None
                    self.retry_after = time.monotonic()+2
                return event
        if self.process is None and time.monotonic()>=self.retry_after:
            shell = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
            try:
                p = self.process = subprocess.Popen([str(shell),'-NoProfile','-NonInteractive','-Command',GRAMMAR],
                    creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=dict(os.environ,AIRDESK_WAKE=phrase))
            except OSError:
                return 'error'
            def read():
                with p.stdout:
                    for line in p.stdout:
                        if line.strip() in (b'ready',b'wake'):
                            self.events.put((p,line.strip().decode()))
                p.wait()
                self.events.put((p,'error'))
            threading.Thread(target=read,daemon=True).start()
            return 'starting'
