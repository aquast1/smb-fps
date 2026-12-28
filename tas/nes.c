// Small NROM NES emulator for replaying input logs: bus-cycle CPU, scanline PPU, APU.
#include <stdint.h>
#include <string.h>
#include <math.h>
typedef uint8_t u8; typedef uint16_t u16;
u8 ram[2048],prg[32768],chr[8192],vram[2048],pal[32],oam[256]; int prgmask;
static u8 A,X,Y,S,P,bus; static u16 PC; long long cyc;
static int sl,dot,odd,nmi_line,nmi_pend; static u8 ctrl,mask,stat,oaddr,rbuf,fx,w,iobus; static u16 v,t;
static int s0x; uint32_t fb[256*240]; int frame_done,latch_req; static u8 strobe; static u8 sh[2]; u8 pads[2]; int vmirror=1; int jam;
// colours: 2C02-like
static const uint32_t PALT[64]={0x626262,0x001FB2,0x2404C8,0x5200B2,0x730076,0x800024,0x730B00,0x522800,0x244400,0x005700,0x005C00,0x005324,0x003C76,0,0,0,
0xABABAB,0x0D57FF,0x4B30FF,0x8A13FF,0xBC08D6,0xD21269,0xC72E00,0x9D5400,0x607B00,0x209800,0x00A300,0x009942,0x007DB4,0,0,0,
0xFFFFFF,0x53AEFF,0x9085FF,0xD365FF,0xFF57FF,0xFF5DCF,0xFF7757,0xFA9E00,0xBDC700,0x7AE700,0x43F611,0x26EF7E,0x2CD5F6,0x4E4E4E,0,0,
0xFFFFFF,0xB6E1FF,0xCED1FF,0xE9C3FF,0xFFBCFF,0xFFBDF4,0xFFC6C3,0xFFD59A,0xE9E681,0xCEF481,0xB6FB9A,0xA9FAC3,0xA9F0F4,0xB8B8B8,0,0};
// ---- APU
static const u8 LEN[32]={10,254,20,2,40,4,80,6,160,8,60,10,14,12,26,14,12,16,24,18,48,20,96,22,192,24,72,26,16,28,32,30};
static const u8 DUTY[4]={0x40,0x60,0x78,0x9F}; static const u16 NP[16]={4,8,16,32,64,96,128,160,202,254,380,508,762,1016,2034,4068};
typedef struct{int en,duty,seq,per,tim,len,halt,cv,vol,envs,envd,envdiv,swen,swp,swn,sws,swrl,swdiv,ch;}Pu; static Pu pu[2];
static int ten,tper,ttim,tseq,tlen,tctl,tlin,trl,tlrl; static int nen,nper,ntim,nlen,nhalt,ncv,nvol,nenvs,nenvd,nenvdiv,nmode,nsh=1;
static int fcmode,fccnt; int16_t abuf[200000]; int an; static double acc,asum; static int ac; static double hp,lpprev; static int noise_trig;
static int swt(Pu*p){int d=p->per>>p->sws;return p->swn?p->per-d-(p->ch==0):p->per+d;}
static void env(int*s,int*d,int*dv,int vol,int loop){if(*s){*s=0;*d=15;*dv=vol;}else if(*dv==0){*dv=vol;if(*d)(*d)--;else if(loop)*d=15;}else(*dv)--;}
static void quarter(void){for(int i=0;i<2;i++)env(&pu[i].envs,&pu[i].envd,&pu[i].envdiv,pu[i].vol,pu[i].halt);env(&nenvs,&nenvd,&nenvdiv,nvol,nhalt);
 if(trl)tlin=tlrl;else if(tlin)tlin--;if(!tctl)trl=0;}
static void half(void){for(int i=0;i<2;i++){Pu*p=&pu[i];if(p->len&&!p->halt)p->len--;int tg=swt(p);if(p->swdiv==0&&p->swen&&p->sws&&p->per>=8&&tg<=0x7ff)p->per=tg;if(p->swdiv==0||p->swrl){p->swdiv=p->swp;p->swrl=0;}else p->swdiv--;}
 if(tlen&&!tctl)tlen--;if(nlen&&!nhalt)nlen--;}
