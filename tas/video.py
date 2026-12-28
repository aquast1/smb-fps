"""Render the video described in tas/VIDEO.md.  Usage: video.py FFMPEG OUT.mp4"""
from run import *
import subprocess,struct
K=C.CDLL(T+'/liboverlay.so'); OUT=(C.c_uint8*(1920*1080*3)).in_dll(K,'out')
log,ev=pickle.load(open(T+'/run.pkl','rb')); E={e[0]:e for e in ev}; ace,gs=E['ace'][1],E['game'][1]; endf=ev[-1][2]
A4=4210; HOLD=72; TITLE=33
SAMPLE=None
ff=None; nv=0; cnt={}
if not SAMPLE:
    ff=subprocess.Popen([sys.argv[1],'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s','1920x1080','-r','60','-i','-','-c:v','libx264','-preset','medium','-crf','16','-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-vf','scale=out_color_matrix=bt709:out_range=tv',T+'/v.mp4'],stdin=subprocess.PIPE)
aud={0:bytearray(),1:bytearray(),2:bytearray()}; ab=(C.c_int16*200000)()
cap=[('',0)]; seen={}
def say(fr,a,b): seen['c']=(fr,a,b)
prev={}
def captions(fr):
    if fr<=gs+2: return
    d=[z('doors',i) for i in range(3)]; e=[z('ehp',i) for i in range(3)]; hp=z('hp'); st=z('state')
    if not prev: say(fr,'FPS RUNNING','1277 BYTES OF CODE IN NES RAM')
    else:
        if st and not prev['st']: say(fr,'LEVEL COMPLETE','EXIT SWITCH PRESSED')
        elif e!=prev['e']:
            k=[i for i in range(3) if e[i]!=prev['e'][i]][0]
            say(fr,*(('ENEMY DOWN','KOOPAS TAKE TWO HITS') if e[k]==0 else ('HIT!','WOUNDED ENEMIES CHANGE COLOUR')))
        elif d!=prev['d']: say(fr,'DOOR OPENED','ENEMIES CAN COME THROUGH NOW')
        elif fr-seen['c'][0]>150:
            v=z('emin',0)!=255 and e[0]
            say(fr,*[('ENEMIES HUNT YOU','THEY WALK TO YOU CELL BY CELL'),('RAYCAST WALLS','DRAWN WITH MARIO BACKGROUND TILES'),('4 COLUMNS PER FRAME','32 COLUMNS MAKE ONE VIEW'),('UNMODIFIED SMB ROM','THE FPS LIVES ENTIRELY IN RAM')][seen.setdefault('n',0)%4]); seen['n']+=1
    prev.update(d=d,e=e,hp=hp,st=st)
def emit(fr,cur,speed,l1,l2,prog,rep=1):
    global nv
    K.compose(fb,cur[0],cur[1],speed.encode(),l1.encode(),l2.encode(),b'%05d'%fr,prog)
    if SAMPLE:
        if fr in SAMPLE: b=bytes(OUT); png('/tmp/v%d.png'%SAMPLE.index(fr),960,540,[b[(y*2*1920+x*2)*3]<<16|b[(y*2*1920+x*2)*3+1]<<8|b[(y*2*1920+x*2)*3+2] for y in range(540) for x in range(960)])
    else:
        for _ in range(rep): ff.stdin.write(bytes(OUT)) 
    nv+=rep; cnt[speed]=cnt.get(speed,0)+rep
def of(fr,cur,ph):
    n=L.nes_audio(ab); seg=0 if fr<A4 else 1 if fr<gs else 2; aud[seg]+=bytes(ab)[:n*2] if fr>TITLE else b''
    captions(fr)
    if fr==TITLE: emit(fr,cur,'8X','SUPER MARIO BROS.','TITLE HELD FOR A SECOND, THEN 8X',-1,HOLD)
    if fr<TITLE: return
    if seg==0:
        if fr%8==0: emit(fr,cur,'8X','WORLD N-1' if fr<2320 else 'WORLD N-2','GLITCHED WORLD, FROM PRESET RAM',-1)
    elif seg==1:
        if fr%4==0:
            if fr<=ace: emit(fr,cur,'4X','ACE SETUP','BEATING BOWSER MAKES SMB RUN RAM',-1)
            else: b=min(1280,max(0,(fr-ace-1)*2)); emit(fr,cur,'4X','LOADING VIA BOTH CONTROLLERS','%04d / 1280 BYTES'%b,b)
    else: emit(fr,cur,'1X',seen['c'][1] if 'c' in seen else 'FPS RUNNING',seen['c'][2] if 'c' in seen else '',-1)
run(replay=log,onframe=of)
if not SAMPLE:
    ff.stdin.close(); ff.wait()
    for k in aud: open(T+'/a%d.raw'%k,'wb').write(aud[k])
print(cnt,'video frames',nv,'seconds',round(nv/60,1))
R='-f s16le -ar 48000 -ac 1 -i'.split(); s8,s4,s1=((cnt['8X']-HOLD)/60,cnt['4X']/60,cnt['1X']/60)
subprocess.run([sys.argv[1],'-y','-loglevel','error','-i',T+'/v.mp4',*R,T+'/a0.raw',*R,T+'/a1.raw',*R,T+'/a2.raw','-filter_complex',
 '[1]atempo=2,atempo=2,atempo=2,volume=0.45,adelay=%d,apad,atrim=0:%f[a];[2]atempo=2,atempo=2,volume=0.45,apad,atrim=0:%f[b];[3]volume=1.6,apad,atrim=0:%f[c];[a][b][c]concat=n=3:v=0:a=1,aformat=channel_layouts=stereo[o]'%(HOLD*1000//60,HOLD/60+s8,s4,s1),
 '-map','0:v','-map','[o]','-c:v','copy','-c:a','aac','-b:a','192k','-movflags','+faststart','-shortest',sys.argv[2]],check=True)
