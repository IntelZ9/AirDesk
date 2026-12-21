import ctypes as c, math, time
from ctypes import wintypes as w
u=c.windll.user32
u.SetProcessDpiAwarenessContext(c.c_void_p(-4))
u.GetForegroundWindow.restype=w.HWND
u.MonitorFromWindow.restype=w.HANDLE
class Monitor(c.Structure):
    _fields_=[('size',w.DWORD),('bounds',w.RECT),('work',w.RECT),('flags',w.DWORD)]

def target():
    h=w.HWND(u.GetForegroundWindow())
    name=c.create_unicode_buffer(128)
    u.GetClassNameW(h,name,128)
    pid=w.DWORD()
    u.GetWindowThreadProcessId(h,c.byref(pid))
    if not h.value or pid.value==c.windll.kernel32.GetCurrentProcessId() or name.value in ('WorkerW','Progman','Shell_TrayWnd','Shell_SecondaryTrayWnd'):
        return None
    return h.value

def geometry(handle):
    h=w.HWND(handle)
    r=w.RECT()
    m=Monitor(c.sizeof(Monitor))
    if not handle or u.IsZoomed(h) or not u.GetWindowLongW(h,-16)&0x40000: return
    if u.GetWindowRect(h,c.byref(r)) and u.GetMonitorInfoW(w.HANDLE(u.MonitorFromWindow(h,2)),c.byref(m)):
        return r,m.work

