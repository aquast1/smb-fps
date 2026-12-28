"""Download the published run (TASVideos #8991 by OnehundredthCoin) and write the
overlay font. The run's inputs are not stored in this repo."""
import io,os,sys,urllib.request,zipfile
R=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); T=R+'/build/tas'; os.makedirs(T,exist_ok=True)
sys.path.insert(0,R+'/tools')
from gen_chr import FONT
if not os.path.exists(T+'/Input Log.txt'):
    q=urllib.request.Request('https://tasvideos.org/8991S?handler=Download',headers={'User-Agent':'smb-fps'})
    z=zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(q).read())); z=zipfile.ZipFile(io.BytesIO(z.read(z.namelist()[0])))
    with z.open('Input Log.txt') as f, open(T+'/Input Log.txt','wb') as o: o.write(f.read(400000))  # up to the exploit
F=dict(FONT); e='.....'
F.update({'.':[e]*5+['.##..','.##..'],':':[e,'.##..','.##..',e,'.##..','.##..',e],'/':['....#','...#.','...#.','..#..','.#...','.#...','#....'],
 '+':[e,'..#..','..#..','#####','..#..','..#..',e],'-':[e]*3+['#####']+[e]*3,'#':['.#.#.','.#.#.','#####','.#.#.','#####','.#.#.','.#.#.'],
 '(':['...#.','..#..','.#...','.#...','.#...','..#..','...#.'],')':['.#...','..#..','...#.','...#.','...#.','..#..','.#...'],
 ',':[e]*4+['.##..','..#..','.#...'],'!':['..#..']*5+[e,'..#..']})
open(T+'/font.h','w').write('static const unsigned char GL[128][7]={'+','.join('[%d]={%s}'%(ord(k),','.join(str(int(r.replace('#','1').replace('.','0'),2)) for r in v)) for k,v in F.items())+'};\n')
