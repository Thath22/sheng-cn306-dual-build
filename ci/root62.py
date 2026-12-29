"""Prepare and check the standalone 26C62 root for the sheng build runner.

Run before packaging. Keep the build tree for the kernel's normal verification
pass. Only the image, its JSON and the public records may enter sealed output.
This program has no device interface and never handles macOS Data.
"""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid

PROFILE = "macos-27.3-26C62"
URL = ("https://updates.cdn-apple.com/2026FallFCS/4686dae0-e307-41d0-91de-505318423d84/"
       "UniversalMac_27.3_26C62_Restore.ipsw")
# Pin the unmodified raw volumes independently of the merged board file.
VOLUMES = {
    "OS": ("OS", "A1F403C5-3F35-493E-9265-223E2549ECF9",
           "09751f838c922bc2fcd0f96263691e4e65935b12cc21255aabd0ed82421cc6db"),
    "SystemOS": ("Cryptex1,SystemOS", "43687859-CAD9-420B-B162-FBF59D0D016C",
                 "f256a51d353572172d90366446f569b75ea23dd31b61453a086154e588c4a97c"),
    "App": ("Cryptex1,AppOS", "F6E84ED8-DAA3-4414-81E8-D96CF0DBFFBA",
            "39d84bfdfb7ed778ee7e9b3340a20b2dbfe4bb4c9c092d47d0f5ffa9931b479e"),
}
SECTOR = 4096
MIB = 1 << 20
FIRST, LAST = 66456320, 128584696
DATA_PAGES = (210 << 30) // SECTOR
DATA_START = LAST + 1 - FIRST - (1 << 30) // SECTOR - DATA_PAGES - (DATA_PAGES + 32767) // 32768 - 1
MAX_ROOT = DATA_START * SECTOR - 4 * MIB


def require(condition, label):
    if not condition:
        raise ValueError(label)


def align(n):
    return (n + MIB - 1) // MIB * MIB


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def check_profile(ctx):
    board = ctx.board
    ipsw = board["ipsw"]
    require((ipsw["url"], ipsw["version"], ipsw["build"], ipsw["product"], ipsw["device_class"]) ==
            (URL, "27.3", "26C62", "Mac17,11", "k114cap"), "IPSW profile")
    require(board["board"]["os_profile"] == PROFILE and board["payload"]["root_policies"]
            and board["payload"]["adt"]["root_match_volume_uuid"] == VOLUMES["OS"][1], "boot profile")
    spec = board["userdata"]
    require((spec["first_lba"], spec["last_lba"], spec["lba_bytes"]) == (FIRST, LAST, SECTOR)
            and board["payload"]["runtime"]["data_gib"] == 210 and DATA_START == 6814312, "layout")
    require([(r["name"], r["component"]) for r in spec["windows"]] ==
            [(name, v[0]) for name, v in VOLUMES.items()], "window order")
    for name, (_, volume, digest) in VOLUMES.items():
        prefix = name.lower()
        require(board["root"][prefix + "_volume_uuid"] == volume and
                board["root"][prefix + "_image_sha256"] == digest, name + " profile")


def extract(ctx, userdata, source):
    """Use upstream IPSW handling, including its ordinary read-only disk reader."""
    cache = source.cache
    require(cache.resolve() == ctx.out_root / "ipsw" / "26C62" and not cache.exists(), "clean IPSW cache")
    paths = {}
    for name, (component, _, digest) in VOLUMES.items():
        archive = cache / Path(source.member(component)).name
        image = source.disk_image(component)
        raw = cache / (name + ".raw.dmg")
        require(image.is_file() and image.resolve().parent == cache and not raw.exists(), "IPSW member")
        size = userdata.image_size(image)
        require(0 < size < MAX_ROOT and size % 512 == 0, name + " size")
        if image.stat().st_size == size and sha(image) == digest:
            image.rename(raw)
        else:
            require(shutil.disk_usage(cache).free > size, name + " extraction space")
            h = hashlib.sha256()
            with raw.open("xb") as out, contextlib.closing(userdata.disk_blocks(image, size)) as blocks:
                for part in blocks:
                    require(out.write(part) == len(part), "short raw write")
                    h.update(part)
            require(h.hexdigest() == digest and raw.stat().st_size == size, name + " raw image")
        require(raw.stat().st_size == size and sha(raw) == digest, name + " raw readback")
        # Retain the verified native cache file, release this run's redundant copies.
        for old in {archive, image}:
            if old != raw and old.is_file():
                require(old.resolve().parent == cache and old not in paths.values(), "cache path")
                old.unlink()
        paths[name] = raw
        print("Pinned raw volume", name, size, flush=True)
    return paths


