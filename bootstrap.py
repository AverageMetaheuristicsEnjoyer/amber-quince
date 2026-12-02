"""Generic authenticated single-entry carrier; the public repository contains no application source."""
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import tempfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def decrypt_native(key, token):
    """Fernet verification and OpenSSL EVP decryption when cryptography is not installed.

    Use the OS crypto library, not a package installation or secret-bearing subprocess.
    The complete public envelope is authenticated before OpenSSL sees any ciphertext.
    """
    import base64
    import ctypes as c
    import ctypes.util
    import hmac
    k = base64.b64decode(key, altchars=b'-_', validate=True)
    t = base64.b64decode(token, altchars=b'-_', validate=True)
    if (len(k) != 32 or len(t) < 73 or t[0] != 0x80 or (len(t)-57) % 16 or
            not hmac.compare_digest(hmac.digest(k[:16], t[:-32], 'sha256'), t[-32:])):
        raise ValueError('authentication failed')
    if sys.platform=='darwin':
        # Do not dlopen Apple's generic libcrypto stub (aborts the entire process).
        library = ctypes.util.find_library('crypto.46') or ctypes.util.find_library('crypto.44')
        if not library: raise ValueError('no versioned crypto library')
    else:
        library = ctypes.util.find_library('crypto') or 'libcrypto.so.3'
    lib = c.CDLL(library)
    ptr, integer = c.c_void_p, c.c_int
    def func(name, result, *args):
        f = getattr(lib, name); f.restype = result; f.argtypes = args
        return f
    ctx = func('EVP_CIPHER_CTX_new', ptr)()
    if not ctx:
        raise ValueError('cipher unavailable')
    try:
        cipher = func('EVP_aes_128_cbc', ptr)()
        init = func('EVP_DecryptInit_ex', integer, ptr, ptr, ptr, ptr, ptr)
        update = func('EVP_DecryptUpdate', integer, ptr, ptr, c.POINTER(integer), ptr, integer)
        final = func('EVP_DecryptFinal_ex', integer, ptr, ptr, c.POINTER(integer))
        data = t[25:-32]; buf = c.create_string_buffer(len(data)+16); n = integer(); m = integer()
        if not (cipher and init(ctx,cipher,None,k[16:],t[9:25]) == 1 and
                update(ctx,buf,c.byref(n),data,len(data)) == 1 and
                final(ctx,c.byref(buf,n.value),c.byref(m)) == 1):
            raise ValueError('cipher failed')
        return buf.raw[:n.value + m.value]
    finally:
        func('EVP_CIPHER_CTX_free', None, ptr)(ctx)


def decrypt(key, token):
    try:
        from cryptography.fernet import Fernet
    except ImportError:
        return decrypt_native(key, token)
    return Fernet(key).decrypt(token)


def restore(plain, root, manifest_digest):
    # root is a newly-created private empty directory, never an existing checkout.
    if any(root.iterdir()) or root.is_symlink():
        raise ValueError('restore target must be empty and private')
    hashes = {}; total = 0
    with tarfile.open(fileobj=io.BytesIO(plain), mode='r:gz') as arc:
        for m in arc:
            p = PurePosixPath(m.name); total += m.size
            if (not m.isfile() or p.is_absolute() or not p.parts or str(p) != m.name or
                    any(s.startswith('.') for s in p.parts) or m.name in hashes or
                    m.size < 0 or total > 16 << 20 or len(hashes) >= 200):
                raise ValueError('unexpected archive member')
            dest = root / p; dest.parent.mkdir(parents=True, exist_ok=True)
            data = arc.extractfile(m).read()
            with dest.open('xb') as w:
                w.write(data)
            hashes[m.name] = sha(data)
    if hashes.pop('bundle_manifest.json') != manifest_digest:
        raise ValueError('manifest digest mismatch')
    mf = json.loads((root/'bundle_manifest.json').read_bytes())
    if hashes != mf['files'] or any(hashes.get(n) != h for n,h in mf['overlay_sha256'].items()):
        raise ValueError('inner file or overlay digest mismatch')
    return mf


def main():
    key = os.environ.pop('BUNDLE_KEY').encode('ascii')
    if os.environ.get('OMPI_COMM_WORLD_RANK', '0') != '0':
        return
    if sys.argv[1:] not in (['study'], ['--verify-only']):
        raise ValueError('immutable single entry')
    os.umask(0o077); sys.dont_write_bytecode = True
    folder = Path(__file__).resolve().parent
    token = (folder/'payload.fernet').read_bytes(); digest = sha(token)
    pin = subprocess.check_output(['git','-C',str(folder),'rev-parse','HEAD'], stderr=subprocess.DEVNULL).decode().strip()
    if (digest != os.environ.get('BUNDLE_SHA256') or pin != os.environ.get('CARRIER_PIN') or
            os.environ.get('CARRIER_BRANCH') != 'pack-'+digest[:20]):
        raise ValueError('carrier identity mismatch')
    plain = decrypt(key, token); del key
    with tempfile.TemporaryDirectory(prefix='job-', dir='/tmp') as tmp:
        base = Path(tmp); source = base/'source'; source.mkdir()
        for var, sub in {'HOME':'home','TMPDIR':'tmp','PYTHONUSERBASE':'user','XDG_CACHE_HOME':'cache',
                         'TRITON_CACHE_DIR':'triton','CUDA_CACHE_PATH':'cuda','TORCH_EXTENSIONS_DIR':'extensions',
                         'TORCHINDUCTOR_CACHE_DIR':'inductor','TORCH_HOME':'torch','HF_HOME':'hf','WANDB_DIR':'wandb'}.items():
            (base/sub).mkdir(); os.environ[var] = str(base/sub)
        os.environ.update(PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',PIP_NO_INDEX='1',WANDB_MODE='disabled')
        mf = restore(plain,source,os.environ['BUNDLE_MANIFEST_SHA256']); del plain
        print('BUNDLE_AUTHENTICATED='+digest,flush=True)
        if sys.argv[1:] == ['study']:
            subprocess.run(mf['entry'],cwd=source,check=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit('Bundle failed: '+type(exc).__name__) from None
