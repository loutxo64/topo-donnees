// Ombres portées et coups de pinceau. Compilé avec gcc -O3 -march=x86-64-v3 -ffast-math -fopenmp -shared -fPIC peindre.c -o peindre.so -lm
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static inline float cl(float v,float a,float b){return v<a?a:v>b?b:v;}
static inline float bil(const float*a,int w,int h,float x,float y){x=cl(x,0,w-1.001f);y=cl(y,0,h-1.001f);int i=x,j=y;float u=x-i,v=y-j;const float*p=a+j*w+i;return (p[0]*(1-u)+p[1]*u)*(1-v)+(p[w]*(1-u)+p[w+1]*u)*v;}
// lumière directe 0..1 avec pénombre ; sx,sy : direction du soleil en pixels, tanEl, px : mètres par pixel
void ombre(const float*z,int w,int h,float sx,float sy,float te,float px,float zmax,float*out){
#pragma omp parallel for schedule(dynamic,16)
 for(int y=0;y<h;y++)for(int x=0;x<w;x++){float z0=z[y*w+x]+2,m=1,d=1.5f;
  while(1){float X=x+sx*d,Y=y+sy*d;if(X<0||Y<0||X>=w-1||Y>=h-1)break;float r=z0+d*px*te;if(r>zmax)break;float g=(r-bil(z,w,h,X,Y))/(d*px);float k=g/0.035f+0.5f;if(k<m)m=k;if(m<=0){m=0;break;}d*=1.02f;d+=0.6f;}
  out[y*w+x]=cl(m,0,1);}
}
static _Thread_local uint32_t rs=12345;static inline float rnd(){rs^=rs<<13;rs^=rs>>17;rs^=rs<<5;return (rs&0xffffff)/16777216.f;}
static _Thread_local float N[4096];
static inline float brin(float v,int s){v+=2048;int i=(int)floorf(v);float f=v-floorf(v);f=f*f*(3-2*f);return N[(i+s)&4095]*(1-f)+N[(i+s+1)&4095]*f;}
// Étire un bruit le long de la pente : les parois prennent de longues facettes. dx,dy : direction, n : demi-longueur en pas
void etirer(const float*b,const float*dx,const float*dy,int w,int h,int n,float*out){
#pragma omp parallel for schedule(dynamic,16)
 for(int y=0;y<h;y++)for(int x=0;x<w;x++){float s=b[y*w+x],p=1;
  for(int side=-1;side<2;side+=2){float X=x,Y=y;for(int i=1;i<=n;i++){float ux=bil(dx,w,h,X,Y),uy=bil(dy,w,h,X,Y),m=sqrtf(ux*ux+uy*uy)+1e-6f;X+=side*ux/m*1.5f;Y+=side*uy/m*1.5f;if(X<1||Y<1||X>=w-2||Y>=h-2)break;float k=1-(float)i/(n+1);s+=k*b[(int)Y*w+(int)X];p+=k;}}
  out[y*w+x]=s/p;}
}
// ref,can : RGB float à la taille W,H ; ang : direction de la pente (x,y) à W/2 ; court : 0..1 touche courte (forêt)
// Chaque touche appartient à une case du monde (x0,y0 : place de l'image dans ce monde) : même couleur, même forme et même ordre quel que soit le carré peint.
typedef struct{uint32_t rang;int i,j;}Case;
static uint32_t hache(uint32_t i,uint32_t j,uint32_t g){uint64_t v=i*0x9E3779B97F4A7C15ull+j*0xC2B2AE3D27D4EB4Full+g*0x165667B19E3779F9ull;v=(v^(v>>31))*0xBF58476D1CE4E5B9ull;v=(v^(v>>29))*0x94D049BB133111EBull;return (uint32_t)(v>>32);}
static int avant(const void*a,const void*b){const Case*p=a,*q=b;if(p->rang!=q->rang)return p->rang<q->rang?-1:1;return p->j!=q->j?p->j-q->j:p->i-q->i;}
void couche(const float*ref,float*can,const float*dx,const float*dy,const float*court,int W,int H,float r,float lon,float seuil,float jit,float op,float points,double x0m,double y0m,int graine){
 rs=graine*7919u+17;for(int i=0;i<4096;i++)N[i]=rnd();
 int w=W/2,h=H/2;double pas=r*1.15;int i0=(int)floor(x0m/pas),j0=(int)floor(y0m/pas),nx=(int)floor((x0m+W)/pas)-i0+1,ny=(int)floor((y0m+H)/pas)-j0+1;int n=nx*ny;Case*ord=malloc(n*sizeof(Case));
 for(int q=0;q<n;q++){ord[q].i=i0+q%nx;ord[q].j=j0+q/nx;ord[q].rang=hache(ord[q].i,ord[q].j,graine);}qsort(ord,n,sizeof(Case),avant);
 for(int q=0;q<n;q++){rs=hache(ord[q].i,ord[q].j,graine+1000)|1;rnd();float cx=(float)((ord[q].i+rnd())*pas-x0m),cy=(float)((ord[q].j+rnd())*pas-y0m);if(cx<0||cy<0)continue;if(cx>=W-1||cy>=H-1)continue;
  const float*c=ref+3*((int)cy*W+(int)cx);const float*k=can+3*((int)cy*W+(int)cx);
  if(seuil>0){float e=fabsf(c[0]-k[0])+fabsf(c[1]-k[1])+fabsf(c[2]-k[2]);if(e<seuil)continue;}
  float s=court[((int)cy/2)*w+(int)cx/2];float L=r*lon*(1-0.8f*s)*(0.7f+0.6f*rnd()),rr=r*(0.75f+0.5f*rnd());
  float j=(rnd()-0.5f)*jit,jr=(rnd()-0.5f)*jit*0.6f,jb=(rnd()-0.5f)*jit*0.6f;if(points>0){if(rnd()>points)continue;j+=rnd()<0.6f?0.10f:-0.09f;L=r*1.4f;}float col[3]={c[0]+j+jr,c[1]+j,c[2]+j+jb};
  // trajectoire centrée, qui suit la pente
  enum{M=40};float px[2*M+1],py[2*M+1];float st=cl(rr*0.6f,1,9);int a=M,b=M;px[M]=cx;py[M]=cy;
  for(int side=0;side<2;side++){float X=cx,Y=cy,l=0;float pdx=0,pdy=0;for(int i=1;i<=M&&l<L/2;i++){float ux=bil(dx,w,h,X/2,Y/2),uy=bil(dy,w,h,X/2,Y/2);float m=sqrtf(ux*ux+uy*uy)+1e-6f;ux/=m;uy/=m;if(i>1&&ux*pdx+uy*pdy<0){ux=-ux;uy=-uy;}else if(i==1&&side){ux=-ux;uy=-uy;}
    pdx=ux;pdy=uy;X+=ux*st;Y+=uy*st;l+=st;if(X<1||Y<1||X>=W-2||Y>=H-2)break;const float*g=ref+3*((int)Y*W+(int)X);if(fabsf(g[0]-c[0])+fabsf(g[1]-c[1])+fabsf(g[2]-c[2])>0.42f)break;
    if(side){a=M-i;}else{b=M+i;}px[side?M-i:M+i]=X;py[side?M-i:M+i]=Y;}}
  float x0=1e9,x1=-1e9,y0=1e9,y1=-1e9;for(int i=a;i<=b;i++){x0=fminf(x0,px[i]);x1=fmaxf(x1,px[i]);y0=fminf(y0,py[i]);y1=fmaxf(y1,py[i]);}
  int ix0=cl(x0-rr-1,0,W-1),ix1=cl(x1+rr+1,0,W-1),iy0=cl(y0-rr-1,0,H-1),iy1=cl(y1+rr+1,0,H-1);int sd=(int)(rnd()*4096);float tot=(b-a)*st+1e-3f;
  for(int y=iy0;y<=iy1;y++)for(int x=ix0;x<=ix1;x++){float best=1e9,bt=0,bs=0;
    if(a==b){float ex=x-cx,ey=y-cy;best=ex*ex+ey*ey;bs=ex;}
    for(int i=a;i<b;i++){float vx=px[i+1]-px[i],vy=py[i+1]-py[i],qx=x-px[i],qy=y-py[i];float vv=vx*vx+vy*vy+1e-6f;float t=cl((qx*vx+qy*vy)/vv,0,1);float ex=qx-t*vx,ey=qy-t*vy,dd=ex*ex+ey*ey;if(dd<best){best=dd;bt=(i-a+t)*st;bs=(vx*qy-vy*qx)/sqrtf(vv);}}
    if(best>rr*rr)continue;float d=sqrtf(best)/(rr*(0.72f+0.28f*brin(bt/cl(rr*0.35f,1.0f,7)+(bs>0?700:0),sd+911)));if(d>1)continue;float n1=brin(bs/cl(rr*0.22f,1.0f,6),sd);
    float bord=cl((1-d)*rr*1.1f+0.25f,0,1);float fin=bt/tot;float sec=cl((n1-0.15f-0.75f*fin*fin*fin)*5+0.5f,0,1);float al=op*bord*(0.55f+0.45f*sec)*(fin>0.8f?sec*0.7f+0.3f:1);
    float relief=(n1-0.5f)*0.030f+ (bs/rr)*0.022f;float*o=can+3*(y*W+x);for(int u=0;u<3;u++)o[u]=o[u]*(1-al)+(col[u]+relief)*al;}
 }free(ord);
}
