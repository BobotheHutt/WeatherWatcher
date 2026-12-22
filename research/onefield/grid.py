# every version as drawn, against the radar precipitation flag on the map's grid and the station reports -> score/<part>/<run>.npz
import sys,os,glob,json,numpy as np; from scipy.ndimage import maximum_filter,uniform_filter
SC=__import__('os').environ['ONEFIELD']; sys.path.insert(0,SC+'/acc'); from fit import lg,SETS
TS=(120,130,145,160,180,210,240,270,300,330,360); WIN=(1,7,21)
sm=lambda a,b,x:(lambda t:t*t*(3-2*t))(np.clip((x-a)/(b-a),0,1))
ramp=lambda P,a,b:np.clip((P-a)/(b-a),0,1)
solid=lambda p:.12+.88*np.clip((p-.03)/.47,0,1); GP=([120,150,200,250,300],[1,.8,.5,.22,0])
W=lambda T,e:float(np.clip((e-T)/(e-120.),0,1))
def variants(T,now,V,dR,F,d,ch,N,P,cov,S=0.):
    oR=sm(.45,.55,V); p=np.where(ch==255,N,ch/100.); w=np.interp(T,*GP); e=np.maximum(sm(8,12,d),sm(.2,.4,p))
    o={'now':now,'blend':(d>=10)*1.,'hrrr':(F>=10)*1.,'carried':oR,'preview':w*oR+(1-w)*e*solid(p)}
    for nm,(r,e) in HAND.items(): w=W(T,e); o[nm]=w*oR+(1-w)*rs(P,S,RAMPS[r])
    return o
RAMPS={'A':(.1,.5,.1,.5),'B':(.15,.5,.05,.3),'C':(.1,.5,.03,.25),'D':(.15,.5,.02,.15),'E':(.2,.5,.03,.25)}
HAND={k+'h':(k,150) for k in 'BCDE'}
rs=lambda P,S,r:ramp(P,r[0]+(r[2]-r[0])*S,r[1]+(r[3]-r[1])*S)
def sums(s,o,ok):
    s=np.where(ok,s,0).astype(np.float32); o=np.where(ok,o,0).astype(np.float32); r=[s.sum(),o.sum(),(s*o).sum(),np.maximum(s,o).sum(),ok.sum()]
    for w in WIN:
        a,b=(uniform_filter(s,w),uniform_filter(o,w)) if w>1 else (s,o); r+=[((a-b)**2).sum(),(a*a+b*b).sum()]
    return r
def coefP(c,T,f,N,S):
    u=(T-120)/180.; c0=np.array(c[0]).reshape(3,-1); k=c0[0]+c0[1]*u+c0[2]*u*u; g=list(f)+[lg(N),1.]; n=len(g); z=c[1]+sum((k[i]+k[i+n]*S)*x for i,x in enumerate(g)); return 1/(1+np.exp(-z))
def go(f,out,CV,C):
    z=np.load(f); day=str(z['date']).replace('-',''); c=CV.get(day,C); G=[];S=[];A=[]
    for i,T in enumerate(TS):
        V,F,Ac,dR,N=[z[f'{k}{T}'].astype(np.float32)/m for k,m in(('V',100),('F',10),('A',100),('dR',10),('N',100))]; g=lambda x,rr:[maximum_filter(x,2*r+1) if r else x for r in rr]
        ft=g(V,(0,2,6,12))+g(F,(0,2,6,12))+g(Ac,(0,2,6,12))+[dR,g(dR,(6,))[0]]; P=coefP(c,T,ft,N,z[f'S{T}']/100.); o=z[f'o{T}']; ok=z[f'c{T}']&(o<255); ch=z[f'h{T}'].astype(np.float32); d=z[f'd{T}'].astype(np.float32)
        vs=variants(T,z[f'n{T}']/100.,V,dR,F*10,d,ch,N,P,ok,z[f'S{T}']/100.); NM=list(vs); G.append([sums(s,o==1,ok) for s in vs.values()]); hk=ok&(ch<255); A.append([[s[hk].sum(),s[hk&(ch<20)].sum(),(s[hk]*np.abs(1)).sum(),(s[hk&(ch>=50)]).sum(),(hk&(ch>=50)).sum()] for s in vs.values()])
        r=z['st'][i]; k=(r[:,5]>0)&np.isfinite(r[:,1]); r=r[k]; Ps=coefP(c,T,[r[:,j-1] for j in SETS['all']],r[:,3],r[:,24]); vs=variants(T,r[:,2],r[:,8],r[:,20]*10,r[:,12]*10,r[:,7],r[:,4],r[:,3],Ps,None,r[:,24])
        S.append([[s.sum(),r[:,1].sum(),(s*r[:,1]).sum(),np.maximum(s,r[:,1]).sum(),len(r),((s-r[:,1])**2).sum()] for s in vs.values()])
    np.savez(out,G=np.array(G),S=np.array(S),A=np.array(A),names=NM,date=day)
if __name__=='__main__':
    part,n,k=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); os.makedirs(f'{SC}/acc/score/{part}',exist_ok=True); C=json.load(open(SC+'/acc/coef.json')); C=[C['c'],C['b']]; CV=json.load(open(SC+'/acc/coef_cv.json')) if part=='dev' else {}
    for f in sorted(glob.glob(f'{SC}/acc/prep/{part}/2???????????.npz'))[k::n]: go(f,f'{SC}/acc/score/{part}/'+os.path.basename(f),CV,C)
