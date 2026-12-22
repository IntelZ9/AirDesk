import json
from pathlib import Path
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest.mock import patch, MagicMock

import msgpack
import voice_call as voice
from assistant_panel import Assistant


class VoiceTests(unittest.TestCase):
    def test_storage(self):
        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder)/'assistant.json'
            voice.save(f,'https://example.org','model','',True,'sample-main','sample-fish','Hello there',True)
            s = f.read_text()
            self.assertNotIn('sample-',s)
            data = json.loads(s)
            self.assertEqual(voice.protect(data['fish_dpapi'],'fish',True),'sample-fish')
            with self.assertRaises(ValueError):
                voice.protect(data['key_dpapi'],'planner/https://other.example',True)

    def test_call(self):
        socket = MagicMock()
        sent = threading.Event()
        frames = []
        def transmit(buf):
            frame = msgpack.unpackb(buf,raw=False)
            frames.append(frame)
            if frame['type']=='audio':
                sent.set()
        socket.send_binary.side_effect = transmit
        def replies():
            yield msgpack.packb(dict(type='session.started',audio=dict(sample_rate=16000)))
            self.assertTrue(sent.wait(2))
            yield msgpack.packb(dict(type='turn.eager',text='wrong'))
            yield msgpack.packb(dict(type='turn.committed',kind='turn',text='Open Calculator'))
        socket.recv.side_effect = replies()
        with patch('websocket.create_connection',return_value=socket),patch('sounddevice.RawInputStream') as mic:
            mic.return_value.__enter__.return_value.read.side_effect=lambda n:(time.sleep(.02) or bytes(2*n),False)
            self.assertEqual(voice.listen('dummy',threading.Event(),lambda *_:None),'Open Calculator')
        self.assertEqual(frames[0]['type'],'session.start')
        self.assertEqual(frames[1]['data'],bytes(640))
        socket.close.assert_called_once()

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
                a.phrase.set('Hey Computer')
                a.enabled.set(True)
                a.save_settings()
                a.close()
                a=Assistant(root,Path(folder))
                a.show()
                self.assertEqual((a.key.get(),a.fish.get()),('key-one','key-two'))
                a.camera()
                self.assertTrue(a.camera_visible)
                self.assertTrue(a.armed)
                with patch.object(a.listener,'poll',return_value='wake') as wake,patch.object(a,'feedback') as card,patch(
                        'voice_call.listen',return_value='Open Calculator'),patch('live_control.run',return_value='Opened') as run:
                    a.tick()
                    wake.assert_called_once_with('Hey Computer')
                    for _ in range(100):
                        if not a.token:
                            break
                        time.sleep(.01)
                        a.tick()
                    card.begin.assert_called_once()
                    self.assertFalse(a.acting)
                    self.assertEqual(run.call_args.args[4],'Open Calculator')
                    run.assert_called_once()
                a.url.set('https://example.org')
                self.assertEqual(a.key.get(),'')
                self.assertFalse(a.armed)
            finally:
                a.close()
                root.destroy()

    def test_billing_error(self):
        import websocket
        with patch('websocket.create_connection',side_effect=websocket.WebSocketBadStatusException('test',402)),patch('sounddevice.RawInputStream') as mic:
            with self.assertRaisesRegex(ValueError,'402.*credits.*spending limit'):
                voice.listen('dummy',threading.Event(),lambda *_:None)
            mic.assert_not_called()

    def test_windows_task(self):
        with patch('agent_bridge.run',return_value='Open Calculator') as helper,patch('websocket.create_connection') as connect:
            self.assertEqual(voice.local_task(threading.Event(),lambda *_:None),'Open Calculator')
            self.assertIn('Confidence',helper.call_args.args[0][-1])
            connect.assert_not_called()
        for transcript in ('','Cancel.'):
            with patch('agent_bridge.run',return_value=transcript):
                with self.assertRaises(ValueError):
                    voice.local_task(threading.Event(),lambda *_:None)
