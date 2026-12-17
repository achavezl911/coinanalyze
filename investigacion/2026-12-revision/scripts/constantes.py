from base import *
out=[]
for s in A:
    for h in [4,24,72,216]:
        q=pd.read_parquet(P/f'w{s}_0_{h}.parquet',filters=[('tramo','in',['A','S'])])
        assert (q.index+pd.Timedelta(hours=h)).max()<=pd.Timestamp('2025-07-01')
        med=np.sqrt(q.v2).median()
        sl,tp=(.005,.01) if h==4 else (.02*np.sqrt(h/24),)*2
        out.append(dict(activo=s,h=h,N=len(q),mediana=med,sl=sl,tp=tp,k_sl=sl/med,k_tp=tp/med))
write(out,'MULTIPLICADORES')
