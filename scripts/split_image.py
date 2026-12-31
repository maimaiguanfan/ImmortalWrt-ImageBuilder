"""Flatten the official RAX3000M trees for U-Boot loading a standalone kernel volume."""

import gzip
import lzma
import os
from pathlib import Path
import re
import subprocess
import tempfile

from downloads import require
from layout import (BASE_FILE, ERASE, FIXED, KERNEL_FILE, MEM, NAND_FILE, OVERLAY_SPI,
                    SPI as NAND, START, STOCK, UBI, _cells, _check_tree, _run)

SPI = NAND.rsplit("/", 1)[0]
PARTS = NAND + "/partitions"
FACTORY = PARTS + "/partition@180000/nvmem-layout"
NODES = [f"partition@{offset:x}" for offset, _ in FIXED.values()] + [f"partition@{START:x}"]
KERNEL = "rax-split.fit"
DTB = "rax-split.dtb"


def _get(*args):
    return _run("fdtget", *args)


def _expect(what, actual, expected):
    if actual != expected:
        raise ValueError(f"Unexpected {what}: {actual!r}, expected {expected!r}")


def _put(*args):
    subprocess.run(["fdtput", *map(str, args)], check=True)


def prepare_tree(kdir, layout):
    """Modify scratch copies only. Reject unknown overlay layouts before merging."""
    stock, nand = kdir / BASE_FILE, kdir / NAND_FILE
    _check_tree(stock, nand, 512, STOCK, {})
    out_dtb = kdir / DTB
    with tempfile.TemporaryDirectory(dir=out_dtb.parent) as tmp:
        base, overlay, merged = (Path(tmp) / n for n in ("base.dtb", "nand.dtbo", "board.dtb"))
        base.write_bytes(stock.read_bytes())
        overlay.write_bytes(nand.read_bytes())
        flash = OVERLAY_SPI
        ubi = flash + UBI
        _expect("stock root", _get(base, "/chosen", "bootargs-override"), "root=/dev/fit0 rootwait")
        _expect("chosen fixup", _get(overlay, "/__fixups__", "chosen"), "/fragment@0:target:0")
        _expect("chosen overlay", _get("-p", overlay, "/fragment@0/__overlay__"), "rootdisk")
        _expect("SPI fixup", _get(overlay, "/__fixups__", "spi0"), "/fragment@4:target:0")
        _expect("stock UBI", _cells(overlay, ubi, "reg"), (START, STOCK))
        _expect("stock volumes", _get("-l", overlay, ubi + "/volumes"), "ubi-volume-fit")
        _expect("stock rootdisk", _get(overlay, "/__symbols__", "ubi_rootdisk"),
                ubi + "/volumes/ubi-volume-fit")

        # Stock pins the root device to fit0. The split layout lets the kernel
        # attach MTD 'ubi' and pick its SquashFS 'rootfs' volume by name.
        _put("-d", base, "/chosen", "bootargs-override")
        _put("-d", overlay, "/__fixups__", "chosen")
        _put("-d", overlay, "/__symbols__", "ubi_rootdisk")
        _put("-r", overlay, "/fragment@0", "/__local_fixups__/fragment@0", ubi + "/volumes")
        _put("-d", overlay, ubi, "compatible")
        _put("-t", "u", base, MEM, "reg", 0, 0x40000000, 0, layout.ram << 20)
        _put("-t", "u", overlay, ubi, "reg", START, layout.size)
        for name, values in layout.mapping.items():
            _put("-t", "u", overlay, flash, name, *values)

        # libfdt prepends new children. Seed empty nodes in reverse so merging
        # the overlay preserves mtd0..4, especially /dev/mtd1 for U-Boot env.
        _put("-pc", base, *(PARTS + "/" + node for node in reversed(NODES)))
        subprocess.run(["fdtoverlay", "-i", base, "-o", merged, overlay], check=True)
        verify_tree(merged, layout)
        merged.replace(out_dtb)


