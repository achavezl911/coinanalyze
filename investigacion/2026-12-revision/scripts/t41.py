from base import *
def hist(con,s,m,tab):
    paths=[ruta(s,b,m,tab) for b in BOLSAS]
    if tab=='histograma':
        sql=f"""select epoch(ts)::bigint//3600 hr,tipo,cubo k,sum(n)::bigint n,sum(usd) usd,sum(if(lado='compra',usd,-usd)) delta
        from read_parquet({paths}) where mes>='2023-01' and lado is not null group by all"""
    else:
        sql=f"""select ts_ms//3600000 hr,tipo,floor(2*log2(usd))::integer k,count(*) n,sum(usd) usd,
        countif(usd>=500000) n5,sum(if(usd>=500000,usd,0)) u5,countif(usd>=1000000) n1,sum(if(usd>=1000000,usd,0)) u1
        from read_parquet({paths}) where mes>='2023-01' and lado is not null group by all"""
    f=P/f'{tab}{s}{m}.parquet'
    con.execute(f"copy ({sql}) to '{f}' (format parquet)")
    return pd.read_parquet(f)
def matriz(g,idx,k,v):
    # Celdas no ocupadas de un histograma observado. Nunca completar una hora ausente.
    a=np.zeros((len(idx),len(k)))
    i=g.hr.to_numpy()-idx[0]
    j=g.k.to_numpy()-k[0]
    ok=(i>=0)&(i<len(idx))
    a[i[ok],j[ok]]=g[v].values[ok]
    return a
def acum(x):
    return np.cumsum(x[:,::-1],axis=1)[:,::-1]
def previo(x):
    c=np.vstack([np.zeros(x.shape[1]),np.cumsum(x,axis=0)])
    return np.r_[np.full_like(x[:168],np.nan),c[168:-1]-c[:-169]]
def corte(v,frac):
    return (v>=frac*v[:,[0]]).sum(axis=1)-1
def main():
    con=db();con.execute("set threads=4")
    rows=[]
    t=pd.date_range('2023-01-01','2026-11-12 15:00',freq='h')
    idx=t.as_unit('s').astype('int64')//3600
    ix=np.arange(len(idx))
    lunes=ix-t.day_of_week*24-t.hour
    for s in A:
        for m in ['perpetuo','spot']:
            hh=hist(con,s,m,'histograma')
            gg=hist(con,s,m,'grandes')
            for tipo in ['grupo_1ms','ejecucion']:
                h=hh[hh.tipo==tipo]
                g=gg[gg.tipo==tipo]
                k=np.arange(h.k.min(),h.k.max()+1)
                bordes=10.**(k/20)
                n=acum(matriz(h,idx,k,'n'))
                u=acum(matriz(h,idx,k,'usd'))
                delta=h.groupby('hr').delta.sum().reindex(idx).to_numpy()
                assert (u[:,0]>0).all() and np.isfinite(delta).all()
                if tipo=='grupo_1ms':total=u[:,0].copy()
                else:assert np.allclose(total,u[:,0],rtol=1e-6)
                big=g.groupby('hr')[['n1','u1','n5','u5']].sum().reindex(idx,fill_value=0)
                kb=np.arange(31,65)
                exact=acum(matriz(g,idx,kb,'usd'))
                counts=acum(matriz(g,idx,kb,'n'))
                top=previo(exact)
                target=.10*previo(u[:,:1])[:,0]
                um=31+(top>=target[:,None]).sum(axis=1)-1
                # Escalones desde 65536 exactos, para los menores reagrupar por centro geométrico
                aprox=np.floor(2*np.log2(bordes*10**.025)).astype(int)
                us=previo(u)
                q=corte(us,.10)
                sem=np.where(um>=32,um,aprox[q])[lunes]
                umbral=np.round(2.**(sem/2))
                if tipo=='grupo_1ms':ref=umbral.copy()
                p99=bordes[corte(previo(n),.001)]
                val=(lunes>=168)
                for name,lim in [('1M',np.full(len(t),1e6)),('500k',np.full(len(t),5e5)),('delta',abs(delta)*.01),('semanal',umbral),('p999',p99),('semanal_grupo',ref)]:
                    if name=='semanal_grupo' and tipo=='grupo_1ms':continue
                    # Inclusión conservadora de cubos enteros y cota al incluir el que cruza
                    j=np.searchsorted(bordes,lim)
                    z=np.maximum(j-1,0)
                    a=np.minimum(j,len(k)-1)
                    N=np.where(j<len(k),n[ix,a],0)
                    U=np.where(j<len(k),u[ix,a],0)
                    Nu=n[ix,z];Uu=u[ix,z]
                    if name in ['1M','500k']:
                        col='1' if name=='1M' else '5'
                        N=Nu=big['n'+col].to_numpy()
                        U=Uu=big['u'+col].to_numpy()
                    if name.startswith('semanal'):
                        valid=lim>=65536
                        col=np.maximum(0,np.rint(2*np.log2(lim)).astype(int)-31)
                        for v,mat in [(N,counts),(Nu,counts),(U,exact),(Uu,exact)]:
                            v[valid]=mat[ix[valid],col[valid]]
                    if name=='p999': Nu=N;Uu=U
                    for tr in 'ASG':
                        b=val&(tramo(t)==tr)
                        cerca=b&(abs(delta)<.01*total)
                        def captura(mask,U):
                            return U[mask].sum()/total[mask].sum()
                        tmp=pd.DataFrame({'n':N[b],'u':U[b],'v':total[b]},index=t[b]).resample('MS').agg({'n':'mean','u':'sum','v':'sum'})
                        cap=tmp.u/tmp.v
                        # IC de conteo y de razón por mes
                        mn,bs=resumen(np.column_stack([N[b],U[b],total[b]]),mes(t[b]))
                        li,ls=np.quantile(bs[:,1]/bs[:,2],[.025,.975])
                        rows.append(dict(activo=s,mercado=m,tipo=tipo,tramo=tr,regla=name,N=b.sum(),meses=len(tmp),umbral_med=np.median(lim[b]),horas_neg=(b&(delta<0)).sum(),horas_cerca=cerca.sum(),por_h=N[b].mean(),por_h_max=Nu[b].mean(),n_li=np.quantile(bs[:,0],.025),n_ls=np.quantile(bs[:,0],.975),captura=captura(b,U),captura_max=captura(b,Uu),li=li,ls=ls,cerca=captura(cerca,U),cerca_max=captura(cerca,Uu),CV_frec=tmp.n.std()/tmp.n.mean(),CV_captura=cap.std()/cap.mean(),horas_umbral_aprox=(b&(lim<65536)).sum() if name.startswith('semanal') else 0))
                del us,n,u,exact,counts
            print(s,m,flush=True)
    write(rows,'T41')
if __name__=='__main__': main()
