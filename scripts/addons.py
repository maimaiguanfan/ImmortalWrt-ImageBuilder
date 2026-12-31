"""Package MaoFan releases and the EasyTier LuCI source using Image Builder's apk."""

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.parser import Parser
from pathlib import Path

MAOFAN = "huladabang/luci-theme-maofan"
EASYTIER = "EasyTier/luci-app-easytier"
# The only host code we compile. Check every source including cached copies.
LUCI = "4b4ebd805036409f37529d20c604cd795fa762b8"
PO_SOURCES = {
    "po2lmo.c": "567caad86e85332a026bc502e10f3f16eb5ef8cb0a7637623217c1a1ba2111ef",
    "lib/lmo.c": "1c42aaa581a2a9f6333bce2acd39d3651765b74f6f2513af0a3e295434b06153",
    "lib/lmo.h": "0cba114fdc0588cd2d372881c1380ae4f4736043aef0d029dfa486c4dde87206",
    "lib/plural_formula.y": "92b89b38b4076dd2ce093784ba781cbb405f3d7fa6068e05ac6ff0e4cb3bdc01",
    "contrib/lemon.c": "2db13d122c17fa204073aec232a1949714b8c8df6e150b8727557750b5848e35",
    "contrib/lempar.c": "f0a1197034470e664534f49955e11be36573a76fcb3363a65bbd2abbd0f03968",
}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=40) as response:
                if not response.url.startswith("https://"):
                    raise ValueError("HTTPS required")
                data = response.read(10 * 1024 * 1024 + 1)
                if len(data) > 10 * 1024 * 1024:
                    raise ValueError(f"Unexpected download size from {url}")
                return data
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def _checked(cache, url, digest):
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError(f"Missing SHA256 for {url}")
    dest = cache / digest
    if dest.is_file():
        data = dest.read_bytes()
        if _sha(data) == digest:
            return data
    data = _read(url)
    if _sha(data) != digest:
        raise ValueError(f"SHA256 mismatch for {url}")
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, dest)
    return data


def _untar(data, commit=None):
    """Read only regular files, never allow archive paths to escape the package."""
    result = {}
    limit = 20 * 1024 * 1024
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        if commit and archive.pax_headers.get("comment") != commit:
            raise ValueError("Wrong GitHub source revision")
        for entry in archive:
            if entry.isdir():
                continue
            name = entry.name.removeprefix("./")
            if (commit and name.endswith("/po/zh-cn") and entry.issym()
                    and entry.linkname == "./zh_Hans"):
                continue  # Ignore upstream locale alias. Read the original PO directly.
            limit -= entry.size
            if (not entry.isfile() or limit < 0 or not name or name in result
                    or any(part in {"", ".", ".."} for part in name.split("/"))
                    or not name.isprintable()):
                raise ValueError(f"Invalid archive member {name!r}")
            result[name] = archive.extractfile(entry).read()
    return result


def _write(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(mode)


def _translate(cache, temp, po):
    base = f"https://raw.githubusercontent.com/immortalwrt/luci/{LUCI}/modules/luci-base/src/"

    def source(name):
        _write(temp / name, _checked(cache, base + name, PO_SOURCES[name]))

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(source, PO_SOURCES))
    _write(temp / "easytier.po", po)
    for cmd in (
        ["cc", "-std=gnu17", "contrib/lemon.c", "-o", "contrib/lemon"],
        ["./contrib/lemon", "-q", "lib/plural_formula.y"],
        ["cc", "-DNDEBUG", "po2lmo.c", "lib/lmo.c", "lib/plural_formula.c", "-o", "po2lmo"],
        ["./po2lmo", "easytier.po", "easytier.lmo"],
    ):
        subprocess.run(cmd, cwd=temp, check=True)
    lmo = (temp / "easytier.lmo").read_bytes()
    if not lmo:
        raise ValueError("Empty EasyTier translation")
    return lmo


def _init(data):
    # IB sources init scripts through rc.common to create /etc/rc.d links.
    # Supply only literal priorities on the host. Run upstream code on target.
    first, _, body = data.partition(b"\n")
    priorities = re.findall(rb"^(?:START|STOP)=[0-9]{1,2}$", body, re.M)
    if first != b"#!/bin/sh /etc/rc.common" or not any(p.startswith(b"START") for p in priorities):
        raise ValueError("Unsupported init script")
    return (first + b'\n# Image Builder: use service priorities only\n'
            b'if [ -n "$IPKG_INSTROOT" ]; then\n' + b"\n".join(priorities)
            + b"\nreturn 0\nfi\n" + body)


def _scripts(name, hooks):
    # Leave target scripts to APK on the router. Never run upstream hooks in IB.
    header = f'''#!/bin/sh
[ -z "$IPKG_INSTROOT" ] && [ "$IPKG_NO_SCRIPT" != 1 ] || exit 0
. /lib/functions.sh
export root="" pkgname="{name}"
'''
    post = header + "add_group_and_user\ndefault_postinst\n" + hooks.get("postinst", "")
    scripts = {
        "post-install": post,
        "post-upgrade": post.replace("#!/bin/sh\n", "#!/bin/sh\nexport PKG_UPGRADE=1\n", 1),
        "pre-deinstall": header + "default_prerm\n" + hooks.get("prerm", ""),
    }
    if "postrm" in hooks:
        scripts["post-deinstall"] = header + hooks["postrm"]
    return scripts