def sign_and_verify(ctx, root_policies, paths, public):
    """Run the stock signing tool and its C verifier. The private keys are temporary."""
    build = ctx.tree / "build"
    build.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    prefix = Path(subprocess.check_output(["brew", "--prefix", "openssl@3"], text=True).strip())
    env["PATH"] = str(prefix / "bin") + os.pathsep + env["PATH"]
    with tempfile.TemporaryDirectory(dir=ctx.work, prefix="root-signer-") as tmp:
        cmd = [sys.executable, "-I", "-B", str(ctx.root / "scripts/make-root-policies.py"),
               "--tree", tmp, "--output", str(public)]
        for name, image in paths.items():
            cmd.extend(["--window", f"{name}={image}:{VOLUMES[name][1]}"])
        subprocess.run(cmd, check=True, env=env, cwd=ctx.root)
        generated = Path(tmp) / "build"
        verifier = build / "verified-root-host"
        verifier.mkdir()
        shutil.copy2(generated / verifier.name / "verified-root.dylib", verifier)
        for name in VOLUMES:
            folder = "verified-root-" + name
            (generated / folder).rename(build / folder)
    # prepare() checks the full signed manifests with the native verifier and
    # stages the public records under the exact build ID used by the compiler.
    root_policies.prepare(ctx)
    tables = {}
    for name in VOLUMES:
        for leaf in ("manifest.header.bin", "trusted-key.bin"):
            require((public / name / leaf).read_bytes() ==
                    (build / "verified-root-26C62" / name / leaf).read_bytes(), name + " public evidence")
        require(json.loads((public / name / 'verification.json').read_bytes()) ==
                json.loads((build / "verified-root-26C62" / name / 'verification.json').read_bytes()),
                name + " public record")
        tables[name] = build / ("verified-root-" + name) / "hashes.bin"
    return tables


def check_root(image, metadata, public):
    """Re-read all six objects and check each against the authenticated header."""
    report = json.loads(metadata.read_bytes())
    total = image.stat().st_size
    require(total == report["image_bytes"] and total <= MAX_ROOT and total % MIB == 0, "root boundary")
    require(report["userdata_bytes"] == (LAST + 1 - FIRST) * SECTOR, "partition bytes")
    require(len(report["windows"]) == len(report["objects"]) == 3, "object count")
    expected, tables, anchors = [], [], set()
    for name, (_, volume, digest) in VOLUMES.items():
        record = json.loads((public / name / "verification.json").read_bytes())
        signed = (public / name / "manifest.header.bin").read_bytes()
        anchor = sha(public / name / "trusted-key.bin")
        anchors.add(anchor)
        size = record["image_bytes"]
        count = (size + SECTOR - 1) // SECTOR
        require(size > 0 and record["blocks_verified"] == count and
                record["real_c_signature_and_block_verification"] is True and
                record["original_image_modified"] is False, name + " validation")
        require(len(signed) == 544 and signed[:8] == b"VROOT01\0" and
                struct.unpack_from("<QQ", signed, 24) == (size, count) and
                signed[40:56] == uuid.UUID(volume).bytes and record["volume_uuid"] == volume and
                signed[56:88].hex() == record["image_sha256"] == digest and
                signed[120:152].hex() == record["trusted_key_sha256"] == anchor, name + " policy")
        expected.append((name, size, digest, 512, 1))
        tables.append((name + ".vroot", count * 32, signed[88:120].hex(), SECTOR, 3))
    require(len(anchors) == 1, "shared public anchor")
    whole = hashlib.sha256()
    with image.open("rb") as handle:
        def consume(n):
            block = handle.read(n)
            require(len(block) == n, "short image read")
            whole.update(block)
            return block

        header = consume(SECTOR)
        require(struct.unpack_from("<8sIIQ", header) == (b"SHNGROOT", 2, 6, total)
                and header[4064:] == hashlib.sha256(header[:4064]).digest()
                and hashlib.sha256(header).hexdigest() == report["manifest_sha256"], "root header")
        rows = report["windows"] + report["objects"]
        for i, (name, size, digest, block, flags) in enumerate(expected + tables):
            start = align(handle.tell())
            require(start + size <= total and not any(consume(start - handle.tell())), "object boundary")
            entry = struct.unpack_from("<32sQQII32s40s", header, 24 + 128 * i)
            require(entry == (name.encode().ljust(32, b"\0"), start, size, block, flags,
                              bytes.fromhex(digest), bytes(40)), name + " manifest")
            require(rows[i] == dict(name=name, offset=start, size=size, sha256=digest), name + " report")
            h = hashlib.sha256()
            remaining = size
            while remaining:
                part = consume(min(8 * MIB, remaining))
                h.update(part)
                remaining -= len(part)
            require(h.hexdigest() == digest, name + " readback")
        require(align(handle.tell()) == total and not any(consume(total - handle.tell()))
                and not handle.read(1), "final extent")
    require(whole.hexdigest() == report["image_sha256"], "whole image readback")
    # The generic one-system target in the upstream report is unsafe for this layout.
    report.pop("flash_command", None)
    report.update(profile=PROFILE, target_partition="macos", max_root_bytes=MAX_ROOT,
                  data_start_lba_relative=DATA_START, trusted_key_sha256=anchors.pop(),
                  host_readback=True, hardware_tested=False)
    metadata.write_text(json.dumps(report, indent=2) + "\n")
    return total


