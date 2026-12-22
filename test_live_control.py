import ctypes
import json
import threading
import unittest
from unittest.mock import patch, Mock
from PIL import Image
import live_control as live


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.rect = (-100,0,200,100)
        self.size = (100,50)
        self.drag = dict(verb='drag',x=0,y=0,to_x=99,to_y=49)

    def test_scale(self):
        self.assertEqual(live.coords(self.drag,self.size,self.rect),(-99,1))
        self.assertEqual(live.coords(self.drag,self.size,self.rect,'to_'),(99,99))
        self.assertEqual(ctypes.sizeof(live.Input),40)

    def test_bounds(self):
        for action in [dict(self.drag,x=True),dict(self.drag,to_y=50),
                       dict(verb='hotkey',keys=['win','r']),dict(verb='shell'),
                       dict(verb='scroll',ticks=900,x=0,y=0)]:
            with self.assertRaises(ValueError):
                live.validate(action,{},self.size,self.rect)

    @patch.object(live,'u')
    def test_cancel_drag(self,u):
        u.GetAsyncKeyState.return_value = 0
        u.mouse_event.side_effect = lambda *_: self.cancel.set()
        with self.assertRaises(InterruptedError):
            live.dispatch(self.drag,{},self.size,self.rect,self.cancel,1)
        self.assertEqual([x.args[0] for x in u.mouse_event.call_args_list],[2,4])

    @patch.object(live,'u')
    def test_input(self,u):
        u.GetAsyncKeyState.return_value = 0
        u.GetForegroundWindow.return_value = 1
        u.SendInput.return_value = 1
        for action in [dict(verb='type',text='ab'),dict(verb='hotkey',keys=['ctrl','a']),
                       dict(verb='double_click',x=1,y=1),dict(verb='right_click',x=1,y=1),
                       dict(verb='scroll',ticks=-2,x=1,y=1)]:
            live.dispatch(action,{},self.size,self.rect,self.cancel,1)
        self.assertEqual(u.SendInput.call_count,8)
        self.assertEqual([x.args[0] for x in u.mouse_event.call_args_list],[2,4,2,4,8,16,2048])

    def simulate(self,stale=False):
        black = Image.new('RGB',(200,100))
        white = Image.new('RGB',(200,100),'white')
        replies = [json.dumps(dict(answer='drag',action=self.drag)),
                   json.dumps(dict(answer='Moved',action=None))]
        with patch.object(live,'geometry',return_value=self.rect), patch.object(
                live,'grab',side_effect=[black,white if stale else black,white]), patch.object(
                live.api,'complete',side_effect=replies) as model, patch.object(
                live,'dispatch') as send, patch.object(live,'u'):
            if stale:
                with self.assertRaisesRegex(ValueError,'Target changed'):
                    live.loop('','model','','','move',False,self.cancel,Mock())
                send.assert_not_called()
            else:
                self.assertEqual(live.loop('','model','','','move',False,self.cancel,Mock()),'Moved')
                self.assertEqual(send.call_count,1)
                frames = [req.args[3][1]['content'][1] for req in model.call_args_list]
                self.assertNotEqual(frames[0],frames[1])

    def test_feedback(self):
        self.simulate()

    def test_stale(self):
        self.simulate(True)

    @patch.object(live,'u')
    def test_review_labels_without_screenshot(self,u):
        u.WindowFromPoint.return_value = u.GetAncestor.return_value = 5
        win = dict(hwnd=5,app='Canvas',title='Drawing')
        state = live.live_review({},self.drag,'Move the shape',dict(windows=[win],image='private'),self.size,self.rect,5)
        self.assertEqual(state['target']['app'],'Canvas')
        self.assertEqual(state['destination'],state['target'])
        self.assertNotIn('private',json.dumps(state))
        self.assertNotIn('hwnd',json.dumps(state))

    @patch.object(live.api,'request_json')
    def test_typed_step(self,request):
        request.return_value = dict(answers=dict(route=dict(type='choice',choice='allow')))
        result = live.api.judge('https://api.nano-gpt.com/v1','decider','',self.cancel,
                                dict(mode='live',steps=[self.drag]),True)
        self.assertEqual(result[0],'allow')
        body = json.loads(request.call_args.args[3])
        self.assertEqual(body['questions']['route']['instructions'],live.api.LIVE_REVIEW)

    @patch.object(live,'dispatch')
    @patch.object(live.api,'complete')
    def test_blocked_live_step(self,model,send):
        model.side_effect = [json.dumps(dict(decision='continue',reason='ok')),
                             json.dumps(dict(answer='Move shape',action=self.drag)),
                             json.dumps(dict(decision='block',reason='unclear target'))]
        with patch.object(live,'geometry',return_value=self.rect), patch.object(
                live,'grab',return_value=Image.new('RGB',(200,100))),patch.object(live,'u'):
            msg=live.loop('https://example.org/v1','planner','judge','','move',False,self.cancel,Mock())
        self.assertIn('step 1 (drag)',msg)
        self.assertIn('unclear target',msg)
        payload=model.call_args.args[3]
        self.assertIn(live.api.LIVE_REVIEW,payload[0]['content'])
        self.assertEqual(json.loads(payload[1]['content'])['purpose'],'Move shape')
        send.assert_not_called()

    def test_zoom_mapping(self):
        box = live.zoom_box((3700,1020),(3840,1080))
        self.assertEqual(box,(2880,440,3840,1080))
        self.assertEqual(live.coords(dict(x=5,y=10),(960,640),
                                     (box[0]-1920,box[1],960,640)),(965,450))

    def test_no_retry_near_miss(self):
        with self.assertRaisesRegex(ValueError,'again'):
            live.check_miss((100,104),[(105,99)])
        live.check_miss((900,700),[(105,99)])
        with self.assertRaisesRegex(ValueError,'Two targets'):
            live.check_miss((1000,700),[(105,99),(900,700)])

    def test_visual_feedback(self):
        first = Image.new('RGB',(1920,1080))
        after = first.copy()
        after.paste('white',(95,95,115,115))
        self.assertFalse(live.visual_change(first,first,(100,100)))
        self.assertTrue(live.visual_change(first,after,(100,100)))

    def test_unchanged_screen_stops_nearby_clicks(self):
        frame = Image.new('RGB',(200,100))
        replies = [json.dumps(dict(answer='Click icon',action=dict(verb='click',x=x,y=45)))
                   for x in (100,103)]
        with patch.object(live,'geometry',return_value=self.rect), patch.object(
                live,'grab',return_value=frame), patch.object(
                live.api,'complete',side_effect=replies) as model, patch.object(
                live,'dispatch') as send, patch.object(live,'u'):
            with self.assertRaisesRegex(ValueError,'again'):
                live.loop('','model','','','click',False,self.cancel,Mock())
            send.assert_called_once()
            self.assertIn('No clear change',model.call_args.args[3][1]['content'][0]['text'])
