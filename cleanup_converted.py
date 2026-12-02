#!/usr/bin/env python3
"""Delete only generated converted checkpoints after proving HF source reproducibility."""
import json,shutil,tempfile
from pathlib import Path
from huggingface_hub import hf_hub_download
cases=[
('/home/jovyan/monarch-dense-tail/monarch-dense-tail-90-10-v1/converted/nb2-step35325-dense-fresh-optimizer','dense/m2-bf16/step-35325/main.pt'),
('/workspace-SR006.nfs2/monarch-dense-tail/monarch-dense-tail-adamw-90-10-v1/converted/nb2-step35325-dense-fresh-optimizer','dense/m2-adamw-bf16/step-35325/main.pt')]
def sha256(path):
    import hashlib
    digest=hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda:handle.read(8*1024*1024),b''): digest.update(chunk)
    return digest.hexdigest()
repo='AverageMetaheuristicsEnjoyer/quiet-mulberry'
for raw,remote in cases:
    converted=Path(raw).resolve()
    report=json.loads((converted/'conversion.json').read_text())
    with tempfile.TemporaryDirectory(prefix='converted-source-check-',dir='/tmp') as tmp:
        source=Path(hf_hub_download(repo,remote,repo_type='model',local_dir=tmp))
        if sha256(source)!=report['source_sha256']: raise RuntimeError(f'HF source mismatch: {remote}')
    audit=converted.parent/'upload'
    audit.mkdir(parents=True,exist_ok=True)
    audit_copy=audit/(converted.name+'-conversion.json')
    if audit_copy.exists() and audit_copy.read_bytes()!=(converted/'conversion.json').read_bytes():
        raise RuntimeError(f'Conflicting audit copy: {audit_copy}')
    shutil.copy2(converted/'conversion.json',audit_copy)
    shutil.rmtree(converted)
    print(f'CONVERTED_DELETED_REPRODUCIBLE={converted} audit={audit_copy}',flush=True)
