"""Python side of the replay emulator (nes.c): boots SMB from power-on, reads
and writes FM2 movies."""
import ctypes as C,os,zlib,struct
B=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'build'); T=os.path.join(B,'tas')
L=C.CDLL(T+'/libnes.so')
def arr(n,ty,c): return (ty*c).in_dll(L,n)
ram=arr('ram',C.c_uint8,2048); fb=arr('fb',C.c_uint32,256*240); vram=arr('vram',C.c_uint8,2048)
def boot():
    d=open(os.environ['SMB_ROM'],'rb').read(); arr('prg',C.c_uint8,32768)[:]=d[16:16+32768]; arr('chr',C.c_uint8,8192)[:]=d[16+32768:16+40960]
    C.c_int.in_dll(L,'prgmask').value=0x7fff; C.c_int.in_dll(L,'vmirror').value=1
    ram[:]=bytes(2048); L.nes_reset()
COLS='RLDUTSBA'   # FM2 button order; column i is bit i of the byte the game sees
def read_fm2(path):
    """-> one (pad 1, pad 2) per frame"""
    return [tuple(sum(1<<i for i,c in enumerate(p[:8]) if c not in ' .') for p in l.split('|')[2:4]) for l in open(path) if l[0]=='|']
def write_fm2(path,rows,comments=()):
    f=lambda v:''.join(c if v>>i&1 else '.' for i,c in enumerate(COLS))
    head=['version 3','emuVersion 22020','rerecordCount 0','palFlag 0','romFilename Super Mario Bros. (World)','romChecksum base64:jjYwGG411HcjG/j9UOVM3Q==','guid 00000000-0000-0000-0000-000000000000','fourscore 0','port0 1','port1 1','port2 0',*('comment '+c for c in comments)]
    open(path,'w',newline='\n').write('\n'.join(head+['|%d|%s|%s||'%(1 if k==0 else 0,f(a),f(b)) for k,(a,b) in enumerate(rows)])+'\n')
def png(path,w=256,h=240,buf=None):
    b=buf or fb; raw=bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w): raw+=int(b[y*w+x]).to_bytes(3,'big')
    ch=lambda t,d: struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d))
    open(path,'wb').write(b'\x89PNG\r\n\x1a\n'+ch(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+ch(b'IDAT',zlib.compress(bytes(raw)))+ch(b'IEND',b''))
