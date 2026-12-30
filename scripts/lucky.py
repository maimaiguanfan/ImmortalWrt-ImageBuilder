"""Resolve the latest release *within* the chosen Lucky channel."""
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from downloads import ARCH, fetch, require

BASE = "https://release.66666.host/"
KEY_SHA = "b7cb9f636d0e21287da2197b7069d7630139df3476e0b14632e270211b7a1aa0"
NAMES = ("lucky", "luci-app-lucky", "luci-i18n-lucky-zh-cn")


class Listing(HTMLParser):
    def __init__(self):
        super().__init__()
        self.candidates = {"stable": {}, "beta": {}}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        link = dict(attrs).get("href") or ""
        m = re.fullmatch(r"(?:\./|/)?(v(\d+)\.(\d+)\.(\d+)(?:[-.]?(beta)(\d*))?)/", link, re.I)
        if m:
            version = tuple(int(m[i] or 0) for i in (2, 3, 4, 6))
            self.candidates["beta" if m[5] else "stable"][version] = m[1]


def latest(listing, channel):
    parser = Listing()
    parser.feed(listing)
    releases = parser.candidates[channel]
    require(releases, f"Lucky 上游无 {channel} 目录，无法自动选择版本")
    return releases[max(releases)]


def prepare(apk, out, cache, channel):
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        tag = latest(fetch([BASE], tmp / "listing").read_text(), channel)
        print(f"Lucky {channel} → {tag} ({ARCH})")
        url = f"{BASE}{tag}/apk/"
        keys = tmp / "keys"
        fetch([url + "lucky-apk-public.pem"], keys / "lucky-apk-public.pem", sha256=KEY_SHA)
        ui = json.loads(fetch([url + "MANIFEST.json"], tmp / "ui").read_bytes())
        core = json.loads(fetch([url + "lucky/MANIFEST.json"], tmp / "core").read_bytes())
        for info in [ui, core]:
            require(info["signed"] is True and info["signing_key_sha256"] == KEY_SHA,
                    "Lucky 签名公钥变动，需人工核实")
        version = re.match(r"v(\d+\.\d+\.\d+)", tag)[1]
        require(core["target"] == "lucky" and core["source_version"] == version and
                core["package_version"].split("-r")[0] == version, "Lucky 核心版本与目录不匹配")
        paths = {}
        for name in NAMES:
            if name == "lucky":
                entries = [p for p in core["packages"] if p["architecture"] == ARCH]
                prefix, expected, arch = f"lucky/{ARCH}/", core["package_version"], ARCH
            else:
                entries = [p for p in ui["companion_packages"] if p["name"] == name]
                require(len(entries) == 1, f"缺少唯一的 {name}")
                prefix, expected, arch = "", entries[0]["version"], "noarch"
            require(len(entries) == 1, f"缺少唯一的 Lucky {ARCH} 核心")
            item = entries[0]
            require(re.fullmatch(r"[0-9][\w.+~-]*", expected, re.ASCII)
                    and re.fullmatch("[0-9a-f]{64}", item["sha256"]), "Lucky 清单格式异常")
            filename = f"{name}-{expected}.apk"
            require(item["file"] == (f"{ARCH}/" if prefix else "") + filename, "Lucky 文件名不匹配")
            path = fetch([url + prefix + filename], cache / tag / filename,
                         sha256=item["sha256"], timeout=300)
            subprocess.run([apk, "--keys-dir", keys, "--no-network", "verify", path], check=True)
            info = subprocess.check_output([apk, "adbdump", path], text=True, errors="replace")
            for prop, value in {"name": name, "arch": arch, "version": expected}.items():
                require(f"  {prop}: {value}" in info.splitlines(), f"Lucky APK {prop} 不匹配")
            shutil.copyfile(path, out / filename)
            paths[filename] = item["sha256"]
        return {"channel": channel, "tag": tag, "source": url, "sha256": paths}
