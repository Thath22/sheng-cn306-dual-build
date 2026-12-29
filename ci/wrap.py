"""Only explicitly named, encrypted outputs can leave the hosted builder."""
import base64, hashlib, json, os, subprocess, sys, zipfile
from pathlib import Path
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

def wrap(index,stream,target,recipient,limit):
    # One independent authenticated encryption envelope per chunk.
    key=os.urandom(32)
    nonce=os.urandom(12)
    cipher=Cipher(algorithms.AES(key),modes.GCM(nonce)).encryptor()
    aad=(os.environ['GITHUB_SHA']+'/'+os.environ['GITHUB_RUN_ID']+'/'+index).encode()
    cipher.authenticate_additional_data(aad)
    packed=recipient.encrypt(key,padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
    count=0
    h=hashlib.sha256()
    path=target/(index+'.sealed')
    with path.open('xb') as out:
        out.write(b'SHENG062'+packed+nonce)
        while count<limit:
            block=stream.read(min(4<<20,limit-count))
            if not block:break
            h.update(block)
            count+=len(block)
            out.write(cipher.update(block))
        out.write(cipher.finalize())
        out.write(cipher.tag)
    if not count:
        path.unlink()
        return None
    return {'size':count,'sha256':h.hexdigest()}

def main():
    assert __debug__ and os.environ['GITHUB_ACTIONS']=='true'
    out=Path(os.environ['WORK_DIR']).resolve()
    store=Path('sealed-output')
    store.mkdir(exist_ok=True)
    recipient=serialization.load_pem_public_key(Path('ci/recipient.pem').read_bytes())
    assert recipient.key_size==3072
    meta={'revision':os.environ['GITHUB_SHA'],'run':os.environ['GITHUB_RUN_ID'],'parts':{}}
    src=out/'userdata'
    if sys.argv[1]=='root':
        image=src/'userdata-root.img'
        assert 14<<30<image.stat().st_size<19<<30
        with subprocess.Popen(['zstd','-q','-T2','-3','-c',str(image)],stdout=subprocess.PIPE) as proc:
            for i in range(8):
                name='system-%02d'%i
                r=wrap(name,proc.stdout,store,recipient,3<<30)
                if not r:break
                meta['parts'][name]=r
                print('Encrypted system block',i,flush=True)
            if proc.stdout.read(1) or proc.wait():raise SystemExit('Root compression failed')
        assert len(meta['parts'])>1
        (src/'pieces.json').write_text(json.dumps(meta))
        assert image.resolve().parent==src and not image.is_symlink()
        image.unlink()
        return
    assert sys.argv[1]=='payload'
    log=out/'tree/build/native-legacy-display/build-report.json'
    display=json.loads(log.read_bytes())
    assert display['sheng_dpu9_frontend'] is True and display['kernelcache_sha256']=='7e467fe71f477b9ccdb9aa6381f0531cf604d407d7df9cbdf69d4e95937b109e'
    img=out/'payload/payload.img'
    assert img.stat().st_size in (256<<20,512<<20)
    report=json.loads((src/'pieces.json').read_bytes())
    report.update(profile='macos-27.3-26C62',base='v1.1.1',ram=12,data_gib=210,hardware_tested=False,
                  sheng_dpu9_frontend=True,display_kernelcache=display['kernelcache_sha256'],
                  display_archive=display.get('archive_sha256'),replace_temporary_template_locally=True,
                  payload=hashlib.sha256(img.read_bytes()).hexdigest(),device='989cd27e39b52b74dad43d1f2b20541111d936ca',
                  files={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in
                         ['device/drivers/ShengUfs/RootLayout.h','device/board.toml','device/package/SourceStorage.cpp']})
    package=out/'verified-package.zip'
    with zipfile.ZipFile(package,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        z.writestr('report.json',json.dumps(report,indent=2))
        z.write(img,'payload.img')
        for rel in ['userdata-root.json']+['owner-public/'+n+'/'+f for n in ('OS','SystemOS','App') for f in ('manifest.header.bin','verification.json','trusted-key.bin')]:
            obj=src/rel
            assert obj.resolve().is_relative_to(src) and not obj.is_symlink() and obj.stat().st_size<65536
            z.write(obj,rel)
    with package.open('rb') as f:
        assert wrap('payload',f,store,recipient,600<<20) and not f.read(1)
    print('Verified four-layer frontend build. Encrypted results only, template replacement required.')
if __name__=='__main__':main()