def verify_tree(dtb, layout):
    """Validate a flattened DTB, including one extracted from the finished FIT."""
    def check(node, prop, expected):
        value = _get("-t", "s", dtb, node, prop) if isinstance(expected, str) else _cells(dtb, node, prop)
        _expect(f"{node} {prop}", value, expected)

    def props(node):
        return set(_get("-p", dtb, node).split())

    def handle(node):
        phandle, = _cells(dtb, node, "phandle")
        if phandle in (0, 0xffffffff):
            raise ValueError(f"Invalid phandle on {node}")
        return phandle

    check("/", "compatible", "cmcc,rax3000m mediatek,mt7981")
    check(MEM, "device_type", "memory")
    check(MEM, "reg", (0, 0x40000000, 0, layout.ram << 20))
    check("/chosen", "stdout-path", "serial0:115200n8")
    _expect("chosen properties", props("/chosen"), {"stdout-path", "phandle"})
    _expect("FIT root symbol", "ubi_rootdisk" in props("/__symbols__"), False)
    check(SPI, "status", "okay")
    check(SPI, "pinctrl-0", (handle("/soc/pinctrl@11d00000/spi0-pins"),))
    check(NAND, "compatible", "spi-nand")
    check(NAND, "reg", (0,))
    check(NAND, "spi-max-frequency", (52000000,))
    for direction in ("rx", "tx"):
        check(NAND, f"spi-{direction}-bus-width", (4,))
    prefixes = ("mediatek,nmbm", "mediatek,bmt", "mediatek,bbt", "mediatek,empty-page-ecc")
    _expect("mapping properties", {p for p in props(NAND) if p.startswith(prefixes)}, set(layout.mapping))
    for name, values in layout.mapping.items():
        check(NAND, name, values)
    check(PARTS, "compatible", "fixed-partitions")
    _expect("MTD order", _get("-l", dtb, PARTS).split(), NODES)
    for name, (offset, size) in dict(FIXED, ubi=(START, layout.size)).items():
        node = f"{PARTS}/partition@{offset:x}"
        check(node, "label", name)
        check(node, "reg", (offset, size))
        _expect(f"{name} read-only", "read-only" in props(node), name in ("bl2", "factory", "fip"))
    _expect("UBI properties", props(NAND + UBI), {"label", "reg"})
    _expect("UBI subnodes", _get("-l", dtb, NAND + UBI), "")

    pio = handle("/soc/pinctrl@11d00000")
    for button, pin, key in (("reset", 1, 0x198), ("mesh", 0, 0x109)):
        node = "/gpio-keys/button-" + button
        check(node, "gpios", (pio, pin, 1))
        check(node, "linux,code", (key,))
    for i, pin in enumerate((9, 12, 35)):
        check(f"/gpio-leds/led-{i}", "gpios", (pio, pin, 1))
    eth = "/soc/ethernet@15100000"
    switch = eth + "/mdio-bus/switch@1f"
    check(eth, "status", "okay")
    check(switch, "compatible", "mediatek,mt7531")
    check(switch, "reset-gpios", (pio, 39, 0))
    check(switch, "interrupts", (38, 4))
    for port, label in enumerate(("lan3", "lan2", "lan1")):
        check(f"{switch}/ports/port@{port}", "label", label)
    check(switch + "/ports/port@6", "ethernet", (handle(eth + "/mac@0"),))
    check(eth + "/mac@0", "phy-mode", "2500base-x")
    check(eth + "/mac@1", "phy-mode", "gmii")
    check(eth + "/mac@1", "phy-handle", (handle(eth + "/mdio-bus/ethernet-phy@0"),))

    # mt7915 reads band 0's MAC directly at EEPROM offset 0x04. The other
    # three addresses must resolve through factory NVMEM after phandle fixups.
    wifi = "/soc/wifi@18000000"
    check(wifi, "status", "okay")
    check(wifi, "compatible", "mediatek,mt7981-wmac")
    check(FACTORY, "compatible", "fixed-layout")
    check(FACTORY + "/eeprom@0", "reg", (0, 0x1000))
    check(wifi, "nvmem-cell-names", "eeprom")
    check(wifi, "nvmem-cells", (handle(FACTORY + "/eeprom@0"),))
    for node, offset in ((eth + "/mac@0", 0x2a), (eth + "/mac@1", 0x24), (wifi + "/band@1", 0xa)):
        cell = f"{FACTORY}/macaddr@{offset:x}"
        check(cell, "compatible", "mac-base")
        check(cell, "reg", (offset, 6))
        check(node, "nvmem-cell-names", "mac-address")
        check(node, "nvmem-cells", (handle(cell), 0))


