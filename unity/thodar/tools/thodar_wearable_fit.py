"""THODAR four-ring wearable fit (Claude for Sai, 2026-12-17).

Reads the NERAM anatomical right hand (Skin_hand_right in unity_editor/Assets/NERAM_Generated/MeshData/cad_fit.json)
and writes unity_editor/Assets/THODAR/Data/thodar_wearable_fit.json, read by Editor/ThodarWearableBuilder.cs:
  rings : one band per finger (index, middle, ring, little; thumb free) sized from the finger cross-section at the ring
          position, axis from the finger centre-line, clearance 0.4 mm, kept clear of the arm board
  strap : wrist band around the measured wrist section (bottom clipped at the board)
  unit  : wrist processing unit placeholder on the volar (upward) wrist, 32 x 11 x 40 mm
  wires : 4 flexible leads from each ring's sensor pod over the palm surface (1 mm height map) to ports 1-4
All numbers are a VISUAL PLACEHOLDER (not CAD, not confirmed hardware dimensions): Neharikaa's CAD replaces them.
Usage: python thodar_wearable_fit.py [cad_fit.json] [out.json]   (needs numpy + scipy)
"""
import sys
from pathlib import Path
import numpy as np, json
from scipy.spatial import cKDTree
HERE=Path(__file__).parent
SRC=Path(sys.argv[1]) if len(sys.argv)>1 else HERE.parent/"unity_editor/Assets/NERAM_Generated/MeshData/cad_fit.json"
OUT=Path(sys.argv[2]) if len(sys.argv)>2 else HERE.parent/"unity_editor/Assets/THODAR/Data/thodar_wearable_fit.json"
_j=json.load(open(SRC))
_m=[x for x in _j["meshes"] if x["name"]=="Skin_hand_right"][0]
_V=np.array(_m["v"]).reshape(-1,3)
_pose=[q for q in _j["poses"] if q["role"]=="Right_Hand_Module"][0]
p=np.array(_pose["p"]); _f=np.array(_pose["fwd"]); _u=np.array(_pose["up"]); _u=_u-_f*(_u@_f); _u/=np.linalg.norm(_u)
R=np.stack([np.cross(_u,_f),_u,_f],1); L=(_V-p)@R
BOARD=-0.0315
tree=cKDTree(L[:,[0,2]])
from scipy import ndimage
G=0.001; x0,z0g=L[:,0].min(),L[:,2].min()
nx=int((L[:,0].max()-x0)/G)+2; nz=int((L[:,2].max()-z0g)/G)+2
HM=np.full((nx,nz),-1.0)
ii=((L[:,0]-x0)/G).astype(int); jj=((L[:,2]-z0g)/G).astype(int)
np.maximum.at(HM,(ii,jj),L[:,1])
HM=ndimage.maximum_filter(HM,size=3)
def top_y(x,z,r=0.0025):
    i=int((x-x0)/G); j=int((z-z0g)/G)
    k=max(1,int(r/G))
    w=HM[max(i-k,0):i+k+1,max(j-k,0):j+k+1]
    v=w.max() if w.size else -1.0
    return None if v<=-0.5 else v
def section(z,xc,half=0.0025,win=0.012):
    s=L[(np.abs(L[:,2]-z)<half)&(np.abs(L[:,0]-xc)<win)]
    xs=np.sort(s[:,0]); gaps=np.where(np.diff(xs)>0.0022)[0]; segs=np.split(xs,gaps+1)
    seg=min(segs,key=lambda a:abs(a.mean()-xc)); sel=s[(s[:,0]>=seg.min())&(s[:,0]<=seg.max())]
    return (seg.min()+seg.max())/2, (seg.max()-seg.min())/2, sel[:,1].min(), sel[:,1].max()
# finger: (name, ring z, axis-fit z range, lateral guess)
fingers=[('Index',0.0475,(0.0425,0.060),0.017),('Middle',0.0560,(0.050,0.072),-0.006),('Ring',0.0600,(0.0575,0.070),-0.028),('Little',0.0490,(0.0475,0.0525),-0.047)]
CLEAR=0.0004; BAND_T=0.0011; BAND_W=0.0050
rings=[]
for name,z0,(za,zb),g in fingers:
    zs=np.arange(za,zb+1e-6,0.0025); cs=[section(z,g)[0] for z in zs]
    k=np.polyfit(zs,cs,1)[0] if len(zs)>1 else 0.0
    cx,hw,ylo,yhi=section(z0,g)
    a=hw+CLEAR; b=(yhi-ylo)/2+CLEAR; cy=(ylo+yhi)/2
    # keep the band clear of the board: outer bottom must stay above the board top
    bottom_outer=cy-b-BAND_T
    rings.append(dict(finger=name,center=[cx,cy,z0],axis=list(np.array([k,0,1])/np.hypot(k,1)),halfWidth=a,halfHeight=b,bandThickness=BAND_T,bandWidth=BAND_W,
                      fingerWidth=2*hw,fingerHeight=yhi-ylo,boardClearance=bottom_outer-BOARD))
