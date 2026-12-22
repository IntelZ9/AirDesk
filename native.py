"""Typed bridge to the Rust core. Only the UI thread may send input."""
import ctypes as c
from pathlib import Path
import sys
import weakref

base = Path(__file__).resolve().parent
if not getattr(sys, 'frozen', False):
    base = base / 'target' / 'release'
dll = c.CDLL(str(base / 'airdesk_core.dll'))


class Hand(c.Structure):
    _fields_ = [('pose', c.c_uint32), ('side', c.c_int32),
                ('x', c.c_double), ('y', c.c_double), ('gap', c.c_double)]


Hands = Hand * 2
Points = c.c_double * 84
Sides = c.c_int32 * 2
Face = c.c_double * 8
Handle, UInt, Float = c.c_void_p, c.c_uint32, c.c_double


def bind(name, result, *args):
    fn = getattr(dll, 'air_' + name)
    fn.restype = result
    fn.argtypes = args
    return fn


bind('init', None)()
pressed = bind('pressed', c.c_bool, c.c_int32)
shortcut_down = bind('shortcut', c.c_bool, c.c_int32, UInt)
_facing = bind('facing', c.c_bool, Face, c.c_bool)
_tracker = bind('tracker', Handle)
_free_tracker = bind('free_tracker', None, Handle)
_track = bind('track', UInt, Handle, Points, Sides, Float, UInt, Float, UInt, Hands)
_engine = bind('engine', Handle)
_free_engine = bind('free_engine', None, Handle)
_reset = bind('reset', None, Handle)
_step = bind('step', UInt, Handle, Hands, UInt, Float, Float, Float, Float, Float,
             c.c_char * 128)


class Attention:
    forward = False

    def check(self, faces, width, height):
        self.forward = bool(faces and len(faces) == 1 and _facing(
            Face(*(v for i in (33, 263, 1, 13)
                   for p in (faces[0].landmark[i],)
                   for v in (p.x * width, p.y * height))), self.forward))
        return self.forward


class Tracker:
    def __init__(self):
        self.handle = _tracker()
        weakref.finalize(self, _free_tracker, self.handle)
        self.points = Points()
        self.sides = Sides()

    def select(self, hands, sides, aspect, stamp, flags):
        count = len(hands)
        if count > 2:
            raise ValueError('Expected at most two hands')
        for i, hand in enumerate(hands):
            self.sides[i] = {'Left': 1, 'Right': 2}.get(sides[i], 0) if i < len(sides) else 0
            self.points[42*i:42*i+42] = [v for p in hand.landmark for v in (p.x, p.y)]
        # Allocate per frame because Tk may still own the previous result.
        poses = Hands()
        mask = _track(self.handle, self.points, self.sides, aspect, count, stamp, flags, poses)
        if mask == 2:
            poses[0] = poses[1]
        return (poses, mask.bit_count()), mask


class Engine:
    flags = 0

    def __init__(self):
        self.handle = _engine()
        weakref.finalize(self, _free_engine, self.handle)
        self.status = c.create_string_buffer(128)

    def reset(self):
        _reset(self.handle)
        self.flags = 0

    def step(self, selected, stamp, now, speed, gain, distance):
        self.flags = _step(self.handle, *selected, stamp, now, speed, gain, distance, self.status)
        return self.status.value.decode('ascii')
