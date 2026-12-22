"""Physical monitor geometry and local, read-only Windows UI Automation hit testing."""
import threading
import ctypes as c
from ctypes import wintypes as w
from uuid import UUID
from agent_bridge import u

P = c.c_void_p
Callback = c.WINFUNCTYPE(w.BOOL,w.HANDLE,w.HDC,c.POINTER(w.RECT),w.LPARAM)


def monitors(desktop):
    result = []
    @Callback
    def collect(handle,dc,ptr,data):
        r = ptr.contents
        result.append((r.left,r.top,r.right-r.left,r.bottom-r.top))
        return True
    if not u.EnumDisplayMonitors(None,None,collect,0) or not result:
        return [desktop]
    result.sort(key=lambda rect:(rect[:2] != (0,0),rect))
    if (min(x for x,y,a,b in result),min(y for x,y,a,b in result),
        max(x+a for x,y,a,b in result),max(y+b for x,y,a,b in result)) != (
        desktop[0],desktop[1],desktop[0]+desktop[2],desktop[1]+desktop[3]):
        return [desktop]
    return result


def view_box(rect,desktop):
    x,y,width,height = rect
    x,y = x-desktop[0],y-desktop[1]
    return x,y,x+width,y+height


def detail(pt,rect):
    x,y,width,height = rect
    a,b = min(540,width),min(360,height)
    return (max(x,min(pt[0]-a//2,x+width-a)),max(y,min(pt[1]-b//2,y+height-b)),a,b)


def invoke(obj,index,types=(),args=()):
    table = c.cast(obj,c.POINTER(c.POINTER(P))).contents
    method = c.WINFUNCTYPE(c.c_long,P,*types)(table[index])
    return method(obj,*args)


def prop(element,index,kind=c.c_int):
    value = kind()
    if invoke(element,index,(P,),(c.byref(value),)) < 0:
        raise OSError('UI Automation property unavailable')
    return value


def inspect_at(client,x,y):
    # Windows SDK IUIAutomation::ElementFromPoint and IUIAutomationElement properties.
    element = P()
    if invoke(client,7,(w.POINT,P),(w.POINT(x,y),c.byref(element))) < 0 or not element:
        return
    try:
        if (not prop(element,28).value or prop(element,35).value or prop(element,38).value):
            return
        r = prop(element,43,w.RECT)
        if not (0 < r.right-r.left <= 640 and 0 < r.bottom-r.top <= 220):
            return
        name = prop(element,23,P)
        if not name:
            return
        try:
            label = c.wstring_at(name).strip().casefold()
        finally:
            c.windll.oleaut32.SysFreeString(name)
        return label,((r.left+r.right)//2,(r.top+r.bottom)//2)
    finally:
        invoke(element,2)


def locate(label,point,cancel):
    if not isinstance(label,str) or not 1 <= len(label.strip()) <= 100:
        return
    ole = c.windll.ole32
    if ole.CoInitializeEx(None,0)<0:
        return
    client = P()
    try:
        cls = UUID('ff48dba4-60ef-4201-aa87-54103eef594e').bytes_le
        iid = UUID('30cbe57d-d9d0-452a-ab13-7ac5ac4825ee').bytes_le
        if ole.CoCreateInstance(cls,None,1,iid,c.byref(client)) < 0 or not client:
            return
        for dx,dy in [(0,0),(0,32),(0,-32),(32,0),(-32,0),(0,64),(0,-64)]:
            if cancel.is_set():
                raise InterruptedError
            found = inspect_at(client,point[0]+dx,point[1]+dy)
            if found and found[0]==label.strip().casefold():
                center = found[1]
                if max(abs(a-b) for a,b in zip(center,point)) <= 96 and inspect_at(client,*center)==found:
                    return center
    except OSError:
        return
    finally:
        if client:
            invoke(client,2)
        ole.CoUninitialize()


_lock = threading.Lock()
u.FindWindowW.restype = w.HWND
u.FindWindowExW.restype = w.HWND
u.FindWindowExW.argtypes = [w.HWND,w.HWND,w.LPCWSTR,w.LPCWSTR]


def start_center(point):
    bar = u.FindWindowW('Shell_TrayWnd',None)
    hwnd = u.FindWindowExW(bar,None,'Start',None) if bar else None
    r = w.RECT()
    if hwnd and u.GetWindowRect(w.HWND(hwnd),c.byref(r)):
        center = (r.left+r.right)//2,(r.top+r.bottom)//2
        if max(abs(x-y) for x,y in zip(point,center))<=96:
            return center


def native_control(label,point):
    # Read captions only on standard named controls; never query edit fields.
    for dx,dy in [(0,0),(0,26),(0,-26),(26,0),(-26,0)]:
        hwnd = u.WindowFromPoint(w.POINT(point[0]+dx,point[1]+dy))
        if not hwnd:
            continue
        name = c.create_unicode_buffer(128)
        u.GetClassNameW(w.HWND(hwnd),name,len(name))
        if name.value.casefold() not in ('button','static','syslink'):
            continue
        u.GetWindowTextW(w.HWND(hwnd),name,len(name))
        if name.value.replace('&','').strip().casefold()!=label.strip().casefold():
            continue
        r = w.RECT()
        if u.GetWindowRect(w.HWND(hwnd),c.byref(r)):
            center = (r.left+r.right)//2,(r.top+r.bottom)//2
            if (max(abs(a-b) for a,b in zip(center,point))<=96 and
                    u.WindowFromPoint(w.POINT(*center))==hwnd):
                return center


def resolve(label,point,cancel):
    if not label:
        return
    if label.casefold().strip() in ('start','start menu','windows start','avvio'):
        center = start_center(point)
        if center:
            return center
    center = native_control(label,point)
    if center:
        return center
    if not _lock.acquire(False):
        return
    done = threading.Event()
    answer = []
    def query():
        try:
            u.SetThreadDpiAwarenessContext(-4)
            answer.append(locate(label,point,cancel))
        finally:
            _lock.release()
            done.set()
    threading.Thread(target=query,daemon=True).start()
    for _ in range(15):
        if cancel.is_set():
            raise InterruptedError
        if done.wait(.05):
            return answer[0] if answer else None
