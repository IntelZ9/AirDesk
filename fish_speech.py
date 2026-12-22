"""One completed utterance per HTTPS request. No open call or automatic retries."""
import http.client
import io
import json
import re
import secrets
import wave
import sounddevice as sd
import webrtcvad

DEFAULT_VOICE = '933563129e564b19a115bedd57b7406a'
MODELS = {'STT':'transcribe-2-pro','TTS':'s3-pro-free'}
HINTS = {400:'Check the voice ID and request format.',401:'Check your Fish API key.',
         402:'Check your API credit balance and key spend limit.',
         403:'Check the API key permissions for this endpoint.',
         429:'Usage or concurrency limit reached. Try later.'}


def check(cancel):
    if cancel.is_set():
        raise InterruptedError


def post(stage,key,body,content_type,cancel):
    check(cancel)
    if not key or not key.isascii() or not key.isprintable():
        raise ValueError('Enter your Fish Audio API key in Assistant.')
    path = '/v1/asr' if stage=='STT' else '/v1/tts'
    conn = http.client.HTTPSConnection('api.fish.audio',timeout=30)
    try:
        conn.request('POST',path,body,{'Authorization':'Bearer '+key,'model':MODELS[stage],
                                      'Content-Type':content_type})
        response = conn.getresponse()
        check(cancel)
        if response.status!=200:
            hint=HINTS.get(response.status,'Request failed. Check Fish Audio service status.')
            raise ValueError(f'Fish {stage} HTTP {response.status}. {hint}')
        if stage=='TTS' and 'json' in response.getheader('Content-Type',''):
            raise ValueError('Fish TTS returned no playable audio.')
        data=response.read(12*1024*1024+1)
        check(cancel)
        if not data or len(data)>12*1024*1024:
            raise ValueError(f'Fish {stage} response empty or too large.')
        return data
    except InterruptedError:
        raise
    except (OSError,http.client.HTTPException):
        raise ValueError(f'Fish {stage} connection failed or timed out.') from None
    finally:
        conn.close()


def record(cancel,progress):
    vad=webrtcvad.Vad(2)
    frames=[]
    hits=[]
    first=last=None
    check(cancel)
    try:
        with sd.RawInputStream(samplerate=16000,channels=1,dtype='int16',blocksize=320) as mic:
            progress('Listening - say your task')
            for n in range(1250):
                check(cancel)
                block,overflow=mic.read(320)
                if overflow:
                    raise ValueError('Microphone dropped audio. Please repeat.')
                frames.append(bytes(block))
                hits.append(vad.is_speech(frames[-1],16000))
                if sum(hits[-12:])>=7:
                    if first is None:
                        first=max(0,n-25)
                    last=n
                if last is not None and n-last>=42:
                    break
                if first is None and n>=400:
                    raise ValueError('No speech detected. Check the default microphone.')
            else:
                raise ValueError('The command was too long. Try a shorter task.')
    except sd.PortAudioError:
        raise ValueError('Microphone unavailable. Check Windows input settings.') from None
    data=io.BytesIO()
    with wave.open(data,'wb') as wav:
        wav.setparams((1,2,16000,0,'NONE',''))
        wav.writeframes(b''.join(frames[first:last+12]))
    return data.getvalue()


def listen(key,language,cancel,progress):
    audio=record(cancel,progress)
    progress('Transcribing with Fish Audio')
    boundary=secrets.token_hex(16)
    fields=dict(diarize='false',tag_audio_events='false',ignore_timestamps='true')
    if language in ('English','Italian'):
        fields['language']='en' if language=='English' else 'it'
    form=b''
    for name,value in fields.items():
        form+=f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    form+=f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="task.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()
    form+=audio+f'\r\n--{boundary}--\r\n'.encode()
    raw=post('STT',key,form,'multipart/form-data; boundary='+boundary,cancel)
    try:
        result=json.loads(raw)
        text=result['text'].strip()
        if not isinstance(text,str) or not text or len(text)>2000:
            raise ValueError
    except (ValueError,TypeError,KeyError,AttributeError):
        raise ValueError('Fish STT did not return a usable command.') from None
    if text.casefold().strip(' .!?') in ('stop','cancel','never mind','annulla','ferma','basta'):
        raise ValueError('Voice task cancelled.')
    return text,'Italian' if result.get('language_code')=='it' or language=='Italian' else 'English'


def speak(key,voice_id,text,cancel):
    if not re.fullmatch('[a-fA-F0-9]{32}',voice_id):
        raise ValueError('Enter a 32-character Fish voice ID.')
    body=json.dumps(dict(text=text,reference_id=voice_id,format='wav',sample_rate=24000)).encode()
    raw=post('TTS',key,body,'application/json',cancel)
    try:
        with wave.open(io.BytesIO(raw),'rb') as wav:
            if wav.getsampwidth()!=2 or wav.getnchannels() not in (1,2) or not wav.getnframes():
                raise ValueError('Fish TTS returned unsupported WAV audio.')
            check(cancel)
            with sd.RawOutputStream(samplerate=wav.getframerate(),channels=wav.getnchannels(),dtype='int16') as device:
                while block:=wav.readframes(1024):
                    check(cancel)
                    device.write(block)
    except (wave.Error,EOFError,sd.PortAudioError):
        raise ValueError('Cannot play Fish TTS audio. Check Windows output settings.') from None