static void aw(int r,u8 d){if(r<8){Pu*p=&pu[r>>2];p->ch=r>>2;switch(r&3){case 0:p->duty=d>>6;p->halt=d>>5&1;p->cv=d>>4&1;p->vol=d&15;break;case 1:p->swen=d>>7;p->swp=d>>4&7;p->swn=d>>3&1;p->sws=d&7;p->swrl=1;break;case 2:p->per=(p->per&0x700)|d;break;case 3:p->per=(p->per&0xff)|(d&7)<<8;if(p->en)p->len=LEN[d>>3];p->envs=1;p->seq=0;}}
 else switch(r){case 8:tctl=d>>7;tlrl=d&127;break;case 10:tper=(tper&0x700)|d;break;case 11:tper=(tper&255)|(d&7)<<8;if(ten)tlen=LEN[d>>3];trl=1;break;
 case 12:nhalt=d>>5&1;ncv=d>>4&1;nvol=d&15;break;case 14:nmode=d>>7;nper=NP[d&15];break;case 15:if(nen)nlen=LEN[d>>3];nenvs=1;noise_trig++;break;
 case 0x15:pu[0].en=d&1;pu[1].en=d>>1&1;ten=d>>2&1;nen=d>>3&1;if(!pu[0].en)pu[0].len=0;if(!pu[1].en)pu[1].len=0;if(!ten)tlen=0;if(!nen)nlen=0;break;
 case 0x17:fcmode=d>>7;fccnt=0;if(fcmode){quarter();half();}}}
static void atick(void){fccnt++;if(fccnt==7457||fccnt==22371)quarter();else if(fccnt==14913){quarter();half();}else if(!fcmode&&fccnt==29829){quarter();half();}else if(!fcmode&&fccnt>=29830)fccnt=0;else if(fcmode&&fccnt==37281){quarter();half();}else if(fcmode&&fccnt>=37282)fccnt=0;
 if(tlen&&tlin&&tper>1){if(ttim==0){ttim=tper;tseq=(tseq+1)&31;}else ttim--;}
 if(cyc&1){for(int i=0;i<2;i++){Pu*p=&pu[i];if(p->tim==0){p->tim=p->per;p->seq=(p->seq+1)&7;}else p->tim--;}}
 if(ntim==0){ntim=nper?nper-1:0;int f=(nsh^(nsh>>(nmode?6:1)))&1;nsh=(nsh>>1)|f<<14;}else ntim--;
 int o[2];for(int i=0;i<2;i++){Pu*p=&pu[i];o[i]=(p->len&&p->per>=8&&swt(p)<=0x7ff&&(DUTY[p->duty]>>(7-p->seq)&1))?(p->cv?p->vol:p->envd):0;}
 int tr=tseq<16?15-tseq:tseq-16;int n=(nlen&&!(nsh&1))?(ncv?nvol:nenvd):0;
 double pp=o[0]+o[1]?95.88/(8128.0/(o[0]+o[1])+100):0,q=tr/8227.0+n/12241.0,tt=q>0?159.79/(1/q+100):0;
 asum+=pp+tt;ac++;acc+=800.0/29780.5;if(acc>=1){acc-=1;double s=asum/ac;asum=0;ac=0;hp+=(s-hp)*0.005;lpprev+=((s-hp)-lpprev)*0.8;double z=lpprev*30000;if(z>32767)z=32767;if(z<-32768)z=-32768;if(an<200000)abuf[an++]=(int16_t)z;}}
