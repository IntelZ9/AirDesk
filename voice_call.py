"""Local wake phrase, then one Fish Audio Duplex caller turn."""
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


def save(file,base,model,decision,share,key,fish,phrase,enabled,local=False):
    data = dict(base=base,model=model,decision_model=decision,share=share,
                key_dpapi=protect(key,'planner/'+base),fish_dpapi=protect(fish,'fish'),
                phrase=phrase,voice=enabled,local_voice=local)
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


def receive(ws,cancel,deadline):
    import websocket,msgpack
    while time.monotonic()<deadline:
        if cancel.is_set():
            raise InterruptedError
        try:
            frame = ws.recv()
        except websocket.WebSocketTimeoutException:
            continue
        if not frame:
            raise ValueError('Fish Audio ended the call before receiving a command.')
        event = msgpack.unpackb(frame,raw=False)
        if event.get('type') in ('error','session.error'):
            raise ValueError('Fish Audio rejected the call. Check the key, realtime access and balance.')
        yield event
    raise ValueError('No complete voice command received. Please try again.')


def listen(key,cancel,progress):
    import msgpack,websocket,sounddevice as sd
    if not key or not key.isascii() or not key.isprintable():
        raise ValueError('Enter your Fish Audio key in Assistant settings.')
    ws = None
    stopped = threading.Event()
    sender = None
    failed = threading.Event()
    try:
        progress('Connecting to Fish Audio')
        ws = websocket.create_connection('wss://api.fish.audio/v1/duplex/converse',
            header={'Authorization':'Bearer '+key},timeout=8,redirect_limit=0)
        def send(**event):
            ws.send_binary(msgpack.packb(event,use_bin_type=True))
        send(type='session.start',audio=dict(encoding='pcm_s16le',sample_rate=16000),
             turns=dict(eager=True))
        ws.settimeout(.5)
        for event in receive(ws,cancel,time.monotonic()+12):
            if event.get('type')=='session.started':
                rate = event.get('audio',{}).get('sample_rate',16000)
                break
        if cancel.is_set():
            raise InterruptedError
        with sd.RawInputStream(samplerate=rate,channels=1,dtype='int16',blocksize=rate//50) as mic:
            def stream():
                try:
                    while not stopped.is_set() and not cancel.is_set():
                        pcm,overflow = mic.read(rate//50)
                        if overflow:
                            raise OSError
                        if not stopped.is_set() and not cancel.is_set():
                            send(type='audio',data=bytes(pcm))
                except Exception:
                    failed.set()
                    ws.shutdown()
            sender = threading.Thread(target=stream,daemon=True)
            progress('Listening - say your task now')
            sender.start()
            try:
                for event in receive(ws,cancel,time.monotonic()+25):
                    if event.get('type')=='turn.committed' and event.get('kind')=='turn':
                        text = (event.get('text') or '').strip()
                        if not text or len(text)>2000:
                            raise ValueError('Could not hear a complete command.')
                        if text.casefold().strip(' .!?') in ('stop','cancel','never mind','annulla'):
                            raise ValueError('Voice task cancelled.')
                        return text
            finally:
                stopped.set()
                sender.join(timeout=1)
    except sd.PortAudioError:
        raise ValueError('Check your default microphone and Windows microphone permissions.') from None
    except websocket.WebSocketBadStatusException as exc:
        hints = {
            402:'Check API credits and the key spending limit, or select Windows speech in Assistant.',
            401:'Check the Fish Audio API key in Assistant.',
            403:'Check realtime:write permission on the Fish Audio key.',
            429:'Too many calls. Wait and try again.'}
        hint = hints.get(exc.status_code,'Check the Fish Audio service and try again.')
        raise ValueError(f'Fish Audio HTTP {exc.status_code}. {hint}') from None
    except (ValueError,InterruptedError):
        raise
    except Exception:
        raise ValueError('Microphone stream interrupted.' if failed.is_set() else 'Fish Audio connection failed.') from None
    finally:
        stopped.set()
        if ws:
            ws.close(timeout=.4)

def local_task(cancel,progress):
    import agent_bridge as bridge
    progress('Windows speech - say your task after the tone')
    shell = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    script = bridge.SPEECH.replace('$phrase=$recognizer.Recognize',
        '[System.Media.SystemSounds]::Asterisk.Play(); $phrase=$recognizer.Recognize').replace(
        'if ($phrase)', 'if ($phrase -and $phrase.Confidence -ge 0.65)')
    try:
        phrase = bridge.run([str(shell),'-NoProfile','-NonInteractive','-Command',script],b'',cancel,25)
    except ValueError:
        raise ValueError('Check your microphone and Windows desktop speech language.') from None
    if not phrase:
        raise ValueError('Windows could not hear a clear command. Please try again.')
    if phrase.casefold().strip(' .!?') in ('stop','cancel','never mind','annulla'):
        raise ValueError('Voice task cancelled.')
    return phrase
