"""RAX3000M NAND parameters, stock tree validation and FIT-root overlay handling."""

import gzip
import hashlib
import re
import subprocess
import tempfile
from pathlib import Path

# Shared by the dispatch generator and the local --modified shortcut.
MODIFIED = {
    "volume_layout": "split", "ram": "1024", "ubi_size": "490MiB",
    "nmbm": "custom", "nmbm_params": "ratio=1,blocks=64",
}
RAX_VERSION = "25.12.3"

BOARD = "mt7981b-cmcc-rax3000m"
NAND, EMMC = BOARD + "-nand", BOARD + "-emmc"
BASE_FILE = f"image-{BOARD}.dtb"
NAND_FILE = f"image-{NAND}.dtbo"
EMMC_FILE = f"image-{EMMC}.dtbo"
KERNEL_FILE = "cmcc_rax3000m-kernel.bin"
MEM = "/memory@40000000"
SPI = "/soc/spi@1100a000/spi_nand@0"
OVERLAY_SPI = "/fragment@4/__overlay__/spi_nand@0"
UBI = "/partitions/partition@580000"
START = 0x580000
STOCK = 0x7200000
ERASE = 0x20000
LIMIT = 0x20000000  # Supported address bound only. The router's usable size may be smaller.
FIXED = {
    "bl2": (0, 0x100000),
    "u-boot-env": (0x100000, 0x80000),
    "factory": (0x180000, 0x200000),
    "fip": (0x380000, 0x200000),
}
RATIO = "mediatek,bmt-max-ratio"
BLOCKS = "mediatek,bmt-max-reserved-blocks"
RANGES = "mediatek,bmt-remap-range"
OOB = "mediatek,bmt-mtd-overridden-oobsize"


def _require(ok, message):
    if not ok:
        raise ValueError(f"RAX3000M 布局检查失败，{message}")


def _size(value):
    value = value.strip()
    if not value:
        return STOCK
    if re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}|[0-9a-fA-F]{8}", value):
        size = int(value, 16)
    elif re.fullmatch(r"[0-9]{1,3}MiB", value, re.I):
        size = int(value[:-3]) << 20
    else:
        raise ValueError("UBI 长度请填 /proc/mtd 的 8 位十六进制 size、0x... 或 490MiB")
    _require(STOCK <= size <= LIMIT - START and size % ERASE == 0,
             "UBI 长度必须在 0x7200000 至 0x1fa80000 之间且按 128 KiB 对齐")
    return size


def _mapping(mode, params):
    """Only allow known properties. Never request creation of a mapping table."""
    params = params.strip()
    _require(mode in ("raw", "default", "custom"), "无效的 NAND 模式")
    if mode != "custom":
        _require(not params, "仅 custom 模式可填写 NMBM 参数")
        return {} if mode == "raw" else {"mediatek,nmbm": ()}

    items = [item.strip() for item in params.split(",")]
    if len(items) == 2 and all(item.isdecimal() for item in items):
        items = ["ratio=" + items[0], "blocks=" + items[1]]
    options = {}
    for item in items:
        name, _, value = item.partition("=")
        _require(name in ("ratio", "blocks", "range", "oob") and name not in options and value,
                 "NMBM 参数缺失、重复或不受支持")
        options[name] = value

    def number(name, maximum):
        s = options.get(name, "")
        _require(re.fullmatch(r"[0-9]{1,4}", s) and 1 <= int(s) <= maximum,
                 f"{name} 需填入 1 至 {maximum} 的整数")
        return int(s)

    props = {"mediatek,nmbm": (), RATIO: (number("ratio", 15),), BLOCKS: (number("blocks", 4096),)}
    if "oob" in options:
        _require(options["oob"] in ("64", "128"), "oob 支持 64 或 128 字节")
        props[OOB] = (int(options["oob"]),)
    if "range" in options:
        cells = []
        for item in options["range"].split("+"):
            _require(re.fullmatch(r"0x[0-9a-f]{1,8}-0x[0-9a-f]{1,8}", item, re.I),
                     "range 使用 0x起点-0x终点，多段用 + 连接")
            start, end = (int(n, 16) for n in item.split("-"))
            _require(0 <= start < end <= LIMIT and start % ERASE == end % ERASE == 0,
                     "range 需按 128 KiB 对齐，终点不包含在内，不能超出 512 MiB")
            _require(not cells or cells[-1] <= start, "range 需递增且不得重叠")
            cells.extend((start, end))
        props[RANGES] = tuple(cells)
    return props


def _run(*args):
    try:
        return subprocess.check_output(args, text=True, stderr=subprocess.PIPE).strip()
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"{args[0]} 失败，{exc.stderr.strip()}") from exc


