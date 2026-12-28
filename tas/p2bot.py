"""Scripted player for the P2 video: walks run.py's route by reading the host's
game state, and only ever presses controller 1."""
import math
from run import WP
A,B,UP,LEFT,RIGHT=128,64,8,2,1
# run.py's route, plus a trip into the east hangar to meet its enemy
ROUTE=WP[:3]+[('go',11.5,3.5),('hunt',0)]+WP[4:]

class P2Bot:
    def __init__(s,gs): s.gs=gs; s.k=0; s.btn=0; s.cool=0; s.hunt=0
    def pads(s):
        s.btn=s.think(); return s.btn
    def aimed(s,p):
        """A live enemy close to the crosshair and in front of the wall."""
        dx,dy=math.cos(p.ang),math.sin(p.ang); wall=s.gs.cast_center_hitscan(p)
        for e in s.gs.enemies:
            ex,ey=e.x-p.x,e.y-p.y; ahead=ex*dx+ey*dy
            if e.hp>0 and 0.1<ahead<min(wall,4.5) and abs(ey*dx-ex*dy)<0.25: return True
        return False
    def threat(s,p,reach):
        """Nearest live enemy within reach with nothing solid in the way."""
        for d,e in sorted(((math.hypot(e.x-p.x,e.y-p.y),e) for e in s.gs.enemies if e.hp>0),key=lambda q:q[0]):
            n=int(d*20)+1
            if d<reach and not any(s.gs.cell_kind(int(p.x+(e.x-p.x)*i/n),int(p.y+(e.y-p.y)*i/n))[0] for i in range(n)): return e
    def think(s):
        gs=s.gs; p=gs.players[0]; s.cool=max(0,s.cool-1)
        if gs.state or s.btn&(A|B): return 0          # release, so the next press counts
        if p.ammo and not s.cool and s.aimed(p): s.cool=22; return B
        def turn(want): return (want-p.ang*32/math.pi+32)%64-32      # in run.py's 64ths
        def face(d): return 0 if abs(d)<0.6 else RIGHT if d>0 else LEFT
        def towards(x,y): return turn(math.atan2(y-p.y,x-p.x)*32/math.pi)
        w=ROUTE[s.k]
        e=p.ammo and s.threat(p,3.2)
        if e: return face(towards(e.x,e.y))          # fight it before walking on
        if w[0]=='end': return 0
        if w[0]=='hunt':
            s.hunt+=1; e=gs.enemies[w[1]]
            if e.hp<=0 or s.hunt>360: s.k+=1; s.hunt=0; return 0
            return face(towards(e.x,e.y))
        if w[0]=='open':
            d=turn(w[1])
            if abs(d)>=0.6: return face(d)
            if w[2]<9 and not gs.doors[w[2]][2]: s.k+=1; return 0
            return A
        if math.hypot(w[1]-p.x,w[2]-p.y)<0.3: s.k+=1; return s.think()
        d=towards(w[1],w[2])
        return face(d)|(UP if abs(d)<=5 else 0)
