"""Private line-based local speech worker. No network downloads at runtime."""
import os
os.environ['HF_HUB_OFFLINE']='1'
os.environ['OMP_NUM_THREADS']='4'
import json
from pathlib import Path
import sys
import re
import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.vad import get_speech_timestamps, VadOptions
from piper_tts import PiperVoice
import sounddevice as sd

ROOT = Path(os.environ['LOCALAPPDATA'])/'Air Desk'/'voice-v1'
VOICES = {'English':'en_US-lessac-medium','Italian':'it_IT-paola-medium'}
voices = {}


def emit(**event):
    print(json.dumps(event),flush=True)


def synthesize(text,language):
    if language not in voices:
        voices[language] = PiperVoice.load(str(ROOT/(VOICES[language]+'.onnx')))
    chunks = list(voices[language].synthesize(text))
    if not chunks:
        raise ValueError('No speech generated.')
    return np.concatenate([chunk.audio_float_array for chunk in chunks]),chunks[0].sample_rate


def record():
    blocks = []
    heard = 0
    opts = VadOptions(min_speech_duration_ms=160,min_silence_duration_ms=240,speech_pad_ms=40)
    with sd.InputStream(samplerate=16000,channels=1,dtype='float32',blocksize=1600) as mic:
        emit(status='Listening - say your task')
        for n in range(250):
            block,overflow = mic.read(1600)
            if overflow:
                raise ValueError('Microphone audio dropped. Please try again.')
            blocks.append(block[:,0].copy())
            if n%2==0:
                continue
            data = np.concatenate(blocks)
            start = max(0,len(data)-48000)
            speech = get_speech_timestamps(data[start:],opts)
            if speech:
                heard = max(heard,start+speech[-1]['end'])
            if heard and len(data)-heard>=14400:
                return data
            if not heard and n>75:
                raise ValueError('No speech detected. Check the default microphone.')
    raise ValueError('Voice command too long. Try a shorter task.')


def decode(model,data,language):
    segments,info = model.transcribe(data,language={'English':'en','Italian':'it'}.get(language),
        beam_size=3,vad_filter=True,condition_on_previous_text=False,temperature=0)
    parts = list(segments)
    if not parts or any(s.avg_logprob < -1.0 or s.no_speech_prob>.65 for s in parts):
        raise ValueError('Whisper could not hear a clear command. Try again.')
    text = ' '.join(s.text.strip() for s in parts).strip()
    if not text or len(text)>2000 or info.language not in ('en','it'):
        raise ValueError('Choose English or Italian in Assistant and repeat the task.')
    if re.sub(r'[^a-z ]','',text.casefold()).strip() in ('stop','cancel','never mind','annulla','ferma','basta'):
        raise ValueError('Voice task cancelled.')
    return text,'Italian' if info.language=='it' else 'English'


def run():
    model = WhisperModel(str(ROOT),device='cpu',compute_type='int8',cpu_threads=5,local_files_only=True)
    get_speech_timestamps(np.zeros(16000,dtype=np.float32))
    emit(ready=True)
    for line in sys.stdin:
        try:
            job=json.loads(line)
            if job['op']=='check':
                for lang in VOICES:
                    synthesize('Test',lang)
                emit(result=True)
            elif job['op']=='listen':
                data=record()
                emit(status='Transcribing locally')
                text,lang=decode(model,data,job['language'])
                emit(result=[text,lang])
            elif job['op']=='speak':
                audio,rate=synthesize(job['text'],job['language'])
                sd.play(audio,rate,blocking=True)
                emit(result=True)
            else:
                raise ValueError('Unsupported speech operation.')
        except sd.PortAudioError:
            emit(error='Check your default Windows microphone or speakers.')
        except ValueError as exc:
            emit(error=str(exc)[:140])
        except Exception:
            emit(error='Local voice processing failed. Check the installed speech models.')


if __name__=='__main__':
    run()
