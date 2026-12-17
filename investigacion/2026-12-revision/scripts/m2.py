from m1 import *
def ventanas(u,r,f,h,hora):
    n=h*60
    start=pd.Timestamp('2020-01-01')+pd.Timedelta(hours=hora)
    step=pd.Timedelta(hours=h)
    I=pd.date_range(start,u.index[-1]+pd.Timedelta('1min')-step,freq=step)
    idx=u.index.get_indexer(I)
    j=r.index.get_indexer(I)
    # Última previsión del día desplazado que ya se conoce.
    o,l,a,c=(u[k].values for k in ['o','l','h','c'])
    y=r.values
    z=f.reindex(I,method='ffill',tolerance=pd.Timedelta(hours=23))
    tr=tramo(I)
    valid=(idx>=0)&(j>=0)&z.HAR.notna().values&(tr==tramo(I+step-pd.Timedelta('1min')))
    for k in np.flatnonzero(valid):
        i=idx[k]
        hi=a[i:i+n];lo=l[i:i+n]
        rv=y[j[k]:j[k]+n//5].sum()
        if not (np.isfinite(hi).all() and np.isfinite(lo).all() and np.isfinite(rv) and rv>0 and o[i]>0):continue
        v=z.HAR.iat[k]*h/24
        v2=v if h<=24 else z['v'+str(h//24)].iat[k]
        yield dict(t=I[k],i=i,tramo=tr[k],v=v,v2=v2,rv=rv,e=o[i],fin=c[i+n-1]),hi/o[i],lo/o[i]
def diferencia(g,v):
    a=g.assign(val=v).dropna(subset=['val'])
    return ci(a.val,mes(a.index))
def analisis():
    comp=[];freq=[];sesgo=[]
    for s in A:
        u=cinta(s)
        r=r5(u)
        for hora in [0,6,12,18]:
            f=modelo(dias(r,hora),9)
            # No extender una previsión saltando un día con ventana inválida
            for h in ([4] if hora==0 else [])+[8,24,72,216]:
                data=[]
                for w,a,b in ventanas(u,r,f,h,hora):
                    if h!=4:
                        a,b=np.log(a),-np.log(b)
                        w['exc']=max(a.max(),b.max())
                        for k in ['v','v2']:
                            sg=np.sqrt(w[k])
                            for lado,x,y in [('L',a,b),('C',b,a)]:
                                for rat in [1,2]:
                                    res,_,emp=primero(x,y,rat*sg,sg)
                                    w[k+lado+str(rat)]='E' if emp else res
                    data.append(w)
                q=pd.DataFrame(data).set_index('t')
                q.to_parquet(P/f'w{s}_{hora}_{h}.parquet')
                if h==4:continue
                base=dict(activo=s,h=h,hora=hora)
                cortes=q.v.expanding(30).quantile(1/3).shift()
                sup=q.v.expanding(30).quantile(2/3).shift()
                q['tercil']=np.where(cortes.isna(),-1,np.where(q.v<cortes,0,np.where(q.v>=sup,2,1)))
                for k in ['v','v2']:
                    barr=.02*np.sqrt(h/24)
                    exc=(q.exc/np.sqrt(q[k])).values
                    ref=barr/np.sqrt(q[k].values)
                    pred=[(exc[:i]>=v).mean() if i>=30 else np.nan for i,v in enumerate(ref)]
                    q[k+'Brier']=(np.array(pred)-(q.exc>=barr).astype(float))**2
                    q[k+'QLIKE']=qlike(q.rv,q[k])
                    q[k+'MAE']=abs(q.rv-q[k])
                    for lado in 'LC':
                        for rat in [1,2]:
                            tp=q[k+lado+str(rat)]=='TP'
                            q[k+lado+str(rat)+'B']=(tp.astype(float)-tp.expanding(30).mean().shift())**2
                for tr,g in q.groupby('tramo'):
                    info=dict(**base,tramo=tr,N=len(g),meses=mes(g.index).nunique())
                    for metric in ['QLIKE','MAE','Brier']:
                        v=g[['v'+metric,'v2'+metric]].dropna()
                        d,lo,hi,p=ci(v.iloc[:,1]-v.iloc[:,0],mes(v.index))
                        comp.append(dict(**info,metrica=metric,n_pares=len(v),raiz=v.iloc[:,0].mean(),suma=v.iloc[:,1].mean(),dif=d,li=lo,ls=hi,p=p if tr=='G' and hora==0 and h>24 and metric!='MAE' else np.nan))
                    for k in ['v','v2']:
                        inf=dict(**info,sigma='raiz' if k=='v' else 'suma')
                        toca=(g[k+'L1']!='V').astype(float)
                        for tercil in [-1,0,1,2]:
                            mask=g.tercil>=0 if tercil==-1 else g.tercil==tercil
                            if not mask.any():continue
                            v=g[mask]
                            tt,lo,hi,_=ci(toca[mask],mes(v.index))
                            sesgo.append(dict(**inf,tercil=tercil,n_tercil=len(v),rv_media=v.rv.mean(),prevista=v[k].mean(),ratio=v.rv.sum()/v[k].sum(),toca=tt,li=lo,ls=hi))
                        for lado in 'LC':
                            for rat in [1,2]:
                                key=k+lado+str(rat)
                                x=g[key]
                                d=dict(**inf,lado=lado,ratio=rat,empates=(x=='E').sum(),N_Brier=g[key+'B'].count(),BrierTP=g[key+'B'].mean())
                                for col,a in [('TP',x=='TP'),('SL',x.isin(['SL','E'])),('V',x=='V')]:
                                    d['n'+col]=a.sum()
                                    d[col],d[col+'_li'],d[col+'_ls'],_=ci(a,mes(x.index))
                                d.update(TP_max=d['TP']+d['empates']/len(x),SL_min=d['SL']-d['empates']/len(x))
                                freq.append(d)
            print(s,hora,flush=True)
    write(comp,'SIGMA');write(freq,'M2');write(sesgo,'TERCILES')
if __name__=='__main__': analisis()
