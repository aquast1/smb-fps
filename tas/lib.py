"""Python side of the replay emulator (nes.c): boots SMB with the RAM preset and
reads the published run's inputs."""
import ctypes as C,os,zlib,struct
B=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'build'); T=os.path.join(B,'tas')
L=C.CDLL(T+'/libnes.so')
# RAM as the cartridge swap leaves it: valid (zero) high scores and the warm-boot
# marker, so SMB keeps world N, plus the loader from TASVideos #8991 at $016B.
LOADER=bytes.fromhex('a9018d164085c04a8d1640ad16404a26c090f8a5c060a202206b0195c1ca10f8a000206b0191c2c8c4c190f6206b01f0e5206b0185c3206b0185c26cc200')
def arr(n,ty,c): return (ty*c).in_dll(L,n)
ram=arr('ram',C.c_uint8,2048); fb=arr('fb',C.c_uint32,256*240); vram=arr('vram',C.c_uint8,2048)
def boot():
    d=open(os.environ['SMB_ROM'],'rb').read(); arr('prg',C.c_uint8,32768)[:]=d[16:16+32768]; arr('chr',C.c_uint8,8192)[:]=d[16+32768:16+40960]
    C.c_int.in_dll(L,'prgmask').value=0x7fff; C.c_int.in_dll(L,'vmirror').value=1
    r=bytearray(2048); r[0x16b:0x16b+len(LOADER)]=LOADER; r[0x7fd]=0x16; r[0x7ff]=0xA5; ram[:]=bytes(r); L.nes_reset(); return r
ORD='UDLRSsBA'   # log order: Up Down Left Right Start Select B A
BIT=dict(A=128,B=64,s=32,S=16,U=8,D=4,L=2,R=1)
def rows(n):
    out=[]
    with open(T+'/Input Log.txt') as f:
        for ln in f:
            if ln.startswith('|'):
                p=ln.rstrip('\n').split('|')[-2]; out.append(sum(BIT[ORD[i]] for i,c in enumerate(p) if c!='.'))
                if len(out)>=n: break
    return out
def png(path,w=256,h=240,buf=None):
    b=buf or fb; raw=bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w): raw+=int(b[y*w+x]).to_bytes(3,'big')
    ch=lambda t,d: struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d))
    open(path,'wb').write(b'\x89PNG\r\n\x1a\n'+ch(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+ch(b'IDAT',zlib.compress(bytes(raw)))+ch(b'IEND',b''))
