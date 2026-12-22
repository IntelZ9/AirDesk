"""Windows integration test. Uses synthetic frames and never sends real input."""
import os
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

import native
import pystray


class GoTests(unittest.TestCase):
    def test_stationary_palm_does_not_cancel_go(self):
        with tempfile.TemporaryDirectory() as folder:
            previous = os.getcwd()
            try:
                os.chdir(folder)
                with patch.object(sys, 'argv', ['airdesk.py', '--self-test']), \
                        patch.object(tk.Tk, 'mainloop'), patch.object(pystray.Icon, 'run_detached'):
                    import airdesk as app
                try:
                    self.check_panel(app)
                finally:
                    app.assistant.close()
                    app.root.destroy()
                    sys.modules.pop('airdesk', None)
            finally:
                os.chdir(previous)

    def check_panel(self, app):
        panel = app.assistant
        panel.show()
        panel.view("plan")
        panel.window.withdraw()
        panel.model.set('fixture')
        panel.share.set(False)
        panel.prompt.insert('end', 'Open a test URL')
        palm = native.Hands()
        palm[0].pose = 3
        palm[0].x = palm[0].y = 0.5
        palm[0].gap = 1.0
        app.mode(True)

        def frame():
            stamp = app.lastframe = time.monotonic()
            data = (None, (palm, 1), stamp, True, app.gate.is_set())
            app.events.put(('frame', data))
            app.tick()

        def wait():
            for _ in range(250):
                frame()
                if not panel.token:
                    return
                time.sleep(.01)
            self.fail('Worker timed out')

        reply = '{"answer":"test","actions":[{"verb":"open_url","url":"https://example.org/"}]}'
        with patch.object(app.root, 'after'), patch('assistant_panel.pressed', return_value=False), \
                patch('shortcut.down', return_value=False), patch('assistant_api.complete', return_value=reply), \
                patch('desktop_plan.webbrowser.open_new_tab', return_value=True) as launch:
            panel.send()
            wait()
            self.assertTrue(panel.pending)
            self.assertIn('Swipe', app.status['text'])
            launch.assert_not_called()
            panel.approve.invoke()
            wait()
            launch.assert_called_once_with('https://example.org/')
            self.assertIn('Finished', panel.info.get())
            self.assertTrue(app.live)
            self.assertFalse(panel.acting)
            panel.send()
            wait()
            panel.approve.invoke()
            panel.stop()
            time.sleep(.2)
            frame()
            self.assertEqual(launch.call_count, 1)
            self.assertFalse(panel.acting)
            self.assertIn('Swipe', app.status['text'])


if __name__ == '__main__':
    unittest.main()
