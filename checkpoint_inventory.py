#!/usr/bin/env python3
"""Read-only inventory of Monarch-related checkpoints on cloud volumes."""
import json,os,re,time
from pathlib import Path
roots=[Path('/home/jovyan'),Path('/workspace-SR006.nfs2'),Path('/workspace-SR006.nfs3')]
needle=re.compile(r'monarch|quiet-mulberry|dense-257m|dense-500m|/m[24](?:-|$)|/moe(?:/|$)',re.I)
active=re.compile(r'monarch-dense-tail-(?:90-10|adamw-90-10)-v1')
rows=[]
for root in roots:
    if not root.is_dir(): continue
    for directory,dirs,files in os.walk(root):
        directory=directory.rstrip('/')
        if not needle.search(directory): continue
        selected=[name for name in files if name.endswith(('.pt','.safetensors'))]
        if not selected: continue
        size=sum((Path(directory)/name).stat().st_size for name in selected)
        rows.append({'path':directory,'bytes':size,'files':sorted(selected),'active':bool(active.search(directory))})
rows.sort(key=lambda row:row['bytes'],reverse=True)
report={'schema':'monarch-checkpoint-inventory-v1','created_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'rows':rows,'total_bytes':sum(r['bytes'] for r in rows)}
out=Path('/home/jovyan/monarch-dense-tail/checkpoint-inventory.json')
out.parent.mkdir(parents=True,exist_ok=True)
out.write_text(json.dumps(report,indent=2)+'\n')
print('INVENTORY_TOTAL_BYTES='+str(report['total_bytes']))
for row in rows: print('CHECKPOINT='+json.dumps(row,sort_keys=True))
print('INVENTORY_REPORT='+str(out))
