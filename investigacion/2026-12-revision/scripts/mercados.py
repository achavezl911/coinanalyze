from base import *
def lee(con,s,b,m):
    f=con.sql(f"""select conocido_ts::timestamp t,cierre c,volumen_usd v,compra_usd-venta_usd d,funding_ts::timestamp pago,funding_tasa tasa from '{ruta(s,b,m)}' where mes>='2023-01' and cobertura=1 and conocido_ts=ts+interval '1 minute' order by t""").df().set_index('t').asfreq('min')
    f.to_parquet(P/f'{s}{b}{m}.parquet')
    return f
def corr(x):
    a,b,c,d,e=x.T
    return (e-a*b)/np.sqrt((c-a*a)*(d-b*b))
def productos(x,y):
    return [x,y,x*x,y*y,x*y]
def liderazgo(f,g,base):
    par=pd.DataFrame(dict(x=f.c,y=g.c,a=f.d,b=g.d,v=f.v,w=g.v)).dropna()
    for tr,d in par.groupby(tramo(par.index)):
        mercados.append(dict(**base,tramo=tr,N=len(d),precio_abs_pb=abs(np.log(d.x/d.y)).mean()*1e4,vol_otro_bin=d.w.sum()/d.v.sum(),corr_delta=d.a.corr(d.b),corr_vol=d.v.corr(d.w)))
    for h in [1,5,15]:
        y=par[['x','y']].reindex(pd.date_range(par.index.min().ceil(f'{h}min'),par.index.max(),freq=f'{h}min'))
        r=np.log(y).diff()
        t=tramo(r.index)
        a=r.assign(z=r.y.shift(-1),w=r.x.shift(-1))
        for tr,d in a[(t==np.roll(t,1))&(t==np.roll(t,-1))].dropna().groupby(lambda t:'A' if t.year<2024 else 'S' if t<pd.Timestamp('2025-07-01') else 'G'):
            mat=np.column_stack(productos(d.x,d.z)+productos(d.y,d.w))
            m,z=resumen(mat,mes(d.index))
            ida,vuelta=corr(m[:5]),corr(m[5:])
            lo,hi,p=intervalo(ida-vuelta,corr(z[:,:5])-corr(z[:,5:]))
            lider.append(dict(**base,tramo=tr,minutos=h,N=len(d),meses=mes(d.index).nunique(),ida=ida,vuelta=vuelta,dif=ida-vuelta,li=lo,ls=hi,p=p if tr=='G' else np.nan))
def t32(x,s,b):
    c=np.log(x.c[x.index.minute==0])
    rv=np.sqrt((c.diff()**2).rolling(24).sum())
    per=rv.rolling(180*24+1,min_periods=90*24+1).rank(pct=True)
    sec=pd.Series(np.where(per<=1/3,'baja',np.where(per<=2/3,'media','alta')),index=c.index).where(per.notna())
    reg=sec+np.where(c.diff(168)>0,'+','-')
    tr=tramo(c.index)
    for h in [4,12,24]:
        y=(c.shift(-h)-c)*1e4
        valid=(tr==np.roll(tr,-h))&(c.rolling(h+1).count().shift(-h)==h+1)
        df=pd.DataFrame(dict(y=y,tr=tr,reg=reg,hor=c.index.hour,dia=c.index.day_of_week),index=c.index)[valid].dropna(subset=['y'])
        for trm,z in df.groupby('tr'):
            for keys in [['hor'],['dia'],['reg'],['hor','dia']]:
                for ix,v in z.groupby(keys):
                    vals=np.column_stack([v.y,abs(v.y),v.y>0])
                    if len(keys)==1:
                        means,bs=resumen(vals,mes(v.index))
                        lim=np.quantile(bs,[.025,.975],axis=0)
                    else:means=vals.mean(0);lim=np.full((2,3),np.nan)
                    reloj.append(dict(activo=s,bolsa=b,tramo=trm,h=h,grupo='_'.join(keys),nivel='_'.join(map(str,ix)),N=len(v),meses=mes(v.index).nunique(),ret=means[0],li=lim[0,0],ls=lim[1,0],magnitud=means[1],mag_li=lim[0,1],mag_ls=lim[1,1],sube=means[2],sube_li=lim[0,2],sube_ls=lim[1,2]))
if __name__=='__main__':
    con=db()
    lider=[];mercados=[];reloj=[]
    for s in A:
        for m in ['perpetuo','spot']:
            for b in BOLSAS:
                g=lee(con,s,b,m)
                if b=='binance': f=g
                else: liderazgo(f,g,dict(activo=s,otra=b,mercado=m))
                if m=='perpetuo':t32(g,s,b)
                print(s,m,b,flush=True)
    write(lider,'LIDER');write(mercados,'MERCADOS');write(reloj,'T32')
