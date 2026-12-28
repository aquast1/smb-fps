#include <stdint.h>
#include <string.h>
#include "font.h"
#define W 1920
#define H 1080
uint8_t out[W*H*3];
static void rect(int x,int y,int w,int h,uint32_t c){for(int j=y;j<y+h;j++)for(int i=x;i<x+w;i++)if(i>=0&&i<W&&j>=0&&j<H){uint8_t*p=out+(j*W+i)*3;p[0]=c>>16;p[1]=c>>8;p[2]=c;}}
static void disc(int cx,int cy,int r,uint32_t c){for(int j=-r;j<=r;j++)for(int i=-r;i<=r;i++)if(i*i+j*j<=r*r)rect(cx+i,cy+j,1,1,c);}
static void round_(int x,int y,int w,int h,int r,uint32_t c){rect(x+r,y,w-2*r,h,c);rect(x,y+r,w,h-2*r,c);disc(x+r,y+r,r,c);disc(x+w-r-1,y+r,r,c);disc(x+r,y+h-r-1,r,c);disc(x+w-r-1,y+h-r-1,r,c);}
void text(int x,int y,int s,uint32_t c,const char*t){for(;*t;t++,x+=6*s)for(int r=0;r<7;r++)for(int b=0;b<5;b++)if(GL[(int)*t][r]>>(4-b)&1)rect(x+b*s,y+r*s,s,s,c);}
static void pad(int x,int y,int in,const char*nm){const uint32_t on=0xFF3B30,off=0x23262E;
 text(x,y,4,0xE8EAF0,nm);y+=40;round_(x,y,680,206,18,0xC9CCD4);round_(x+12,y+12,656,182,10,0x3A3F4B);
 int cx=x+110,cy=y+103;rect(cx-23,cy-69,46,138,off);rect(cx-69,cy-23,138,46,off);
 if(in&8)rect(cx-23,cy-69,46,46,on);if(in&4)rect(cx-23,cy+23,46,46,on);if(in&2)rect(cx-69,cy-23,46,46,on);if(in&1)rect(cx+23,cy-23,46,46,on);
 round_(x+222,y+100,84,32,14,in&32?on:off);round_(x+326,y+100,84,32,14,in&16?on:off);text(x+227,y+146,2,0xC9CCD4,"SELECT");text(x+338,y+146,2,0xC9CCD4,"START");
 for(int k=0;k<2;k++){int bx=x+490+k*104;round_(bx-44,y+50,88,88,8,0xC9CCD4);disc(bx,y+94,37,in&(k?128:64)?on:off);text(bx-6,y+150,3,0xE8EAF0,k?"A":"B");}}
void compose(const uint32_t*fb,int p1,int p2,const char*speed,const char*l1,const char*l2,const char*frame,int prog){
 rect(0,0,W,H,0x0E1016);rect(56,52,1040,976,0x2A2E3A);
 for(int y=0;y<960;y++)for(int x=0;x<1024;x++){uint32_t c=fb[(y>>2)*256+(x>>2)];uint8_t*p=out+((y+60)*W+x+64)*3;p[0]=c>>16;p[1]=c>>8;p[2]=c;}
 int X=1168;text(X,64,7,0xFFFFFF,"HANGAR BREACH");text(X,128,3,0x9AA3B8,"AN FPS INSIDE SUPER MARIO BROS. (NES)");
 round_(X,176,150,72,10,0xFFC53D);{int n=strlen(speed);text(X+75-n*21+3,188,7,0x0E1016,speed);}
 text(X+176,180,3,0x9AA3B8,"FRAME");text(X+176,214,4,0xE8EAF0,frame);
 pad(X,284,p1,"PLAYER 1");pad(X,558,p2,"PLAYER 2");
 text(X,836,4,0xFFC53D,l1);text(X,880,3,0xE8EAF0,l2);
 if(prog>=0){rect(X,916,680,22,0x2A2E3A);rect(X,916,680*prog/1280,22,0x3DDC84);}
 text(X,962,2,0x7C859A,"TOOL-ASSISTED, RECORDED IN AN EMULATOR.");text(X,984,2,0x7C859A,"STARTS WITH RAM PRESET, AS BY A CARTRIDGE SWAP.");text(X,1006,2,0x7C859A,"SMB ROUTE + EXPLOIT: ONEHUNDREDTHCOIN, TASVIDEOS #8991");}