def _cells(blob, node, prop="reg"):
    return tuple(map(int, _run("fdtget", "-t", "u", blob, node, prop).split()))


def _put(blob, node, prop, values):
    _run("fdtput", "-t", "x", blob, node, prop, *map(hex, values))


def _check_tree(base, overlay, ram, size, mapping):
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "merged.dtb"
        _run("fdtoverlay", "-i", base, "-o", tree, overlay)

        def get(path, prop):
            return _run("fdtget", tree, path, prop)

        _require(get("/", "compatible").split()[:1] == ["cmcc,rax3000m"], "机型不匹配")
        _require(_cells(tree, MEM) == (0, 0x40000000, 0, ram << 20), "内存范围错误")
        _require(get(SPI, "compatible") == "spi-nand", "SPI NAND 节点不匹配")
        props = _run("fdtget", "-p", tree, SPI).split()
        prefixes = ("mediatek,nmbm", "mediatek,bmt", "mediatek,bbt", "mediatek,empty-page-ecc")
        _require({p for p in props if p.startswith(prefixes)} == set(mapping),
                 "NAND 映射属性不符合指定模式")
        for name, values in mapping.items():
            _require(_cells(tree, SPI, name) == values, name)

        parts = SPI + "/partitions"
        _require(get(parts, "compatible") == "fixed-partitions", "分区格式异常")
        expected = dict(FIXED, ubi=(START, size))
        _require(len(_run("fdtget", "-l", tree, parts).split()) == len(expected), "分区数量异常")
        for label, address in expected.items():
            node = f"{parts}/partition@{address[0]:x}"
            _require(get(node, "label") == label and _cells(tree, node) == address, f"{label} 分区不符")
        _require(get(SPI + UBI, "compatible") == "linux,ubi", "UBI 节点不匹配")
        volume = SPI + UBI + "/volumes/ubi-volume-fit"
        _require(get(volume, "volname") == "fit", "未找到 fit 卷")
        _require(_cells(tree, "/chosen", "rootdisk") == _cells(tree, volume, "phandle"),
                 "rootdisk 未指向 fit 卷")
        _require("root=/dev/fit0" in get("/chosen", "bootargs-override").split(),
                 "FIT 根设备不匹配")


