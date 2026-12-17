"""Márgenes comparables de la réplica histórica sin reestimar reglas."""
from base import *
import os,sys,collections
G=next(next(Path('/home/revisor/insumos').glob('*-1216')).glob('guiones-*'))
dest=Path.cwd()
os.chdir(P)
tab=[]
def add(id,muestra,metrica,n,ms,val,lo,hi,n_rep=10000):
    tab.append(dict(consulta=id,muestra=muestra,metrica=metrica,N=n,meses=ms,valor=val,li=lo,ls=hi,replicas=n_rep))
def bloque(id,label,metric,t,v):
    b=mes(pd.DatetimeIndex(t))
    add(id,label,metric,len(v),b.nunique(),*ci(v,b)[:3])
def extra33(err,T,tramo):
    for tr in ['ajuste','seleccion','SELLADO']:
        ii=[i for i in err['HAR'] if tramo(i)==tr]
        for k in ['HAR','ayer','EWMA','HAR-ayer','HAR-EWMA']:
            v=[err[k][i] if '-' not in k else err['HAR'][i]-err[k[4:]][i] for i in ii]
            bloque('33','BTC '+tr,k,[T[i] for i in ii],v)
src=(G/'har.py').read_text().split('random.seed(5)')[0]
src=src.replace(next(l for l in src.splitlines() if l.startswith('D=')),f"D='{V}/klines/'")
exec(src+'\nextra33(err,T,tramo)',dict(extra33=extra33))
def extra34(s,res,hn):
    for tr,rows in res.items():
        label=' '.join([s[:3],hn,tr])
        r=pd.DataFrame(rows)
        t=pd.to_datetime(r[0]+'-01')
        for j,name in enumerate(['L1','C1','L2','C2'],2):
            for k in ['TP','SL','no']:
                bloque('34b',label,name+' '+k,t,(r[j]==k).to_numpy(float))
        n=len(r)
        cuts=np.sort(r[1])
        bajo=r[1]<cuts[n//3]
        alto=r[1]>=cuts[2*n//3]
        toca=r[2]!='no'
        mat=np.column_stack([bajo&toca,bajo,alto&toca,alto])
        z,bs=resumen(mat,t)
        def diff(arr):
            a,b,c,d=arr.T
            with np.errstate(invalid='ignore',divide='ignore'):
                return a/b-c/d
        ds=diff(bs)
        ok=np.isfinite(ds)
        add('34b',label,'toca bajo-alto',int((bajo|alto).sum()),t.nunique(),diff(z),*np.quantile(ds[ok],[.025,.975]),ok.sum())
src=(G/'m2.py').read_text().split("        for tr in ('ajuste'")[0]
args=sys.argv
sys.argv=['margenes']+[s+'USDT' for s in A]
exec(src+'        extra34(s,res,hn)\n',dict(extra34=extra34))
sys.argv=args
os.chdir(dest)
write(tab,'MARGENES_R')
