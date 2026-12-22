import json
import threading
import unittest
from unittest.mock import patch, Mock
import assistant_api as api
import desktop_plan as desktop

SNAP = dict(windows=[dict(app='test', title='Fixture')], selected=0, size=[500, 300], pointer=[40, 50], image=None,
            elements=[dict(role='button', title='Test', n=7, id='private', x=20, y=30),
                      dict(role='field'), dict(role='button', enabled=False)])


class AgentTests(unittest.TestCase):
    @patch('assistant_api.http.client.HTTPSConnection')
    def test_native_decisions(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 200
        def choice(name):
            return json.dumps({'answers': {'route': {'type': 'choice', 'choice': name}}}).encode()
        response.read.side_effect = [
            choice('continue'),
            json.dumps({'choices': [{'message': {'content': DecisionTests.press}}]}).encode(),
            choice('block')]
        args = ('https://api.nano-gpt.com/api/v1', 'planner', 'typesafe/jev-1.14', 'dummy',
                'Press test', {'app': 'fixture', 'title': 'Fixture'}, [],
                lambda: dict(SNAP, image='SCREENSHOT'), threading.Event())
        answer, action, _ = api.plan(*args)
        self.assertIsNone(action)
        self.assertIn('blocked', answer)
        calls = conn.return_value.request.call_args_list
        self.assertEqual([c.args[1] for c in calls],
                         ['/api/v1/decisions', '/api/v1/chat/completions', '/api/v1/decisions'])
        for i in (0, 2):
            body = json.loads(calls[i].args[2])
            self.assertEqual(body['model'], 'typesafe/jev-1.14')
            self.assertEqual(body['questions']['route']['type'], 'choice')
            self.assertNotIn('messages', body)
            self.assertNotIn('SCREENSHOT', str(body))
        response.read.side_effect = [choice('allow')]
        with self.assertRaisesRegex(ValueError, 'Invalid decision'):
            api.plan(*args)

    @patch('assistant_api.http.client.HTTPSConnection')
    def test_decision_catalog(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({'data': [
            {'id': 'planner'}, {'id': 'typesafe/jev-1.14', 'supported_endpoints': ['/v1/decisions']}
        ]}).encode()
        result = api.models('https://api.nano-gpt.com/api/v1', '', threading.Event(), decisions=True)
        self.assertEqual(result, ['typesafe/jev-1.14'])
        self.assertEqual(conn.return_value.request.call_args.args[1],
                         '/api/v1/models?detailed=true&output_modalities=decisions')

    @patch('assistant_api.http.client.HTTPSConnection')
    def test_model_picker(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"data":[{"id":"z"},{"id":"a"},{"id":"a"},{}]}'
        ids = api.models('https://example.org/api/v1/chat/completions', 'dummy', threading.Event())
        self.assertEqual(ids, ['a', 'z'])
        method, path, body, headers = conn.return_value.request.call_args.args
        self.assertEqual((method, path, body), ('GET', '/api/v1/models', None))
        self.assertEqual(headers['Authorization'], 'Bearer dummy')

    @patch('assistant_api.http.client.HTTPSConnection')
    def test_http_400_identifies_failing_model(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 400
        response.read.return_value = b'{"error":{"message":"Unknown model. Token: dummy-secret"}}'
        for judge, expected in [('bad-id', 'Decision model (bad-id)'), ('', 'Planning model (planner)')]:
            with self.assertRaises(ValueError) as caught:
                api.plan('https://example.org/v1', 'planner', judge, 'dummy-secret',
                         'hello', None, [], lambda: SNAP, threading.Event())
            error = str(caught.exception)
            self.assertIn(expected, error)
            self.assertIn('HTTP 400', error)
            self.assertIn('Unknown model', error)
            self.assertNotIn('dummy-secret', error)

    def test_urls(self):
        for base in ('http://localhost:8080/v1/', 'https://example.org/v1/chat/completions'):
            self.assertEqual(api.endpoint(base)[1], '/v1/chat/completions')
        for bad in ('ftp://localhost', 'https://key@host/v1', 'https://host?key=value', 'http://example.org'):
            with self.assertRaises(ValueError):
                api.endpoint(bad)

    def test_vision_opt_in(self):
        target = dict(app='test', title='Fixture')
        text = desktop.messages('hello', SNAP)[-1]['content']
        self.assertEqual(json.loads(text)['controls'][0]['id'], 0)
        self.assertNotIn('private', text)
        vision = desktop.messages('hello', dict(SNAP, image='AAAA'))[-1]['content']
        self.assertEqual(vision[1]['image_url']['url'], 'data:image/jpeg;base64,AAAA')

    def test_only_exact_commands(self):
        for action in (dict(verb='shell'), dict(verb='press', id=-1), dict(verb='press', id=True),
                       dict(verb='press', id=2), dict(verb='press', id=0, script='x'),
                       dict(verb='insert', id=0, text='x'), dict(verb='insert', id=1, text='x\n')):
            with self.assertRaises(ValueError):
                desktop.parse(json.dumps(dict(answer='ok', action=action)), SNAP)
        self.assertIsNone(desktop.parse('press button', SNAP)[1])
        with self.assertRaises(ValueError):
            desktop.parse('{"answer":"ok","action":{"verb":"maximize"}}', None)

    def test_valid_press(self):
        a = desktop.parse('{"answer":"ok","action":{"verb":"press","id":0}}', SNAP)[1]
        self.assertEqual(a[0]['element'], SNAP['elements'][0])

    @patch('assistant_api.http.client.HTTPSConnection')
    def test_endpoint_and_auth(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"choices":[{"message":{"content":"yes"}}]}'
        args = ('https://example.org/v1', 'test-model', 'fake-key', [], threading.Event())
        self.assertEqual(api.complete(*args), 'yes')
        method, path, body, headers = conn.return_value.request.call_args.args
        self.assertEqual((method, path), ('POST', '/v1/chat/completions'))
        self.assertEqual(json.loads(body)['model'], 'test-model')
        self.assertEqual(headers['Authorization'], 'Bearer fake-key')
        response.status = 307
        with self.assertRaises(ValueError):
            api.complete(*args)


class DecisionTests(unittest.TestCase):
    proceed = '{"decision":"continue","reason":"clear"}'
    press = '{"answer":"press it","action":{"verb":"press","id":0}}'

    def setUp(self):
        self.cancel = threading.Event()
        self.inspect = Mock(return_value=dict(SNAP, image='SCREENSHOT'))
        self.target = dict(app='fixture.exe', title='Fixture')

    def plan(self, decision='small', history=None):
        return api.plan('https://example.org/v1', 'planner', decision, 'fake-key',
                        'press Test', self.target, history or [], self.inspect, self.cancel)

    @patch('assistant_api.complete')
    def test_blank_decision_keeps_one_call(self, complete):
        complete.return_value = self.press
        self.assertEqual(self.plan('')[1][0]['verb'], 'press')
        complete.assert_called_once()
        self.assertEqual(complete.call_args.args[1], 'planner')

    @patch('assistant_api.complete')
    def test_review_and_privacy(self, complete):
        complete.side_effect = [self.proceed, self.press, '{"decision":"allow","reason":"matches"}']
        self.assertEqual(self.plan()[1][0]['verb'], 'press')
        calls = complete.call_args_list
        self.assertEqual([c.args[1] for c in calls], ['small', 'planner', 'small'])
        for call in calls:
            self.assertEqual(call.args[0], 'https://example.org/v1')
            self.assertEqual(call.args[2], 'fake-key')
            self.assertEqual('SCREENSHOT' in str(call.args[3]), call.args[1] == 'planner')
        self.assertNotIn('private', str(calls[-1].args[3]))

    @patch('assistant_api.complete')
    def test_stop_before_capture(self, complete):
        for decision in ('clarify', 'stop', 'done'):
            complete.return_value = json.dumps(dict(decision=decision, reason='test'))
            self.assertIsNone(self.plan(history=['step'])[1])
        self.inspect.assert_not_called()
        self.assertEqual(complete.call_count, 3)

    @patch('assistant_api.complete')
    def test_bad_review_never_falls_back(self, complete):
        for reply in ('allow', '{}', self.proceed, ValueError('server unavailable')):
            complete.side_effect = [self.proceed, self.press, reply]
            with self.assertRaises(ValueError):
                self.plan()
        complete.side_effect = [self.proceed, self.press, '{"decision":"block","reason":"risky"}']
        self.assertIsNone(self.plan()[1])

    @patch('assistant_api.complete')
    def test_answer_needs_no_action_review(self, complete):
        complete.side_effect = [self.proceed, '{"answer":"finished"}']
        self.assertEqual(self.plan()[0], 'finished')
        self.assertEqual(complete.call_count, 2)

    @patch('assistant_api.complete')
    def test_cancel_between_calls(self, complete):
        def cancel(*args):
            self.cancel.set()
            return self.proceed
        complete.side_effect = cancel
        with self.assertRaises(InterruptedError):
            self.plan()
        self.inspect.assert_not_called()


class DesktopPlanTests(unittest.TestCase):
    def setUp(self):
        self.cancel = threading.Event()
        self.windows = [dict(app=f'app{i}', title=f'Window {i}', hwnd=i, pid=i, start=1)
                        for i in range(2)]
        self.snap = dict(windows=self.windows, selected=None, elements=[], image=None)
        self.steps = [dict(verb='maximize', window=0), dict(verb='press', window=1, control='Test')]

    def test_validate_entire_plan_before_execution(self):
        for bad in [dict(verb='unknown', window=0), dict(verb='press', window=7, control='x'),
                    dict(verb='open_url', url='file:///example'), dict(verb='open_url', url='javascript:test')]:
            with self.assertRaises(ValueError):
                desktop.parse(json.dumps(dict(answer='ok', actions=self.steps + [bad])), self.snap)

    @patch('desktop_plan.webbrowser.open_new_tab', return_value=True)
    def test_stop_cancels_remaining_steps(self, open_tab):
        steps = [dict(verb='open_url', url='https://example.org/' + str(n)) for n in range(3)]
        open_tab.side_effect = lambda url: self.cancel.set() or True
        with self.assertRaises(InterruptedError):
            desktop.execute(steps, self.snap, self.cancel, Mock())
        open_tab.assert_called_once_with(steps[0]['url'])

    @patch('desktop_plan.bridge.input_tick', return_value=123)
    @patch('desktop_plan.bridge.freefall')
    def test_two_windows_one_plan(self, helper, tick):
        helper.side_effect = [self.windows[0], SNAP | dict(rect=[]), 'maximize',
                              self.windows[1], SNAP | dict(rect=[]), 'ax-press']
        progress = Mock()
        count = desktop.execute(self.steps, self.snap, self.cancel, progress)
        self.assertEqual(count, 2)
        self.assertEqual(progress.call_count, 2)
        actions = [c.kwargs for c in helper.call_args_list if c.args[0] == 'act']
        self.assertEqual([(a['hwnd'], a['verb']) for a in actions], [(0, 'maximize'), (1, 'press')])

    @patch('desktop_plan.bridge.freefall')
    def test_changed_window_stops_sequence(self, helper):
        helper.return_value = dict(self.windows[0], start=2)
        with self.assertRaisesRegex(ValueError, 'step 1 of 2'):
            desktop.execute(self.steps, self.snap, self.cancel, Mock())
        helper.assert_called_once()

    @patch('assistant_api.complete')
    def test_one_decision_review_for_whole_plan(self, complete):
        complete.side_effect = [DecisionTests.proceed, json.dumps(dict(answer='ok', actions=self.steps)),
                                '{"decision":"allow","reason":"requested"}']
        _, actions, _ = api.plan('https://example.org/v1', 'planner', 'judge', '',
                                 'two steps', None, [], lambda: self.snap, self.cancel)
        self.assertEqual(len(actions), 2)
        self.assertEqual(complete.call_count, 3)
        review = json.loads(complete.call_args.args[3][1]['content'])
        self.assertEqual(len(review['steps']), 2)


if __name__ == '__main__':
    unittest.main()
