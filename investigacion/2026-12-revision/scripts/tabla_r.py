"""Los literales de referencia transcriben solo los agregados de las consultas."""
from base import *
import re
ref=(P/'original.txt').read_text().splitlines()
rep=(P/'replica.txt').read_text()
compl=(P/'complemento.txt').read_text()
rows=[]
corte='Parcial. El corte no contiene el día final completo'
faltan='Parcial. R5 sin rellenar ausencias de liquidaciones y corte anterior'
veto='R6. Predicción direccional excluida'
arch='R6. Cortos tras liquidaciones archivados'
ig='Coincide a precisión publicada'
def add(id,key,original,actual=None,n=None,why=ig):
    try: diff=round(float(actual)-float(original),10)
    except (TypeError,ValueError): diff=None
    rows.append(dict(consulta=id,cifra=key,original=original,replica=actual,diferencia=diff,N_efectivo=n,causa=why))
def triple(id,key,orig,r,n,why=ig):
    for suf,o,a in zip(['',' li',' ls'],orig,r):
        add(id,key+suf,o,a,n,why)
def num(line):
    return [float(i) for i in re.findall(r'[+-]?\d+(?:\.\d+)?',line)]
def parse_stats(key):
    line=rep.split('\n'+key+'\n')[1].splitlines()[0].replace('np.float64','')
    return num(line)
for label,values in [('spot 15m',[-.025,-.037,-.010,48.9,-.1,-11.1]),('spot 1h',[-.028,-13.4]),('dOI 15m',[.009]),('dOI 1h',[.001,-12.4]),('cortos 15m',[-.030]),('cortos 1h',[-.030,6.8,-4.2])]:
    keys={6:['IC','IC li','IC ls','acierto %','bruto','neto'],2:['IC','neto'],3:['IC','bruto','neto'],1:['IC']}[len(values)]
    for k,v in zip(keys,values): add('32',label+' '+k,v,why=arch if 'cortos' in label else veto)
for nm,ix,orig in [('spot 15m',1,1547),('largos 1h',3,316),('cortos 1h',4,249)]:
    l=[x for x in rep.splitlines() if x.startswith('N '+('1' if ix==1 else '4')+' ')][0]
    n=int(num(l)[6+ix])
    add('32',nm+' casos',orig,n,n,corte if ix==1 else faltan)
for name,k,ic,g,n in [('momentum',1,-.031,.4,None),('momentum',4,-.035,-.6,-11.6),('largos',1,0,None,None),('largos',4,None,5.4,-5.6)]:
    vals=parse_stats(name+' '+str(k))
    for key,i,v,prec in [('IC',2,ic,3),('bruto',7,g,1),('neto',10,n,1)]:
        if v is not None:add('32',f'{name} {15*k}m {key}',v,round(vals[i],prec),int(vals[0 if i==2 else 6]),corte if name=='momentum' else faltan)
add('32','días con z y etiqueta momentum 15m',118,117,11220,'20 agosto a 14 diciembre. Falta 15 diciembre')
add('32','días con 96 ternas de precio',118,118,11421,'Otra definición. 27 octubre incompleto y 15 diciembre parcial')
add('32','OLS días posibles con 5 series',73,71,5986,'Calendario a 1h con ausencias excluidas y sin último día')
for label,val in [('R2 15m %',-.29),('R2 1h %',-.49),('acierto %',50),('neto decil 15m',-13),('neto decil 1h',-15.4),('R2 15m % redondeado',-.3),('R2 1h % redondeado',-.5),('neto redondeado',-15)]:add('32','OLS '+label,val,why=veto)
har=num(rep.split('corte HAR ')[1].split(']')[0])
for k,x,y in zip(['días','HAR','ayer','EWMA'],[50,.786,.766,.793],har):
    add('32','MAE log '+k,x,round(y,3),49,corte)
for hz,a,b,n in [(15,28.8,28.65903154,11421),(60,56.7,56.50152208,11415)]:add('32',f'sigma pb {hz}m',a,round(b,1),n,corte)
for label,v,r,n in [('venues',9,9,45879),('minutos',47600,45879,45879),('esperados',51100,49330,45879),('saltos >1h',5,5,45879),('máx h',34.6,34.6,45879),('1min máx h',13.3,13.28,170057),('5min máx min',95,95,41455),('5min días de calendario',146,146,41455),('liq vivo salto h dos bolsas',34.7,34.58,402144),('liq vivo saltos >6h',1,1,402144)]:
    add('32-R1',label,v,r,n,ig if r==v else 'Ventana distinta o redondeo. Ver COBERTURA')
