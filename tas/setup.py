"""Download the World 1-2 exploit movie (Mikola Lysenko's ratnes, MIT License) and
write the overlay font."""
import hashlib,os,sys,urllib.request
R=os.path.dirname(os.path.dirname(os.path.abspath(__file__))); T=R+'/build/tas'; os.makedirs(T,exist_ok=True)
sys.path.insert(0,R+'/tools')
from gen_chr import FONT
URL='https://raw.githubusercontent.com/mikolalysenko/ratnes/afdffccf3aa00fc9e653eec53beaec552ab82b9e/runs/mario-3416.fm2'
SHA='1bf7fefecce9ec603baccada5c25d371f4add1404445a85749592ff40ba11d4e'
if not os.path.exists(T+'/mario-3416.fm2'):
    d=urllib.request.urlopen(URL).read()
    if hashlib.sha256(d).hexdigest()!=SHA: sys.exit('mario-3416.fm2 is not the expected file')
    open(T+'/mario-3416.fm2','wb').write(d)
F=dict(FONT); e='.....'
F.update({'.':[e]*5+['.##..','.##..'],':':[e,'.##..','.##..',e,'.##..','.##..',e],'/':['....#','...#.','...#.','..#..','.#...','.#...','#....'],
 '+':[e,'..#..','..#..','#####','..#..','..#..',e],'-':[e]*3+['#####']+[e]*3,'#':['.#.#.','.#.#.','#####','.#.#.','#####','.#.#.','.#.#.'],
 '(':['...#.','..#..','.#...','.#...','.#...','..#..','...#.'],')':['.#...','..#..','...#.','...#.','...#.','..#..','.#...'],
 ',':[e]*4+['.##..','..#..','.#...'],'!':['..#..']*5+[e,'..#..']})
open(T+'/font.h','w').write('static const unsigned char GL[128][7]={'+','.join('[%d]={%s}'%(ord(k),','.join(str(int(r.replace('#','1').replace('.','0'),2)) for r in v)) for k,v in F.items())+'};\n')
