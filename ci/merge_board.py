"""Integrate the 26C62 sheng fixtures into the pinned v1.1.1 display frontend.

Usage: python3 -I -B merge_board.py device
The upstream checkout must contain the git object for PORT. Only board files are
edited. Partition layout and installed Data selection are handled separately.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tomllib

OFFICIAL = '989cd27e39b52b74dad43d1f2b20541111d936ca'
PORT = 'c217ff6de75198f340306c83b7ed16a6473f8efb'  # myendless1/UniXNU-sheng, Dec 24
KERNEL = '7e467fe71f477b9ccdb9aa6381f0531cf604d407d7df9cbdf69d4e95937b109e'
OLD = 'macos-27.3-26C5035r'
NEW = 'macos-27.3-26C62'
STEMS = 'legacy-display hid-device hid-event-service net-ether software-aes usb-uvc usb-xdci usb-xhci'.split()


def check(condition, reason):
    if not condition:
        raise SystemExit('sheng 26C62: ' + reason)


def once(source, old, new):
    check(source.count(old) == 1, 'unexpected input: ' + old[:75])
    return source.replace(old, new, 1)


# v1.1.1 uses seven IOSurface methods absent from the older Dec 24 fixture.
# Resolve their actual addresses by the same exported names as gen-board-abi.py,
# using only the release kernel collection already fetched by "unixnu release".
# Do not copy addresses from another build. Check two shared symbols as anchors.
PLANAR = '''
def sheng_release_surfaces(abi):
    from kc_image import Image
    profile = Path(os.environ['UNIXNU_OS_PROFILE']).resolve()
    out = Path(os.environ.get('UNIXNU_OUT') or profile.parents[3] / 'out')
    path = out / 'ipsw' / BUILD / 'kernelcache.decompressed'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != abi['kernelcache_sha256']:
        raise SystemExit('Display: unexpected kernel collection')
    _, offset = Image(raw).entries['com.apple.iokit.IOSurface']
    symbols = Image(raw, offset).symbols()
    by_name = {name: address for address, names in symbols.items() for name in names}
    resolved = {}
    for key, symbol in SURFACE_EXPORTS.items():
        address = by_name[symbol]
        if not address or (key in abi['bindings'] and int(abi['bindings'][key], 16) != address):
            raise SystemExit('Display: mismatched IOSurface export ' + symbol)
        resolved[key] = hex(address)
    if len(set(resolved.values())) != len(resolved):
        raise SystemExit('Display: aliased IOSurface exports')
    abi['bindings'].update(resolved)
    print('Verified 26C62 IOSurface exports for the v1.1.1 display frontend')


if BUILD == '26C62':
    sheng_release_surfaces(abi)
'''


def board(base, donor):
    # Keep v1.1.1 kernel arguments, keybag, persistent identity, and menu.
    # Import just the matched 26C62 runtime and UI offsets from the early port.
    marker = '["os_overrides"."' + OLD + '"."kernel"]'
    check(base.count(marker) == 1, 'no macOS section')
    part = base[base.index(marker):].replace('26C5035r', '26C62')
    start, end = '# Signed-text fixups', '["os_overrides"."' + NEW + '"."payload"."install"]'
    donor = donor[donor.index('["os_overrides"."' + NEW + '"."kernel"]'):]
    part = part[:part.index(start)] + donor[donor.index(start):donor.index(end)] + part[part.index(end):]
    part = once(part, '"bluetooth_target" = "macos27"', '"bluetooth_target" = "macos27-26C62"')
    line = '"' + OLD + '" = "sheng_macos_defconfig"'
    result = once(base, line, line + '\n' + line.replace(OLD, NEW)).rstrip() + '\n\n' + part
    doc = tomllib.loads(result)['os_overrides']
    expected = tomllib.loads(base)['os_overrides'][OLD]
    expected['payload']['text_fixups'] = tomllib.loads(donor)['os_overrides'][NEW]['payload']['text_fixups']
    expected['payload']['runtime'].update(build='26C62', bluetooth_target='macos27-26C62')
    check(doc[NEW] == expected, 'configuration outside the allowed release delta')
    args = doc[NEW]['payload']['kernel_args']
    check({'aks-data-identity=1', 'aks-keybag=1', 'data-persist=2'} <= set(args)
          and not any(a.startswith('data-reset') for a in args), 'non-upgrade boot arguments')
    return result


def display_abi(reference, release):
    # Verify that v1.1.1's reviewed C++ declarations cover the same interface.
    slots = release['slots']
    check(len(slots) == 483 and [s[1] for s in slots] == [s[1] for s in reference['slots']],
          'display slot layout has changed')
    for key in ('abi', 'base_slots', 'instance_size', 'display', 'request', 'notify', 'collection_slide'):
        check(reference[key] == release[key], 'incompatible display field ' + key)
    for key in ('methods', 'prototypes', 'names'):
        release[key] = reference[key]
    for i, key in [(100, '__ZN25IOMobileFramebufferLegacy13setPropertiesEP8OSObject'),
                   (471, '__ZN25IOMobileFramebufferLegacy25clear_up_swap_queue_gatedEv')]:
        check(reference['slots'][i][0] == reference['bindings'][key], 'unexpected display slot')
        release['bindings'][key] = slots[i][0]
    return release


def builder(source, generator, missing):
    import ast
    spec = {}
    for node in ast.walk(ast.parse(generator)):
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'getters' for t in node.targets):
            for key, val in zip(node.value.keys, node.value.values):
                k = ast.literal_eval(key)
                if k in missing | {'_native_legacy_surface_planes', '_native_legacy_surface_width'}:
                    module, symbol = ast.literal_eval(val)
                    check(module == 'com.apple.iokit.IOSurface', 'unexpected method provider')
                    spec[k] = symbol
    check(len(missing) == 7 and missing <= spec.keys() and len(spec) == 9, 'missing IOSurface definitions')
    assign = 'abi = json.loads(ABI_PATH.read_text())'
    source = once(source, assign, assign + '\nSURFACE_EXPORTS = ' + repr(spec) + '\n' + PLANAR)
    source = once(source, "('26C5035r', True)):", "('26C5035r', True), ('26C62', True)):")
    source = once(source, "and macOS 27.3 (26C5035r).", "and macOS 27.3 (26C5035r or 26C62).")
    source = once(source, "paired = MACOS and BUILD == '26C5035r' and HAS_PLANAR_IOSURFACE",
                  "paired = MACOS and BUILD in ('26C5035r', '26C62') and HAS_PLANAR_IOSURFACE")
    source = once(source, "if MACOS and BUILD == '26C5035r' and (DEVICE",
                  "if MACOS and BUILD in ('26C5035r', '26C62') and (DEVICE")
    source = once(source, 'object_vtable, discriminator, require\n        )',
                  'object_vtable, discriminator, require, build=BUILD\n        )')
    return once(source, "DEVICE / 'scripts/usb-uvc-26C5035r.json'", "DEVICE / f'scripts/usb-uvc-{BUILD}.json'")


def merge(device):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(device), *args])

    def read(path, rev=OFFICIAL):
        return git('show', rev + ':' + path).decode()

    check(git('rev-parse', 'HEAD').decode().strip() == OFFICIAL, 'wrong official commit')
    check(git('rev-parse', PORT + '^{commit}').decode().strip() == PORT, 'missing 26C62 donor commit')
    result = {'board.toml': board(read('board.toml'), read('board.toml', PORT))}
    for stem in STEMS:
        name = f'scripts/{stem}-26C62.json'
        result[name] = read(name, PORT)
        abi = json.loads(result[name])
        check(abi['kernelcache_sha256'] == KERNEL, name + ': unexpected kernel identity')
        if stem == 'legacy-display':
            ref = json.loads(read('scripts/legacy-display-26C5035r.json'))
            final = display_abi(ref, abi)
            result[name] = json.dumps(final, indent=1) + '\n'
            missing = ref['bindings'].keys() - final['bindings'].keys()
    for path in ('scripts/build-sheng-uvc.py', 'scripts/build-bluetooth-userspace.py',
                 'scripts/package.sh', 'scripts/check-legacy27-binds.py'):
        result[path] = read(path, PORT)
    name = 'scripts/build-gop-legacy-display-27.py'
    result[name] = builder(read(name), read('scripts/gen-board-abi.py'), missing)
    for path, content in result.items():
        dest = device / path
        check(dest.resolve().is_relative_to(device) and not dest.is_symlink(), 'invalid destination')
        data = content.encode()
        if dest.exists() and dest.read_bytes() != data:
            check(not path.endswith('-26C62.json') and dest.read_bytes() == read(path).encode(),
                  'unexpected local changes at ' + path)
        if path.endswith('.py'):
            compile(content, path, 'exec')
    for path, content in result.items():
        (device / path).write_bytes(content.encode())
    print('sheng v1.1.1 + 26C62, 8 ABI fixtures, 483 display slots, default AKS preserved')
    print('board.toml sha256:', hashlib.sha256(result['board.toml'].encode()).hexdigest())


if __name__ == '__main__':
    merge(Path(sys.argv[1]).resolve(strict=True))
