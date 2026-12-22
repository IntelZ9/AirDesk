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
                live.loop('','model','','','move',False,self.cancel,Mock())
                self.assertIn('Target moved',model.call_args.args[3][1]['content'][0]['text'])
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
            replies.append(json.dumps(dict(answer='Use another method',action=None)))
            model.side_effect=replies
            live.loop('','model','','','click',False,self.cancel,Mock())
            send.assert_called_once()
            self.assertIn('different target',model.call_args.args[3][1]['content'][0]['text'])

    def scenario(self, actions, monitors, size, origin=(0,0)):
        frame=Image.new('RGB',size)
        replies=[json.dumps(dict(answer='next',action=a)) for a in actions+[None]]
        with patch.object(live,'geometry',return_value=(*origin,*size)), patch.object(
                live,'grab',return_value=frame),patch.object(live.targeting,'monitors',return_value=monitors),patch.object(
                live.api,'complete',side_effect=replies) as model,patch.object(
                live,'dispatch') as send,patch.object(live,'u'),patch.object(live,'pause'):
            live.loop('','model','','','do task',False,self.cancel,Mock())
            states=[json.loads(call.args[3][1]['content'][0]['text']) for call in model.call_args_list]
            return states,send

    def test_portrait_detail(self):
        actions=[dict(verb='monitor',index=1),dict(verb='click',x=500,y=1300),dict(verb='click',x=270,y=180)]
        states,send=self.scenario(actions,[(0,0,2560,1440),(-1080,79,1080,1920)],(3640,1999),(-1080,0))
        self.assertEqual(states[0]['image_size'],[2560,1440])
        self.assertEqual(states[1]['image_size'],[1080,1920])
        self.assertEqual(states[2]['image_size'],[540,360])
        send.assert_called_once()
        a,_,size,rect,*_=send.call_args.args
        self.assertEqual(live.coords(a,size,rect),(-580,1379))
        self.assertTrue(states[-1]['zoomed'])
        self.assertIn('missed area',states[-1]['feedback'])

    def test_start_shortcut(self):
        with patch.object(live.targeting,'start_center',return_value=(1032,1410)):
            _,send=self.scenario([dict(verb='click',label='Start',x=1030,y=1360)],[(0,0,2560,1440)],(2560,1440))
            self.assertEqual(send.call_args.args[0],dict(verb='hotkey',keys=['ctrl','esc']))

    def test_named_target(self):
        with patch.object(live.targeting,'resolve',return_value=(320,245)):
            _,send=self.scenario([dict(verb='click',label='Save',x=321,y=218)],[(0,0,800,600)],(800,600))
            self.assertEqual(send.call_args.args[0],dict(verb='click',x=320,y=245))

    def test_slow_provider_falls_back(self):
        target=live.targeting
        gate=threading.Event()
        try:
            with patch.object(target,'native_control',return_value=None),patch.object(
                    target,'locate',side_effect=lambda *args: gate.wait(5)),patch.object(
                    target,'_lock',threading.Lock()):
                import time
                start=time.monotonic()
                self.assertIsNone(target.resolve('Save',(50,60),self.cancel))
                self.assertLess(time.monotonic()-start,2)
                gate.set()
                self.assertTrue(target._lock.acquire(timeout=1))
                target._lock.release()
        finally:
            gate.set()

    def test_browser_opens_during_verification(self):
        old=Image.new('RGB',(400,100))
        new=old.copy()
        new.paste('white',(200,0,400,100))
        windows=Mock()
        windows.GetForegroundWindow.return_value=1
        calls=[]
        def capture():
            calls.append(1)
            if len(calls)==4:
                windows.GetForegroundWindow.return_value=2
            return new if len(calls)>=4 else old
        replies=[json.dumps(dict(answer='Open browser',action=dict(verb='click',x=35,y=22))),
                 json.dumps(dict(answer='Browser ready',action=dict(verb='hotkey',keys=['ctrl','l']))),
                 json.dumps(dict(answer='Done',action=None))]
        with patch.object(live,'u',windows),patch.object(live,'pause'),patch.object(
                live,'geometry',return_value=(0,0,400,100)),patch.object(live.targeting,
                'monitors',return_value=[(0,0,200,100),(200,0,200,100)]),patch.object(
                live,'foreground_screen',return_value=1),patch.object(live,'grab',side_effect=capture),patch.object(
                live.api,'complete',side_effect=replies) as model,patch.object(live,'dispatch') as send:
            self.assertEqual(live.loop('','model','','','open browser',False,self.cancel,Mock()),'Done')
            self.assertEqual([x.args[0]['verb'] for x in send.call_args_list],['click','hotkey'])
            self.assertEqual(send.call_args.args[-1],2)
            state=json.loads(model.call_args_list[1].args[3][1]['content'][0]['text'])
            self.assertEqual(state['monitor'],1)
            self.assertEqual(len(state['dispatched']),1)
            self.assertFalse(state['zoomed'])

    def test_drop_stale_typing(self):
        windows=Mock()
        windows.GetForegroundWindow.return_value=1
        def plan(*args):
            if windows.GetForegroundWindow.return_value==1:
                windows.GetForegroundWindow.return_value=2
                return json.dumps(dict(answer='Type',action=dict(verb='type',text='wrong')))
            return json.dumps(dict(answer='New window',action=None))
        with patch.object(live,'u',windows),patch.object(live,'pause'),patch.object(
                live,'geometry',return_value=self.rect),patch.object(live,'grab',return_value=Image.new('RGB',(200,100))),patch.object(
                live.api,'complete',side_effect=plan),patch.object(live,'dispatch') as send:
            self.assertEqual(live.loop('','model','','','type',False,self.cancel,Mock()),'New window')
            send.assert_not_called()

    def test_follow_negative_origin_monitor(self):
        def read_rect(hwnd,out):
            r=out._obj
            r.left,r.top,r.right,r.bottom=-1040,100,60,1300
            return 1
        with patch.object(live.u,'GetWindowRect',side_effect=read_rect):
            self.assertEqual(live.foreground_screen(12,[(0,0,2560,1440),(-1080,79,1080,1920)],0),1)

    def test_unstable_focus_bounded(self):
        with patch.object(live,'u') as windows,patch.object(live,'pause'),patch.object(
                live,'geometry',return_value=self.rect),patch.object(live,'grab',return_value=Image.new('RGB',(200,100))),patch.object(
                live.api,'complete') as model,patch.object(live,'dispatch') as send:
            windows.GetForegroundWindow.side_effect=iter(range(1,20))
            with self.assertRaisesRegex(ValueError,'five retries'):
                live.loop('','model','','','launch',False,self.cancel,Mock())
            model.assert_not_called()
            send.assert_not_called()

    def test_cancel_during_refresh(self):
        def progress(message):
            if 'Refreshing' in message:
                self.cancel.set()
        with patch.object(live,'u') as windows,patch.object(
                live,'geometry',return_value=self.rect),patch.object(live,'grab',return_value=Image.new('RGB',(200,100))),patch.object(
                live.api,'complete') as model,patch.object(live,'dispatch') as send:
            windows.GetForegroundWindow.side_effect=[1,2]
            with self.assertRaises(InterruptedError):
                live.loop('','model','','','launch',False,self.cancel,progress)
            model.assert_not_called()
            send.assert_not_called()
