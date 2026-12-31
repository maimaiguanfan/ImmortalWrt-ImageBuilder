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
from layout import Layout, MODIFIED, RAX_VERSION
import lucky
import packages as pk
import profiles
import split_image
import split_runtime
import verify


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device", choices=pk.PRESETS)
    parser.add_argument("--profile", default="", help="custom 必填，填 Filogic 机型 ID，例如 glinet_gl-mt3000")
    parser.add_argument("--version", choices=VERSIONS)
    parser.add_argument("--packages", help="覆盖设备预设，传空字符串只使用官方默认包和所选功能")
    parser.add_argument("--maofan", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--lucky", choices=("off", "stable", "beta"), default="off")
    parser.add_argument("--usb", action=argparse.BooleanOptionalAction)
    parser.add_argument("--modified", action="store_true", help="套用 RAX3000M 1 GiB / 490 MiB 三卷预设")
    parser.add_argument("--volume-layout", choices=("fit", "split"), help="UBI 启动卷布局")
    parser.add_argument("--ram", choices=("512", "1024"))
    parser.add_argument("--ubi-size", help="UBI 长度，例 490MiB 或 1ea00000")
    parser.add_argument("--nmbm", choices=("raw", "default", "custom"))
    parser.add_argument("--nmbm-params", help="仅 custom 使用，例 ratio=1,blocks=64")
    parser.add_argument("--cached-feeds", action="store_true",
                        help="复用已缓存的官方签名清单、软件源和 IB，第三方组件仍会查询上游")
    args = parser.parse_args()
    if args.device == "custom":
        try:
            args.profile = profiles.profile_id(args.profile)
        except ValueError as exc:
            parser.error(str(exc))
    else:
        if args.profile:
            parser.error("仅 custom 接受 --profile")
        args.profile = pk.PROFILES[args.device]
    rax = args.device == "rax3000m"
    if not rax and (args.modified or any(getattr(args, k) is not None for k in MODIFIED)):
        parser.error("仅 RAX3000M 专用工作流接受设备树参数")
    if args.version is None:
        args.version = RAX_VERSION if rax else "25.12-SNAPSHOT"
    # Keep explicit pre-existing CLI overrides relative to stock unless --modified is set.
    defaults = MODIFIED if args.modified else Layout().fields
    if args.nmbm in ("raw", "default") and args.nmbm_params is None:
        args.nmbm_params = ""
    for name, value in defaults.items():
        if getattr(args, name) is None:
            setattr(args, name, value)
    if args.usb is None:
        args.usb = args.device == "tr3000"
    if args.packages is None:
        args.packages = pk.preset(args.device)
    return args


def prepare_board(ib, layout, profile):
    kdir = ib / "build_dir/target-aarch64_cortex-a53_musl/linux-mediatek_filogic"
    # 25.12.3: the opkg-only conditional otherwise expands to "then ;" on IB.
    rootfs = ib / "include/rootfs.mk"
    template = rootfs.read_text()
    if "$(if $(IB),,awk -i inplace" in template:
        rootfs.write_text(template.replace("$(if $(IB),,awk -i inplace", "$(if $(IB),:,awk -i inplace"))
    if layout:
        # Leave the original archive intact. Do not produce stock BL2/FIP in this run.
        recipe = ib / "target/linux/mediatek/image/filogic.mk"
        text = recipe.read_text()
        marker = f"endef\nTARGET_DEVICES += {profile}\n"
        require(text.count(marker) == 1, "上游 RAX3000M 镜像定义有变化")
        override = f'  ARTIFACTS :=\n  IMAGE_METADATA := "rax3000m_layout":"{layout.tag}"\n'
        if layout.split:
            block = text.split(marker, 1)[0].rpartition(f"define Device/{profile}\n")[2]
            require("$(call Device/cmcc_rax3000m_common)" in block and "endef" not in block,
                    "上游 RAX3000M 设备模板不匹配")
            split_image.prepare(ib, kdir, layout)
            override += split_image.recipe(layout)
        else:
            layout.prepare(kdir)
        recipe.write_text(text.replace(marker, override + marker))
    return kdir


def build_image(ib, profile, ext, tag, options, files, solved):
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
    images = list(dest.glob(f"*-{profile}-squashfs-sysupgrade.{ext}"))
    manifests = list(dest.glob(f"*-{profile}.manifest"))
    require(len(images) == 1 and len(manifests) == 1,
            f"{profile} 未生成唯一的 sysupgrade.{ext} 和 manifest。请查看构建日志，"
            "若提示 image too big，请精简选包后重试")
    if profile == pk.PROFILES["rax3000m"]:
        extra = [p.name for p in dest.glob(f"*-{profile}-*") if p != images[0]
                 and p.suffix in (".itb", ".bin", ".fip")]
        require(not extra, f"RAX3000M 生成了预期之外的镜像 {extra}")
    image, manifest = images[0], manifests[0]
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
[ "$(printf '%s\\n' "$report" | tail -n {len(layout.fields)})" = "$expected" ] || {{
    echo '设备与固件布局不符。固件要求如下' >&2
    echo "$expected" >&2
    exit 1
}}
echo '当前 Linux 与本镜像的 NAND 布局匹配，仍需确认 U-Boot。'
"""


def export(tmp, args, layout, release, sources, options, image, manifest, log, local):
    dest = tmp / "verified"
    dest.mkdir()
    for src in (image, manifest):
        shutil.copyfile(src, dest / src.name)
    if args.profile in pk.PROFILES.values():
        shutil.copyfile(ROOT / "detect-hardware.sh", dest / "detect-hardware.sh")
    if layout:
        (dest / "check-device.sh").write_text(checker(layout))
        (dest / "layout.txt").write_text(layout.report)
    (dest / "packages.txt").write_text(options + "\n")
    (dest / "verify.log").write_text(log)
    meta = {
        "inputs": vars(args), "revision": release.profiles["version_code"],
        "kernel_abi": release.abi, "profile": args.profile,
        "sources": sources, "layout": layout.fields if layout else None,
        "layout_tag": layout.tag if layout else None,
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
    name = args.profile if args.device == "custom" else args.device
    if layout:
        name += "-" + layout.tag
    result = ROOT / "dist" / f"{name}-{args.version}-{stamp}"
    result.parent.mkdir(exist_ok=True)
    dest.rename(result)
    print(f"验证通过，{result}\n{image.name}  SHA256 {digest(image)}")


def build(args):
    require(not any(c.isspace() for c in str(ROOT)), "Image Builder 目录路径不能包含空白字符")
    require(os.geteuid() != 0, "请用普通用户运行 Image Builder")
    profile = args.profile
    layout = (Layout(args.ram, args.ubi_size, args.nmbm, args.nmbm_params, args.volume_layout)
              if profile == pk.PROFILES["rax3000m"] else None)
    if layout:
        print(layout.report)
    tag = layout.tag if layout else ("cpe-udx710" if args.usb else "custom")
    if args.lucky != "off":
        tag += "-lucky-" + args.lucky
    tr3000 = profile == pk.PROFILES["tr3000"]
    add, remove = pk.tokens(args.packages, args.maofan, args.lucky, args.usb,
                            "tr3000" if tr3000 else args.device)
    cache = ROOT / ".cache"
    full = Release(args.version, cache / "downloads", args.cached_feeds)
    ext = profiles.select(full.metadata(), profile)
    if layout:
        require(ext == "itb", "上游 RAX3000M 固件格式已变化，需要重新核对")
        if layout.split:
            ext = "bin"
    print(f"Profile {profile} / squashfs-sysupgrade.{ext}")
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
        if layout and layout.split:
            required = {"uboot-envtools", "fit-check-sign", "fwtool", "jsonfilter", "ubi-utils"}
            require(required <= solved.keys(), f"三卷升级必需包缺失 {sorted(required - solved.keys())}")
            split_runtime.prepare(ib, files, layout)
        if tr3000:
            require("kmod-input-gpio-keys" not in solved, "TR3000 物理开关驱动冲突")
        image, manifest = build_image(ib, profile, ext, tag, options, files, solved)
        log = verify.verify(image, profile, full, layout, kdir, solved, sources, args.usb, tmp)
        export(tmp, args, layout, full, sources, options, image, manifest, log, local)


if __name__ == "__main__":
    os.environ.update(LC_ALL="C", PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    try:
        build(arguments())
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"打包终止，{exc}")