// ---- PPU
static u8*nt(int a){a&=0xfff;return &vram[vmirror?(a&0x7ff):((a&0x3ff)|(a>>1&0x400))];}
static u8 pr(int a){a&=0x3fff;if(a<0x2000)return chr[a];if(a<0x3f00)return *nt(a);a&=31;if((a&19)==16)a&=15;return pal[a];}
static void pw(int a,u8 d){a&=0x3fff;if(a<0x2000)return;if(a<0x3f00){*nt(a)=d;return;}a&=31;if((a&19)==16)a&=15;pal[a]=d&63;}
static void line(int y){u8 bg[264],out[256];s0x=-1;memset(bg,0,sizeof bg);int ren=mask&0x18;
 if(mask&8){u16 vv=v;for(int i=0;i<33;i++){int tile=*nt(vv),fy=vv>>12&7;int a=(ctrl>>4&1)*0x1000+tile*16+fy;int at=*nt(0x3c0|(vv&0xc00)|(vv>>4&0x38)|(vv>>2&7));int pl=at>>((vv>>4&4)|(vv&2))&3;u8 l=chr[a],h=chr[a+8];
  for(int b=0;b<8;b++){int c=(l>>(7-b)&1)|(h>>(7-b)&1)<<1;int x=i*8+b-fx;if(x>=0&&x<256)bg[x]=c?pl*4+c:0;}
  if((vv&31)==31)vv=(vv&~31)^0x400;else vv++;}
  if(!(mask&2))memset(bg,0,8);}
 memcpy(out,bg,256);
 if(mask&16){u8 sp[256]={0},pri[256],z[256]={0};int n=0,H=ctrl&0x20?16:8;for(int i=0;i<64;i++){int d=y-1-oam[i*4];if(d<0||d>=H)continue;if(++n>8){stat|=0x20;break;}
   int at=oam[i*4+2],tl=oam[i*4+1];if(at&0x80)d=H-1-d;int a=H==16?((tl&1)*0x1000+(tl&0xfe)*16+(d&7)+(d&8?16:0)):((ctrl>>3&1)*0x1000+tl*16+d);u8 l=chr[a],h=chr[a+8];
   for(int b=0;b<8;b++){int x=oam[i*4+3]+b;if(x>255||(x<8&&!(mask&4)))continue;int k=at&0x40?b:7-b;int c=(l>>k&1)|(h>>k&1)<<1;if(!c)continue;if(i==0&&bg[x]&&x<255&&s0x<0)s0x=x;if(!sp[x]){sp[x]=16+(at&3)*4+c;pri[x]=at>>5&1;}}}
  for(int x=0;x<256;x++)if(sp[x]&&(!pri[x]||!bg[x]))out[x]=sp[x];}
 for(int x=0;x<256;x++)fb[y*256+x]=PALT[ren?pal[out[x]&31&(out[x]?31:0)]:pal[(v&0x3f00)==0x3f00?0:0]];}
static void ptick(void){int ren=mask&0x18;dot++;if(dot==340&&sl==261&&odd&&ren){dot=341;}
 if(dot>=341){dot=0;if(++sl==262){sl=0;odd^=1;}}
 if(sl<240){if(dot==1)line(sl);if(s0x>=0&&dot==s0x+2)stat|=0x40;}
 if(ren&&(sl<240||sl==261)){if(dot==256){if((v&0x7000)!=0x7000)v+=0x1000;else{v&=~0x7000;int y=v>>5&31;if(y==29){y=0;v^=0x800;}else if(y==31)y=0;else y++;v=(v&~0x3e0)|y<<5;}}
  if(dot==257)v=(v&~0x41f)|(t&0x41f);if(sl==261&&dot==280)v=(v&0x41f)|(t&~0x41f&0x7fff);}
 if(sl==241&&dot==1){stat|=0x80;frame_done=1;}if(sl==261&&dot==1){stat&=0x1f;s0x=-1;}
 int l=(stat&0x80)&&(ctrl&0x80);if(l&&!nmi_line)nmi_pend=1;nmi_line=l;}
