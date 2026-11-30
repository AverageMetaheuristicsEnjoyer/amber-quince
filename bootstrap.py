"""Generic authenticated single-entry carrier. No training code or application time limit here."""
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import tempfile


def restore(plaintext, root):
    hashes = {}
    with tarfile.open(fileobj=io.BytesIO(plaintext), mode='r:gz') as arc:
        for member in arc:
            p = PurePosixPath(member.name)
            if (not member.isfile() or p.is_absolute() or not p.parts or str(p) != member.name
                    or any(s.startswith('.') for s in p.parts) or member.name in hashes):
                raise ValueError('unexpected archive member')
            dest = root / p
            dest.parent.mkdir(parents=True, exist_ok=True)
            data = arc.extractfile(member).read()
            with dest.open('xb') as f:
                f.write(data)
            hashes[member.name] = hashlib.sha256(data).hexdigest()
    manifest = json.loads((root / 'bundle_manifest.json').read_bytes())
    hashes.pop('bundle_manifest.json')
    if hashes != manifest['files']:
        raise ValueError('inner manifest mismatch')
    return manifest


def main():
    if os.environ.get('OMPI_COMM_WORLD_RANK', '0') != '0':
        return
    if sys.argv[1:] not in (['study'], ['--verify-only']):
        raise SystemExit('immutable single entry')
    key = os.environ.pop('BUNDLE_KEY').encode()
    os.umask(0o077)
    sys.dont_write_bytecode = True
    carrier = Path(__file__).resolve().parent
    cipher = (carrier / 'payload.fernet').read_bytes()
    digest = hashlib.sha256(cipher).hexdigest()
    pin = subprocess.check_output(['git', '-C', str(carrier), 'rev-parse', 'HEAD'], text=True).strip()
    if (digest != os.environ.get('BUNDLE_SHA256') or pin != os.environ.get('CARRIER_PIN')
            or os.environ.get('CARRIER_BRANCH') != 'pack-' + digest[:20]):
        raise ValueError('carrier pin mismatch')
    with tempfile.TemporaryDirectory(prefix='job-', dir='/tmp') as t:
        tmp = Path(t)
        paths = {'HOME':'home', 'TMPDIR':'tmp', 'PYTHONUSERBASE':'user', 'XDG_CACHE_HOME':'cache',
                 'TRITON_CACHE_DIR':'triton', 'CUDA_CACHE_PATH':'cuda', 'TORCH_EXTENSIONS_DIR':'extensions',
                 'TORCHINDUCTOR_CACHE_DIR':'inductor', 'TORCH_HOME':'torch', 'HF_HOME':'hf', 'WANDB_DIR':'wandb'}
        for name, sub in paths.items():
            (tmp / sub).mkdir()
            os.environ[name] = str(tmp / sub)
        os.environ.update(PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1', PIP_NO_CACHE_DIR='1', WANDB_MODE='disabled')
        try:
            from cryptography.fernet import Fernet
        except ImportError:
            if sys.argv[1:] == ['--verify-only']:
                raise SystemExit('offline verification requires local cryptography') from None
            deps = tmp / 'deps'
            subprocess.run([sys.executable, '-B', '-m', 'pip', 'install', '--disable-pip-version-check',
                            '--no-cache-dir', '--only-binary=:all:', '--target', str(deps), 'cryptography==46.0.5'], check=True)
            sys.path.insert(0, str(deps))
            from cryptography.fernet import Fernet
        source = tmp / 'source'
        source.mkdir()
        mf = restore(Fernet(key).decrypt(cipher), source)
        del key
        print('BUNDLE_AUTHENTICATED=' + digest, flush=True)
        if sys.argv[1:] == ['study']:
            subprocess.run(mf['entry'], cwd=source, check=True)


if __name__ == '__main__':
    main()
