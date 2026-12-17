import hashlib
from pathlib import Path
p=Path('/home/revisor/privado')
with open('HASHES.tsv','w') as out:
    print('relativo_privado','bytes','sha256',sep='\t',file=out)
    for f in sorted(p.rglob('*')):
        if f.is_file():
            with f.open('rb') as h:
                digest=hashlib.file_digest(h,'sha256').hexdigest()
            print(f.relative_to(p),f.stat().st_size,digest,sep='\t',file=out)