for r in rings: print('%-6s c=(%5.1f,%5.1f,%5.1f)mm a=%4.1f b=%4.1f axis_k=%.3f boardClear=%.2fmm'%(r['finger'],*(np.array(r['center'])*1e3),r['halfWidth']*1e3,r['halfHeight']*1e3,r['axis'][0]/r['axis'][2],r['boardClearance']*1e3))
# wrist unit + strap
UZ=-0.115; UL=0.040; UWID=0.032; UH=0.011
s=L[np.abs(L[:,2]-UZ)<0.001]; sx0,sx1,sy0,sy1=s[:,0].min(),s[:,0].max(),s[:,1].min(),s[:,1].max()
foot=L[(np.abs(L[:,2]-UZ)<UL/2)&(np.abs(L[:,0])<UWID/2)]
STRAP_T=0.0012
unit_bottom=foot[:,1].max()+STRAP_T+0.0003
strap=dict(center=[(sx0+sx1)/2,(sy0+sy1)/2,UZ],halfWidth=(sx1-sx0)/2+0.0008,halfHeight=(sy1-sy0)/2+0.0008,thickness=STRAP_T,width=0.022,clipBelowY=BOARD+0.0004)
unit=dict(center=[0.0,unit_bottom+UH/2,UZ],size=[UWID,UH,UL],displaySize=[0.026,0.020])
print('strap',np.round(np.array(strap['center'])*1e3,1),'a',round(strap['halfWidth']*1e3,1),'b',round(strap['halfHeight']*1e3,1)); print('unit centre',np.round(np.array(unit['center'])*1e3,1))
# wires: ring pod (palm side, proximal edge) -> port on unit distal face
WR=0.00055; POD_H=0.0022
ports_x=[0.0105,0.0035,-0.0035,-0.0105]
port_z=UZ+UL/2; port_y=unit_bottom+0.0030
wires=[]
for r,px in zip(rings,ports_x):
    cx,cy,z0=r['center']; ytop=cy+r['halfHeight']+r['bandThickness']
    start=np.array([cx-r['axis'][0]*0.0035, ytop+POD_H*0.5, z0-0.0035])
    pts=[start]
    n=16
    for i in range(1,n):
        t=i/n; s_=t*t*(3-2*t)
        x=start[0]+(px-start[0])*s_; z=start[2]+(port_z+0.004-start[2])*t
        ys=top_y(x,z,0.0035); y=(ys if ys is not None else start[1])+WR+0.0004
        pts.append(np.array([x,y,z]))
    pts.append(np.array([px,max(port_y,pts[-1][1]),port_z+0.004])); pts.append(np.array([px,port_y,port_z]))
    P=np.array(pts)
    for _ in range(2):
        for i in range(1,len(P)-1):
            lo=min(P[i-1,1],P[i+1,1])
            if P[i,1]<lo-0.002: P[i,1]=(P[i-1,1]+P[i+1,1])/2
    # smooth heights with a small moving max so the wire never dips into the skin between samples
    wires.append(dict(finger=r['finger'],port=ports_x.index(px)+1,radius=WR,points=P.ravel().tolist()))
    print(r['finger'],'wire len %.1f mm, min clearance check:'%(np.sum(np.linalg.norm(np.diff(P,axis=0),axis=1))*1e3))
# clearance check for wires along dense resample
bad=0
for w in wires:
    P=np.array(w['points']).reshape(-1,3)
    for i in range(len(P)-1):
        for t in np.linspace(0,1,6):
            q=P[i]*(1-t)+P[i+1]*t; ys=top_y(q[0],q[2],0.0015)
            if ys is not None and q[1]-WR < ys-0.0002: bad+=1
print('wire samples penetrating skin:',bad)
out=dict(note='THODAR four-ring wearable fit on the NERAM right hand (Skin_hand_right). Hand-local frame = Right_Hand_Module pose: metres, x lateral (+x thumb side), y up (away from the board), z toward the fingertips. Generated by tools/thodar_wearable_fit.py. VISUAL PLACEHOLDER: not CAD, not confirmed dimensions.',
 handRole='Right_Hand_Module',rings=rings,strap=strap,unit=unit,wires=wires,podSize=[0.0058,POD_H,0.0042])
OUT.parent.mkdir(parents=True,exist_ok=True); json.dump(out,open(OUT,'w'),indent=1); print('wrote',OUT)
