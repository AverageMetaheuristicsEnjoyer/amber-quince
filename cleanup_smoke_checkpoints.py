#!/usr/bin/env python3
"""Archive inactive smoke checkpoints to HF, verify by SHA, then delete locally."""
import hashlib,json,os,shutil,tempfile
from pathlib import Path
from huggingface_hub import HfApi,hf_hub_download
inventory_path=Path('/home/jovyan/monarch-dense-tail/checkpoint-inventory.json')
inventory=json.loads(inventory_path.read_text())
token=os.environ['HF_TOKEN']
api=HfApi(token=token)
repo='AverageMetaheuristicsEnjoyer/quiet-mulberry'
base=Path('/home/jovyan/monarch-dense-tail').resolve()
def sha256(path):
    digest=hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda:handle.read(8*1024*1024),b''): digest.update(chunk)
    return digest.hexdigest()
rows=[]
for row in inventory['rows']:
    raw=row['path']
    if row['active'] or '/shares/' in raw or '-smoke-' not in raw: continue
    path=Path(raw).resolve()
    if base not in path.parents: raise RuntimeError(f'Unsafe smoke path: {path}')
    if not path.is_dir():
        print('ALREADY_CLEANED='+raw,flush=True); continue
    files=sorted(p for p in path.rglob('*') if p.is_file())
    if not files: continue
    relative=path.relative_to(base).as_posix()
    remote='debug/monarch-dense-tail-smoke/'+relative
    hashes={str(p.relative_to(path)):sha256(p) for p in files}
    for file in files:
        name=str(file.relative_to(path)); remote_file=remote+'/'+name
        if not api.file_exists(repo,remote_file,repo_type='model'):
            api.upload_file(path_or_fileobj=str(file),path_in_repo=remote_file,repo_id=repo,repo_type='model',commit_message='Archive dense-tail smoke checkpoint')
    with tempfile.TemporaryDirectory(prefix='smoke-hf-verify-',dir='/tmp') as tmp:
        for file in files:
            name=str(file.relative_to(path)); remote_file=remote+'/'+name
            downloaded=hf_hub_download(repo,remote_file,repo_type='model',token=token,local_dir=tmp)
            if sha256(Path(downloaded))!=hashes[name]: raise RuntimeError(f'SHA mismatch: {remote_file}')
    shutil.rmtree(path)
    rows.append({'local_path':raw,'hf_path':remote,'bytes':row['bytes'],'files':sorted(hashes),'download_sha256_verified':True})
    print('HF_VERIFIED_LOCAL_DELETED='+raw,flush=True)
report={'schema':'monarch-smoke-hf-cleanup-v1','rows':rows,'freed_bytes':sum(r['bytes'] for r in rows)}
out=base/'smoke-cleanup-report.json'
out.write_text(json.dumps(report,indent=2)+'\n')
print('SMOKE_CLEANUP_DONE count='+str(len(rows))+' freed_bytes='+str(report['freed_bytes']),flush=True)
