import json
from pathlib import Path
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch, MagicMock

import offline_voice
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
                a.language.set('Italian')
                a.phrase.set('Hey Computer')
                a.enabled.set(True)
                a.save_settings()
                a.close()
                a=Assistant(root,Path(folder))
                a.show()
                self.assertEqual((a.key.get(),a.language.get()),('key-one','Italian'))
                a.camera()
                self.assertTrue(a.camera_visible)
                self.assertTrue(a.armed)
                with patch.object(a.listener,'poll',return_value='wake') as wake,patch.object(a,'feedback') as card,patch.object(
                        a.engine,'call',side_effect=[('Apri calcolatrice','Italian'),True]) as audio,patch('live_control.run',return_value='Opened') as run:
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
                    self.assertEqual(audio.call_count,2)
                    self.assertEqual(audio.call_args.kwargs,dict(op='speak',language='Italian',text='Opened'))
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