static void tick(void){ptick();ptick();ptick();atick();cyc++;}
static u8 rd(u16 a){tick();if(a<0x2000)bus=ram[a&2047];else if(a<0x4000){switch(a&7){case 2:iobus=(stat&0xe0)|(iobus&31);stat&=0x7f;w=0;nmi_line=0;break;case 4:iobus=oam[oaddr];break;case 7:{u16 q=v&0x3fff;if(q>=0x3f00){iobus=pr(q);rbuf=*nt(q);}else{iobus=rbuf;rbuf=pr(q);}v+=ctrl&4?32:1;}}bus=iobus;}
 else if(a==0x4016||a==0x4017){int k=a&1;int b=strobe?pads[k]>>7:sh[k]>>7;if(!strobe)sh[k]=sh[k]<<1|1;bus=(bus&0xe0)|(b&1);}
 else if(a==0x4015)return (pu[0].len>0)|(pu[1].len>0)<<1|(tlen>0)<<2|(nlen>0)<<3;
 else if(a>=0x8000)bus=prg[a&prgmask];return bus;}
static void wr(u16 a,u8 d){tick();bus=d;if(a<0x2000)ram[a&2047]=d;else if(a<0x4000){iobus=d;switch(a&7){case 0:ctrl=d;t=(t&~0xc00)|(d&3)<<10;break;case 1:mask=d;break;case 3:oaddr=d;break;case 4:oam[oaddr++]=d;break;
  case 5:if(!w){fx=d&7;t=(t&~31)|d>>3;}else t=(t&~0x73e0)|(d&7)<<12|(d&0xf8)<<2;w^=1;break;case 6:if(!w)t=(t&255)|(d&63)<<8;else{t=(t&0x7f00)|d;v=t;}w^=1;break;case 7:pw(v,d);v+=ctrl&4?32:1;}}
 else if(a==0x4014){tick();if(cyc&1)tick();for(int i=0;i<256;i++){u8 q=rd(d<<8|i);tick();oam[(u8)(oaddr+i)]=q;}}
 else if(a==0x4016){if((strobe&1)&&!(d&1))latch_req=1;strobe=d&1;}
 else if(a<0x4018)aw(a-0x4000,d);}
// ---- CPU
#define NZ(x) (P=(P&0x7d)|((x)&0x80)|(((x)&0xff)?0:2))
static void push(u8 d){wr(0x100|S--,d);} static u8 pop(void){return rd(0x100|++S);}
static u16 zpw(u8 z){u16 l=rd(z);return l|rd((u8)(z+1))<<8;}
static u16 am(int m,int wrt){u16 a,b;switch(m){case 1:return PC++;case 2:return rd(PC++);case 3:a=rd(PC++);rd(a);return (u8)(a+X);case 4:a=rd(PC++);rd(a);return (u8)(a+Y);
 case 5:a=rd(PC++);a|=rd(PC++)<<8;return a;case 6:case 7:a=rd(PC++);a|=rd(PC++)<<8;b=a+(m==6?X:Y);if(wrt||((a^b)&0xff00))rd((a&0xff00)|(b&0xff));return b;
 case 8:a=rd(PC++);rd(a);return zpw(a+X);case 9:a=zpw(rd(PC++));b=a+Y;if(wrt||((a^b)&0xff00))rd((a&0xff00)|(b&0xff));return b;}return 0;}
