"""Package selection, signed feed snapshots and offline dependency resolution."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import shutil
import subprocess

from downloads import ARCH, ROOT, require
import lucky

PROFILES = {"rax3000m": "cmcc_rax3000m", "tr3000": "cudy_tr3000-256mb-v1"}
PRESETS = {**{device: device for device in PROFILES}, "custom": "tr3000"}
MAOFAN = ("luci-theme-maofan", "luci-app-maofan", "maofan-data", "maofan-stun")
ET = "luci-app-easytier"
ET_ZH = "luci-i18n-easytier-zh-cn"
USB = (ROOT / "packages/usb-5g-cpe.txt").read_text().split()


def preset(device):
    return (ROOT / "devices" / PRESETS[device] / "packages.txt").read_text().strip()


def tokens(text, maofan, channel, usb, device):
    # make interprets variables in PACKAGES even when executed without a shell.
    raw = text.split()
    require(len(raw) <= 512 and all(re.fullmatch(r"-?[a-zA-Z0-9][a-zA-Z0-9_.+-]{0,126}", t)
                                   and not t.endswith(".apk") for t in raw),
            "只接受软件包名和 -包名，以空格分隔")
    add = {t for t in raw if not t.startswith("-")}
    remove = {t[1:] for t in raw if t.startswith("-")}
    require(not remove.intersection({"kernel", "base-files", "libc", "fitblk", "busybox", "procd"}),
            "不能移除启动必需组件")
    require(not add.intersection({"easytier", "easytier-noweb", "easytier-core", "easytier-cli"}),
            "EasyTier 仅支持前端及中文包")
    for enabled, group in [(maofan, MAOFAN), (channel != "off", lucky.NAMES)]:
        if enabled:
            add.update(group)
        else:
            require(not add.intersection(group), f"请通过对应的选项开启 {group[0]}")
    if usb:
        add.update(USB)
    if ET not in add:
        add.discard(ET_ZH)  # deleting the frontend from the preset must suffice
    if device == "tr3000":
        require("kmod-input-gpio-keys" not in add, "TR3000 拨动开关与该驱动冲突")
    require(not add.intersection(remove), f"同时要求安装和排除 {sorted(add & remove)}")
    return add, remove


def languages(add, remove, available):
    for name in sorted(add):
        if name.startswith("luci-app-"):
            i18n = "luci-i18n-" + name[9:] + "-zh-cn"
            if (i18n in available or name == ET) and i18n not in remove:
                add.add(i18n)


def index_packages(apk, index):
    data = subprocess.check_output([apk, "adbdump", index], text=True)
    for entry in data.split("\n  - name: ")[1:]:
        name = entry.splitlines()[0]
        version = re.search(r"^    version: (.+)$", entry, re.M)
        size = re.search(r"^    file-size: (\d+)$", entry, re.M)
        checksum = re.search(r"^    hashes: ([a-f0-9]{64})$", entry, re.M)
        require(version and size and checksum, f"无法解析索引中的 {name}")
        yield (name, version[1]), (int(size[1]), checksum[1])


def indexes(release, ib):
    feeds = release.feeds()
    with ThreadPoolExecutor(max_workers=6) as pool:
        files = list(pool.map(release.index, feeds))
    (ib / "repositories").write_text("".join(f"{path.as_uri()}\n" for path in files))
    entries = {}
    for feed, index in zip(feeds, files):
        for pair, (size, checksum) in index_packages(release.apk, index):
            entries.setdefault(pair, (feed, size, checksum))
    print(f"{len(files)} 份签名索引已验证，共 {len(entries)} 个软件包版本")
    return entries


def matches(apk, path, pair, size, checksum):
    # ADB hashes cover package metadata (including file digests), not the .apk bytes.
    # Recompute even for a cache hit: a snapshot can rebuild an unchanged version.
    with TemporaryDirectory() as temp:
        index = Path(temp) / "check.adb"
        result = subprocess.run([apk, "mkndx", "--allow-untrusted", "--output", index, path],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return not result.returncode and list(index_packages(apk, index)) == [(pair, (size, checksum))]


def resolve(release, profile, ib, add, remove, entries, local):
    """Resolve against the exact same indexes as make. No scripts or network in simulation."""
    p = release.profiles
    defaults = p["default_packages"] + p["profiles"][profile]["device_packages"]
    base = set(defaults) - {v[1:] for v in defaults if v.startswith("-")}
    requested = {v for v in base if not v.startswith("-")} | add
    local_names = set()
    local_paths = sorted(local.glob("*.apk"))
    for path in local_paths:
        blob = subprocess.check_output([release.apk, "adbdump", path], text=True, errors="replace")
        name = re.search(r"^  name: (.+)$", blob, re.M)[1]
        require(name in add and name not in local_names, f"意外的本地 APK {name}")
        local_names.add(name)
    expected = add & {*MAOFAN, *lucky.NAMES, ET, ET_ZH}
    require(expected == local_names, f"缺少本地 APK {expected - local_names}")
    world = sorted(requested - remove - local_names)
    sim = ib.parent / "simulate"
    sim.mkdir(exist_ok=True)
    cmd = [release.apk, "--usermode", "--root", sim, "--arch", ARCH,
           "--no-cache", "--no-logfile", "--no-network", "--no-scripts", "--keys-dir", release.keys]
    subprocess.run([*cmd, "--repositories-file", "/dev/null", "--initdb", "add"],
                   check=True, stdout=subprocess.DEVNULL)
    # Only the disposable simulation accepts unsigned local packages. The IB builds
    # its own signed local index, and checks the official feeds at installation.
    result = subprocess.check_output([*cmd, "--repositories-file", ib / "repositories",
                                      "--allow-untrusted", "add", "--simulate", *world, *local_paths],
                                     text=True)
    solved = dict(re.findall(r"^\(\s*\d+/\d+\) Installing (\S+) \(([^)]+)\)", result, re.M))
    require("kernel" in solved and "base-files" in solved, f"依赖解析异常\n{result[-500:]}")
    require(not remove.intersection(solved), f"依赖重新引入排除项 {sorted(remove.intersection(solved))}")
    locations = release.feeds()

    def obtain(item):
        name, version = item
        if name in local_names:
            return
        require(item in entries, f"签名索引中缺少 {name} {version}")
        feed, size, checksum = entries[item]
        filename = f"{name}-{version}.apk"
        require(re.fullmatch("[a-zA-Z0-9_.+~-]+", filename), f"无效的 APK 文件名 {filename}")
        dest = release.cache / "cache" / feed / filename
        release.get(f"{locations[feed]}/{filename}", dest, size=size,
                    verify=lambda path: matches(release.apk, path, item, size, checksum))

    print(f"解析到 {len(solved)} 个软件包，下载缺少的官方 APK")
    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(obtain, sorted(solved.items())))
    for path in local_paths:
        shutil.copyfile(path, ib / "packages" / path.name)
    return solved
