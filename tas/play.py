#!/usr/bin/env python3
"""Play the RAM edition the way it is meant to start: boots your own SMB ROM,
replays the World 1-2 exploit, then gives you controller 1 on the FPS's first
frame. Needs SDL2 and a C compiler.  Usage: play.py [SMB_ROM]"""
import ctypes as C, os, subprocess, sys, time
H=os.path.dirname(os.path.abspath(__file__))
D=os.environ.get('SMB_FPS_DATA') or (os.path.join(H,'..','build','tas') if os.path.exists(os.path.join(H,'run.py')) else H)
TEST='--test' in sys.argv; args=[a for a in sys.argv[1:] if a[0]!='-']
ROM=args[0] if args else os.environ.get('SMB_ROM',os.path.expanduser('~/.local/share/smb-doom/smb.nes'))
SO=os.path.join(D,'libplay.so'); SRC=os.path.join(H,'nes.c')
if not os.path.exists(SO) or os.path.getmtime(SO)<os.path.getmtime(SRC):
    subprocess.run(['cc','-O2','-shared','-fPIC','-o',SO,SRC,'-lm'],check=True)
L=C.CDLL(SO); arr=lambda n,t,c:(t*c).in_dll(L,n)
ram=arr('ram',C.c_uint8,2048); fb=arr('fb',C.c_uint32,256*240)
raw=open(os.path.join(D,'ace.bin'),'rb').read(); ROWS=list(zip(raw[::2],raw[1::2])); START=len(ROWS)
pay=raw[-1280:]                      # the game itself, sent through both controllers
ACE=3200                            # 8x up to here, 4x until the FPS, as in the video
A,B,UP,DOWN,LEFT,RIGHT,ST=128,64,8,4,2,1,16
KEYS={82:UP,81:DOWN,80:LEFT,79:RIGHT,26:UP,22:DOWN,4:LEFT,7:RIGHT,29:B,44:B,27:A,8:A,40:ST}   # SDL scancodes
PAD={0:A,1:B,2:B,11:UP,12:DOWN,13:LEFT,14:RIGHT,6:ST}                                          # SDL gamepad buttons
S=C.CDLL(os.environ.get('SDL2_LIB','libSDL2-2.0.so.0')); P=C.c_void_p
for f in ('CreateWindow','CreateRenderer','CreateTexture','GameControllerOpen'): getattr(S,'SDL_'+f).restype=P
S.SDL_GetError.restype=C.c_char_p; S.SDL_GetQueuedAudioSize.restype=C.c_uint32
def ok(v):
    if not v: sys.exit('SDL: '+S.SDL_GetError().decode())
    return v
class Spec(C.Structure): _fields_=[('freq',C.c_int),('fmt',C.c_uint16),('ch',C.c_uint8),('sil',C.c_uint8),('samples',C.c_uint16),('pad',C.c_uint16),('size',C.c_uint32),('cb',P),('ud',P)]
S.SDL_SetHint(b'SDL_RENDER_SCALE_QUALITY',b'0')
ok(S.SDL_Init(0x20|0x10|0x2000)==0)
win=P(ok(S.SDL_CreateWindow(b'SMB FPS',0x2FFF0000,0x2FFF0000,768,720,0x20)))
ren=P(ok(S.SDL_CreateRenderer(win,-1,0))); S.SDL_RenderSetLogicalSize(ren,256,240)
tex=P(ok(S.SDL_CreateTexture(ren,370546692,1,256,240)))
dev=S.SDL_OpenAudioDevice(None,0,C.byref(Spec(48000,0x8010,1,0,1024,0,0,None,None)),None,0)
if dev: S.SDL_PauseAudioDevice(dev,0)
abuf=(C.c_int16*200000)(); ev=(C.c_uint8*128)()
def i32(o): return int.from_bytes(bytes(ev[o:o+4]),'little')
held=seen=0; pads=[]; slow=False; full=False
def title(t): S.SDL_SetWindowTitle(win,t.encode()); print(t,flush=True)
def boot():
    global fr,cur
    d=open(ROM,'rb').read()
    if len(d)<40976 or d[:6]!=b'NES\x1a\x02\x01': sys.exit(ROM+' is not the Super Mario Bros. (World) ROM')
    arr('prg',C.c_uint8,32768)[:]=d[16:32784]; arr('chr',C.c_uint8,8192)[:]=d[32784:40976]
    C.c_int.in_dll(L,'prgmask').value=0x7fff; C.c_int.in_dll(L,'vmirror').value=1
    ram[:]=bytes(2048); L.nes_reset(); fr=0; cur=(0,0)
    title('SMB FPS - running the ACE (T: normal speed)')
