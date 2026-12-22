"""One-time per-user installation for Whisper Small and the two Piper voices."""
from pathlib import Path
import hashlib
import os
import subprocess
import sys
import urllib.request
import venv

root = Path(os.environ['LOCALAPPDATA'])/'Air Desk'/'voice-v1'
runtime = root/'runtime'
python = runtime/'Scripts/python.exe'
hashes = {'config.json': 'b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828', 'en_US-lessac-medium.onnx': '5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f', 'en_US-lessac-medium.onnx.json': 'efe19c417bed055f2d69908248c6ba650fa135bc868b0e6abb3da181dab690a0', 'it_IT-paola-medium.onnx': 'f9b8658aa8c01f8280aa88488f6e7643a639b6225a81514c40440a01f6364a20', 'it_IT-paola-medium.onnx.json': '10e46e8534dd2d4051f1534ba6542f189f854454acea44a6d45ff464a83260fa', 'model.bin': '3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671', 'tokenizer.json': 'fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab', 'vocabulary.txt': '34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913'}


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def install():
    if sys.version_info[:2] != (3,12):
        raise SystemExit('Use Windows Python 3.12 x64.')
    root.mkdir(exist_ok=True,parents=True)
    if not python.exists():
        venv.create(runtime,with_pip=True)
    subprocess.run([str(python),'-m','pip','install','faster-whisper==1.2.1','piper-tts==1.9.2','sounddevice==0.5.6'],check=True)
    for name,expected in hashes.items():
        dest = root/name
        if dest.exists() and digest(dest)==expected:
            continue
        base = 'Systran/faster-whisper-small/resolve/main/'
        if '.onnx' in name:
            folder = 'en/en_US/lessac/medium/' if name.startswith('en_') else 'it/it_IT/paola/medium/'
            base = 'rhasspy/piper-voices/resolve/main/'+folder
        temp=root/(name+'.part')
        urllib.request.urlretrieve('https://huggingface.co/'+base+name,temp)
        if digest(temp)!=expected:
            raise SystemExit('Unexpected model file: '+name)
        temp.replace(dest)
    print('Local speech is ready.')


if __name__=='__main__':
    install()
