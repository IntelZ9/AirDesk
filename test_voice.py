import json
from pathlib import Path
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch, MagicMock

import offline_voice
import fish_speech as fish
import voice_call as voice
from assistant_panel import Assistant


class VoiceTests(unittest.TestCase):
    def test_storage(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)/'assistant.json'
            voice.save(f,'https://example.org','model','',True,'sample-main','Hello there',True,'Auto',True)
            s = f.read_text()
            self.assertNotIn('sample-',s)
            data = json.loads(s)
            self.assertNotIn('fish_dpapi',data)
            with self.assertRaises(ValueError):
                voice.protect(data['key_dpapi'],'planner/https://other.example',True)

    def test_wake_route(self):
        with tempfile.TemporaryDirectory() as folder:
            root=tk.Tk()
            root.withdraw()
            a=Assistant(root,Path(folder))
            try:
                a.show()
                self.assertIsInstance(a.window,tk.Frame)
                a.model.set('fixture')
                a.key.set('key-one')
                a.fish.set('key-two')
                a.cloud.set(True)
                a.language.set('Italian')
                a.phrase.set('Hey Computer')
                a.enabled.set(True)
                a.save_settings()
                a.close()
                a=Assistant(root,Path(folder))
                a.show()
                self.assertEqual((a.key.get(),a.language.get()),('key-one','Italian'))
                self.assertEqual(a.fish.get(),'key-two')
                self.assertTrue(a.cloud.get())
                a.view('errors')
                a.log_error('Fish STT','HTTP 402 key-one key-two')
                self.assertIn('HTTP 402',a.log_text.get('1.0','end'))
                self.assertNotIn('key-',str(a.errors))
                a.clear_log()
                self.assertFalse(a.errors)
                a.camera()
                self.assertTrue(a.camera_visible)
                self.assertTrue(a.armed)
                with patch.object(a.listener,'poll',return_value='wake') as wake,patch.object(a,'feedback') as card,patch.object(
                        fish,'listen',return_value=('Apri calcolatrice','Italian')) as audio,patch.object(fish,'speak') as talk,patch('live_control.run',return_value='Opened') as run:
                    a.tick()
                    wake.assert_called_once_with('Hey Computer')
                    for _ in range(100):
                        if not a.token:
                            break
                        time.sleep(.01)
                        a.tick()
                    card.begin.assert_called_once()
                    self.assertFalse(a.acting)
                    self.assertEqual(run.call_args.args[4],'Apri calcolatrice')
                    audio.assert_called_once()
                    self.assertEqual(talk.call_args.args[2],'Opened')
                    run.assert_called_once()
                a.url.set('https://example.org')
                self.assertEqual(a.key.get(),'')
                self.assertFalse(a.armed)
            finally:
                a.close()
                root.destroy()


    def test_private_summary(self):
        for text in ['Your password is ABC','Visit https://example.com','123456','abc '*80]:
            self.assertEqual(offline_voice.summary(text,'English'),'Check the result in AirDesk.')
        self.assertEqual(offline_voice.summary('**Opened** Calculator','English'),'Opened Calculator')

    def test_cancel_before_microphone(self):
        e=offline_voice.Engine()
        cancel=threading.Event()
        cancel.set()
        with patch.object(e,'start') as start,self.assertRaises(InterruptedError):
            e.call(cancel,print,op='listen',language='English')
        start.assert_not_called()

    def test_file_stt(self):
        with patch.object(fish,'record',return_value=b'RIFFsample'),patch.object(
                fish,'post',return_value=b'{"text":"Apri il browser","language_code":"it"}') as post:
            self.assertEqual(fish.listen('dummy','Italian',threading.Event(),print),('Apri il browser','Italian'))
            self.assertIn(b'RIFFsample',post.call_args.args[2])
            self.assertIn('multipart/form-data',post.call_args.args[3])

    def test_http_errors(self):
        with patch.object(fish.http.client,'HTTPSConnection') as conn:
            response=conn.return_value.getresponse.return_value
            for stage,status in [('TTS',429),('STT',402),('STT',401)]:
                response.status=status
                with self.assertRaisesRegex(ValueError,f'{stage} HTTP {status}'):
                    fish.post(stage,'dummy',b'','test',threading.Event())
            self.assertEqual(conn.return_value.request.call_count,3)
            self.assertEqual(conn.return_value.request.call_args.args[1],'/v1/asr')
            self.assertEqual(conn.return_value.request.call_args_list[0].args[3]['model'],'s3-pro-free')

    def test_wav_playback(self):
        buf=fish.io.BytesIO()
        with fish.wave.open(buf,'wb') as out:
            out.setparams((1,2,24000,0,'NONE',''))
            out.writeframes(bytes(1024))
        with patch.object(fish,'post',return_value=buf.getvalue()),patch.object(fish.sd,'RawOutputStream') as speakers:
            fish.speak('dummy',fish.DEFAULT_VOICE,'Hi',threading.Event())
            speakers.return_value.__enter__.return_value.write.assert_called_once_with(bytes(1024))