for k,a,b in [('futuros 1min','12-09 05:41','12-09 19:25'),('retención visible futuros días',7,5.197),('flujo minuto','11-10 18:00','11-10 18:00'),('ohlcv 1min','08-18','08-18'),('ohlcv 5min','07-23','07-23'),('ohlcv 4h','2025-11-10','2026-07-18'),('ohlcv diario','2024-08-05','2026-07-18'),('liq vivo','11-09','11-09'),('liq, OI y spot','08-18','08-18'),('cobertura','10-17','10-17'),('libro minuto','12-12',None),('foto','12-13',None),('snapshot','12-15 23:40',None),('derivados vivo','12-15',None),('futuros vivo','12-15 17:40',None),('celda','11-16',None),('celda hora','11-15',None),('archivo','10-18',None)]:
    add('32-R1',k,a,b,why=ig if a==b else ('Serie fuera del manifiesto local' if b is None else 'Ventana retenida en el corte local'))
for s,n,cor,rho,pr,vol in zip(A,[45858,45859,45859],[.958,.977,.979],[.956269,.976540,.982677],[99.2935,99.2848,99.2848],[1.9086,1.9179,2.0281]):
    for k,x,y in [('corr',cor,rho),('iguales %',99.3,pr),('error volumen %',1.7,vol)]:add('32-R1',s+' delta '+k,x,y,n,'Solo minutos comunes, fin anterior')
for i,v in enumerate([.159,.314,.015]): add('32-R1',f'alineación {i-1} min',v,round([.159142,.314242,.014738][i],3),10065)
for tr,ic in [('A+S',[-.030,-.058,-.009]),('G',[.013,-.022,.046])]:
    triple('32-R1','H1 '+tr,ic,[None]*3,None,veto)
for tr,pairs,counts in [('A+S',[[1.4,-9.1,12.1],[4.2,-4.4,14.1]],[243,17,24,271]),('G',[[-21.8,-59,23],[-17.7,-36,22]],[None]*4)]:
    for lab,v in zip(['++','--'],pairs):triple('32-R1','H2 '+lab+' '+tr,v,[None]*3,None,veto)
    for lab,v,n in zip(['++','+-','-+','--'],counts,[[243,17,24,271],[45,6,7,48]][tr=='G']):
        add('32-R1','H2 N '+lab+' '+tr,v,n,n,ig if v==n else 'N local sin medir dirección')
for k,v in [('retorno A+S p todas','<0.01'),('signo dOI mbit',1.33),('signo dOI p','<0.005'),('signo futuros p',.045),('signo G p','0.37..0.93'),('par signo p A+S',.085),('par signo p G',.93)]: add('32-R1','H3 '+k,v,why=veto)
for i,txt in enumerate(rep.split('===== tramo ')[1:]):
    tr=['A+S','G'][i]
    add('32-R1','días '+tr,[96,24][i],int(txt.split(' cubos, ')[1].split()[0]),int(txt.split(': ')[1].split()[0]),ig if not i else corte)
    for line in txt.splitlines():
        if line.startswith('H3'):
            nm=line.split('MI ')[1].split(' n=')[0].strip()
            n=int(line.split('n=')[1].split()[0])
            add('32-R1','H3 |ret| p '+nm+' '+tr,'>=0.005' if i and nm=='liq_c' else '<0.005',float(line.split('p=')[-1]),n,'200 desplazamientos. Cero excedencias no implica p nula. R5 y fin distinto')
        if line.startswith('H6'):
            v=num(line.split('evento=')[1])
            for k,orig,a in zip(['evento','control'],[[[36.7,28.1],[126.9,87.4]],[[57.4,59.8],[168.3,207.6]]][i]['p90' in line],v):
                add('32-R1','H6 '+tr+' '+('p90' if 'p90' in line else 'p50')+' '+k,orig,a,int(line.split('n=')[1].split()[0]),ig if orig==a else corte)
    n=[82,24][i]
    para=[('N',224,82),('días con evento',86,53),('r4',6.3,-1.9),('r4 li',-10.1,-23.6),('r4 ls',23.8,20.4),('r4 control',-3.4,-3),('TP',29,30.5),('TP li',23.5,21.3),('TP ls',34.6,40.2),('TP control',27,28.3),('SL',37.1,48.8),('SL control',29.1,31),('neto',-4.7,-12.9)] if not i else [('N',49,24),('r4',-28.7,-65.3),('TP',24.5,25),('TP control',29.8,31.5)]
    for k,a,b in para:add('32-R1','H4 '+tr+' '+k,a,b,[2278,542][i] if 'control' in k else n,faltan)
    add('32-R1','H5 N '+tr,[222,58][i],[41,35][i],[41,35][i],faltan+' sin medir resultado')