def resized(rect,area,scale):
    width=min(area.right-area.left,max(300,round((rect.right-rect.left)*scale)))
    height=min(area.bottom-area.top,max(180,round((rect.bottom-rect.top)*scale)))
    x=max(area.left,min(area.right-width,(rect.left+rect.right-width)//2))
    y=max(area.top,min(area.bottom-height,(rect.top+rect.bottom-height-height)//2))
    return x,y,width,height

def perform(action,h):
    kind,value=action
    if not h or h!=target(): return 'Focus an app first'
    if any(u.GetAsyncKeyState(k)&32768 for k in (1,2,16,17,18,91,92)): return 'Waiting for mouse or keys'
    if kind=='scroll':
        u.mouse_event(0x800,0,0,value,0)
    elif kind=='move':
        keys=[91,16,39 if value>0 else 37]
        for k in keys: u.keybd_event(k,0,0,0)
        for k in reversed(keys): u.keybd_event(k,0,2,0)
    else:
        if not u.SetWindowPos(w.HWND(h),None,*value,0x4014): return 'Resize blocked'

def describe(hand,aspect):
    p=[(v.x,v.y/aspect) for v in hand.landmark]
    d=lambda a,b:math.dist(p[a],p[b])
    size=max(.001,d(0,9))
    fingers=[d(i,0)>1.24*d(i-2,0) for i in [8,12,16,20]]
    pose='rest'
    gap=d(4,8)/size
    # A bent wrist can shorten fingertip-to-wrist distances even on straight fingers.
    def extended(i):
        length=d(i-3,i-2)+d(i-2,i-1)+d(i-1,i)
        return d(i-3,i)>.91*length and d(i,0)>1.10*d(i-2,0)
    if extended(8) and extended(12) and not any(fingers[2:]) and gap>.40:
        pose='two'
    elif sum(fingers)>=3 and gap>.48: pose='palm'
    elif gap<.37: pose='pinch'
    elif fingers==[True,False,False,False]: pose='point'
    elif fingers==[True,True,False,False]: pose='two'
    # Average the knuckles to reduce motion from individual fingers.
    return pose,sum(p[i][0] for i in (5,9,13,17))/4,sum(p[i][1] for i in (5,9,13,17))*aspect/4,gap

class Scroll:
    """A two-finger hold uses its first position as the origin."""
    def __init__(self,t,h):
        self.target=h
        self.seen=t
        self.center=None
        self.previous=0
        self.direction=0
        self.due=t
        self.last_sent=-10
        self.last_sign=0

    def stop(self):
        self.previous=0
        self.direction=0

    def update(self,y,t,speed):
        self.seen=t
        if self.center is None:
            self.center=y
            return 'Two fingers   /   move up or down',None
        offset=self.center-y
        last=self.previous
        self.previous=offset
        sign=1 if offset>0 else -1
        # A single bad sample cannot start or reverse scrolling.
        if self.direction!=sign or abs(offset)<.032 or last==0:
            self.direction=0
            if abs(offset)<.052 or sign*last<.042:
                return 'Two fingers   /   move up or down',None
            self.direction=sign
            if sign!=self.last_sign or t-self.last_sent>.35: self.due=t
        label='Scroll up' if sign>0 else 'Scroll down'
        rate=min(12,max(1.8,(min(abs(offset),abs(last))-.018)*52*speed))
        if self.due>t: self.due=min(self.due,self.last_sent+1/rate)
        if t<self.due: return label,None
        self.last_sent=t
        self.last_sign=sign
        self.due=max(t+.5/rate,self.due+1/rate)
        return label,('scroll',120*sign)

class Gestures:
    def __init__(self):
        self.mode=None
        self.cool=0
        self.path=[]
        self.locked=False
        self.lastpalm=-10
        self.pointer=Pointer()
        self.scroll=None
        self.pair_seen=-10
    def step(self,hands,t,h,practice=False,speed=1,gain=1,distance=.16):
        # Keep the original window and scale through a brief landmark dropout.
        if self.mode==('resize',h) and t-self.pair_seen<.15:
            if len(hands)!=2 or not all(a[0]=='pinch' or (len(a)>3 and a[3]<.49) for a in hands):
                return 'Resize paused',None
            hands=[('pinch',*a[1:]) for a in hands]
        two=len(hands)==1 and hands[0][0]=='two'
        if self.scroll:
            if h!=self.scroll.target or t-self.scroll.seen>.24 or len(hands)>1:
                self.scroll=None
            elif not two:
                self.scroll.stop()
                return 'Scroll paused',None
        if t-self.lastpalm>.22:
            self.path.clear()
            self.locked=False
        if len(hands)==1 and hands[0][0]=='palm':
            self.lastpalm=t
        result=self.pointer.step(hands,t,gain)
        if result:
            self.mode=None
            self.path.clear()
            return result
        if t<self.cool: return 'Release gesture',None
        if two:
            self.mode=None
            self.path.clear()
            if self.scroll is None: self.scroll=Scroll(t,h)
            return self.scroll.update(hands[0][2],t,speed)
        mode='rest'
        v=0
        if len(hands)==2 and all(a[0]=='pinch' for a in hands):
            self.pair_seen=t
            mode='resize'
            v=abs(hands[0][1]-hands[1][1])
        elif len(hands)==1:
            mode,x,y=hands[0][:3]
            v=x
        if (mode,h)!=self.mode:
            self.mode=(mode,h)
            self.start=self.last=t
            self.anchor=self.smooth=v
            self.geo=geometry(h) if mode=='resize' and not practice else None
        dt=t-self.start
        self.smooth=.5*v+.5*self.smooth
        if mode=='palm':
            if self.locked: return 'Lower hand to reset swipe',None
            self.path=[a for a in self.path if t-a[0]<1.05 and a[3]==h]
            self.path.append((t,x,y,h))
            progress=0
            for stamp,sx,sy,_ in self.path:
                dx=x-sx
                if abs(dx)<1.55*abs(y-sy): continue
                progress=max(progress,abs(dx)/distance)
                if len(self.path)>=3 and t-stamp>=.075 and abs(dx)>=distance:
                    self.locked=True
                    self.cool=t+.55
                    return ('Move right' if dx>0 else 'Move left'),('move',1 if dx>0 else -1)
            return f'Swipe   /   {min(100,int(progress*100))}%',None
        if mode=='resize':
            if self.anchor<.12: return 'Release and start farther apart',None
            scale=max(.4,min(2.5,self.smooth/self.anchor))
            label=f'Resize   /   {scale:.0%}'
            if practice: return label,None
            if not self.geo: return 'Use a restored, resizable window',None
            if dt>.22 and t-self.last>.06:
                self.last=t
                return label,('resize',resized(*self.geo,scale))
            return label,None
        return ('Pinch with both hands' if mode=='pinch' else 'Ready'),None


class Pointer:
    def __init__(self):
        self.armed=False
        self.pin=None
        self.drag=False
        self.pos=None
        self.last=-10
        self.begin=None

    def step(self,hands,t,gain):
        if len(hands)!=1 or t-self.last>.22:
            drop=self.drag
            self.__init__()
            if drop: return 'Released',('up',None)
            if len(hands)!=1: return
        pose,x,y,*extra=hands[0]
        gap=extra[0] if extra else (0 if pose=='pinch' else 1)
        if self.pin is not None:
            if gap>.54:
                duration=t-self.pin
                drag=self.drag
                self.__init__()
                if drag: return 'Dropped',('up',None)
                if duration>=.055 and pose not in ('palm','two'):
                    return 'Click',('click',None)
                return 'Released',None
            self.last=t
            if not self.drag:
                if t-self.pin<.36: return 'Pinch   /   hold to drag',None
                self.drag=True
                self.pos=(x,y)
                return 'Dragging',('down',None)
        elif pose=='pinch' and self.armed:
            self.pin=self.last=t
            return 'Pinch   /   release to click',None
        elif pose=='point':
            self.last=t
            if self.begin is None: self.begin=t
            if t-self.begin<.12 or not self.armed:
                self.armed=t-self.begin>=.12
                self.pos=(x,y)
                return 'Pointing',None
            if gap<.55: return 'Pinching',None
        else:
            if pose in ('two','palm'): self.__init__()
            return
        # Relative movement lets the user reposition their hand between strokes.
        dx=x-self.pos[0]
        dy=y-self.pos[1]
        r=math.hypot(dx,dy*.65)
        label='Dragging' if self.drag else 'Pointing'
        if r<.0035: return label,None
        alpha=min(.88,.22+r*12)
        self.pos=(self.pos[0]+alpha*dx,self.pos[1]+alpha*dy)
        factor=alpha*gain*min(2.6,.55+r*48)
        return label,('cursor',(dx*factor,dy*factor))

class Mouse:
    def __init__(self):
        self.held=False
        self.previous=None
        self.until=0

    def release(self):
        if self.held: u.mouse_event(4,0,0,0,0)
        self.held=False
        self.previous=None

    def send(self,action,h,now):
        kind,value=action
        if kind=='up':
            self.release()
            return
        if kind not in ('cursor','down','click'):
            self.release()
            return perform(action,h)
        pt=w.POINT()
        if not u.GetCursorPos(c.byref(pt)):
            self.release()
            return 'Cursor unavailable'
        moved=self.previous and math.dist(self.previous,(pt.x,pt.y))>6
        if moved or any(u.GetAsyncKeyState(k)&32768 for k in (2,16,17,18,91,92)) or (not self.held and u.GetAsyncKeyState(1)&32768):
            self.release()
            self.until=now+.65
        if now<self.until: return 'Mouse or keyboard in use'
        if kind=='cursor':
            dx,dy=value
            u.SetCursorPos(pt.x+round(dx*u.GetSystemMetrics(0)),pt.y+round(dy*u.GetSystemMetrics(1)))
            u.GetCursorPos(c.byref(pt))
            self.previous=(pt.x,pt.y)
        elif kind=='click':
            u.mouse_event(6,0,0,0,0)
            self.previous=None
        else:
            self.held=True
            u.mouse_event(2,0,0,0,0)

