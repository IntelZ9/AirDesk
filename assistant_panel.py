"""On-demand assistant with one approval per desktop plan."""
import json
import queue
import voice_call as voice
import offline_voice
from pointer_feedback import Feedback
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
        self.feedback = Feedback(root)
        self.listener = voice.Listener()
        self.engine = offline_voice.Engine()
        self.mic = tk.StringVar(root,value='Voice off')
        self.armed = False
        self.camera_widgets = ()
        self.camera_visible = True
        self.hidden_root = False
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

    def camera(self):
        if self.live_active:
            return
        if self.window:
            self.window.pack_forget()
        for widget,opts in self.camera_widgets:
            widget.pack(**opts)
        self.camera_visible = True
        self.root.title('Air Desk  /  Camera settings')

    def display(self):
        for widget,_ in self.camera_widgets:
            widget.pack_forget()
        self.window.pack(fill='both',expand=True,padx=12,pady=(0,12))
        self.camera_visible = False

    def new_task(self):
        self.show()
        if not self.token:
            self.view('task')

    def view(self, mode):
        if self.token:
            return
        if self.pending:
            self.stop()
        self.page = mode
        for widget in self.pages:
            widget.grid_remove()
        for widget in self.views[mode]:
            widget.grid()
        self.root.title('AirDesk  /  '+mode.title())
        self.display()
        self.window.rowconfigure(5,minsize=0 if mode=='settings' else 135)
        if mode=='plan':
            self.approve.pack(side='right')
        else:
            self.approve.pack_forget()
        self.action.configure(text='Run task' if mode=='task' else 'Plan')
        self.subtitle.configure(text={'task':'Any monitor may be shared    /    Double Esc stops',
                                      'settings':'Choose a vision model for desktop tasks',
                                      'plan':'Review the steps before pressing Go'}[mode])
        for name,tab in self.tabs.items():
            tab.config(bg='#b79aff' if name==mode else FIELD,fg=BG if name==mode else INK)
        if mode!='settings':
            self.prompt.focus_set()

    def persist(self):
        base = self.url.get().strip()
        api.endpoint(base)
        phrase = ' '.join(self.phrase.get().split())
        model = self.model.get().strip()
        if self.enabled.get() and (not model or not 2<=len(phrase)<=60):
            raise ValueError('Enter your planning model and a wake phrase of 2 to 60 characters.')
        voice.save(self.config,base,model,self.decision.get().strip(),self.share.get(),
                   self.key.get().strip(),phrase,self.enabled.get(),self.language.get(),self.replies.get())
        if not self.enabled.get():
            self.engine.stop()
        self.armed = self.enabled.get()
        self.saved_phrase = phrase
        self.listener.stop()
        self.mic.set('Starting mic' if self.armed else 'Voice off')

    def save_settings(self):
        try:
            self.persist()
        except (ValueError,OSError) as exc:
            self.info.set(str(exc)[:120])
            return
        self.info.set('Settings saved. Keys protected by Windows.')
        self.view('task')

    def voice_tick(self):
        if not self.armed:
            return
        if self.token or self.pending or (not self.camera_visible and self.page!='task'):
            self.listener.stop()
            self.mic.set('Voice busy' if self.token else 'Voice paused')
            return
        event = self.listener.poll(self.saved_phrase)
        if event=='error':
            self.armed = False
            self.mic.set('Mic unavailable')
            self.info.set('Check microphone access and your Windows desktop speech language.')
        elif event=='starting':
            try:
                self.engine.start()
            except (ValueError,OSError):
                self.listener.stop()
                self.armed=False
                self.mic.set('Check voice pack')
                return
            self.mic.set('Starting mic')
        elif event=='ready':
            self.mic.set('Mic on')
        elif event=='wake':
            self.mic.set('Voice call')
            self.send(spoken=True)

    def show(self):
        if self.window:
            if self.live_active:
                return
            self.view("settings")
            return
        try:
            settings = json.loads(self.config.read_text('utf8'))
            if not isinstance(settings, dict):
                settings = {}
        except (ValueError, OSError):
            settings = {}
        w = self.window = tk.Frame(self.root,bg=BG)
        w.columnconfigure(0,weight=1)
        w.rowconfigure(5,weight=1)
        self.url = tk.StringVar(value=settings.get('base', 'http://127.0.0.1:11434/v1'))
        self.model = tk.StringVar(value=settings.get('model', ''))
        self.decision = tk.StringVar(value=settings.get('decision_model', ''))
        self.key = tk.StringVar()
        self.language = tk.StringVar(value=settings.get('voice_language','Auto'))
        self.replies = tk.BooleanVar(value=settings.get('spoken_replies',True))
        self.saved_phrase = settings.get('phrase','Hey AirDesk')
        self.phrase = tk.StringVar(value=self.saved_phrase)
        self.enabled = tk.BooleanVar(value=settings.get('voice',False))
        key_error = False
        try:
            self.key.set(voice.protect(settings.get('key_dpapi'),'planner/'+self.url.get(),True))
        except (ValueError,TypeError):
            key_error = True
            self.enabled.set(False)
        self.armed = bool(self.enabled.get() and self.saved_phrase and self.model.get())
        self.model_fields = []
        self.url.trace_add('write', self.endpoint_changed)
        self.share = tk.BooleanVar(value=settings.get("share",True))
        self.image = tk.BooleanVar()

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
        label(header,'Assistant',14,'#c7afff').pack(side='left',padx=(0,22))
        self.tabs = {}
        for mode,caption in [('task','New task'),('plan','Plan'),('settings','Settings')]:
            tab = button(header,caption,lambda m=mode:self.view(m))
            tab.pack(side='left',padx=3)
            self.tabs[mode] = tab
        self.subtitle = label(w,'',10,'#c7afff')
        self.subtitle.grid(row=1,column=0,sticky='nw',padx=20)
        header.grid_configure(pady=(15,10))
        form = row(2, CARD)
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
        label(form,'Voice language').grid(row=4,column=0,sticky='w',padx=10,pady=4)
        ttk.Combobox(form,textvariable=self.language,values=('Auto','English','Italian'),state='readonly',
                     font=('Segoe UI',10)).grid(row=4,column=1,sticky='ew',padx=10,pady=4)
        label(form,'Wake phrase').grid(row=5,column=0,sticky='w',padx=10,pady=4)
        tk.Entry(form,textvariable=self.phrase,bg=FIELD,fg=INK,insertbackground=INK,relief='flat',
                 font=('Segoe UI',10)).grid(row=5,column=1,sticky='ew',padx=10,pady=4,ipady=2)
        opts = tk.Frame(form,bg=CARD)
        opts.grid(row=6,columnspan=2,sticky='w',padx=8)
        for caption,var in [('Enable wake phrase',self.enabled),('Spoken replies',self.replies),('Share window titles',self.share)]:
            tk.Checkbutton(opts,text=caption,variable=var,command=self.scope_changed,bg=CARD,fg=INK,
                           activebackground=CARD,activeforeground=INK,selectcolor=FIELD).pack(side='left')
        label(form,'Whisper and Piper run locally. Your planner receives the transcript and screen context.',9).grid(
            row=7,columnspan=2,sticky='w',padx=10)
        button(form,'Load models',self.load_models).grid(row=8,column=0,pady=8)
        button(form,'Save settings',self.save_settings,True).grid(row=8,column=1,sticky='e',padx=12)
        scope = row(2)
        button(scope, 'Clear pointer', self.clear).pack(side='right')
        for caption, var in [('Share visible window titles',self.share),
                             ('Include a screenshot in the plan',self.image)]:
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
        self.action = button(controls,'Run task',self.send,True)
        self.action.config(bg='#bc9aff',activebackground='#d4c2ff')
        self.action.pack(side='right')
        label(controls,'Ctrl + Enter',9).pack(side='right',padx=10)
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
        self.pages = [form,scope,self.prompt,controls,out]
        self.views = dict(settings=[form],task=[self.prompt,controls,out],plan=[scope,self.prompt,controls,out])
        self.write('What would you like to do?\n\nDescribe the result you want. AirDesk will work on your desktop and check each step. Run task shares one screen or detail at a time. The model can view any monitor.')
        self.view('settings')
        def edited(*args):
            if self.armed:
                self.armed = False
                self.listener.stop()
                self.mic.set('Save voice settings')
        for var in (self.language,self.url,self.key,self.model,self.decision,self.enabled,self.phrase):
            var.trace_add('write',edited)
        if key_error:
            self.info.set('Windows could not unlock the saved keys. Enter and save them again.')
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

    def dismiss(self):
        self.stop()
        self.camera()

    def close(self):
        self.listener.stop()
        self.engine.stop()
        self.armed = False
        if self.window:
            self.clear()
            self.feedback.close()
            self.key.set('')
            self.window.destroy()
            self.window = None

    def restore_live(self):
        if self.live_active:
            self.live_active = False
            if self.hidden_root:
                self.root.deiconify()
                self.hidden_root = False

    def cancel_task(self):
        if self.live_active:
            self.feedback.finish('Task cancelled',True)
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
        self.voice_tick()
        keys = {k for k in (27, 119) if pressed(k)}
        new = keys - self.held
        self.held = keys
        if 27 in new:
            now = time.monotonic()
            if now - self.last_escape < .65:
                self.stop()
            self.last_escape = now
        if not self.camera_visible and self.page=='plan' and not self.token and 119 in new and pressed(17) and pressed(16):
            self.pick()
        while not self.queue.empty():
            token, done, result, error = self.queue.get()
            if token is self.token and not token.is_set():
                if done is None:
                    if self.live_active:
                        self.feedback.update(result)
                    self.info.set(result)
                    continue
                if self.live_active:
                    self.feedback.finish(error or result,bool(error or str(result).startswith('Decision model')))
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
            self.display()
            self.prompt.focus_force()
        self.start('Selecting app…', lambda c: bridge.freefall('pick', c, hwnd=hwnd), selected)

    def voice(self):
        if self.token:
            return
        def heard(text):
            self.prompt.insert('insert', text)
            self.info.set('Review the transcript before sending')
        self.start('Listening once…', bridge.dictate, heard)

    def send(self,spoken=False):
        if self.token or (not spoken and self.page=='settings'):
            return
        if self.pending:
            self.stop()
        prompt = self.prompt.get('1.0', 'end-1c').strip()
        base, model, key = self.url.get().strip(), self.model.get().strip(), self.key.get().strip()
        decision = self.decision.get().strip()
        target, image, share = self.target, self.image.get(), self.share.get()
        point = getattr(self, 'point', None)
        if (not prompt and not spoken) or not model:
            if not model:
                self.view('settings')
            self.info.set('Enter a model ID and a request.')
            return
        try:
            api.endpoint(base)
            if not spoken:
                self.persist()
        except (ValueError, OSError) as exc:
            self.info.set(str(exc)[:120])
            return
        if spoken or self.page=='task':
            language,replies = self.language.get(),self.replies.get()
            self.listener.stop()
            self.target = None
            self.target_label.set('Ctrl+Shift+F8 points at a specific app (optional)')
            def operate(cancel):
                import live_control
                def progress(message):
                    self.queue.put((cancel,None,message,None))
                request = prompt
                if spoken:
                    request,lang = self.engine.call(cancel,progress,op='listen',language=language)
                if cancel.is_set():
                    raise InterruptedError
                if spoken:
                    progress('Heard: '+request)
                try:
                    answer = live_control.run(base,model,decision,key,request,share,cancel,progress)
                except ValueError:
                    if spoken and replies and not cancel.is_set():
                        try:
                            self.engine.call(cancel,progress,op='speak',language=lang,
                                text='Controlla AirDesk.' if lang=='Italian' else 'Task stopped. Check AirDesk.')
                        except ValueError:
                            pass
                    raise
                if spoken and replies and not cancel.is_set():
                    progress(answer)
                    try:
                        self.engine.call(cancel,progress,op='speak',language=lang,text=offline_voice.summary(answer,lang))
                    except ValueError as exc:
                        return answer+'\nVoice playback failed. '+str(exc)
                return answer
            def finished(summary):
                self.write(summary)
                self.info.set('Task stopped' if summary.startswith('Decision model') else 'Session ended')
            self.hidden_root = self.root.state()=='normal'
            if self.hidden_root:
                self.root.withdraw()
            try:
                self.feedback.begin()
                if spoken:
                    self.feedback.update('Starting local Whisper')
                self.start('Live control  |  Double Esc stops',operate,finished,acting=True)
                self.live_active = True
            except Exception as exc:
                self.feedback.close()
                self.live_active = True
                self.restore_live()
                self.write(str(exc))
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