for k,v in [('r4',-8.3),('r4 li',-22.8),('r4 ls',6.5),('r4 control',3.2),('TP',28.4),('TP control',30.7),('neto',-19.3),('TP G',34.5),('TP li G',22.4),('TP ls G',45.8),('TP control G',22.1)]:add('32-R1','H5 '+k,v,why=arch)
for k,a,b in [('minutos',43200,43200),('local',42717,42717),('cierre %',100,99.98127),('volumen %',99.3,86.28883),('compra %',99.4,92.85296)]:add('33','noviembre '+k,a,b,42717 if k!='minutos' else 43200,ig if a==b else 'Tolerancia original sin especificar, absoluta 1e-7 en réplica')
add('33','días',2541,num(ref[1])[0],2541)
for i,tr in enumerate('ASG'):
    r=2+3*i
    n=[1066,547,533][i]
    for k,x,y in zip(['N','meses','HAR','ayer','EWMA'],[[1066,36,.524,.618,.583],[547,18,.551,.665,.618],[533,18,.531,.646,.612]][i],num(ref[r])):add('33',tr+' '+k,x,y,n)
    for j,k in enumerate(['ayer','EWMA']):
        orig=[[[-.094,-.110,-.078],[-.059,-.078,-.040]],[[-.114,-.134,-.092],[-.067,-.088,-.045]],[[-.115,-.146,-.078],[-.081,-.107,-.052]]][i][j]
        triple('33',tr+' HAR-'+k,orig,num(ref[r+1+j]),n)
for i,tr in enumerate('ASG'):
    for k,v in zip(['HAR','GARCH','GJR'],[[.524,.677,.699],[.551,.609,.599],[.531,.606,.606]][i]):
        add('34a',tr+' BTC '+k,v,float(ref[18+i*5].split(k+'=')[1].split()[0]),[1066,547,533][i])
for k,v,r in [('GARCH',[-.075,-.115,-.041],31),('GJR',[-.074,-.132,-.034],32)]:
    triple('34a','G BTC HAR-'+k,v,num(ref[r]),533)
for k,x,y in zip(['a GARCH','b GARCH','a GJR','b GJR','g GJR'],[.1,.87,.06,.86,.08],num(ref[16])):add('34a',k,x,round(y,2),None,'Redondeado, ajuste mensual final')
for s,r,orig,dif in [('ETH',40,[.505,.601,.572],[-.096,-.128,-.066]),('SOL',50,[.470,.542,.527],[-.072,-.096,-.049])]:
    for k,x,y in zip(['HAR','ayer','EWMA'],orig,num(ref[r])[1:]):add('34a','G '+s+' '+k,x,y,533)
    triple('34a','G '+s+' HAR-ayer',dif,num(ref[r+1]),533)
origs=[[-1,-6,4],[6,-2,15],[2,-3,7],[7,0,16],[8,1,16],[8,1,15],[15,5,27],[26,12,43],[5,-9,27],[22,3,43],[33,7,59],[13,-17,42]]
for i,x in enumerate(ref[-3].split(' · ')):
    nom=x.split()[0 if i else 1]
    n=int(ref[55+i].split('n=')[1].split('|')[0])
    triple('34b','BTC bajo-alto pp '+nom,origs[i],num(x)[-3:],n)