def assemble_raw(ctx, userdata, paths):
    """Feed the upstream packer the already extracted, validated whole-disk bytes.

    These files are the outputs of disk_blocks(), not the original UDIF files.
    Avoid attaching or interpreting a raw disk as a new container a second time.
    Do not initiate a second connection to the restore server during assembly.
    """
    from unittest.mock import patch
    require(tuple(paths) == tuple(VOLUMES), "cached volume order")
    sizes = {path: path.stat().st_size for path in paths.values()}
    components = {v[0]: paths[name] for name, v in VOLUMES.items()}
    require(len(sizes) == len(components) == 3, "distinct raw images")

    class CachedVolumes:
        remote = True

        def __init__(self, selected):
            require(selected is ctx, "wrong build context")

        def member(self, component):
            return components[component].name

        def disk_image(self, component):
            return components[component]

    def read_raw(path, length):
        name = next(n for n in paths if paths[n] == path)
        require(length == sizes[path] and not path.is_symlink(), "raw layout changed")
        print("Packing verified window", name, length, file=sys.stderr, flush=True)
        h = hashlib.sha256()
        with path.open('rb') as f:
            for buf in iter(lambda: f.read(8 * MIB), b''):
                h.update(buf)
                yield buf
            require(f.tell() == length and h.hexdigest() == VOLUMES[name][2], "changed input " + name)

    with (patch.object(userdata, 'Ipsw', CachedVolumes),
          patch.object(userdata, 'image_size', sizes.__getitem__),
          patch.object(userdata, 'disk_blocks', read_raw),
          open(os.devnull, "w") as sink, contextlib.redirect_stdout(sink)):
        return userdata.build(ctx)


def main():
    root = Path.cwd().resolve()
    require(os.environ.get("GITHUB_ACTIONS") == "true" and platform.system() == "Darwin"
            and root == Path(os.environ["GITHUB_WORKSPACE"]).resolve(), "GitHub macOS runner only")
    core = root / "UniXNU"
    work = core / "out" / "sheng" / PROFILE / "sheng_macos"
    require(Path(os.environ["WORK_DIR"]).resolve() == work == work.resolve()
            and not (core / "unixnu.local.toml").exists() and not os.getenv("UNIXNU_IPSW")
            and not os.getenv("UNIXNU_OUT"), "workspace")
    sys.path.insert(0, str(core / "scripts"))
    from unixnu import cli, ipsw, root_policies, userdata
    from unixnu.config import Context

    ctx = Context(cli.parser().parse_args(["build", "userdata", "-D", str(root / "device"),
                                         "--os", PROFILE, "--ipsw", URL]))
    require(ctx.work == work and ctx.tree == work / "tree" and ctx.root == core, "resolved output")
    check_profile(ctx)
    out, image, metadata = userdata.paths(ctx)
    out.mkdir(parents=True, exist_ok=False)
    public = out / "owner-public"
    source = ipsw.Ipsw(ctx)
    with source.zip, source.stream:
        paths = extract(ctx, userdata, source)
        # The display archive is built before the normal kernel prelink phase.
        kc = ipsw.kernelcache(ctx, source)
        require(sha(kc) == "7e467fe71f477b9ccdb9aa6381f0531cf604d407d7df9cbdf69d4e95937b109e",
                "release display kernel collection")
        print("26C62 display kernel collection verified before compilation", flush=True)
    tables = sign_and_verify(ctx, root_policies, paths, public)
    size = MIB + sum(align(p.stat().st_size) for p in [*paths.values(), *tables.values()])
    require(size <= MAX_ROOT and shutil.disk_usage(out).free > size, "image space")
    ctx.args.object = [f"{name}.vroot={path}" for name, path in tables.items()]
    # Upstream logs its generic single-system command. Never publish that command here.
    print("Assembling the six verified objects", flush=True)
    result = assemble_raw(ctx, userdata, paths)
    print("Six objects packed. Verifying layout and hashes", flush=True)
    require(result == image and check_root(image, metadata, public) == size, "verified output")
    print("Verified 26C62 SHNGROOT v2, 3 windows and 3 tables,", size, "bytes", flush=True)


if __name__ == "__main__":
    main()
