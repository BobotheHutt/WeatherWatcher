import numpy as np,glob,sys; SC=__import__('os').environ['ONEFIELD']; part=sys.argv[1]; TS=(120,130,145,160,180,210,240,270,300)
Z=[np.load(f) for f in sorted(glob.glob(f'{SC}/acc/score/{part}/2*.npz'))]; nm=list(Z[0]['names']); G=sum(z['G'] for z in Z); S=sum(z['S'] for z in Z); A=sum(z['A'] for z in Z); print(len(Z),'runs',len({str(z['date']) for z in Z}),'dates')
for ttl,ix in(('145-180',[2,3,4]),('210-300',[5,6,7,8]),('330-360',[9,10])):
    print(ttl,'| radar flag: bias POD FAR CSI FSS1 FSS31km FSS92km | reports: bias POD FAR CSI | color where hour chance <20%')
    for j,n in enumerate(nm):
        g=G[ix,j].sum(0); s=S[ix,j].sum(0); a=A[ix,j].sum(0); print(f'{n:9s}',*['%.2f'%x for x in(g[0]/g[1],g[2]/g[1],1-g[2]/g[0],g[2]/g[3])],*['%.3f'%(1-g[5+2*q]/g[6+2*q]) for q in range(3)],'|',*['%.2f'%x for x in(s[0]/s[1],s[2]/s[1],1-s[2]/s[0],s[2]/s[3])],'| %.0f%%'%(100*a[1]/a[0]))
