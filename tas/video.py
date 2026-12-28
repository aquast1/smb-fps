"""Render the video described in tas/VIDEO.md.  Usage: video.py [--p2] FFMPEG OUT.mp4"""
from run import *
import subprocess
K=C.CDLL(T+'/liboverlay.so'); OUT=(C.c_uint8*(1080*1080*3)).in_dll(K,'out')
P2='--p2' in sys.argv; FFMPEG,OUTFILE=[a for a in sys.argv[1:] if a!='--p2']
if P2:                 # same exploit and loader, but the P2 kernel is sent instead
    from p2bot import P2Bot
    from p2_host import P2Streamer
    pay=open(B+'/p2_stream.bin','rb').read(); pay+=bytes(1280-len(pay))
    rows=PREFIX+type_in(loader,0x80)+list(zip(pay[::2],pay[1::2])); start=len(rows)
    streamer=P2Streamer(); bot=P2Bot(streamer.gs); p1=[0]; won=[None]
    def port2(): return (p1[0],streamer.next_byte(p1[0]))
else:
    rows=read_fm2(T+'/hangar-breach.fm2'); start=pickle.load(open(T+'/run.pkl','rb'))['start']
TITLE=38       # the title screen shows for 10 frames: freeze this one ...
HOLD=72        # ... for this many video frames
ACE=3200       # 4x from here: just before the four enemies that corrupt memory
ff=subprocess.Popen([FFMPEG,'-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgb24','-s','1080x1080','-r','60','-i','-','-c:v','libx264','-preset','medium','-crf','16','-pix_fmt','yuv420p','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-vf','scale=out_color_matrix=bt709:out_range=tv',T+'/v.mp4'],stdin=subprocess.PIPE)
aud={8:bytearray(),4:bytearray(),1:bytearray()}; cnt={8:0,4:0,1:0}; ab=(C.c_int16*200000)()
def emit(cur,speed,rep=1):
    K.compose(fb,cur[0],cur[1],speed)
    for _ in range(rep): ff.stdin.write(bytes(OUT))
def of(fr,cur):
    if P2:
        if fr==start and bytes(ram[0x300:0x800])!=pay: sys.exit('the P2 kernel did not arrive intact')
        if fr>=start: p1[0]=bot.pads()
        if streamer.gs.state==2 and not won[0]: won[0]=fr
    n=L.nes_audio(ab); speed=8 if fr<ACE else 4 if fr<start else 1
    if fr==TITLE: emit((0,0),1,HOLD)
    if fr<=TITLE: return
    aud[speed]+=bytes(ab)[:n*2]
    if fr%speed==0: emit(cur,speed); cnt[speed]+=1
if P2:
    play(rows,of,lambda fr:(won[0] and fr>won[0]+150) or fr>start+2400,port2=port2)
    print('P2 run: state %d, hp %d, ammo %d, kills %d, %d screen flips'%(streamer.gs.state,streamer.gs.players[0].hp,streamer.gs.players[0].ammo,sum(e.hp<=0 for e in streamer.gs.enemies),streamer.flips))
    if streamer.gs.state!=2: sys.exit('the scripted P2 player did not reach the exit')
else:
    play(rows,of,lambda fr:fr>=len(rows)-1)
ff.stdin.close(); ff.wait()
for k in aud: open(T+'/a%d.raw'%k,'wb').write(aud[k])
R='-f s16le -ar 48000 -ac 1 -i'.split()
subprocess.run([FFMPEG,'-y','-loglevel','error','-i',T+'/v.mp4',*R,T+'/a8.raw',*R,T+'/a4.raw',*R,T+'/a1.raw','-filter_complex',
 '[1]atempo=2,atempo=2,atempo=2,volume=0.45,adelay=%d,apad,atrim=0:%f[a];[2]atempo=2,atempo=2,volume=0.45,apad,atrim=0:%f[b];[3]volume=1.6,apad,atrim=0:%f[c];[a][b][c]concat=n=3:v=0:a=1,aformat=channel_layouts=stereo[o]'%(HOLD*1000//60,(HOLD+cnt[8])/60,cnt[4]/60,cnt[1]/60),
 '-map','0:v','-map','[o]','-c:v','copy','-c:a','aac','-b:a','192k','-movflags','+faststart','-shortest',OUTFILE],check=True)
print('title %.1f s, 8x %.1f s, 4x %.1f s, 1x %.1f s'%tuple(q/60 for q in (HOLD,cnt[8],cnt[4],cnt[1])))
