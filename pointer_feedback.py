"""Transient Windows arrow and non-activating cursor status card."""
import atexit
import ctypes as c
from ctypes import wintypes as w
import tkinter as tk
from PIL import Image, ImageDraw

u = c.windll.user32
g = c.windll.gdi32
H = c.c_void_p
for fn, result, args in [
    (u.LoadCursorW,H,[H,H]), (u.CopyIcon,H,[H]), (u.DestroyCursor,w.BOOL,[H]),
    (u.SetSystemCursor,w.BOOL,[H,w.DWORD]), (u.CreateIconIndirect,H,[H]),
    (g.CreateBitmap,H,[c.c_int,c.c_int,w.UINT,w.UINT,H]), (g.DeleteObject,w.BOOL,[H]),
    (u.GetParent,H,[H]), (u.GetWindowLongW,c.c_long,[H,c.c_int]),
    (u.SetWindowLongW,c.c_long,[H,c.c_int,c.c_long]),
    (u.SetWindowDisplayAffinity,w.BOOL,[H,w.DWORD]),
    (u.SetWindowPos,w.BOOL,[H,H,c.c_int,c.c_int,c.c_int,c.c_int,w.UINT]),
    (u.MonitorFromPoint,H,[w.POINT,w.DWORD]),(u.GetMonitorInfoW,w.BOOL,[H,H])]:
    fn.restype,fn.argtypes = result,args


class Icon(c.Structure):
    _fields_ = [('icon',w.BOOL),('x',w.DWORD),('y',w.DWORD),('mask',H),('color',H)]


class Monitor(c.Structure):
    _fields_ = [('size',w.DWORD),('rect',w.RECT),('work',w.RECT),('flags',w.DWORD)]


def purple():
    size = max(32,u.GetSystemMetrics(13))
    im = Image.new('RGBA',(size,size))
    path = [(2,1),(3,26),(10,20),(15,31),(21,28),(15,17),(25,16),(2,1)]
    ImageDraw.Draw(im).polygon([(round(x*size/32),round(y*size/32)) for x,y in path],
                               fill='#992fff',outline='white',width=2)
    color = g.CreateBitmap(size,size,1,32,im.tobytes('raw','BGRA'))
    mask = g.CreateBitmap(size,size,1,1,bytes(((size+15)//16)*2*size))
    try:
        if color and mask:
            return u.CreateIconIndirect(c.byref(Icon(False,2,1,mask,color)))
    finally:
        g.DeleteObject(mask)
        g.DeleteObject(color)


class Feedback:
    def __init__(self,root):
        self.root = root
        self.card = self.original = self.timer = self.expiry = None
        atexit.register(self.restore)

    def restore(self):
        if self.original:
            saved,self.original = self.original,None
            if not u.SetSystemCursor(saved,32512):
                u.SystemParametersInfoW(0x57,0,None,0)

    def close(self):
        self.restore()
        for job in (self.timer,self.expiry):
            if job:
                self.root.after_cancel(job)
        self.timer = self.expiry = None
        if self.card:
            self.card.destroy()
            self.card = None

    def begin(self):
        self.close()
        card = self.card = tk.Toplevel(self.root,bg='#a480f8')
        card.withdraw()
        card.overrideredirect(True)
        card.attributes('-topmost',True)
        card.attributes('-alpha',.97)
        body = tk.Frame(card,bg='#1c1530',padx=13,pady=9)
        body.pack(padx=1,pady=1,fill='both',expand=True)
        self.title = tk.Label(body,bg='#1c1530',fg='#c8adff',anchor='w',
                              font=('Segoe UI',9,'bold'))
        self.title.pack(fill='x')
        self.note = tk.Label(body,bg='#1c1530',fg='#faf7ff',anchor='w',
                             wraplength=265,justify='left',font=('Segoe UI',10))
        self.note.pack(fill='x')
        self.update('Reading your request')
        card.update_idletasks()
        hwnd = self.hwnd = u.GetParent(card.winfo_id())
        # Layered, click-through, tool window, no activation.
        u.SetWindowLongW(hwnd,-20,u.GetWindowLongW(hwnd,-20)|0x080800a0)
        if not u.SetWindowDisplayAffinity(hwnd,0x11):
            self.close()
            raise ValueError('Windows could not exclude the status card from screen capture.')
        self.pos = None
        self.follow()
        card.deiconify()
        saved = u.CopyIcon(u.LoadCursorW(None,32512))
        if saved:
            arrow = purple()
            if arrow and u.SetSystemCursor(arrow,32512):
                self.original = saved
            else:
                u.DestroyCursor(saved)

    def follow(self):
        p = w.POINT()
        m = Monitor(c.sizeof(Monitor))
        if u.GetCursorPos(c.byref(p)) and u.GetMonitorInfoW(u.MonitorFromPoint(p,2),c.byref(m)):
            width,height = self.card.winfo_reqwidth(),self.card.winfo_reqheight()
            r = m.work
            x = p.x+27 if p.x+width+28 < r.right else p.x-width-19
            y = p.y+32 if p.y+height+35 < r.bottom else p.y-height-16
            x,y = max(x,r.left),max(y,r.top)
            if self.pos and abs(self.pos[0]-x)<180 and abs(self.pos[1]-y)<180:
                x,y = (round(a*.55+b*.45) for a,b in zip(self.pos,(x,y)))
            self.pos = x,y
            u.SetWindowPos(self.hwnd,-1,x,y,width,height,0x10)
        self.timer = self.root.after(16,self.follow)

    def update(self,message,title='AIRDESK    /    ESC TWICE TO STOP',error=False):
        if self.card:
            self.title.config(text=title,fg='#ffa5b7' if error else '#c8adff')
            msg = ' '.join(message.split())
            self.note.config(text=msg[:125]+('...' if len(msg)>125 else ''))

    def finish(self,message,error=False):
        self.restore()
        if self.card:
            self.update(message,'AIRDESK    /    STOPPED' if error else 'AIRDESK    /    RESULT',error)
            self.expiry = self.root.after(5500 if error else 3200,self.close)