def _package(apk, out, temp, name, version, epoch, repo, data, depends, hooks, arch="noarch"):
    root = temp / name / "root"
    metadata = root / "lib/apk/packages"
    for path, payload in data.items():
        if not path.startswith(("etc/", "usr/", "www/")) or any(
                part in {"", ".", ".."} for part in path.split("/")):
            raise ValueError(f"Unexpected package path {path!r}")
        if path.startswith("etc/init.d/"):
            payload = _init(payload)
        executable = path.startswith(("etc/init.d/", "etc/uci-defaults/", "usr/libexec/")) or path.endswith(".sh")
        _write(root / path, payload, 0o755 if executable else 0o644)
    _write(metadata / f"{name}.list", "".join(f"/{p}\n" for p in sorted(data)).encode())
    config = hooks.get("conffiles", "").split()
    if config:
        _write(metadata / f"{name}.conffiles", ("\n".join(config) + "\n").encode())
        sums = "".join(f"{p} {_sha(data[p[1:]])}\n" for p in config if not p.endswith("/"))
        _write(metadata / f"{name}.conffiles_static", sums.encode())
    for path in [root, *root.rglob("*")]:
        if path.is_dir():
            path.chmod(0o755)
        os.utime(path, (epoch, epoch))
    info = dict(name=name, version=version, description=name, arch=arch, license="Apache-2.0",
                origin=repo, url=f"https://github.com/{repo}", provides=f"{name}-any",
                depends=" ".join(sorted({"libc", *depends})))
    cmd = [apk.with_name("fakeroot"), apk, "mkpkg", "--files", root, "--output", out / f"{name}-{version}.apk"]
    for field, value in info.items():
        cmd.extend(["--info", f"{field}:{value}"])
    for action, script in _scripts(name, hooks).items():
        path = root.parent / action
        _write(path, script.encode(), 0o755)
        cmd.extend(["--script", f"{action}:{path}"])
    env = dict(os.environ, STAGING_DIR_HOST=str(apk.parents[1]), SOURCE_DATE_EPOCH=str(epoch))
    subprocess.run(cmd, check=True, env=env)


def _epoch(date):
    return int(datetime.fromisoformat(date.replace("Z", "+00:00")).timestamp())


def _stun_version(makefile, stun):
    # The STUN tool is versioned independently of the three LuCI release IPKs.
    # Neither the downloaded Makefile nor the ARM program runs on the build host.
    def field(name, pattern):
        values = re.findall(rf"^{name}[ \t]*:=[ \t]*(.*)$", makefile, re.M)
        if len(values) != 1 or not re.fullmatch(pattern, values[0].strip(), re.ASCII):
            raise ValueError(f"Unexpected MaoFan STUN {name}")
        return values[0].strip()

    field("PKG_NAME", "maofan-stun")
    version = field("PKG_VERSION", r"\d+\.\d+\.\d+")
    release = field("PKG_RELEASE", r"\d+")
    if b"\0" + version.encode() + b"\0" not in stun:
        raise ValueError("MaoFan STUN executable and Makefile versions differ")
    return f"{version}-r{release}"


def _maofan(apk, out, files, cache, temp):
    release = json.loads(_read(f"https://api.github.com/repos/{MAOFAN}/releases/latest"))
    tag = release["tag_name"]
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError(f"Unexpected MaoFan tag {tag!r}")
    base = f"https://github.com/{MAOFAN}/releases/download/{tag}/"
    hashes = {a["name"]: (a.get("digest") or "").removeprefix("sha256:")
              for a in release["assets"]}
    manifest = _checked(cache, base + "SHA256SUMS.txt", hashes["SHA256SUMS.txt"])
    sums = {name: sha for sha, name in (line.split() for line in manifest.decode().splitlines() if line)}
    used = {}

    def asset(name):
        if sums[name] != hashes[name]:
            raise ValueError(f"Conflicting SHA256 for {name}")
        used[name] = sums[name]
        return _checked(cache, base + name, sums[name])

    epoch = _epoch(release["published_at"])
    print(f"MaoFan {tag}", flush=True)
    version = None
    for name in ("luci-app-maofan", "luci-theme-maofan", "maofan-data"):
        filename, = [n for n in sums if re.fullmatch(rf"{name}_\d+\.\d+\.\d+-r\d+_all\.ipk", n)]
        ipk = _untar(asset(filename))
        control = {k: v.decode() for k, v in _untar(ipk["control.tar.gz"]).items()}
        meta = Parser().parsestr(control["control"])
        version = version or meta["Version"]
        if (meta["Package"] != name or meta["Architecture"] != "all" or meta["Version"] != version
                or meta["License"] != "Apache-2.0" or not version.startswith(tag[1:] + "-r")
                or filename != f"{name}_{version}_all.ipk"):
            raise ValueError(f"Incompatible IPK metadata in {filename}")
        data = _untar(ipk["data.tar.gz"])
        if name == "maofan-data":
            for license_file in ("LICENSE", "NOTICE"):
                url = f"https://raw.githubusercontent.com/{MAOFAN}/{tag}/{license_file}"
                data[f"usr/share/doc/maofan/{license_file}"] = _read(url)
        deps = [d.strip() for d in meta["Depends"].split(",")]
        if not all(re.fullmatch(r"[a-zA-Z0-9_.+-]+", dep) for dep in deps):
            raise ValueError(f"Unsupported IPK dependency list in {filename}")
        _package(apk, out, temp, name, version, epoch, MAOFAN, data, deps, control)
    stun = asset("maofan-stun-linux-arm64")
    if stun[:6] != b"\x7fELF\x02\x01" or stun[18:20] != b"\xb7\x00":
        raise ValueError("Expected a 64-bit ARM MaoFan STUN executable")
    url = f"https://raw.githubusercontent.com/{MAOFAN}/{tag}/packages/maofan-stun/Makefile"
    stun_version = _stun_version(_read(url).decode(), stun)
    _package(apk, out, temp, "maofan-stun", stun_version, epoch, MAOFAN,
             {"usr/libexec/maofan-stun": stun}, [], {}, arch="aarch64_cortex-a53")
    _write(files / "etc/uci-defaults/99-maofan-theme",
           Path(__file__).with_name("99-maofan-theme").read_bytes(), 0o755)
    return {"tag": tag, "version": version, "stun_version": stun_version, "assets": used}


