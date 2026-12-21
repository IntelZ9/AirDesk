from pathlib import Path
import json
from gestures import u

DEFAULT=(17,18,71)
FILE=Path(__file__).with_name('shortcut.json')
MODS=(17,18,16)
NAMES={17:'Ctrl',18:'Alt',16:'Shift',5:'Mouse 4',6:'Mouse 5',32:'Space',45:'Insert',36:'Home',35:'End',33:'Page Up',34:'Page Down',19:'Break',145:'Scroll Lock'}
NAMES.update({i:chr(i) for i in [*range(48,58),*range(65,91)]})
NAMES.update({112+i:f'F{i+1}' for i in range(24)})
NAMES.update({96+i:f'Num {i}' for i in range(10)})
def read():
    try:
        keys=tuple(json.loads(FILE.read_text()))
        if keys and keys[-1] in NAMES and keys[-1] not in MODS and all(k in MODS for k in keys[:-1]):
            return keys
    except (OSError,ValueError,TypeError): pass
    return DEFAULT
def pressed(k):
    return bool(u.GetAsyncKeyState(k)&32768)
def display(keys):
    return ' + '.join(NAMES[k] for k in keys)
def down(keys):
    return pressed(keys[-1]) and all(pressed(k)==(k in keys) for k in MODS)
