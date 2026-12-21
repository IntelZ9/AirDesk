import math

class Attention:
    def __init__(self):
        self.forward=False

    def check(self,faces,width,height):
        if not faces or len(faces)!=1:
            self.forward=False
            return False
        pts=faces[0].landmark
        def xy(i):
            return complex(pts[i].x*width,pts[i].y*height)
        a,b=xy(33),xy(263)
        axis=b-a
        if abs(axis)<22:
            self.forward=False
            return False
        center=(a+b)/2
        nose=(xy(1)-center)/axis
        mouth=(xy(13)-center)/axis
        pitch=nose.imag/mouth.imag if mouth.imag>.2 else -1
        slack=.025 if self.forward else 0
        if abs(nose.real)>.18+slack or not .29-slack<pitch<.80+slack:
            self.forward=False
            return False
        self.forward=True
        return True