static void adc(u8 m){int r=A+m+(P&1);P=(P&~0x41)|(r>255)|(((A^r)&(m^r)&0x80)?0x40:0);A=r;NZ(A);}
static void cmp(u8 r,u8 m){P=(P&~1)|(r>=m);NZ((u8)(r-m));}
static void br(int c){int8_t o=rd(PC++);if(c){rd(PC);u16 n=PC+o;if((n^PC)&0xff00)rd((PC&0xff00)|(n&255));PC=n;}}
static u8 shf(int k,u8 d){int c=P&1;switch(k){case 0:P=(P&~1)|d>>7;d<<=1;break;case 1:P=(P&~1)|d>>7;d=d<<1|c;break;case 2:P=(P&~1)|(d&1);d>>=1;break;case 3:P=(P&~1)|(d&1);d=d>>1|c<<7;break;case 6:d--;break;case 7:d++;}NZ(d);return d;}
static void intr(u16 vec,int b){push(PC>>8);push(PC);push(P|0x20|b);P|=4;u16 l=rd(vec);PC=l|rd(vec+1)<<8;}
static void step(void){if(nmi_pend){nmi_pend=0;rd(PC);rd(PC);intr(0xfffa,0);return;}
 u8 op=rd(PC++);int hi=op>>5,m=op>>2&7,cc=op&3;u16 a;u8 d;
 switch(op){case 0x00:rd(PC++);intr(0xfffe,16);return;case 0x20:{u16 l=rd(PC++);rd(0x100|S);push(PC>>8);push(PC);PC=l|rd(PC)<<8;return;}
 case 0x40:rd(PC);rd(0x100|S);P=(pop()&0xcf)|0x20;PC=pop();PC|=pop()<<8;return;case 0x60:rd(PC);rd(0x100|S);PC=pop();PC|=pop()<<8;rd(PC++);return;
 case 0x4c:PC=am(5,0);return;case 0x6c:a=am(5,0);d=rd(a);PC=d|rd((a&0xff00)|(u8)(a+1))<<8;return;
 case 0x10:br(!(P&128));return;case 0x30:br(P&128);return;case 0x50:br(!(P&64));return;case 0x70:br(P&64);return;case 0x90:br(!(P&1));return;case 0xb0:br(P&1);return;case 0xd0:br(!(P&2));return;case 0xf0:br(P&2);return;
 case 0x08:rd(PC);push(P|0x30);return;case 0x28:rd(PC);rd(0x100|S);P=(pop()&0xcf)|0x20;return;case 0x48:rd(PC);push(A);return;case 0x68:rd(PC);rd(0x100|S);A=pop();NZ(A);return;
 case 0x18:rd(PC);P&=~1;return;case 0x38:rd(PC);P|=1;return;case 0x58:rd(PC);P&=~4;return;case 0x78:rd(PC);P|=4;return;case 0xb8:rd(PC);P&=~64;return;case 0xd8:rd(PC);P&=~8;return;case 0xf8:rd(PC);P|=8;return;
 case 0x88:rd(PC);Y--;NZ(Y);return;case 0xc8:rd(PC);Y++;NZ(Y);return;case 0xca:rd(PC);X--;NZ(X);return;case 0xe8:rd(PC);X++;NZ(X);return;
 case 0x8a:rd(PC);A=X;NZ(A);return;case 0x98:rd(PC);A=Y;NZ(A);return;case 0xa8:rd(PC);Y=A;NZ(Y);return;case 0xaa:rd(PC);X=A;NZ(X);return;case 0xba:rd(PC);X=S;NZ(X);return;case 0x9a:rd(PC);S=X;return;case 0xea:rd(PC);return;
 case 0x24:case 0x2c:d=rd(am(op==0x24?2:5,0));P=(P&0x3d)|(d&0xc0)|((A&d)?0:2);return;
 case 0x0a:case 0x2a:case 0x4a:case 0x6a:rd(PC);A=shf(hi,A);return;
 case 0xa0:case 0xa4:case 0xb4:case 0xac:case 0xbc:Y=rd(am(op==0xa0?1:op==0xa4?2:op==0xb4?3:op==0xac?5:6,0));NZ(Y);return;
 case 0xa2:case 0xa6:case 0xb6:case 0xae:case 0xbe:X=rd(am(op==0xa2?1:op==0xa6?2:op==0xb6?4:op==0xae?5:7,0));NZ(X);return;
 case 0x84:case 0x94:case 0x8c:wr(am(op==0x84?2:op==0x94?3:5,1),Y);return;case 0x86:case 0x96:case 0x8e:wr(am(op==0x86?2:op==0x96?4:5,1),X);return;
 case 0xc0:case 0xc4:case 0xcc:cmp(Y,rd(am(op==0xc0?1:op==0xc4?2:5,0)));return;case 0xe0:case 0xe4:case 0xec:cmp(X,rd(am(op==0xe0?1:op==0xe4?2:5,0)));return;}
 static const int M1[8]={8,2,1,5,9,3,7,6};static const int M2[8]={1,2,0,5,0,3,0,6};
 if(cc==1){if(op==0x89){jam=op;return;}a=am(M1[m],hi==4);if(hi==4){wr(a,A);return;}d=rd(a);switch(hi){case 0:A|=d;NZ(A);break;case 1:A&=d;NZ(A);break;case 2:A^=d;NZ(A);break;case 3:adc(d);break;case 5:A=d;NZ(A);break;case 6:cmp(A,d);break;case 7:adc(d^255);}return;}
 if(cc==2&&(m&1)&&hi!=4&&hi!=5){a=am(M2[m],1);d=rd(a);wr(a,d);d=shf(hi,d);wr(a,d);return;}
 // undocumented opcodes: the 1-2 glitch runs game data as code
 if((op&0x1f)==0x1a){rd(PC);return;} // NOP
 if(op==0x80||op==0x82||op==0xc2||op==0xe2||op==0x89){rd(PC++);return;}
 if(cc==0&&(m&1)){rd(am(m==1?2:m==3?5:m==5?3:6,0));return;} // NOP with a read; the real opcodes were handled above
 if(cc==3&&m!=2){static const int M3[8]={8,2,0,5,9,3,7,6};int q=M3[m];if(hi==4||hi==5){if(m==5)q=4;if(m==7)q=7;}
  if(hi==4){if(m!=4&&m<6){wr(am(q,1),A&X);return;}}
  else if(hi==5){if(m!=6){A=X=rd(am(q,0));NZ(A);return;}}
  else{a=am(q,1);d=rd(a);wr(a,d);d=shf(hi,d);wr(a,d);switch(hi){case 0:A|=d;NZ(A);break;case 1:A&=d;NZ(A);break;case 2:A^=d;NZ(A);break;case 3:adc(d);break;case 6:cmp(A,d);break;case 7:adc(d^255);}return;}}
 if(cc==3&&m==2){d=rd(PC++);switch(hi){case 0:case 1:A&=d;NZ(A);P=(P&~1)|A>>7;return;case 2:A&=d;A=shf(2,A);return;
  case 3:A&=d;A=A>>1|(P&1)<<7;NZ(A);P=(P&~0x41)|(A>>6&1)|((A>>6^A>>5)&1)<<6;return;case 6:{u8 r=A&X;P=(P&~1)|(r>=d);X=r-d;NZ(X);return;}case 7:adc(d^255);return;}PC--;}
 jam=op?op:1;}