def _easytier(apk, out, cache, temp, chinese):
    commit = json.loads(_read(f"https://api.github.com/repos/{EASYTIER}/commits/main"))
    sha = commit["sha"]
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("Unexpected EasyTier SHA")
    epoch = _epoch(commit["commit"]["committer"]["date"])
    print(f"LuCI EasyTier {sha}", flush=True)
    archive = _read(f"https://codeload.github.com/{EASYTIER}/tar.gz/{sha}")
    src = _untar(archive, commit=sha)
    root = f"luci-app-easytier-{sha}/"
    app = root + "luci-app-easytier/"
    ver = re.search(rb"^EASYTIER_VERSION=(\d+\.\d+\.\d+)$", src[root + "version.mk"], re.M)
    if not ver:
        raise ValueError("Unsupported EasyTier version.mk")
    version = f"{ver[1].decode()}-r{epoch}"
    makefile = src[app + "Makefile"].decode()
    # Parse the LuCI metadata as text, do not invoke make on the source archive.
    hooks = dict(re.findall(r"^define Package/\$\(PKG_NAME\)/(postinst|prerm|conffiles)\n(.*?)^endef",
                            makefile, re.M | re.S))
    deps = re.search(r"^LUCI_DEPENDS:=(.+)$", makefile, re.M)
    if (len(hooks) != 3 or not deps or
            not all(re.fullmatch(r"\+[a-zA-Z0-9_.+-]+", dep) for dep in deps[1].split())):
        raise ValueError("EasyTier packaging rules have changed, review the upstream Makefile")
    data = {"usr/share/doc/luci-app-easytier/LICENSE": src[root + "LICENSE"]}
    for subdir, target in (("root/", ""), ("luasrc/", "usr/lib/lua/luci/")):
        prefix = app + subdir
        data.update({target + n[len(prefix):]: v for n, v in src.items() if n.startswith(prefix)})
    if not all(p in data for p in ("usr/lib/lua/luci/controller/easytier.lua", "etc/init.d/easytier",
                                   "usr/share/rpcd/acl.d/luci-app-easytier.json")):
        raise ValueError("Incomplete EasyTier LuCI sources")
    depends = [d[1:] for d in deps[1].split()] + ["luci-lua-runtime", "curl", "unzip"]
    _package(apk, out, temp, "luci-app-easytier", version, epoch, EASYTIER, data, depends, hooks)
    if chinese:
        name = "luci-i18n-easytier-zh-cn"
        lang = {
            "usr/lib/lua/luci/i18n/easytier.zh-cn.lmo":
                _translate(cache, temp, src[app + "po/zh_Hans/easytier.po"]),
            f"etc/uci-defaults/{name}":
                "uci set luci.languages.zh_cn='简体中文 (Simplified Chinese)'; uci commit luci\n".encode(),
        }
        _package(apk, out, temp, name, version, epoch, EASYTIER, lang, ["luci-app-easytier"], {})
    return {"commit": sha, "version": version, "archive_sha256": _sha(archive)}


def prepare(apk: Path, out: Path, files: Path, cache: Path, *,
            maofan: bool, easytier: bool, chinese: bool) -> dict:
    """Resolve each upstream once. The caller supplies an empty package directory."""
    for directory in (cache, files, out):
        directory.mkdir(parents=True, exist_ok=True)
    result = {}
    with tempfile.TemporaryDirectory(prefix="ib-addons-") as scratch:
        temp = Path(scratch)
        if maofan:
            result["maofan"] = _maofan(apk, out, files, cache, temp)
        if easytier:
            result["easytier"] = _easytier(apk, out, cache, temp, chinese)
    return result
