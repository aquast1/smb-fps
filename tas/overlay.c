// Video frame: the game at 4x, two small controllers below it on the left, and a
// fast-forward symbol on the picture while the video is sped up.
#include <stdint.h>
#include "font.h"
#define W 1080
#define H 1080
#define GX 28
#define GY 12
uint8_t out[W*H*3];
static void rect(int x,int y,int w,int h,uint32_t c){for(int j=y;j<y+h;j++)for(int i=x;i<x+w;i++)if(i>=0&&i<W&&j>=0&&j<H){uint8_t*p=out+(j*W+i)*3;p[0]=c>>16;p[1]=c>>8;p[2]=c;}}
static void disc(int cx,int cy,int r,uint32_t c){for(int j=-r;j<=r;j++)for(int i=-r;i<=r;i++)if(i*i+j*j<=r*r)rect(cx+i,cy+j,1,1,c);}
static void round_(int x,int y,int w,int h,int r,uint32_t c){rect(x+r,y,w-2*r,h,c);rect(x,y+r,w,h-2*r,c);disc(x+r,y+r,r,c);disc(x+w-r-1,y+r,r,c);disc(x+r,y+h-r-1,r,c);disc(x+w-r-1,y+h-r-1,r,c);}
static void text(int x,int y,int s,uint32_t c,const char*t){for(;*t;t++,x+=6*s)for(int r=0;r<7;r++)for(int b=0;b<5;b++)if(GL[(int)*t][r]>>(4-b)&1)rect(x+b*s,y+r*s,s,s,c);}
static void pad(int x,int y,int in){const uint32_t on=0xFF3B30,off=0x15171C;
 round_(x,y,236,84,10,0xC9CCD4);round_(x+5,y+5,226,74,6,0x3A3F4B);
 int cx=x+42,cy=y+42;rect(cx-9,cy-27,18,54,off);rect(cx-27,cy-9,54,18,off);
 if(in&8)rect(cx-9,cy-27,18,18,on);if(in&4)rect(cx-9,cy+9,18,18,on);if(in&2)rect(cx-27,cy-9,18,18,on);if(in&1)rect(cx+9,cy-9,18,18,on);
 round_(x+81,y+42,30,13,6,in&32?on:off);round_(x+118,y+42,30,13,6,in&16?on:off);
 disc(x+174,y+46,15,in&64?on:off);disc(x+210,y+46,15,in&128?on:off);}
static void tri(int x,int y,int h,uint32_t c){for(int i=0;i<h*3/4;i++){int k=h-i*4/3;rect(x+i,y+(h-k)/2,1,k,c);}}
void compose(const uint32_t*fb,int p1,int p2,int speed){
 rect(0,0,W,H,0);
 for(int y=0;y<960;y++)for(int x=0;x<1024;x++){uint32_t c=fb[(y>>2)*256+(x>>2)];uint8_t*p=out+((y+GY)*W+x+GX)*3;p[0]=c>>16;p[1]=c>>8;p[2]=c;}
 pad(GX,984,p1);pad(GX+252,984,p2);
 if(speed>1){char s[3]={'0'+speed,'X',0};int x=GX+1024-262,y=GY+158;
  round_(x-22,y-18,264,100,16,0x101216);tri(x,y,64,0xFFFFFF);tri(x+52,y,64,0xFFFFFF);text(x+122,y+1,9,0xFFFFFF,s);}}
