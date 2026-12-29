"""Overlay the two 2026-12-24 macOS 26C62 changes on the official sheng v1.1.1 core.

python3 -I -B merge_core.py UniXNU core62
Use clean Git checkouts, with core62 from myendless1/UniXNU. No fetch or builds.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

OFFICIAL = '8d507acef18c003e276199af3a72edecf27fa881'
RELEASE = 'ad33eabe8170b01f1aa0ec8f97f1148fd88165c8'
OLD = 'profiles/os/macos-27.3-26C5035r'
NEW = 'profiles/os/macos-27.3-26C62'
ABI = 'scripts/data/ioaccelerator-base-abi-26C62.json'
ACCEL = 'scripts/build-adreno740-accelerator.py'
METAL = 'scripts/build-native-metal-plugin.py'
BOOT = 'scripts/build-boot-runtime.py'


def check(ok, why):
    if not ok:
        raise SystemExit('26C62 core: ' + why)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def read(root, name, sha):
    path = root / name
    check(not path.is_symlink() and path.resolve().is_relative_to(root), name)
    data = path.read_bytes()
    check(digest(data) == sha, 'unexpected file ' + name)
    return data


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()


def merge(dst, src):
    for repo, pin in ((dst, OFFICIAL), (src, RELEASE)):
        check(git(repo, 'rev-parse', 'HEAD') == pin, 'unexpected checkout ' + pin)
    check(not (dst / NEW).exists() and not (dst / ABI).exists(), 'target already exists')
    check(not git(dst, 'status', '--porcelain', '--untracked-files=all', '--', OLD), 'dirty source profile')
    check(not any(p.is_symlink() for p in (dst / OLD).rglob('*')), 'unexpected profile symlink')
    profile = read(src, NEW + '/profile.toml', '7b7425163f5074e996ffb3d9120a1a84b2607254ae20d64add181ceb30ad3a9f')
    abi = read(src, ABI, '94b6a9253af02c2256f7cf7f98e450a47a11d6305d79988a166233847c2731f7')
    cfg = tomllib.loads(profile.decode())
    check(cfg['ipsw']['build'] == '26C62' and cfg['os']['name'] == Path(NEW).name, 'wrong profile')
    check(json.loads(abi)['kernelcache_sha256'] == cfg['kernel']['prelink']['kernelcache_sha256'], 'GPU ABI mismatch')
    read(dst, ACCEL, 'a9ddc90be828bf6892f4f95ca4ed5c371291a87f039915c177155bc97ec9e9bc')
    read(dst, METAL, '73be4a0afc6d61f16a8db4ae605e423dc1475705ad2a33ef12375ee48336d9d5')
    accel = read(src, ACCEL, 'e9f43e5fa3aed1eb5cc12dd88239dfd515bfc1cea3eb65961b2c7ce0d4ff3b25')
    metal = read(src, METAL, '4a7ed2af1f470bde956a445b280618ec82f8fc1a9bf0c6eb0d8aa66991f4b2d1')
    # Preserve the newer official runtime, importing only the GPU builder and its call.
    boot = read(dst, BOOT, '0b67522a1a16a9cc5eeb4745652b87715c13f567cbad1d6e4f509f8995d511e3')
    donor = read(src, BOOT, '19bcb2b136471178abb11ab24f57a234f02e1eddfd4cb5b8cd2c478c48d5f062')
    def block(data):
        return data[data.index(b'def build_native_plugin('):data.index(b'def build_boot_shims(')]
    boot = boot.replace(block(boot), block(donor))
    boot = boot.replace(b"plugin = (build_native_plugin(request['target'], pagesize=pagesize)",
                        b"plugin = (build_native_plugin(request['target'], pagesize=pagesize, build=request.get('build'), os_root=mount)")
    check(digest(boot) == '02ed4fc0219ffdf191d10e2c5d062e409c740eef3191bdbc0085b2e9acae07a1', 'merged runtime mismatch')
    scripts = {ACCEL: accel, METAL: metal, BOOT: boot}
    for name, data in scripts.items():
        compile(data, name, 'exec')
    # The 12/24 OS profile copied all 78 shared files from its then-current beta
    # tree. Keep official v1.1.1 versions of those files, including its series.
    shutil.copytree(dst / OLD, dst / NEW)
    for name, data in {NEW + '/profile.toml': profile, ABI: abi, **scripts}.items():
        (dst / name).write_bytes(data)
        print('26C62 core', name, digest(data))


if __name__ == '__main__':
    check(len(sys.argv) == 3, 'expected paths to UniXNU and core62')
    merge(*(Path(p).resolve(strict=True) for p in sys.argv[1:]))
