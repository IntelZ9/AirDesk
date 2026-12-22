from native import Attention, Tracker, Engine
from assistant_panel import Assistant
import shortcut, json
import tkinter as tk
from tkinter import ttk
import queue, threading, time
from PIL import Image,ImageTk,ImageDraw
import pystray

engine=Engine()
root=tk.Tk()
root.title('Air Desk')
root.configure(bg='#112233')
root.resizable(False,False)
events=queue.SimpleQueue()
stop=threading.Event()
worker=None
live=False
preview=threading.Event()
preview.set()
root.bind('<Map>',lambda event: preview.set() if event.widget is root else None)
root.bind('<Unmap>',lambda event: preview.clear() if event.widget is root else None)
lastframe=0
def camera(index):
    cap=face=reader=None
    finished=threading.Event()
    attention=Attention()
    lock=Tracker()
    try:
        import cv2, mediapipe as mp
        cap=cv2.VideoCapture(index,cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap.release()
            cap=cv2.VideoCapture(index)
        cap.set(3,640)
        cap.set(4,360)
        with mp.solutions.hands.Hands(model_complexity=0,max_num_hands=2,min_detection_confidence=.7,min_tracking_confidence=.65) as model:
            # Drain the camera continuously so inference sees the newest frame.
            frames=queue.Queue(maxsize=1)
            def capture_latest():
                try:
                    while not stop.is_set() and not finished.is_set():
                        ok,frame=cap.read()
                        stamp=time.monotonic()
                        try: frames.get_nowait()
                        except queue.Empty: pass
                        frames.put_nowait((stamp,frame if ok else None))
                        if not ok: break
                finally:
                    cap.release()
            reader=threading.Thread(target=capture_latest,daemon=True)
            reader.start()
            while not stop.is_set():
                try: stamp,frame=frames.get(timeout=.25)
                except queue.Empty:
                    if not reader.is_alive(): raise RuntimeError('Camera disconnected')
                    continue
                if frame is None: raise RuntimeError('Camera unavailable. Try another number or close other camera apps.')
                rgb=cv2.cvtColor(cv2.flip(frame,1),cv2.COLOR_BGR2RGB)
                gated=gate.is_set()
                allowed=True
                if gated:
                    if face is None:
                        face=mp.solutions.face_mesh.FaceMesh(max_num_faces=1,min_detection_confidence=.6)
                    allowed=attention.check(face.process(rgb).multi_face_landmarks,rgb.shape[1],rgb.shape[0])
                elif face is not None:
                    face.close()
                    face=None
                    attention=Attention()
                selected=None
                if allowed:
                    result=model.process(rgb)
                    hands=result.multi_hand_landmarks or []
                    sides=[item.classification[0].label for item in result.multi_handedness or []]
                    if lock is None: lock=Tracker()
                    selected,mask=lock.select(hands,sides,rgb.shape[1]/rgb.shape[0],stamp,engine.flags)
                else:
                    lock=None
                if events.empty():
                    im=None
                    if preview.is_set():
                        if allowed:
                            for i,hand in enumerate(hands):
                                if mask & (1 << i):
                                    mp.solutions.drawing_utils.draw_landmarks(rgb,hand,mp.solutions.hands.HAND_CONNECTIONS)
                        im=Image.fromarray(rgb)
                        im.thumbnail((512,288))
                    events.put(('frame',(im,selected,stamp,allowed,gated)))

    except Exception as exc: events.put(('error',str(exc)))
    finally:
        finished.set()
        if reader is not None: reader.join(timeout=1)
        elif cap is not None: cap.release()
        if face is not None: face.close()
        events.put(('end',None))

import os,sys
from pathlib import Path
BG='#0b131e'
CARD='#142131'
INK='#f3f7fa'
MUTED='#a1b5c8'
MINT='#64e6c1'
BLUE='#24374e'
ASSET=Path(__file__).with_name('air.ico')
base=Path(sys.executable if getattr(sys,'frozen',False) else __file__).parent
testing='--self-test' in sys.argv
folder=Path(os.environ.get('LOCALAPPDATA',base))/'Air Desk'
if testing: folder=Path.cwd()/'test-profile'
config=folder/'settings.json'
shortcut.FILE=base/'shortcut.json'
try:
    prefs=json.loads(config.read_text())
    if not isinstance(prefs,dict): prefs={}
except (ValueError,OSError): prefs={}
def setting(k,default,lo,hi):
    n=prefs.get(k)
    return n if isinstance(n,(float,int)) and lo<=n<=hi else default
keys=shortcut.read()
try:
    saved=tuple(prefs['keys'])
    if saved and saved[-1] in shortcut.NAMES and saved[-1] not in shortcut.MODS and all(k in shortcut.MODS for k in saved[:-1]): keys=saved
except (KeyError,TypeError): pass
root.configure(bg=BG)
root.iconbitmap(str(ASSET))
root.tk.call('tk','scaling',min(1.55,root.winfo_fpixels('1i')/72))
def panel(parent,color=CARD,**opts):
    return tk.Frame(parent,bg=color,**opts)
def text(parent,s,size=10,color=INK,bold=False,**opts):
    return tk.Label(parent,text=s,font=('Segoe UI',size,'bold' if bold else 'normal'),fg=color,bg=parent['bg'],anchor='w',**opts)
def button(parent,s,cmd,primary=False):
    return tk.Button(parent,text=s,command=cmd,bg=MINT if primary else BLUE,fg=BG if primary else INK,activebackground='#91f4d8' if primary else '#314c67',activeforeground=BG if primary else INK,relief='flat',bd=0,padx=15,pady=8,cursor='hand2',font=('Segoe UI',10,'bold'),disabledforeground='#7791a5')
top=panel(root,BG)
top.pack(fill='x',padx=24,pady=(16,14))
logo=ImageTk.PhotoImage(Image.open(ASSET).resize((38,38)))
tk.Label(top,image=logo,bg=BG).pack(side='left',padx=(0,10))
text(top,'Air Desk',18,INK,True).pack(side='left')
button(top,'Hide to tray',root.withdraw).pack(side='right')
assistant=Assistant(root,folder,reset_gestures=engine.reset)
button(top,'Camera settings',assistant.camera).pack(side='right',padx=6)
button(top,'Assistant',assistant.show).pack(side='right',padx=(0,6))
task=button(top,'New task',assistant.new_task,True)
task.config(bg='#bd9aff',activebackground='#d4bfff')
task.pack(side='right')
title=text(top,'●  Camera off',10,MUTED,True)
title.pack(side='right',padx=10)
tk.Label(top,textvariable=assistant.mic,bg=BG,fg='#c7afff',font=('Segoe UI',9,'bold')).pack(side='right',padx=6)
body=panel(root,BG)
body.pack(fill='both',padx=24)
left=panel(body)
left.pack(side='left',fill='y',padx=(0,14))
right=panel(body,padx=20,pady=15)
right.pack(side='left',fill='both',expand=True)
canvas=tk.Canvas(left,width=512,height=288,highlightthickness=0,bg='#08111b')
canvas.pack()
canvas.create_rectangle(229,105,267,130,outline=MINT,width=2)
canvas.create_polygon(267,113,282,105,282,130,267,122,fill='',outline=MINT,width=2)
canvas.create_text(256,160,text='Camera preview',fill=INK,font=('Segoe UI',14,'bold'))
canvas.create_text(256,187,text='Starting the camera enables live gestures',fill=MUTED,font=('Segoe UI',10))
picture=canvas.create_image(256,144)
status=text(left,'Ready to start',11,MINT,True,wraplength=480,justify='left')
status.pack(fill='x',padx=17,pady=(12,5))
row=panel(left)
row.pack(fill='x',padx=17,pady=(5,16))
text(row,'Camera',10,MUTED).pack(side='left',padx=(0,7))
style=ttk.Style()
style.theme_use('clam')
style.configure('TCombobox',fieldbackground=BLUE,background=BLUE,arrowcolor=MINT,foreground=INK,bordercolor=BLUE,padding=5)
style.map('TCombobox',fieldbackground=[('readonly',BLUE)],foreground=[('readonly',INK)])
index=ttk.Combobox(row,values=list(range(6)),width=3,state='readonly')
index.current(int(setting('camera',0,0,5)))
index.pack(side='left')
speed=tk.DoubleVar(value=setting('scroll',1,.4,2))
gain=tk.DoubleVar(value=setting('pointer',1.15,.45,2.4))
distance=tk.DoubleVar(value=setting('distance',.16,.09,.30))
mapping=False
gate=threading.Event()
facing=tk.BooleanVar(value=prefs.get('facing') is True)
if facing.get(): gate.set()
savejob=None
def save():
    global savejob
    if savejob: root.after_cancel(savejob)
    savejob=None
    data=dict(camera=index.current(),scroll=speed.get(),pointer=gain.get(),distance=distance.get(),keys=keys,facing=facing.get())
    try:
        folder.mkdir(parents=True,exist_ok=True)
        tmp=config.with_suffix('.tmp')
        tmp.write_text(json.dumps(data,indent=2))
        tmp.replace(config)
        savedlabel.config(text='Settings saved',fg=MUTED)
    except OSError:
        assistant.log_error('Camera','Could not save settings')
        savedlabel.config(text='Could not save settings',fg='#ff9d89')
def changed(*args):
    global savejob
    if savejob: root.after_cancel(savejob)
    savedlabel.config(text='Saving…')
    savejob=root.after(300,save)
def reset():
    gain.set(1.15)
    speed.set(1)
    distance.set(.16)
head=panel(right)
head.pack(fill='x')
text(head,'Motion',14,INK,True).pack(side='left')
button(head,'Reset sliders',reset).pack(side='right')
for name,var,lo,hi in [('Pointer speed',gain,.45,2.4),('Scroll speed',speed,.4,2),('Swipe distance',distance,.09,.30)]:
    bar=panel(right)
    bar.pack(fill='x',pady=(11,1))
    text(bar,name,10,INK,True).pack(side='left')
    value=text(bar,'',10,MINT,True)
    value.pack(side='right')
    def update_value(*_,v=var,out=value):
        out.config(text=f'{v.get():.0%}' if v is distance else f'{v.get():.2f}×')
    var.trace_add('write',update_value)
    update_value()
    tk.Scale(right,from_=lo,to=hi,resolution=.01,variable=var,length=284,orient='horizontal',showvalue=False,highlightthickness=0,bd=0,sliderrelief='flat',sliderlength=19,width=11,troughcolor='#344961',bg=MINT,activebackground='#b5ffe9').pack(fill='x',pady=6)
panel(right,BLUE,height=1).pack(fill='x',pady=13)
text(right,'Pause / resume shortcut',10,MUTED).pack(anchor='w')
def mode(on):
    global live
    engine.reset()
    live=on
    title.config(fg=MINT if on else '#ffcf80',text='●  '+('LIVE' if on else 'Paused'))
    toggle.config(text='Pause' if on else 'Resume')
    tray.title='Air Desk | '+('Live' if on else 'Paused')
def switch():
    if mapping: return
    if worker and not stop.is_set() and time.monotonic()-lastframe<.5: mode(not live)
def power():
    global worker,lastframe
    if worker:
        mode(False)
        stop.set()
        powerbtn.config(state='disabled')
        return
    stop.clear()
    lastframe=0
    title.config(text='●  Starting camera',fg=MUTED)
    status.config(text='Opening camera…')
    index.config(state='disabled')
    powerbtn.config(text='Stop camera')
    worker=threading.Thread(target=camera,args=(int(index.get()),),daemon=True)
    worker.start()
powerbtn=button(row,'Start camera',power,True)
powerbtn.pack(side='right')
toggle=button(row,'Resume',switch)
toggle.config(state='disabled')
toggle.pack(side='right',padx=10)
def map_button():
    global mapping
    if live: mode(False)
    mapping=not mapping
    refresh_mapping()
    root.focus_set()
def refresh_mapping():
    keylabel.config(text='Press key or side button' if mapping else shortcut.display(keys))
    remap.config(text='Cancel' if mapping else 'Map button')
def capture(event):
    global keys,mapping,wasdown
    if not mapping: return
    k=event.keycode
    if k==27:
        map_button()
    elif k in shortcut.NAMES and k not in shortcut.MODS:
        candidate=tuple(m for m in shortcut.MODS if shortcut.pressed(m))+(k,)
        keys=candidate
        save()
        wasdown=True
        mapping=False
        refresh_mapping()
    return 'break'
def map_mouse(k):
    from types import SimpleNamespace
    capture(SimpleNamespace(keycode=k))
keyrow=panel(right)
keyrow.pack(fill='x',pady=6)
keylabel=text(keyrow,'',10,MINT,True,wraplength=180)
keylabel.pack(side='left')
remap=button(keyrow,'Map button',map_button)
remap.pack(side='right')
root.bind('<KeyPress>',capture)
refresh_mapping()
def change_attention():
    if facing.get(): gate.set()
    else: gate.clear()
    engine.reset()
    save()
attention_button=tk.Checkbutton(right,text='Only track when facing the camera',variable=facing,
    command=change_attention,bg=CARD,fg=INK,activebackground=CARD,activeforeground=MINT,
    selectcolor=BLUE,font=('Segoe UI',10),cursor='hand2',bd=0,highlightthickness=0)
attention_button.pack(anchor='w',pady=(5,0))
savedlabel=text(right,'Settings saved',9,MUTED)
savedlabel.pack(anchor='w',pady=(5,0))
for v in [gain,distance,speed]: v.trace_add('write',changed)
index.bind('<<ComboboxSelected>>',changed)
guide=panel(root,CARD,padx=16,pady=12)
guide.pack(fill='x',padx=24,pady=(14,20))
assistant.camera_widgets = [(body,dict(fill='both',padx=24)),(guide,dict(fill='x',padx=24,pady=(14,20)))]
for i,(name,desc) in enumerate([('Point','Move your hand'),('Click','Pinch and release'),('Drag','Hold a pinch'),('Scroll','Raise two fingers'),('Move window','Swipe an open palm'),('Resize','Pinch both hands')]):
    col=panel(guide)
    col.grid(row=0,column=i,sticky='w',padx=5)
    guide.columnconfigure(i,weight=1)
    text(col,name,10,MINT,True).pack(anchor='w')
    text(col,desc,9,MUTED).pack(anchor='w')
save()
def quitapp():
    assistant.close()
    save()
    engine.reset()
    stop.set()
    tray.stop()
    root.destroy()
root.protocol('WM_DELETE_WINDOW',quitapp)
icon=Image.open(ASSET).resize((64,64))
def menu(name,key,default=False):
    return pystray.MenuItem(name,lambda icon,item: events.put((key,None)),default=default)
tray=pystray.Icon('Air Desk',icon,'Air Desk',pystray.Menu(menu('Show','show',True),menu('Pause / resume','toggle'),menu('Quit','quit')))
tray.run_detached()
wasdown=False
def tick():
    global lastframe,worker,wasdown
    now=time.monotonic()
    assistant.tick()
    if mapping and root.focus_displayof() is not None:
        for button in (5,6):
            if shortcut.pressed(button):
                map_mouse(button)
                break
    down=shortcut.down(keys)
    if down and not wasdown and not mapping: switch()
    wasdown=down
    if live and now-lastframe>.6: mode(False)
    while not events.empty():
        key,data=events.get()
        if key=='quit': return quitapp()
        if key=='show': root.deiconify(); root.lift()
        if key=='toggle': switch()
        if key=='error':
            assistant.log_error('Camera',data)
            status.config(text=data)
        if key=='end':
            mode(False)
            worker=None
            title.config(text='●  Camera off',fg=MUTED)
            tray.title='Air Desk | Off'
            canvas.itemconfig(picture,image='')
            canvas.photo=None
            powerbtn.config(text='Start camera',state='normal')
            toggle.config(state='disabled')
            index.config(state='readonly')
            if stop.is_set(): status.config(text='Camera stopped')
        if key=='frame' and not stop.is_set():
            im,hands,stamp,allowed,gated=data
            if now-stamp>.25: continue
            if not lastframe:
                mode(not mapping)
                toggle.config(state='normal')
            lastframe=stamp
            if im is not None and root.state()=='normal':
                canvas.photo=ImageTk.PhotoImage(im)
                canvas.itemconfig(picture,image=canvas.photo)
            if not live:
                status.config(text='Paused')
                continue
            # Keep the camera and preview live, but never inject gesture input
            # or interpret pose labels as cancellation during an approved plan.
            if assistant.acting:
                status.config(text='Assistant running  •  Gestures paused')
                continue
            if not allowed or gated!=gate.is_set():
                engine.reset()
                status.config(text='Tracking paused  •  Face the camera to resume')
                continue
            msg=engine.step(hands,stamp,now,speed.get(),gain.get(),distance.get())
            if msg: status.config(text=msg)
    root.after(8 if worker else 20,tick)
def fail_safe(*args):
    assistant.log_error('Interface',getattr(args[0],'__name__','UI error') if args else 'UI error')
    if assistant.window:
        assistant.cancel_task()
        assistant.info.set('Assistant interrupted by a UI error.')
    mode(False)
    status.config(text='Paused after an error. Restart Air Desk.')
root.report_callback_exception=fail_safe
if testing:
    import traceback
    root.withdraw()
    def verify():
        try:
            import agent_bridge, voice_call, fish_speech
            assert fish_speech.webrtcvad.Vad(2).is_speech(bytes(640),16000)==False
            assert voice_call.protect(voice_call.protect("sample","test"),"test",True)=="sample"
            assert agent_bridge.freefall('test',threading.Event())=='ready'
            assistant.show()
            assistant.camera()
            assistant.close()
            import cv2,mediapipe as mp,numpy as np
            with mp.solutions.hands.Hands(model_complexity=0,max_num_hands=2) as model:
                model.process(np.zeros((360,640,3),np.uint8))
            with mp.solutions.face_mesh.FaceMesh(max_num_faces=1) as face:
                assert not Attention().check(face.process(np.zeros((360,640,3),np.uint8)).multi_face_landmarks,640,360)
            selected,mask=Tracker().select([],[],640/360,1.,0)
            assert not mask and engine.step(selected,1.,1.,1.,1.,.16)=='Ready'
            if '--set-test' in sys.argv:
                facing.set(True)
                speed.set(1.38)
                gain.set(.84)
                distance.set(.21)
                index.current(2)
                keys_test=(17,119)
                globals()['keys']=keys_test
            save()
            Path('report.txt').write_text(str((root.winfo_reqwidth(),root.winfo_reqheight()))+config.read_text())
        except Exception:
            Path('report.txt').write_text(traceback.format_exc())
        quitapp()
    root.after(300,verify)
else:
    assistant.show()
    assistant.camera()
    tick()
    power()
try:
    root.mainloop()
finally:
    engine.reset()

