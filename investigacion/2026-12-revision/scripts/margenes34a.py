from base import *
import sys,os
G=next(next(Path('/home/revisor/insumos').glob('*-1216')).glob('guiones-*'))
tab=[]
def agrega(s,T,err,tramo):
    for tr in ('ajuste','seleccion','SELLADO'):
        idx=[i for i in err['HAR'] if tramo(T[i])==tr]
        t=pd.DatetimeIndex([T[i] for i in idx])
        b=mes(t)
        e=pd.DataFrame(err).loc[idx]
        for k in e:
            v,l,h,_=ci(e[k],b)
            d,a,c,_=ci(e.HAR-e[k],b)
            tab.append(dict(activo=s[:3],tramo=tr,modelo=k,N=len(e),meses=b.nunique(),MAElog=v,li=l,ls=h,HAR_menos=d,dif_li=a,dif_ls=c))
src=(G/'m1.py').read_text().split('    pickle.dump')[0]
sys.argv=['margenes']+[s+'USDT' for s in A]
destino=Path.cwd()
os.chdir(P)
exec(src+'    agrega(s,T,err,tramo)\n',dict(agrega=agrega))
os.chdir(destino)
write(tab,'MARGENES_34A')
