"""Download verified ImmortalWrt 25.12 inputs, independently of any source tree."""
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.exceptions import InvalidSignature

ROOT = Path(__file__).resolve().parent.parent
TARGET = "mediatek/filogic"
ARCH = "aarch64_cortex-a53"
VERSIONS = ("25.12.3", "25.12-SNAPSHOT", "25.12.2")
MIRRORS = ("https://downloads.immortalwrt.org", "https://mirrors.pku.edu.cn/immortalwrt",
           "https://mirrors.nju.edu.cn/immortalwrt")
KEY = ROOT / "keys/467a35c14d7fbc5c"


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fetch(urls, dest, *, sha256=None, size=None, timeout=120, verify=None):
    """Use an untrusted cache only with a digest or a separate verifier."""
    dest.parent.mkdir(exist_ok=True, parents=True)

    def good(path):
        return (path.is_file() and path.stat().st_size > 0
                and (size is None or path.stat().st_size == size)
                and (not sha256 or digest(path) == sha256)
                and (not verify or verify(path)))

    if (sha256 or size is not None) and good(dest):
        return dest
    errors = []
    with TemporaryDirectory(dir=dest.parent) as tmp:
        part = Path(tmp) / dest.name
        for url in urls:
            cmd = ["curl", "-q", "-fsSL", "--proto", "=https", "--connect-timeout", "15",
                   "--retry", "1", "--max-time", str(timeout), "-o", str(part), url]
            result = subprocess.run(cmd, stderr=subprocess.PIPE, text=True)
            if not result.returncode and good(part):
                part.replace(dest)
                return dest
            errors.append(f"{url} ({result.stderr.strip() or '校验失败'})")
    raise RuntimeError("无法获取或验证文件 " + " / ".join(errors))


def verify_usign(data, signature):
    """Verify the Ed (raw Ed25519) usign packet with the pinned release key."""
    header = base64.b64decode(KEY.read_bytes().splitlines()[1], validate=True)
    lines = signature.splitlines()
    require(len(lines) == 2, "Invalid usign signature format")
    packet = base64.b64decode(lines[1], validate=True)
    require(len(header) == 42 and header[:2] == b"Ed"
            and len(packet) == 74 and packet[:10] == header[:10], "Unexpected release signing key")
    try:
        Ed25519PublicKey.from_public_bytes(header[10:]).verify(packet[10:], data)
    except InvalidSignature as error:
        raise ValueError("ImmortalWrt sha256sums 签名无效") from error


class Release:
    def __init__(self, version, cache, offline=False):
        require(version in VERSIONS, "Unsupported version")
        self.version = version
        self.cache = cache / version
        self.offline = offline
        self.base = f"releases/{version}"
        self.target = f"{self.base}/targets/{TARGET}"
        self.name = f"immortalwrt-imagebuilder-{version}-mediatek-filogic.Linux-x86_64"
        self.mirrors = MIRRORS

    def get(self, remote, path, **kwargs):
        if self.offline:
            require(path.is_file(), f"缓存中缺少 {path.name}")
            if kwargs.get("sha256"):
                require(digest(path) == kwargs["sha256"], f"缓存文件校验失败 {path.name}")
            if kwargs.get("verify"):
                require(kwargs["verify"](path), f"文件验签失败 {path.name}")
            return path
        return fetch([f"{m}/{remote}" for m in self.mirrors], path, **kwargs)

    def metadata(self, profile):
        # A rolling snapshot can change between requests. Keep each signed pair together.
        folder = self.cache
        folder.mkdir(parents=True, exist_ok=True)
        if not self.offline:
            errors = []
            for mirror in MIRRORS:
                try:
                    with TemporaryDirectory(dir=folder) as tmp:
                        for name in ["sha256sums", "sha256sums.sig"]:
                            fetch([f"{mirror}/{self.target}/{name}"], Path(tmp) / name)
                        verify_usign((Path(tmp) / "sha256sums").read_bytes(),
                                     (Path(tmp) / "sha256sums.sig").read_bytes())
                        for name in ["sha256sums", "sha256sums.sig"]:
                            (Path(tmp) / name).replace(folder / name)
                    self.mirrors = (mirror, *(m for m in MIRRORS if m != mirror))
                    break
                except (ValueError, RuntimeError) as error:
                    errors.append(str(error))
            else:
                raise RuntimeError(f"{self.version} {TARGET} 尚未就绪或无法验签\n" + "\n".join(errors))
        data = (folder / "sha256sums").read_bytes()
        verify_usign(data, (folder / "sha256sums.sig").read_bytes())
        self.sums = dict((name, sha) for sha, name in
                         re.findall(r"^([a-f0-9]{64}) [ *](\S+)$", data.decode(), re.M))
        for name in ("profiles.json", self.name + ".tar.zst"):
            require(name in self.sums, f"{self.version} {TARGET} 尚未提供已签名的 {name}")
        overview = self.get(f"{self.target}/profiles.json", folder / "profiles.json",
                            sha256=self.sums["profiles.json"])
        p = self.profiles = json.loads(overview.read_bytes())
        require(p["version_number"] == self.version and p["target"] == TARGET
                and p["arch_packages"] == ARCH and profile in p["profiles"], "设备或版本与官方清单不符")
        k = p["linux_kernel"]
        self.abi = f"{k['version']}-{k['release']}-{k['vermagic']}"
        print(f"ImmortalWrt {self.version} {p['version_code']} / {TARGET} / {self.abi} (usign OK)")
        return p

    def extract(self, scratch):
        name = self.name + ".tar.zst"
        print("校验并解包", name)
        archive = self.get(f"{self.target}/{name}", self.cache / name,
                           sha256=self.sums[name], timeout=1200)
        subprocess.run(["tar", "--zstd", "-xf", archive, "-C", scratch], check=True)
        ib = scratch / self.name
        require("CONFIG_SIGNATURE_CHECK=y" in (ib / ".config").read_text().splitlines(),
                "Image Builder 未启用签名校验")
        require(not any((ib / "keys").glob("*private*")), "不接受带有私钥的 Image Builder")
        self.apk = ib / "staging_dir/host/bin/apk"
        self.keys = ib / "keys"
        return ib

    def feeds(self):
        common = f"{self.base}/packages/{ARCH}"
        return {"target": f"{self.target}/packages", "base": f"{common}/base",
                "kmods": f"{self.target}/kmods/{self.abi}",
                **{f: f"{common}/{f}" for f in ("luci", "packages", "routing", "telephony")}}

    def index(self, feed):
        def trusted(path):
            return subprocess.run([self.apk, "--keys-dir", self.keys, "verify", path],
                                  stdout=subprocess.DEVNULL).returncode == 0

        return self.get(f"{self.feeds()[feed]}/packages.adb",
                        self.cache / "cache" / feed / "packages.adb", verify=trusted)
