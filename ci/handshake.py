"""CI transport for the original APFS template volume number. No logins or backups."""
import sys, os, subprocess, base64, json, uuid, time
import urllib.request, urllib.error
from pathlib import Path
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

def setup(tmp):
    priv=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    pem=priv.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
    with (tmp/'session.pem').open('xb') as f: f.write(pem)
    spki=priv.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    txt=base64.urlsafe_b64encode(spki).decode()
    assert 400<len(txt)<=650
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:
        for i in range(3): print(f'part{i}='+txt[i*220:i*220+220],file=out)
    (tmp/'request.txt').write_text('Ephemeral public key for the Data volume selector. No user data.\n')

def receive(tmp):
    run=os.environ['GITHUB_RUN_ID']
    commit=os.environ['GITHUB_SHA']
    url='https://api.github.com/repos/Thath22/sheng-cn306-dual-build/contents/requests/'+run+'.sealed?ref=main'
    keyfile=tmp/'session.pem'
    private=serialization.load_pem_private_key(keyfile.read_bytes(),None)
    keyfile.unlink()
    for i in range(90):
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'volume-selector','Authorization':'Bearer '+os.environ['READ_ONLY_TOKEN'],'Accept':'application/vnd.github+json'})
            with urllib.request.urlopen(req,timeout=10) as resp:
                meta=json.loads(resp.read(8192))
            assert meta['size']<=530 and meta['type']=='file'
            cipher=base64.b64decode(base64.b64decode(meta['content']).strip(),validate=True)
            plain=private.decrypt(cipher,padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
            ident,rev,number=plain.decode('ascii').split()
            assert ident==run and rev==commit and str(uuid.UUID(number)).upper()==number
            print('::add-mask::'+number,flush=True)
            print('::add-mask::'+number.lower(),flush=True)
            with (tmp/'volume.txt').open('x') as f:f.write(number)
            print('Installation volume selector received and bound to this run.')
            return
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(10)
    raise SystemExit('No sealed volume selector for this run.')

if __name__=='__main__':
    assert __debug__ and os.environ['GITHUB_REPOSITORY']=='Thath22/sheng-cn306-dual-build'
    os.umask(0o077)
    {'setup':setup,'receive':receive}[sys.argv[1]](Path(os.environ['RUNNER_TEMP']))
