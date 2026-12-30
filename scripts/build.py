#!/usr/bin/env python3
"""Local and Actions entry point. Only completed, verified runs reach dist/."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import addons
from downloads import ROOT, VERSIONS, Release, digest, require
from layout import Layout
import lucky
import packages as pk
import verify


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", choices=pk.PROFILES)
    parser.add_argument("--version", choices=VERSIONS, default="25.12-SNAPSHOT")
    parser.add_argument("--packages", help="覆盖设备预设，传空字符串只使用官方默认包和所选功能")
    parser.add_argument("--maofan", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--lucky", choices=("off", "stable", "beta"), default="off")
    parser.add_argument("--usb", action=argparse.BooleanOptionalAction)
    parser.add_argument("--ram", choices=["512", "1024"], default="512")
    parser.add_argument("--ubi-size", default="")
    parser.add_argument("--nmbm", choices=["raw", "default", "custom"], default="raw")
    parser.add_argument("--nmbm-params", default="")
    parser.add_argument("--cached-feeds", action="store_true",
                        help="复用已缓存的官方签名清单、软件源和 IB，第三方组件仍会查询上游")
    args = parser.parse_args()
    if args.device == "tr3000" and (args.ram != "512" or args.ubi_size or
                                   args.nmbm != "raw" or args.nmbm_params):
        parser.error("TR3000 不接受 RAX3000M 设备树参数")
    if args.usb is None:
        args.usb = args.device == "tr3000"
    if args.packages is None:
        args.packages = pk.preset(args.device)
    return args


def prepare_board(ib, layout, profile):
    kdir = ib / "build_dir/target-aarch64_cortex-a53_musl/linux-mediatek_filogic"
    if layout:
        layout.prepare(kdir)
        # Leave the original archive intact. Do not produce stock BL2/FIP in this run.
        recipe = ib / "target/linux/mediatek/image/filogic.mk"
        text = recipe.read_text()
        marker = f"endef\nTARGET_DEVICES += {profile}\n"
        require(text.count(marker) == 1, "上游 RAX3000M 镜像定义有变化")
        override = f'  ARTIFACTS :=\n  IMAGE_METADATA := "rax3000m_layout":"{layout.tag}"\n'
        recipe.write_text(text.replace(marker, override + marker))
    return kdir


def build_image(ib, profile, tag, options, files, solved):
    base = [f"PROFILE={profile}", f"PACKAGES={options}", f"FILES={files}", f"EXTRA_IMAGE_NAME={tag}"]
    print("make manifest")
    planned = verify.manifest(subprocess.check_output(["make", "manifest", *base], cwd=ib, text=True))
    require(planned == solved, f"解析与 make manifest 不符 {planned.items() ^ solved.items()}")
    print("make image")
    log = ib.parent / "image.log"
    with log.open("w") as out:
        result = subprocess.run(["make", "image", *base], cwd=ib, stdout=out, stderr=subprocess.STDOUT)
    if result.returncode:
        print("\n".join(log.read_text(errors="replace").splitlines()[-80:]), file=sys.stderr)
        raise RuntimeError("Image Builder 打包失败")
    dest = ib / "bin/targets/mediatek/filogic"
    ext = "itb" if profile == "cmcc_rax3000m" else "bin"
    image, = dest.glob(f"*-{profile}-squashfs-sysupgrade.{ext}")
    manifest, = dest.glob(f"*-{profile}.manifest")
    require(tag in image.name and verify.manifest(manifest.read_text()) == planned,
            "固件标签或最终包清单出错")
    return image, manifest


def checker(layout):
    # Compare the detector's exact canonical fields. A missing/ambiguous value is a failure.
    expected = "\n".join(f"{k}={v}" for k, v in layout.fields.items())
    script = (ROOT / "detect-hardware.sh").read_text()
    return f"""#!/bin/sh
