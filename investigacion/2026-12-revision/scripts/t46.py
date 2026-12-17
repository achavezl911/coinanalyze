from m1 import *
def cola(x,b,rep=True):
    # Masa exacta del 5%, incluso si N no es múltiplo de 20
    x=np.asarray(x)
    j=np.argsort(x)
    y=x[j]
    k=.05*len(x)
    es=-(np.clip(k-np.arange(len(y)),0,1)@y)/k
    if not rep:return es
    _,i=np.unique(b,return_inverse=True)
    w=pesos(i.max()+1)
    total=.05*(w@np.bincount(i))
    # Acumular la cola en orden, deteniéndose cuando todas las réplicas están cubiertas
    tot=total.copy()
    loss=np.zeros(len(w))
    for a in range(0,len(y),32):
        v=w[:,i[j[a:a+32]]]
        acc=v.cumsum(axis=1)
        loss-=np.minimum(v,np.maximum(tot[:,None]-acc+v,0))@y[a:a+32]
        tot-=acc[:,-1]
        if tot.max()<=0:break
    return es,loss/total
def main():
    colas=[];sal=[];diff=[]
    m=pd.read_csv('MULTIPLICADORES.tsv',sep='\t')
    for s in A:
        u=cinta(s)
        high=u.h.values;low=u.l.values
        z=u.dropna(subset=['tasa']).sort_values('pago')
        pagos=z.pago.values.astype('datetime64[ms]').astype('int64')
        assert np.all(np.diff(pagos)>0)
        acum=np.r_[0,z.tasa.cumsum().values]*1e4
        for r in m[m.activo==s].itertuples():
            h=r.h
            q=pd.read_parquet(P/f'w{s}_0_{h}.parquet',filters=[('tramo','==','G')])
            eventos=[]
            for a in q.itertuples():
                t=a.Index.value//1000000
                l=np.searchsorted(pagos,t,side='right')
                j=np.searchsorted(pagos,t+h*3600000,side='right')
                if l==0 or j>=len(pagos) or np.diff(pagos[l-1:j+1]).max()>8*3600000+60000:continue
                x=high[a.i:a.i+h*60]/a.e-1
                y=1-low[a.i:a.i+h*60]/a.e
                fac=np.sqrt(a.v2)/r.mediana
                for lado,signo,fav,adv in [('L',1,x,y),('C',-1,y,x)]:
                    for tipo,k in [('fija',1),('sigma',fac)]:
                        tp=r.tp*k
                        sl=r.sl*k
                        res,ix,emp=primero(fav,adv,tp,sl)
                        bruto=tp if res=='TP' else -sl if res=='SL' else signo*(a.fin/a.e-1)
                        fin=t+(ix+1)*60000
                        pago=signo*(acum[np.searchsorted(pagos,fin,side='right')]-acum[l])
                        eventos.append(dict(t=a.Index,lado=lado,tipo=tipo,fac=fac,res=res,emp=emp,bruto=bruto*1e4,extra=(tp+sl)*1e4*emp,funding=pago,MAE=adv.max()*1e4,MFE=fav.max()*1e4))
            df=pd.DataFrame(eventos).set_index('t')
            df.to_parquet(P/f't46{s}{h}.parquet')
            for lado,d in df.groupby('lado'):
                g=d[d.tipo=='fija']
                b=mes(g.index)
                info=dict(activo=s,h=h,lado=lado,N_bruto=len(q),N=len(g),meses=b.nunique())
                colas.append(dict(**info,**{k+str(p):np.percentile(g[k],p) for k in ['MAE','MFE'] for p in [95,99]}))
                for usd in [200,1000]:
                    for modo in ['nominal','inverso']:
                        base=dict(**info,USD=usd,tamano=modo)
                        a,bis={},{}
                        for tipo,x in d.groupby('tipo'):
                            assert x.index.equals(g.index)
                            size=np.ones(len(g)) if modo=='nominal' else np.clip(1/x.fac.values,.5,2)
                            bruto=x.bruto.values*size
                            funding=x.funding.values*size
                            slip=.5*usd/200*size**2
                            net=bruto-funding-12*size-slip
                            opt=net+x.extra.values*size
                            es,rp=cola(net,b)
                            avg,rs=resumen(net,b)
                            a[tipo]=np.r_[avg,es]
                            bis[tipo]=np.column_stack([rs,rp])
                            sal.append(dict(**base,barrera=tipo,TP=(x.res=='TP').sum(),SL=(x.res=='SL').sum(),V=(x.res=='V').sum(),empates=x.emp.sum(),USD_medio=usd*size.mean(),bruto=bruto.mean(),comision=11*size.mean(),spread=size.mean(),desliz=slip.mean(),funding=funding.mean(),neto=net.mean(),li=np.quantile(rs,.025),ls=np.quantile(rs,.975),estres=(net-2*size).mean(),neto_max=opt.mean(),ES_bruta=cola(bruto,b,False),ES=es,ES_li=np.quantile(rp,.025),ES_ls=np.quantile(rp,.975),ES_estres=cola(net-2*size,b,False),ES_min=cola(opt,b,False)))
                        v=a['sigma']-a['fija']
                        rep=bis['sigma']-bis['fija']
                        for j,met in enumerate(['media','ES']):
                            lo,hi,p=intervalo(v[j],rep[:,j])
                            diff.append(dict(**base,metrica=met,fija=a['fija'][j],sigma=a['sigma'][j],dif=v[j],li=lo,ls=hi,p=p if h==24 and modo=='nominal' and usd==200 else np.nan))
            print(s,h,flush=True)
    write(colas,'EXCURSIONES');write(sal,'T46');write(diff,'DIF_T46')
if __name__=='__main__':main()
