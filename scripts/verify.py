"""Verify the actual sysupgrade payload and compare its package DB to the solver."""
import hashlib
import json
import os
import re
import subprocess
import tarfile
import zlib

import split_image
import split_runtime
from downloads import TARGET, require
from packages import ET, ET_ZH, MAOFAN, PROFILES, USB

FDT_MAGIC = b"\xd0\x0d\xfe\xed"


def read(*args):
    return subprocess.check_output(args, text=True).strip()


def manifest(text):
    rows = [line.split(" - ", 1) for line in text.strip().splitlines()]
    require(rows and all(len(row) == 2 for row in rows) and len(dict(rows)) == len(rows),
            "manifest 格式错误或存在重复项")
    return dict(rows)


def fit(path, required, log):
    blob = path.read_bytes()
    total = int.from_bytes(blob[4:8], "big")
    require(blob.startswith(FDT_MAGIC) and 40 <= total <= len(blob), "无效 FIT 头")

    def prop(node, name, kind="s"):
        return read("fdtget", "-t", kind, path, node, name)

    def raw(node, attr):
        return bytes(int(n, 16) for n in prop(node, attr, "bx").split())

    images = {}
    for name in read("fdtget", "-l", path, "/images").splitlines():
        node = "/images/" + name
        properties = read("fdtget", "-p", path, node).split()
        locations = {"data", "data-position", "data-offset"}.intersection(properties)
        require(len(locations) == 1, f"FIT {name} 数据位置缺失或冲突")
        location, = locations
        if location != "data":
            pos = int(prop(node, location, "u"))
            if location == "data-offset":
                # U-Boot counts from the end of the FIT tree rounded to four bytes.
                pos += (total + 3) & ~3
            size = int(prop(node, "data-size", "u"))
            require(total <= pos <= len(blob) - size, f"FIT {name} 越界")
            data = blob[pos:pos + size]
        else:
            data = raw(node, "data")
        require(len(data) > 0, f"FIT {name} 为空")
        algorithms = set()
        for child in read("fdtget", "-l", path, node).splitlines():
            if child.startswith("hash"):
                sub = f"{node}/{child}"
                alg = prop(sub, "algo")
                require(alg in {"crc32", "sha1", "sha256", "sha384", "sha512"}, f"未知算法 {alg}")
                actual = (zlib.crc32(data).to_bytes(4, "big") if alg == "crc32"
                          else hashlib.new(alg, data).digest())
                require(actual == raw(sub, "value"), f"FIT {name} {alg} 校验失败")
                algorithms.add(alg)
        require(len(algorithms) >= 2, f"FIT {name} 缺少校验")
        log(f"{name} {len(data)} bytes {'+'.join(sorted(algorithms))} OK")
        images[name] = data
    require(required <= images.keys(), "缺少必要 FIT 组件")
    return images


def tar_root(image, profile, kernel, *, strict=False):
    prefix = f"sysupgrade-{profile}/"
    try:
        with tarfile.open(image, "r:") as archive:
            if strict:
                expected = [prefix[:-1], prefix + "CONTROL", prefix + "kernel", prefix + "root"]
                require(archive.getnames() == expected and archive.getmembers()[0].isdir(),
                        "三卷固件归档结构不符")

            def member(name):
                entries = [m for m in archive.getmembers() if m.name == prefix + name]
                require(len(entries) == 1 and entries[0].isfile(), f"无效 sysupgrade 成员 {name}")
                return archive.extractfile(entries[0]).read()

            require(member("CONTROL").strip() == f"BOARD={profile}".encode(), "CONTROL 设备不符")
            require(member("kernel") == kernel, "tar 内核与官方 Image Builder 不符")
            return member("root")
    except tarfile.TarError as exc:
        raise ValueError("无法识别 sysupgrade.bin，预期 sysupgrade tar 或 FIT + SquashFS") from exc


def tr3000(parts, tmp, log):
    dtb = tmp / "tr3000.dtb"
    dtb.write_bytes(parts["fdt-1"])
    dts = read("dtc", "-q", "-I", "dtb", "-O", "dts", dtb)
    for needle in ("cudy,tr3000-256mb-v1", "reg = <0x5c0000 0xe600000>;", "mediatek,nmbm;",
                   "mediatek,mt7986-xhci", "u2port0", "u3port0"):
        require(needle in dts, f"TR3000 设备树缺少 {needle}")
    require(re.search(r'mode\s*\{[^}]*linux,code = <0x100>;[^}]*linux,input-type = <0x05>;', dts),
            "未找到 TR3000 物理开关")
    log("TR3000 256MB sysupgrade tar, 230 MiB UBI, NMBM, xHCI, BTN_0 OK")


