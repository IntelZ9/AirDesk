"""Keep Whisper warm between commands. Audio stays in the worker process."""
import ctypes
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time

ROOT = Path(os.environ['LOCALAPPDATA'])/'Air Desk'/'voice-v1'
PYTHON = ROOT/'runtime/Scripts/python.exe'


def summary(text,language):
    # Avoid reading credentials, long documents and links out loud.
    private = re.search(r'(?i)https?://|password|api[ _-]?key|token|secret|passcode|codice|\d{5}|[\w-]{25}',text)
    if private or len(text)>260:
        return 'Controlla il risultato in AirDesk.' if language=='Italian' else 'Check the result in AirDesk.'
    return ' '.join(re.sub(r'[*#`_]',' ',text).split())


class Engine:
    def __init__(self):
        self.proc = None
        self.lock = threading.Lock()

    def start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                return
            if not PYTHON.is_file():
                raise ValueError('Install the local voice pack first.')
            channel=self.channel=queue.SimpleQueue()
            self.ready=False
            frozen=getattr(sys,'frozen',False)
            if frozen:
                ctypes.windll.kernel32.SetDllDirectoryW(None)
            try:
                child=self.proc=subprocess.Popen(
                    [str(PYTHON),'-I','-u',str(Path(__file__).with_name('speech_worker.py'))],
                    cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            finally:
                if frozen:
                    ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
            def reader():
                with child.stdout:
                    try:
                        for line in child.stdout:
                            channel.put(json.loads(line))
                    finally:
                        channel.put(dict(error='Local voice stopped. Check your voice pack.'))
            threading.Thread(target=reader,daemon=True).start()

    def stop(self):
        with self.lock:
            p,self.proc=self.proc,None
            if p:
                if p.poll() is None:
                    p.kill()
                p.stdin.close()

    def call(self,cancel,progress,**job):
        if cancel.is_set():
            raise InterruptedError
        self.start()
        p=self.proc
        channel=self.channel
        end=time.monotonic()+65
        if not self.ready:
            progress('Loading local speech models')
        try:
            p.stdin.write(json.dumps(job).encode()+b'\n')
            p.stdin.flush()
            while time.monotonic()<end:
                if cancel.is_set():
                    self.stop()
                    raise InterruptedError
                try:
                    event=channel.get(timeout=.05)
                except queue.Empty:
                    continue
                if 'ready' in event:
                    self.ready=True
                elif 'status' in event:
                    progress(event['status'])
                elif 'error' in event:
                    raise ValueError(event['error'])
                elif 'result' in event:
                    return event['result']
            self.stop()
            raise ValueError('Local speech timed out.')
        except OSError:
            self.stop()
            raise ValueError('Local speech engine unavailable.') from None