triple('34b','SOL bajo-alto pp 9d G',[33,3,66],num(ref[-1])[-3:],58)
for i,h in enumerate(['8h','1d','3d','9d']):
    line=ref[57+i*3]
    n=int(line.split('n=')[1].split('|')[0])
    add('34b','G BTC '+h+' N',[1598,532,177,58][i],n,n)
    for j,lado in enumerate(['L','C']):
        orig=[[[25,23,27,28],[28,26,31,25]],[[28,23,32,32],[32,None,None,28]],[[31,24,37,30],[None]*4],[[22,12,32,36],[36,22,51,22]]][i][j]
        for k,o,v in zip(['TP','TP li','TP ls','SL'],orig,num(line.split('|')[j+1].split('TP')[1])):
            if o is not None:add('34b',f'G BTC {h} {lado} {k} %',o,v,n)
    x=num(ref[94+i])
    for k,o,v in zip(['TP1','SL1','toca','TP2','SL2'],['31..34','28..30','61','5','27..30'],[x[3],x[4],x[5],x[8],x[9]]):
        add('34b',f'simulación {h} {k}',o,v,int(x[-1]),'Referencia posterior, rango publicado y redondeo')
for j,k in enumerate(['MFE p50','MFE p90','MAE p50','MAE p10']):
    vals=[num(x.split('p50/p90 ')[1])[-4+j] for x in ref[55:67]]
    add('34b',k,['0.5..0.8','1.7..2.0','-0.8..-0.6','-2.6..-1.8'][j],f'{min(vals)}..{max(vals)}','12 celdas','Rango sobre celdas BTC, antes de redondear')
for j,k in [(0,'TP'),(3,'SL')]:
    vals=[num(x.split('|')[a].split('TP')[1])[j] for x in ref[57:67:3] for a in [3,4]]
    add('34b',k+' 2:1 BTC G',['5..12','22..38'][j==3],f'{min(vals)}..{max(vals)}','8 celdas','Rango sobre celdas')
add('34c','horas',60984,int(rep.split('horas ')[-1].splitlines()[0]),60984)
for i,tr in enumerate('ASG'):
    for h in [1,4]:
        v=parse_stats(f'ret {h} {tr}')
        for j,met,orig,pres in [(2,'IC',[[-.058,-.067,-.028],[-.035,-.043,-.023]],3),(7,'bruto',[[1.1,2.8,-.6],[None]*3],1),(10,'neto',[[-9.9,-8.2,-11.6],[-9.4,-5.3,-11.9]],1)]:
            o=orig[h==4][i]
            if o is not None:add('34c',f'retorno {h}h {tr} '+met,o,round(v[j],pres),int(v[0 if j==2 else 6]))
        if tr=='G' and h==1:
            for k,orig,value in zip(['li','ls'],[-.048,-.006],v[3:5]):add('34c','retorno 1h G IC '+k,orig,round(value,4),int(v[0]),'10.000 mensuales, semilla nueva')
        u=parse_stats(f'cuentas {h} {tr}')
        add('34c',f'cuentas {h}h {tr} IC',(-.018 if h==1 else -.031) if i==0 else '~0',round(u[2],3),int(u[0]),ig if i==0 else 'Original aproximado')
        if i==0 and h==4:
            for k,o,t in [('bruto',11.2,7),('neto',.2,10)]: add('34c','cuentas 4h A '+k,o,round(u[t],1),int(u[6]))
    for label,orig in [('delta IC',[-.040,-.042,-.013]),('delta neto',[-9.9,-10.4,-12.3]),('dOI IC',[-.009,-.001,-.001]),('funding 1h IC',['~0']*3)]:
        add('34c',label+' '+tr,orig[i],why=veto)
for k,o in [('delta IC G li',-.03),('delta IC G ls',.006),('funding 4h A IC',-.022)]:add('34c',k,o,why=veto)
for r in pd.read_csv('DELTA.tsv',sep='\t').itertuples():
    add('32-R1',r.activo+' error volumen % como d2.sql',1.7,round(r.error_d2*100,4),r.N_comun,'Denominador de todas las velas, incluidos minutos sin par')
add('32','días efectivos con spot y etiqueta 15m',118,116,10880,'Tras calentamiento y sin 17 noviembre. Faltan 15 y 16 diciembre')
write(rows,'REPRODUCCION')
