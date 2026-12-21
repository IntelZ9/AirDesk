"""Route one-hand gestures to a single owner, independent of detection order."""
import math

class HandLock:
    def __init__(self):
        self.pos=None
        self.side=None
        self.pinching=False
        self.active=self.last=-10
        self.pair_since=None
        self.other_pinched=False
        self.owns_click=False

    def choose(self,hands,sides,t,dragging=False,armed=False):
        if t-self.active>.24 and not dragging:
            self.__init__()
        indexes=list(range(len(hands)))
        pair=len(hands)==2 and all(h[0]=='pinch' for h in hands)
        if not pair:
            self.pair_since=None
        elif not dragging and not self.owns_click:
            # A second hand already pinching before a click cannot steal it.
            if armed and self.other_pinched and not self.pinching:
                self.owns_click=True
            else:
                if self.pair_since is None: self.pair_since=t
                if not armed or t-self.pair_since>=.14:
                    self.__init__()
                    return indexes
        if self.pos is None:
            for pose in ('two','point','palm','pinch'):
                choices=[j for j in indexes if hands[j][0]==pose]
                if choices: break
            if len(choices)!=1: return indexes
            i=choices[0]
            self.side=sides[i]
        else:
            candidates=[]
            for j,hand in enumerate(hands):
                distance=math.dist(self.pos,hand[1:3])
                mismatch=self.side and sides[j] and sides[j]!=self.side
                if mismatch: continue
                limit=.18 if hand[0]=='palm' else .11
                if distance>min(.34,limit+1.25*(t-self.last)): continue
                candidates.append((distance,j))
            if not candidates: return []
            i=min(candidates)[1]
        hand=hands[i]
        self.pos=hand[1:3]
        self.last=t
        self.pinching=hand[0]=='pinch' or (self.pinching and len(hand)>3 and hand[3]<.54 and hand[0]=='rest')
        if not self.pinching:
            self.owns_click=False
            self.other_pinched=any(j!=i and hands[j][0]=='pinch' for j in indexes)
        if hand[0] in ('point','two','palm') or self.pinching:
            self.active=t
        return [i]
