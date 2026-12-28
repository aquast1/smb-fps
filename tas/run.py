"""Build the movie: Mikola Lysenko's World 1-2 exploit, a loader typed in through the
controllers, the game sent through both of them, then a scripted player.
Writes build/tas/hangar-breach.fm2, a normal FCEUX movie from power-on.  Usage: run.py"""
from lib import *
import math,collections,pickle,sys
LB={p[2][1:]:int(p[1],16) for p in (l.split() for l in open(B+'/doom_ram.lbl')) if len(p)==3}
z=lambda n,i=0: ram[LB[n]+i]
pay=open(B+'/doom_ram.bin','rb').read(); SIZE=len(pay); pay+=bytes(1280-SIZE)
loader=open(T+'/loader.bin','rb').read()
HANDOFF=3450      # the exploit is set up; from here every row is ours
PREFIX=read_fm2(T+'/mario-3416.fm2')[:HANDOFF]

# The exploit leaves SMB jumping to $06FC every frame. That is where it stores the
# controllers, so pad 1 is an opcode, pad 2 the address, and the next byte is 0: one
# instruction per frame. A, X and Y are always $06, $FF and $0E there; stores plus
# INC/DEC/ASL/LSR make any value. SMB drops Start and Select when they are held for a
# second frame, so neither may repeat. (Method: github.com/paapa-kusi/smb-ace-ff3, MIT.)
OP=dict(STA=0x8D,STX=0x8E,STY=0x8C,INC=0xEE,DEC=0xCE,ASL=0x0E,LSR=0x4E,JMP=0x4C); SS=0x30
def recipes():
    best={6:('STA',),255:('STX',),14:('STY',)}; todo=collections.deque(best)
    fs=dict(INC=lambda v:v+1&255,DEC=lambda v:v-1&255,ASL=lambda v:v<<1&255,LSR=lambda v:v>>1)
    while todo:
        v=todo.popleft()
        for op,f in fs.items():
            if f(v) not in best: best[f(v)]=best[v]+(op,); todo.append(f(v))
    return best
def type_in(code,at):
    rec=recipes(); left={at+i:list(rec[b]) for i,b in enumerate(code)}; out=[]; held=(SS,SS)
    while left:
        ok=[a for a,q in left.items() if not (OP[q[0]]&held[0]&SS or a&held[1]&SS)]
        if ok:
            share=collections.Counter()
            for a,q in left.items(): share[a&SS]+=len(q)
            a=max(ok,key=lambda a:(share[a&SS],len(left[a]),-a)); row=(OP[left[a].pop(0)],a)
            if not left[a]: del left[a]
        else: row=(OP['ASL'],0)          # harmless: SMB's leftovers shift $0000 anyway
        out.append(row); held=row
    if at&held[1]&SS: out.append((OP['ASL'],0))
    return out+[(OP['JMP'],at)]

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
def play(rows,onframe=None,stop=None,live=None,port2=None):
    """Run from power-on with one row per frame. live() supplies rows past the end,
    or port2() supplies both pads at every latch past the end."""
    boot(); fr=0; cur=(0,0)
    while True:
        e=L.nes_run()
        if e==3: sys.exit('jammed: opcode %02x at %04x, frame %d'%(L.nes_jam(),L.nes_pc(),fr))
        if e==1:
            if fr+1<len(rows): cur=rows[fr+1]
            elif live: cur=(live(),0)
            elif port2: cur=port2()
            else: cur=(0,0)
            L.nes_latch(*cur)
        else:
            fr+=1
            if (live or port2) and fr>=len(rows): rows.append(cur)
            if onframe: onframe(fr,rows[fr] if fr<len(rows) else (0,0))
            if stop and stop(fr): return fr
if __name__=='__main__':
    typed=type_in(loader,0x80); data=[(pay[k],pay[k+1]) for k in range(0,1280,2)]
    rows=PREFIX+typed+data; start=len(rows)
    open(T+'/ace.bin','wb').write(bytes(b for r in rows for b in r))
    if '--ace' in sys.argv: sys.exit(0)
    print('exploit at %d, loader typed in %d frames, game sent in %d, starts at frame %d'%(HANDOFF,len(typed),len(data),start))
    got=[]; bot=Bot(); done=[None]
    def of(fr,cur):
        if fr==start: got.append(bytes(ram[0x300:0x300+SIZE])==pay[:SIZE])
        if fr>start+5 and z('state') and not done[0]: done[0]=fr
    play(rows,of,lambda fr:(done[0] and fr>done[0]+120) or fr>start+2600,bot.pads)
    for l in bot.log: print('  ',l)
    print('game arrived intact:',got,' state',z('state'),' hp',z('hp'),' gameplay %.1f s'%((len(rows)-start)/60.1))
    if got!=[True] or z('state')!=2: png(T+'/fail.png'); sys.exit('the run did not reach the exit')
    write_fm2(T+'/hangar-breach.fm2',rows,['author World 1-2 exploit: Mikola Lysenko (github.com/mikolalysenko/ratnes)'])
    again=read_fm2(T+'/hangar-breach.fm2'); h=[[],[]]
    for k in (0,1): play(again,lambda fr,c:h[k].append(zlib.crc32(bytes(fb)+bytes(ram))),lambda fr:fr>=len(again)-1)
    if again!=rows or h[0]!=h[1] or z('state')!=2: sys.exit('the saved movie does not replay')
    print('hangar-breach.fm2: %d frames, replays identically'%len(rows))
    pickle.dump(dict(start=start,done=done[0]),open(T+'/run.pkl','wb'))