// Power-on: everything the emulator remembers is cleared, so runs cannot affect each other.
static void clear(void){memset(vram,0,2048);memset(pal,0,32);memset(oam,0,256);bus=0;nmi_line=nmi_pend=0;ctrl=mask=stat=oaddr=rbuf=fx=w=iobus=0;v=t=0;s0x=-1;frame_done=latch_req=0;strobe=0;sh[0]=sh[1]=pads[0]=pads[1]=0;jam=0;
 memset(pu,0,sizeof pu);ten=tper=ttim=tseq=tlen=tctl=tlin=trl=tlrl=nen=nper=ntim=nlen=nhalt=ncv=nvol=nenvs=nenvd=nenvdiv=nmode=0;nsh=1;fcmode=fccnt=an=ac=noise_trig=0;acc=asum=hp=lpprev=0;}
void nes_reset(void){clear();A=X=Y=0;S=0xfd;P=0x24;PC=prg[0x7ffc&prgmask]|prg[0x7ffd&prgmask]<<8;cyc=0;sl=dot=0;odd=0;for(int i=0;i<7;i++)tick();}
// run to the next event: 1 = controllers latched (set pads, call nes_latch), 2 = vblank, 3 = jammed
int nes_run(void){for(;;){if(latch_req){latch_req=0;return 1;}if(frame_done){frame_done=0;return 2;}if(jam)return 3;step();}}
void nes_latch(int a,int b){pads[0]=a;pads[1]=b;sh[0]=a;sh[1]=b;}
int nes_pc(void){return PC;} int nes_jam(void){return jam;} int nes_audio(int16_t*o){int n=an;memcpy(o,abuf,n*2);an=0;return n;} int nes_ctrl(void){return ctrl|mask<<8;}