def prepare(ib, kdir, layout):
    """Build an inline LZMA FIT with the signed IB's kernel, without changing stock inputs."""
    require(layout.split, "需要三卷布局")
    image = (kdir / "Image").read_bytes()
    require(image[56:60] == b"ARMd" and image == gzip.decompress((kdir / KERNEL_FILE).read_bytes()),
            "Image 与官方 RAX3000M ARM64 内核不一致")
    layout.check_kernel(image)
    for token in (b"UBI: auto-attach mtd", b"ubiblock: device ubiblock"):
        require(token in image, "内核缺少 UBI 自动挂载支持标识")
    version = (ib / "include/version.mk").read_text()
    epoch = re.search(r"^SOURCE_DATE_EPOCH:=(\d+)$", version, re.M)
    kernel = re.search(r"^KERNEL_VERSION:=([0-9.]+)~", version, re.M)
    require(epoch and kernel, "无法确定内核版本或时间戳")
    prepare_tree(kdir, layout)
    tools = ib / "staging_dir/host/bin"
    compressed = "rax-split.lzma"
    its = "rax-split.its"
    subprocess.run([tools / "lzma", "e", "Image", "-lc1", "-lp2", "-pb2", compressed], cwd=kdir, check=True)
    subprocess.run(["sh", ib / "scripts/mkits.sh", "-A", "arm64", "-C", "lzma", "-c", "config-1",
                    "-a", "0x48000000", "-e", "0x48000000", "-v", kernel[1], "-k", compressed,
                    "-d", DTB, "-D", "CMCC RAX3000M", "-o", its], cwd=kdir, check=True)
    subprocess.run([tools / "mkimage", "-f", its, KERNEL], cwd=kdir, check=True,
                   env=dict(os.environ, SOURCE_DATE_EPOCH=epoch[1]), stdout=subprocess.DEVNULL)
    require("$(call param_get_default,kernel," in (ib / "include/image-commands.mk").read_text(),
            "上游 sysupgrade-tar 不支持指定 kernel")


def recipe(layout):
    # Keep upstream DEVICE_PACKAGES. Suppress the FIT-root and UBI-env recipe.
    return f"""  DEVICE_DTS_OVERLAY :=
  UBOOTENV_IN_UBI :=
  KERNEL_IN_UBI := 1
  IMAGES := sysupgrade.bin
  IMAGE_SIZE := {layout.size // 1024}k
  IMAGE/sysupgrade.bin := sysupgrade-tar kernel=$$(KDIR)/{KERNEL} | append-metadata
"""


def verify_fit(kdir, parts, layout, squash, tmp, log):
    """Check the actual boot configuration, DT and usable flash after tar extraction."""
    path = kdir / KERNEL
    _expect("FIT images", set(parts), {"kernel-1", "fdt-1"})
    _expect("boot configurations", _get("-l", path, "/configurations"), "config-1")
    _expect("boot default", _get(path, "/configurations", "default"), "config-1")
    for prop, name in (("kernel", "kernel-1"), ("fdt", "fdt-1")):
        _expect(prop, _get(path, "/configurations/config-1", prop), name)
        _expect("architecture", _get(path, "/images/" + name, "arch"), "arm64")
    for prop in ("load", "entry"):
        _expect(prop, _cells(path, "/images/kernel-1", prop), (0x48000000,))
    _expect("compression", _get(path, "/images/kernel-1", "compression"), "lzma")
    _expect("DT compression", _get(path, "/images/fdt-1", "compression"), "none")
    image = lzma.decompress(parts["kernel-1"], format=lzma.FORMAT_ALONE)
    require(image == (kdir / "Image").read_bytes(), "三卷 FIT 解压后与官方内核不符")
    require(parts["fdt-1"] == (kdir / DTB).read_bytes(), "三卷 FIT 的 DTB 已被改变")
    dtb = tmp / DTB
    dtb.write_bytes(parts["fdt-1"])
    verify_tree(dtb, layout)
    # 128 KiB PEB with two 2048-byte headers. Leave space for UBI and writable data.
    leb = ERASE - 4096
    blocks = sum((size + leb - 1) // leb for size in (path.stat().st_size, len(squash)))
    require(blocks + 128 < layout.size // ERASE, "kernel 和 rootfs 占用过多 UBI 块，请精简选包")
    log(f"sysupgrade-tar {layout.tag}, inline FIT + merged NAND DTB, {blocks} LEBs OK")
