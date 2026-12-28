"""Scripted run: published SMB inputs up to the exploit, the game sent through both
controllers, then a scripted player. Saves every input to build/tas/run.pkl."""
from lib import *
import math,pickle,sys
LB={p[2][1:]:int(p[1],16) for p in (l.split() for l in open(B+'/doom_ram.lbl')) if len(p)==3}
z=lambda n,i=0: ram[LB[n]+i]
pay=open(B+'/doom_ram.bin','rb').read(); pay=pay+bytes(1280-len(pay)); s2=open(T+'/stage2.bin','rb').read()
BASE=rows(9000)   # two per frame: controller read, vblank
stage1=[2,0,len(s2)]+list(s2)+[1,2,0]
WP=[('go',6.6,3.5),('open',0,0),('go',8.3,3.5),('hunt',0),('go',7.0,3.5),('go',3.6,3.6),('go',3.5,5.0),('open',16,1),('go',3.6,7.1),('go',13.6,7.5),('go',14.5,8.6),('go',14.4,11.2),('go',11.3,11.4),('open',16,2),('hunt',2),('go',11.0,13.5),('go',8.0,14.3),('go',5.0,14.4),('go',1.9,13.6),('open',32,9),('end',)]
class Bot:
    def __init__(s): s.k=0; s.sw=None; s.btn=0; s.tick=0; s.fired=0; s.log=[]; s.wait=0
    see=(255,0)
    def pads(s):
        if z('sweepc')!=s.sw or z('state'):
            if z('sweepc')!=s.sw: s.sw=z('sweepc'); s.tick+=1; s.btn=s.think()
            elif z('state'): s.btn=0
        if z('col')>=32: t=z('target'); s.see=(t,z('edist',t) if t<3 else 0)   # sweep fully cast
        return s.btn
    def think(s):
        x=(z('pxh')*256+z('pxl'))/4096; y=(z('pyh')*256+z('pyl'))/4096; a=z('ang')&63
        tg,ed=s.see
        if s.btn&64: return 0                       # release B between shots
        if tg<3 and z('ehp',tg)>0 and ed<44 and z('ammo'):
            s.log.append((s.tick,'shoot',tg,'hp',z('ehp',tg),'dist',ed)); return 64
        w=WP[s.k]
        def turn(want):
            d=(want-a+32)%64-32
            return d
        if w[0]=='end': return 0
        if w[0]=='hunt':
            s.fw=getattr(s,'fw',0)+1; e=w[1]
            if z('ehp',e)==0 or s.fw>45: s.k+=1; s.fw=0; s.log.append((s.tick,'hunt over',e,z('ehp',e))); return 0
            c=z('epos',e); d=turn(round(math.atan2((c>>4)+.5-y,(c&15)+.5-x)*32/math.pi))
            return 0 if abs(d)<2 else 1 if d>0 else 2
        if w[0]=='open':
            d=turn(w[1])
            if abs(d)>1: return 1 if d>0 else 2
            if w[2]<9 and z('doors',w[2])==255: s.k+=1; s.log.append((s.tick,'opened',w[2])); return s.think()
            return 0 if s.btn&128 else 128
        dx,dy=w[1]-x,w[2]-y; dist=math.hypot(dx,dy)
        if dist<0.45: s.k+=1; s.log.append((s.tick,'at',w[1:])); return s.think()
        d=turn(round(math.atan2(dy,dx)*32/math.pi)); b=0
        if d>=2: b|=1
        elif d<=-2: b|=2
        if abs(d)<=9: b|=8
        return b
def run(record=None,maxgame=2600,replay=None,onframe=None):
    boot(); C.c_int.in_dll(L,'jam').value=0
    i=0; fr=0; phase='smb'; q=[]; log=[]; ev=[]; cur=(0,0); bot=Bot(); gs=None; endf=None; n=0
    while True:
        e=L.nes_run(); pc=L.nes_pc()
        if e==3: raise SystemExit('JAM %02x at %04x frame %d'%(L.nes_jam(),pc,fr))
        if e==1:
            if replay is not None: cur=replay[n]
            else:
                if phase=='smb' and 0x16b<=pc%0x800<0x1b0 and pc<0x2000: phase='stage1'; q=list(stage1); ev.append(('ace',fr,L.nes_ctrl()))
                if phase=='stage1' and not q: phase='stage2'; q=[(pay[k],pay[k+1]) for k in range(0,1280,2)]; ev.append(('stage2',fr))
                if phase=='stage2' and not q: phase='game'; ev.append(('game',fr)); gs=fr
                if phase=='smb': cur=(BASE[i],0); i+=1
                elif phase=='stage1': cur=(q.pop(0),0)
                elif phase=='stage2': cur=q.pop(0)
                else: cur=(bot.pads(),0)
            n+=1; log.append(cur); L.nes_latch(*cur)
        else:
            i+=1; fr+=1
            if onframe: onframe(fr,cur,phase)
            if replay is not None:
                if n>=len(replay)-1: break
            elif phase=='game':
                if z('state') and endf is None: endf=fr; ev.append(('state',z('state'),fr))
                if (endf and fr>endf+120) or fr>gs+maxgame: break
    return log,ev,bot,fr
if __name__=='__main__':
    log,ev,bot,fr=run()
    print(ev,'frames',fr,'inputs',len(log)); g=[e for e in ev if e[0]=='game']
    if not g or z('state')!=2: sys.exit('the run did not reach the exit')
    h=[]; ok=[]
    def of(fr,cur,ph):
        h.append(zlib.crc32(bytes(fb)))
        if fr==g[0][1]+1: ok.append(bytes(ram[0x300:0x300+1277])==pay[:1277])
    run(replay=log,onframe=of); a=list(h); h.clear(); run(replay=log,onframe=of)
    if a!=h or ok!=[True,True]: sys.exit('replay differs, or the game in RAM is not the built one')
    print('replay identical, game in RAM matches build/doom_ram.bin; gameplay %.1f s'%((fr-g[0][1])/60.1))
    pickle.dump((log,ev),open(T+'/run.pkl','wb'))