set -eu
expected='{expected}'
report=$(sh -s <<'DETECT_EOF'
{script}
DETECT_EOF
) || {{ echo "$report"; exit 1; }}
echo "$report"
[ "$(printf '%s\\n' "$report" | tail -n 4)" = "$expected" ] || {{
    echo '设备与固件布局不符。固件要求如下' >&2
    echo "$expected" >&2
    exit 1
}}
echo '当前 Linux 与本镜像的 NAND 布局匹配，仍需确认 U-Boot。'
"""


def export(tmp, args, layout, release, sources, options, image, manifest, log, local):
    dest = tmp / "verified"
    dest.mkdir()
    for src in (image, manifest, ROOT / "detect-hardware.sh"):
        shutil.copyfile(src, dest / src.name)
    if layout:
        (dest / "check-device.sh").write_text(checker(layout))
        (dest / "layout.txt").write_text(layout.report)
    (dest / "packages.txt").write_text(options + "\n")
    (dest / "verify.log").write_text(log)
    meta = {
        "inputs": vars(args), "revision": release.profiles["version_code"],
        "kernel_abi": release.abi, "profile": pk.PROFILES[args.device],
        "sources": sources, "layout": layout.fields if layout else None,
        "builder_sha256": release.sums[release.name + ".tar.zst"],
        "profiles_sha256": release.sums["profiles.json"],
        "indexes": {f: digest(release.cache / "cache" / f / "packages.adb") for f in release.feeds()},
        "local_apks": {p.name: digest(p) for p in sorted(local.glob("*.apk"))},
        "git_revision": os.getenv("GITHUB_SHA") or subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"], cwd=ROOT, text=True, capture_output=True
        ).stdout.strip(),
    }
    (dest / "build-info.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")
    (dest / "SHA256SUMS").write_text("".join(f"{digest(p)}  {p.name}\n" for p in sorted(dest.iterdir())))
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], check=True, cwd=dest)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    result = ROOT / "dist" / f"{args.device}-{args.version}-{stamp}"
    result.parent.mkdir(exist_ok=True)
    dest.rename(result)
    print(f"验证通过，{result}\n{image.name}  SHA256 {digest(image)}")


def build(args):
    require(not any(c.isspace() for c in str(ROOT)), "Image Builder 目录路径不能包含空白字符")
    require(os.geteuid() != 0, "请用普通用户运行 Image Builder")
    profile = pk.PROFILES[args.device]
    layout = (Layout(args.ram, args.ubi_size, args.nmbm, args.nmbm_params)
              if args.device == "rax3000m" else None)
    if layout:
        print(layout.report)
    tag = layout.tag if layout else ("cpe-udx710" if args.usb else "custom")
    if args.lucky != "off":
        tag += "-lucky-" + args.lucky
    add, remove = pk.tokens(args.packages, args.maofan, args.lucky, args.usb, args.device)
    cache = ROOT / ".cache"
    full = Release(args.version, cache / "downloads", args.cached_feeds)
    full.metadata(profile)
    work = ROOT / ".work"
    work.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=work) as folder:
        tmp = Path(folder)
        ib = full.extract(tmp)
        kdir = prepare_board(ib, layout, profile)
        entries = pk.indexes(full, ib)
        pk.languages(add, remove, {pair[0] for pair in entries})
        options = " ".join(sorted(add) + ["-" + name for name in sorted(remove)])
        local, files = tmp / "local", tmp / "files"
        sources = addons.prepare(full.apk, local, files, cache / "sources", maofan=args.maofan,
                                 easytier=pk.ET in add, chinese=pk.ET_ZH in add)
        if args.lucky != "off":
            sources["lucky"] = lucky.prepare(full.apk, local, cache / "lucky", args.lucky)
        solved = pk.resolve(full, profile, ib, add, remove, entries, local)
        if args.device == "tr3000":
            require("kmod-input-gpio-keys" not in solved, "TR3000 物理开关驱动冲突")
        image, manifest = build_image(ib, profile, tag, options, files, solved)
        log = verify.verify(image, profile, full, layout, kdir, solved, sources, args.usb, tmp)
        export(tmp, args, layout, full, sources, options, image, manifest, log, local)


if __name__ == "__main__":
    os.environ.update(LC_ALL="C", PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    try:
        build(arguments())
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"打包终止，{exc}")