class Layout:
    def __init__(self, ram="512", ubi_size="", mode="raw", params="", volume_layout="fit"):
        _require(volume_layout in ("fit", "split"), "不支持的 UBI 卷布局")
        self.volume_layout = volume_layout
        self.split = volume_layout == "split"
        _require(ram in ("512", "1024"), "内存容量只支持 512 或 1024 MiB")
        self.ram = int(ram)
        self.size = _size(ubi_size)
        self.mode = mode
        self.mapping = _mapping(mode, params)
        # A writable mapping needs at least its signature, both tables and a spare.
        # The actual data boundary comes from the device, not the search parameters.
        _require(not self.mapping or START + self.size + 4 * ERASE <= LIMIT,
                 "NMBM 管理区域不足，无法容纳签名、双表和备用块")
        self._hashes = {}

    @property
    def tag(self):
        # Keep the metadata understood by existing 512rom-490m upgrade scripts.
        if (self.split and self.ram == 1024 and self.size == (490 << 20)
                and self.mapping == _mapping("custom", "1,64")):
            return "512rom-490m-nmbm"
        if not self.split and self.ram == 512 and self.size == STOCK and not self.mapping:
            return "stock"
        suffix = "raw"
        if self.mapping:
            suffix = "nmbm-" + hashlib.sha256(repr(self.mapping).encode()).hexdigest()[:12]
        prefix = "split-" if self.split else ""
        return f"{prefix}{self.ram}m-ubi{self.size:x}-{suffix}"

    @property
    def fields(self) -> dict[str, str]:
        """Canonical values in detect-hardware.sh output order."""
        params = []
        if self.mode == "custom":
            params = [f"ratio={self.mapping[RATIO][0]}", f"blocks={self.mapping[BLOCKS][0]}"]
            if RANGES in self.mapping:
                bounds = self.mapping[RANGES]
                ranges = (f"{a:#x}-{b:#x}" for a, b in zip(bounds[::2], bounds[1::2]))
                params.append("range=" + "+".join(ranges))
            if OOB in self.mapping:
                params.append(f"oob={self.mapping[OOB][0]}")
        return {"volume_layout": self.volume_layout, "ram": str(self.ram), "ubi_size": hex(self.size), "nmbm": self.mode,
                "nmbm_params": ",".join(params)}

    @property
    def report(self):
        lines = [
            f"CMCC RAX3000M    {self.tag}",
            f"NAND 启动内存    {self.ram} MiB",
            f"UBI 起点    {START:#x}    长度    {self.size:#x} ({self.size / 2**20:g} MiB)",
            f"UBI 终点（不含）    {START + self.size:#x}    擦除块    128 KiB",
            f"NAND 模式    {self.mode}",
            ("三卷 kernel / rootfs / rootfs_data    sysupgrade.bin    config-1" if self.split
             else f"fit 启动卷    sysupgrade.itb    config-1#{NAND}"),
        ]
        for name, values in self.mapping.items():
            fmt = hex if name == RANGES else str
            lines.append(f"{name}    " + (" ".join(map(fmt, values)) or "启用"))
        if self.mapping:
            lines.append("仅用于已有兼容 NMBM 映射表的设备，不创建映射表。请核对映射后的可用容量。")
        if self.tag != "stock":
            lines.append("仅适配对应布局的 NAND 设备。机型检查无法区分内存、分区和映射方式。")
        lines.append("升级前请核对实机和 U-Boot 的分区边界、映射方式及启动卷。静态检查无法验证硬件。")
        return "\n".join(lines) + "\n"

    def prepare(self, kdir: Path):
        """Run on an isolated Image Builder before make image."""
        _require(not self.split, "三卷布局需要独立内核 FIT")
        base, overlay = kdir / BASE_FILE, kdir / NAND_FILE
        _check_tree(base, overlay, 512, STOCK, {})
        if self.tag != "stock":
            with tempfile.TemporaryDirectory(dir=kdir) as tmp:
                out = Path(tmp) / NAND_FILE
                out.write_bytes(overlay.read_bytes())
                if self.size != STOCK:
                    _put(out, OVERLAY_SPI + UBI, "reg", (START, self.size))
                for name, values in self.mapping.items():
                    _put(out, OVERLAY_SPI, name, values)
                if self.ram != 512:
                    # Override RAM only for the NAND boot configuration.
                    fragment = "/fragment@6"
                    _require("fragment@6" not in _run("fdtget", "-l", out, "/").split(),
                             "上游已占用 fragment@6，需核对设备树")
                    _run("fdtput", "-c", out, fragment)
                    _run("fdtput", "-t", "s", out, fragment, "target-path", MEM)
                    _run("fdtput", "-c", out, fragment + "/__overlay__")
                    _put(out, fragment + "/__overlay__", "reg", (0, 0x40000000, 0, self.ram << 20))
                _check_tree(base, out, self.ram, self.size, self.mapping)
                out.replace(overlay)
        self._hashes = {f: hashlib.sha256((kdir / f).read_bytes()).digest()
                        for f in (BASE_FILE, NAND_FILE, EMMC_FILE, KERNEL_FILE)}

    def verify(self, image: Path, kdir: Path):
        """Check selected boot components against the prepared files and merge the final DTs."""
        _require(not self.split, "三卷布局不能使用 ITB")
        blob = image.read_bytes()

        def extract(name, filename):
            node = "/images/" + name
            pos, = _cells(image, node, "data-position")
            length, = _cells(image, node, "data-size")
            _require(0 < length <= len(blob) - pos, f"FIT {name} 越界")
            data = blob[pos:pos + length]
            if self._hashes:
                _require(hashlib.sha256(data).digest() == self._hashes[filename], f"{filename} 已被更改")
            else:
                _require(data == (kdir / filename).read_bytes(), f"{filename} 不一致")
            return data

        for name, value in [("default", "config-1"), ("config-1/kernel", "kernel-1"),
                            ("config-1/loadables", "rootfs-1"), ("config-1/fdt", "fdt-1"),
                            (NAND + "/fdt", "fdt-" + NAND), (EMMC + "/fdt", "fdt-" + EMMC)]:
            path, _, prop = name.rpartition("/")
            _require(_run("fdtget", image, "/configurations/" + path, prop) == value, f"FIT {name}")

        kernel = gzip.decompress(extract("kernel-1", KERNEL_FILE))
        self.check_kernel(kernel)
        extract("fdt-" + EMMC, EMMC_FILE)
        with tempfile.TemporaryDirectory() as tmp:
            base, overlay = Path(tmp) / BASE_FILE, Path(tmp) / NAND_FILE
            base.write_bytes(extract("fdt-1", BASE_FILE))
            overlay.write_bytes(extract("fdt-" + NAND, NAND_FILE))
            _check_tree(base, overlay, self.ram, self.size, self.mapping)

    def check_kernel(self, kernel):
        if self.size > STOCK:
            _require(b"W25N04KV" in kernel, "内核缺少 W25N04KV 标识")
        if self.mapping:
            _require(b"NMBM has been successfully attached" in kernel and
                     all(name.encode() in kernel for name in self.mapping), "内核缺少 NMBM 支持标识")