def bin_root(image, profile, kdir, limits, tmp, log):
    kernel_file = kdir / f"{profile}-kernel.bin"
    kernel = kernel_file.read_bytes()
    if "kernel" in limits:
        require(len(kernel) <= limits["kernel"], "内核超过官方分区限制")
    with image.open("rb") as stream:
        raw = stream.read(4) == FDT_MAGIC
        if raw:
            # Filogic NOR recipes append the rootfs after 128 KiB kernel padding.
            require(profile != PROFILES["tr3000"], "TR3000 256MB 应为 sysupgrade tar")
            stream.seek(0)
            require(stream.read(len(kernel)) == kernel, "内核与官方 Image Builder 不符")
            alignment = 128 * 1024
            stream.seek((len(kernel) + alignment - 1) // alignment * alignment)
            squash = stream.read()
            log("FIT + 128 KiB aligned rootfs OK")
    if not raw:
        squash = tar_root(image, profile, kernel)
        log(f"sysupgrade tar {profile} OK")
    parts = fit(kernel_file, {"kernel-1", "fdt-1"}, log)
    if profile == PROFILES["tr3000"]:
        require(image.stat().st_size < 230 * 2**20, "TR3000 镜像超出 UBI 容量")
        tr3000(parts, tmp, log)
    return squash


def check_files(root, installed, kernel, usb, sources, log):
    def needed(*files):
        for name in files:
            require((root / name).is_file(), f"缺少 {name}")

    def service(name):
        init = root / "etc/init.d" / name
        require(os.access(init, os.X_OK) and any(p.resolve() == init for p in
                (root / "etc/rc.d").glob(f"S??{name}")), f"{name} 启动脚本或自启链接错误")

    for name in ("easytier-core", "easytier-cli", "easytier-web", "easytier-web-embed"):
        require(not (root / "usr/bin" / name).exists(), f"意外内置 {name}")
    if ET in installed:
        service("easytier")
        needed("etc/config/easytier", "usr/share/rpcd/acl.d/luci-app-easytier.json",
               "usr/lib/lua/luci/controller/easytier.lua")
        if ET_ZH in installed:
            needed("usr/lib/lua/luci/i18n/easytier.zh-cn.lmo")
        require(installed[ET] == sources["easytier"]["version"], "EasyTier 版本不符")
    if MAOFAN[0] in installed:
        service("maofan-collector")
        needed("www/luci-static/maofan/cascade.css", "etc/uci-defaults/99-maofan-theme",
               "usr/share/maofan/collector.uc")
        stun = root / "usr/libexec/maofan-stun"
        require(stun.read_bytes()[:4] == b"\x7fELF" and stun.read_bytes()[18:20] == b"\xb7\x00"
                and os.access(stun, os.X_OK), "maofan-stun 架构或权限错误")
        maofan = sources["maofan"]
        for name in MAOFAN:
            key = "stun_version" if name == "maofan-stun" else "version"
            require(installed[name] == maofan[key], f"{name} 版本不符")
        require(hashlib.sha256(stun.read_bytes()).hexdigest() == maofan["assets"]["maofan-stun-linux-arm64"],
                "maofan-stun 与上游发布文件不符")
    if "lucky" in installed:
        service("lucky")
        require(f"lucky-{installed['lucky']}.apk" in sources["lucky"]["sha256"], "Lucky 版本不符")
    if "ttyd" in installed:
        service("ttyd")
    if "luci-app-openclash" in installed:
        needed("etc/init.d/openclash", "etc/config/openclash")
    if usb:
        require(set(USB) <= installed.keys(), "USB CPE 组件不完整")
        needed("etc/usb-mode.json", "usr/bin/adb", "usr/bin/picocom")
    if "kmod-tcp-bbr" in installed:
        conf = list((root / "etc/sysctl.d").glob("*.conf")) + [root / "etc/sysctl.conf"]
        require(any(re.search(r"^net\.ipv4\.tcp_congestion_control\s*=\s*bbr\b", p.read_text(), re.M)
                    for p in conf if p.is_file()), "缺少 BBR 默认配置")
    modules = list((root / "lib/modules" / kernel).glob("*.ko"))
    require(modules, "没有目标内核模块")
    for ko in modules:
        raw = ko.read_bytes()
        require(raw.startswith(b"\x7fELF") and f"vermagic={kernel} ".encode() in raw,
                f"内核模块版本不匹配 {ko.name}")
    require(not list(root.rglob("*.apk")) and not list(root.rglob("local-private-key.pem")),
            "镜像中有安装包或打包私钥")
    log(f"{len(modules)} modules vermagic={kernel}, selected services and files OK")


def verify_metadata(meta, profile, release):
    version = meta["version"]
    expected = {"dist": "ImmortalWrt", "target": TARGET, "version": release.version,
                "revision": release.profiles["version_code"], "board": profile}
    require(expected.items() <= version.items(), "镜像元数据与签名清单不符")
    # Non-1.0 images put an upgrade warning in supported_devices.
    key = "supported_devices" if meta.get("compat_version", "1.0") == "1.0" else "new_supported_devices"
    actual = meta.get(key)
    devices = release.profiles["profiles"][profile]["supported_devices"]
    require(devices and isinstance(actual, list) and sorted(actual) == sorted(devices),
            "兼容设备列表与官方 profiles.json 不符")
    if profile in PROFILES.values():
        require(profile.replace("_", ",", 1) in actual, "设备兼容标记不符")
    if profile == PROFILES["tr3000"]:
        require("R103" in actual, "缺少 R103")


def verify(image, profile, release, layout, kdir, solved, sources, usb, tmp):
    lines = []

    def log(text):
        lines.append(text)
        print(text)

    # Check the payload size before fwtool's trailer, keeping the final image intact.
    info, payload = tmp / "metadata.json", tmp / ("payload" + image.suffix)
    with payload.open("wb") as out:
        subprocess.run([release.apk.with_name("fwtool"), "-T", "-i", info, image],
                       check=True, stdout=out)
    meta = json.loads(info.read_bytes())
    verify_metadata(meta, profile, release)
    log(f"fwtool {meta['version']['revision']} {profile} OK")
    limits = release.profiles["profiles"][profile].get("file_size_limits", {})
    if "image" in limits and not layout:
        require(payload.stat().st_size <= limits["image"], "固件超过官方空间限制，请精简选包")
    if layout:
        require(meta.get("rax3000m_layout") == layout.tag, "缺少正确的布局标记")
        require(image.stat().st_size < layout.size, "固件大于 UBI 分区")
    if layout and layout.split:
        require(image.suffix == ".bin", "三卷布局需要 sysupgrade.bin")
        kernel = kdir / split_image.KERNEL
        squash = tar_root(payload, profile, kernel.read_bytes(), strict=True)
        parts = fit(kernel, {"kernel-1", "fdt-1"}, log)
        split_image.verify_fit(kdir, parts, layout, squash, tmp, log)
    elif layout:
        require(image.suffix == ".itb", "fit 布局需要 sysupgrade.itb")
        parts = fit(payload, {"kernel-1", "fdt-1", "rootfs-1"}, log)
        layout.verify(payload, kdir)
        log(f"FIT + merged NAND DTB {layout.tag} OK")
        squash = parts["rootfs-1"]
    elif image.suffix == ".itb":
        parts = fit(payload, {"kernel-1", "fdt-1", "rootfs-1"}, log)
        require(parts["kernel-1"] == (kdir / f"{profile}-kernel.bin").read_bytes(),
                "FIT 内核与官方 Image Builder 不符")
        squash = parts["rootfs-1"]
    elif image.suffix == ".bin":
        squash = bin_root(payload, profile, kdir, limits, tmp, log)
    else:
        raise ValueError(f"不支持的 sysupgrade 格式 {image.suffix}")

    require(squash.startswith(b"hsqs"), "无效 SquashFS")
    fs = tmp / "root.squashfs"
    fs.write_bytes(squash)
    root = tmp / "unpacked"
    subprocess.run(["fakeroot", "unsquashfs", "-no-xattrs", "-no-progress", "-d", root, fs],
                   check=True, stdout=subprocess.DEVNULL)
    db = (root / "lib/apk/db/installed").read_text()
    installed = dict(re.findall(r"^P:(.+)\nV:(.+)$", db, re.M))
    require(installed == solved, f"SquashFS 与 manifest 不符 {installed.items() ^ solved.items()}")
    k = release.profiles["linux_kernel"]
    require(installed["kernel"] == f"{k['version']}~{k['vermagic']}-r{k['release']}",
            "内核 ABI 与签名清单不符")
    log(f"SquashFS = manifest = solver, {len(installed)} packages OK")
    check_files(root, installed, k["version"], usb, sources, log)
    if layout and layout.split:
        log(split_runtime.verify(root, layout).strip())
    return "\n".join(lines) + "\n"
