"""On-demand assistant with one approval per desktop plan."""
import json
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk
import desktop_plan as desktop
from pathlib import Path

import assistant_api as api
import agent_bridge as bridge
from native import pressed

BG, CARD, FIELD = '#0b131e', '#142131', '#24374e'
INK, MUTED, MINT = '#f3f7fa', '#a1b5c8', '#64e6c1'


class Assistant:
    def __init__(self, root, folder, reset_gestures=None):
        self.root = root
        self.reset_gestures = reset_gestures
        self.window = None
        self.config = folder / 'assistant.json'
        self.queue = queue.SimpleQueue()
        self.token = None
        self.target = self.pending = None
        self.held = set()
        self.acting = False
        self.last_escape = -10
        self.live_active = False

    def show(self):
        if self.window:
            self.window.deiconify()
            self.window.lift()
            return
        try:
            settings = json.loads(self.config.read_text('utf8'))
            if not isinstance(settings, dict):
                settings = {}
        except (ValueError, OSError):
            settings = {}
        w = self.window = tk.Toplevel(self.root, bg=BG)
        w.title('Air Desk  |  Assistant')
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.columnconfigure(0, weight=1)
        w.rowconfigure(5, weight=1)
        w.geometry(f'660x{min(730, w.winfo_screenheight()-90)}')
        self.url = tk.StringVar(value=settings.get('base', 'http://127.0.0.1:11434/v1'))
        self.model = tk.StringVar(value=settings.get('model', ''))
        self.decision = tk.StringVar(value=settings.get('decision_model', ''))
        self.key = tk.StringVar()
        self.model_fields = []
        self.url.trace_add('write', self.endpoint_changed)
        self.share = tk.BooleanVar(value=True)
        self.image = tk.BooleanVar()
        self.live = tk.BooleanVar()
        self.target_label = tk.StringVar(value='Ctrl+Shift+F8 points at a specific app (optional)')
        self.info = tk.StringVar(value='Ready  ·  Double Esc stops the current request')

        def row(n, color=BG):
            f = tk.Frame(w, bg=color)
            f.grid(row=n, column=0, sticky='nsew', padx=18, pady=5)
            return f

        def label(parent, title, size=10, color=MUTED):
            return tk.Label(parent, text=title, bg=parent['bg'], fg=color,
                            font=('Segoe UI', size), anchor='w')

        def button(parent, title, cmd, primary=False):
            return tk.Button(parent, text=title, command=cmd, relief='flat', bd=0,
                             bg=MINT if primary else FIELD, fg=BG if primary else INK,
                             padx=12, pady=7, font=('Segoe UI', 10, 'bold'), cursor='hand2')

        header = row(0)
        label(header, 'Assistant', 17, INK).pack(side='left')
        button(header, 'Load models', self.load_models).pack(side='right', padx=8)
        label(header, 'Freefall  /  Windows', 10, MINT).pack(side='right')
        form = row(1, CARD)
        form.columnconfigure(1, weight=1)
        for i, (name, var) in enumerate([('API base URL', self.url), ('Planning model', self.model),
                                         ('Decision model  ·  optional', self.decision),
                                         ('API key  ·  optional', self.key)]):
            label(form, name).grid(row=i, column=0, sticky='w', padx=10, pady=4)
            if var is self.model or var is self.decision:
                field = ttk.Combobox(form, textvariable=var, font=('Segoe UI', 10))
                self.model_fields.append(field)
            else:
                field = tk.Entry(form, textvariable=var, bg=FIELD, fg=INK, insertbackground=INK,
                                 relief='flat', show='*' if var is self.key else '', font=('Segoe UI', 10))
            field.grid(row=i, column=1, sticky='ew', padx=10, pady=4, ipady=2)
        label(form, 'Leave the decision model blank for single-model use. Both share the URL and key.', 9).grid(
            row=4, columnspan=2, sticky='w', padx=10, pady=(0, 6))
        scope = row(2)
        button(scope, 'Clear pointer', self.clear).pack(side='right')
        for caption, var in [('Share visible window titles across the desktop', self.share),
                             ('Include one screenshot of all monitors in a plan', self.image),
                             ('Live control: Send runs actions and shares all screens each step', self.live)]:
            tk.Checkbutton(scope, text=caption, variable=var, bg=BG, selectcolor=FIELD,
                           fg=INK, activebackground=BG, activeforeground=INK,
                           command=self.scope_changed).pack(anchor='w')
        tk.Label(scope, textvariable=self.target_label, bg=BG, fg=MINT, anchor='w',
                 font=('Segoe UI', 10), width=52).pack(anchor='w')
        self.prompt = tk.Text(w, height=3, width=48, wrap='word', bg=FIELD, fg=INK,
                              insertbackground=INK, relief='flat', padx=10, pady=8,
                              font=('Segoe UI', 11), undo=True)
        self.prompt.grid(row=3, column=0, sticky='ew', padx=18)
        self.prompt.bind('<Control-Return>', lambda e: self.send() or 'break')
        controls = row(4)
        button(controls, 'Dictate', self.voice).pack(side='left')
        button(controls, 'Stop', self.stop).pack(side='left', padx=8)
        button(controls, 'Send', self.send, True).pack(side='right')
        out = row(5, CARD)
        scroll = tk.Scrollbar(out)
        scroll.pack(side='right', fill='y')
        self.out = tk.Text(out, height=6, width=48, bg=CARD, fg=INK, relief='flat',
                           padx=10, pady=10, font=('Segoe UI', 10), wrap='word',
                           yscrollcommand=scroll.set, state='disabled')
        self.out.pack(fill='both', expand=True)
        scroll.config(command=self.out.yview)
        bottom = row(6)
        self.approve = button(bottom, 'Go', self.review, True)
        self.approve.pack(side='right')
        self.approve.config(state='disabled')
        tk.Label(bottom, textvariable=self.info, fg=MINT, bg=BG, wraplength=420,
                 font=('Segoe UI', 10), justify='left').pack(side='left')
        self.write('Live control needs a vision model. Send hides this panel and runs up to 16 actions. '
                   'Double Esc stops. Use only with a trusted endpoint.\n\n'
                   'Describe the whole task. Send shares the checked desktop context with your endpoint. '
                   'Pointing also includes that window’s accessible controls and field values. '
                   'A screenshot can include private content.\n\n'
                   'Review the numbered plan and press Go once to run it. Stop or double Escape cancels the remaining steps.')
        self.prompt.focus_set()
        self.held.clear()
        self.last_escape = -10

    def endpoint_changed(self, *_):
        self.key.set('')
        for field in self.model_fields:
            field.configure(values=())

    def load_models(self):
        if self.token or self.pending:
            self.info.set('Finish or stop the current request first.')
            return
        base, key = self.url.get().strip(), self.key.get().strip()

        def fetch(cancel):
            planners = api.models(base, key, cancel)
            if api.native_decisions(base):
                return planners, api.models(base, key, cancel, decisions=True)
            return planners, planners

        def loaded(catalogs):
            if (base, key) != (self.url.get().strip(), self.key.get().strip()):
                self.info.set('Settings changed. Load models again.')
                return
            for field, ids in zip(self.model_fields, catalogs):
                field.configure(values=ids)
            missing = [name for name, field, ids in zip(('Planner', 'Decision model'), self.model_fields, catalogs)
                       if field.get().strip() and field.get().strip() not in ids]
            summary = (f'{len(catalogs[0])} planners and {len(catalogs[1])} decision models'
                       if api.native_decisions(base) else f'{len(catalogs[0])} model IDs available')
            self.info.set(', '.join(missing) + ' not listed. Pick an ID from the dropdown.'
                          if missing else summary)

        self.start('Loading model IDs…', fetch, loaded)

    def write(self, text):
        self.out.config(state='normal')
        self.out.delete('1.0', 'end')
        self.out.insert('end', text)
        self.out.config(state='disabled')

    def close(self):
        if self.window:
            self.clear()
            self.key.set('')
            self.window.destroy()
            self.window = None

    def restore_live(self):
        if self.live_active:
            self.live_active = False
            self.window.deiconify()
            self.window.lift()

    def cancel_task(self):
        self.restore_live()
        self.acting = False
        if self.token:
            self.token.set()
        self.token = self.pending = None
        self.approve.config(state='disabled')

    def stop(self):
        running = self.acting
        self.cancel_task()
        self.info.set('Plan stopped  ·  Remaining steps cancelled' if running else 'Cancelled')

    def clear(self):
        self.cancel_task()
        self.target = None
        self.target_label.set('Ctrl+Shift+F8 points at a specific app (optional)')
        self.info.set('Ready')

    def scope_changed(self):
        if not self.share.get():
            self.clear()
        elif self.pending or self.token:
            self.stop()

    def start(self, status, task, done, *, acting=False):
        self.cancel_task()
        if acting and self.reset_gestures:
            self.reset_gestures()
        self.acting = acting
        token = self.token = threading.Event()
        self.info.set(status)

        def worker():
            try:
                result = task(token)
                error = None
            except Exception as exc:
                result = None
                error = str(exc)[:500] if isinstance(exc, ValueError) else 'Local operation failed. Check your installation.'
            self.queue.put((token, done, result, error))
        threading.Thread(target=worker, daemon=True).start()

    def tick(self):
        if not self.window:
            return
        keys = {k for k in (27, 119) if pressed(k)}
        new = keys - self.held
        self.held = keys
        if 27 in new:
            now = time.monotonic()
            if now - self.last_escape < .65:
                self.stop()
            self.last_escape = now
        if 119 in new and pressed(17) and pressed(16):
            self.pick()
        while not self.queue.empty():
            token, done, result, error = self.queue.get()
            if token is self.token and not token.is_set():
                if done is None:
                    self.info.set(result)
                    continue
                self.restore_live()
                self.token = None
                self.acting = False
                if error:
                    self.info.set('Could not complete request')
                    self.write(error)
                else:
                    done(result)

    def pick(self):
        self.clear()
        try:
            hwnd, self.point = bridge.pointed()
        except ValueError as exc:
            self.info.set(str(exc))
            return

        def selected(target):
            self.target = target
            self.target_label.set('Sharing controls  ·  ' + target['app'] + '  ·  ' + target['title'][:20])
            self.share.set(True)
            self.info.set('Selected  ·  Nothing shared yet')
            self.show()
            self.prompt.focus_force()
        self.start('Selecting app…', lambda c: bridge.freefall('pick', c, hwnd=hwnd), selected)

    def voice(self):
        if self.token:
            return
        def heard(text):
            self.prompt.insert('insert', text)
            self.info.set('Review the transcript before sending')
        self.start('Listening once…', bridge.dictate, heard)

    def send(self):
        if self.token:
            return
        if self.pending:
            self.stop()
        prompt = self.prompt.get('1.0', 'end-1c').strip()
        base, model, key = self.url.get().strip(), self.model.get().strip(), self.key.get().strip()
        decision = self.decision.get().strip()
        target, image, share = self.target, self.image.get(), self.share.get()
        point = getattr(self, 'point', None)
        if not prompt or not model:
            self.info.set('Enter a model ID and a request.')
            return
        try:
            api.endpoint(base)
            self.config.parent.mkdir(parents=True, exist_ok=True)
            self.config.write_text(json.dumps(dict(base=base, model=model, decision_model=decision)), 'utf8')
        except (ValueError, OSError) as exc:
            self.info.set(str(exc)[:120])
            return
        if self.live.get():
            if target:
                self.info.set('Clear pointer first. Live control works across the entire desktop.')
                return
            def operate(cancel):
                import live_control
                def progress(message):
                    self.queue.put((cancel,None,message + '  |  Double Esc stops',None))
                return live_control.run(base,model,decision,key,prompt,share,cancel,progress)
            def finished(summary):
                self.write(summary)
                self.info.set('Live session ended')
            self.start('Live control  |  Double Esc stops',operate,finished,acting=True)
            self.live_active = True
            self.window.withdraw()
            return

        def ask(cancel):
            def inspect():
                return desktop.observe(cancel, share, target, point, image)
            return api.plan(base, model, decision, key, prompt, target, [], inspect, cancel)

        def received(result):
            answer, steps, snap = result
            if steps:
                lines = [f'{i}. {desktop.describe(step, snap)}' for i, step in enumerate(steps, 1)]
                plan = '\n\n'.join(lines)
                self.write(plan + '\n\n' + answer)
                self.pending = (steps, snap, prompt, plan)
                self.approve.config(state='normal')
                self.info.set(f'{len(steps)} planned  ·  Go runs the full plan')
            else:
                self.write(answer)
                self.info.set('Response received')
        self.start('Planning desktop task…', ask, received)

    def review(self):
        if not self.pending or self.token:
            return
        steps, snap, prompt, plan = self.pending
        if prompt != self.prompt.get('1.0', 'end-1c').strip():
            self.stop()
            self.info.set('Request changed. Press Send for a new plan.')
            return

        def execute(cancel):
            def progress(i, total):
                self.queue.put((cancel, None, f'Running step {i} of {total}  ·  Double Esc stops', None))
            return desktop.execute(steps, snap, cancel, progress)

        def completed(count):
            self.info.set(f'Finished  ·  {count} of {count} steps dispatched')
            self.write(plan)

        self.start('Running plan…', execute, completed, acting=True)