def events():
    global held,seen,slow,full
    while S.SDL_PollEvent(ev):
        t=i32(0)
        if t==0x100: return False
        if t in (0x300,0x301):
            k=i32(16); b=KEYS.get(k,0)
            if t==0x301: held&=~b; continue
            held|=b; seen|=b
            if ev[13]: continue
            if k==41: return False
            if k==21: boot()
            if k==23: slow=not slow
            if k==9: full=not full; S.SDL_SetWindowFullscreen(win,0x1001 if full else 0)
        elif t==0x653:
            g=S.SDL_GameControllerOpen(i32(8))
            if g: pads.append(P(g))
        elif t==0x200 and ev[12]==13: held=0      # focus lost: release everything
    return True
def buttons():
    global seen
    b=held|seen; seen=0
    for g in pads:
        for k,v in PAD.items():
            if S.SDL_GameControllerGetButton(g,k): b|=v
        x,y=(C.c_int16(S.SDL_GameControllerGetAxis(g,a)).value for a in (0,1))
        b|=(RIGHT if x>12000 else LEFT if x<-12000 else 0)|(DOWN if y>16000 else UP if y<-16000 else 0)
    return b
def frame():
    global fr,cur
    while True:
        e=L.nes_run()
        if e==1:
            cur=ROWS[fr+1] if fr+1<START else (buttons(),0)
            L.nes_latch(*cur)
        elif e==2: break
        else: sys.exit('the emulated CPU jammed at frame %d'%fr)
    fr+=1
    if fr==START:
        if bytes(ram[0x300:0x300+len(pay)])!=pay: sys.exit('the game did not arrive in RAM intact')
        title('SMB FPS - arrows/WASD move, Z/Space shoot, X/E use, F fullscreen, R replay, Esc quit')
def draw():
    S.SDL_UpdateTexture(tex,None,fb,1024); S.SDL_RenderClear(ren); S.SDL_RenderCopy(ren,tex,None,None)
def shown():
    """How many different colours the window itself holds (0 = nothing drawn)."""
    w,h=C.c_int(),C.c_int(); S.SDL_GetRendererOutputSize(ren,C.byref(w),C.byref(h)); n=w.value*h.value
    px=(C.c_uint32*n)(); r=S.SDL_RenderReadPixels(ren,None,370546692,px,w.value*4)
    return len({v&0xffffff for v in px[::97]}) if r==0 else -1
def key(sc,down):
    e=(C.c_uint8*128)(); e[0:4]=(0x300 if down else 0x301).to_bytes(4,'little'); e[16:20]=sc.to_bytes(4,'little'); S.SDL_PushEvent(e)
boot(); due=time.perf_counter(); told=False
if TEST:
    LB={p[2][1:]:int(p[1],16) for p in (l.split() for l in open(os.path.join(D,'..','doom_ram.lbl'))) if len(p)==3}
    z=lambda n:ram[LB[n]]; pos=lambda:(z('pxh'),z('pxl'),z('pyh'),z('pyl'))
    def run(n):
        for _ in range(n): events(); frame()
    run(START+60); draw(); print('colours in window:',shown()); p,a,m=pos(),z('ang'),z('ammo')
    run(120); idle=pos()==p and z('ang')==a and z('ammo')==m
    key(82,1); run(60); key(82,0); run(20); moved=pos()!=p
    key(79,1); run(40); key(79,0); run(20); turned=z('ang')!=a
    key(29,1); key(29,0); run(30); shot=z('ammo')==m-1
    key(21,1); key(21,0); events(); again=fr==0; run(START+60)
    print('idle until you press:',idle,' walk:',moved,' turn:',turned,' shoot (quick tap):',shot,' replay:',again and z('ammo')==m)
    sys.exit(not(idle and moved and turned and shot and again))
while events():
    speed=1 if slow or fr>=START else 8 if fr<ACE else 4
    for _ in range(speed): frame()
    n=L.nes_audio(abuf)
    if dev:
        if S.SDL_GetQueuedAudioSize(dev)>14400: S.SDL_ClearQueuedAudio(dev)
        if speed==1: S.SDL_QueueAudio(dev,abuf,n*2)
    draw()
    if not told and fr>START+30: told=True; print('colours in window: %d, driver %s'%(shown(),C.cast(S.SDL_GetCurrentVideoDriver,C.CFUNCTYPE(C.c_char_p))().decode()),flush=True)
    S.SDL_RenderPresent(ren)
    due=max(due+1/60.0988,time.perf_counter()-.05); time.sleep(max(0,due-time.perf_counter()))
S.SDL_Quit()
