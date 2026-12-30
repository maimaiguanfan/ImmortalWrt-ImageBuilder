"""Run the standalone detector over stdin against a synthetic OpenWrt sysfs."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build import checker
from layout import Layout

SCRIPT = (ROOT / "detect-hardware.sh").read_text()
DT = Path("sys/firmware/devicetree/base")
SPI = DT / "soc/spi@1100a000/spi_nand@0"
MTD = Path("sys/class/mtd")
UBI = Path("sys/class/ubi")
LOG = ("[ 1.2] spi-nand spi0.0: Winbond W25N04KV SPI NAND was found.\n"
       "[ 1.3] spi-nand spi0.0: 512 MiB, block size: 128 KiB, page size: 2048, OOB size: 128\n")
ATTACHED = "[ 1.4] NMBM has been successfully attached\n"


def cells(*words):
    return struct.pack(">" + "I" * len(words), *words)


class Detect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.write("boot", LOG)
        self.write("tmp/sysinfo/board_name", "cmcc,rax3000m")
        self.write("proc/meminfo", "MemTotal: 1003456 kB")
        self.write("proc/mounts", "/dev/ubi0_1 /overlay ubifs rw,noatime 0 0")
        self.write(DT / "compatible", b"cmcc,rax3000m\0mediatek,mt7981\0")
        self.write(DT / "memory@40000000/reg", cells(0, 0x40000000, 0, 1024 << 20))
        self.write(DT / "chosen/rootdisk", cells(18))
        self.write(SPI / "compatible", b"spi-nand\0")
        self.write(SPI / "partitions/compatible", b"fixed-partitions\0")
        parts = [
            ("bl2", 0, 0x100000), ("u-boot-env", 0x100000, 0x80000),
            ("factory", 0x180000, 0x200000), ("fip", 0x380000, 0x200000),
            ("ubi", 0x580000, 0x1EA00000),
        ]
        for i, (name, offset, size) in enumerate(parts):
            part = MTD / f"mtd{i}"
            node = SPI / "partitions" / f"partition@{offset:x}"
            self.write(node / "reg", cells(offset, size))
            self.write(node / "label", name.encode() + b"\0")
            self.write(part / "name", name)
            self.write(part / "offset", offset)
            self.write(part / "size", size)
            (self.root / part / "of_node").symlink_to(self.root / node)
        self.write(node / "compatible", b"linux,ubi\0")
        self.write(node / "volumes/ubi-volume-fit/phandle", cells(18))
        self.write(node / "volumes/ubi-volume-fit/volname", b"fit\0")
        for key, val in dict(writesize=2048, erasesize=131072, oobsize=128, type="nand",
                             bad_blocks=1, ecc_failures=0, corrected_bits=8).items():
            self.write(part / key, val)
        self.write(UBI / "ubi0/mtd_num", 4)
        self.write(UBI / "ubi0/ro_mode", 0)
        for i, name in enumerate(("fit", "rootfs_data")):
            vol = UBI / f"ubi0_{i}"
            self.write(vol / "name", name)
            self.write(vol / "corrupted", 0)
            self.write(vol / "upd_marker", 0)

    def write(self, path, value):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value if isinstance(value, bytes) else f"{value}\n".encode())
        return path

    def run_over_stdin(self, script):
        # Inject both fixtures inside the detector, including when run by a nested shell.
        self.assertEqual(script.count("root=''"), 1)
        script = script.replace("root=''", 'root="$FIXTURE"\ndmesg() { cat "$FIXTURE/boot"; }')
        env = dict(os.environ, FIXTURE=str(self.root))
        return subprocess.run(["sh", "-s"], input=script, text=True, capture_output=True,
                              cwd=self.root, env=env, timeout=15)

    def detect(self, expected=None):
        run = self.run_over_stdin(SCRIPT)
        if expected is None:
            self.assertNotEqual(run.returncode, 0, run.stdout)
            self.assertNotIn("\nram=", run.stdout)
        else:
            self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
            self.assertIn(expected, run.stdout)
            values = dict(line.split("=", 1) for line in run.stdout.splitlines()[-4:])
            Layout(values["ram"], values["ubi_size"], values["nmbm"], values["nmbm_params"])

    def test_raw(self):
        self.detect("ram=1024\nubi_size=0x1ea00000\nnmbm=raw\nnmbm_params=\n")
        self.write("proc/meminfo", "MemTotal: 500000 kB")
        self.detect()  # inconsistent with DT
        self.write(DT / "memory@40000000/reg", cells(0, 0x40000000, 0, 512 << 20))
        self.write("boot", LOG.replace("512 MiB", "128 MiB"))
        self.detect()  # out of bounds
        self.write(MTD / "mtd4/size", 0x7200000)
        self.detect()  # DT size mismatch
        self.write(MTD / "mtd4/of_node/reg", cells(0x580000, 0x7200000))
        self.detect("ram=512\nubi_size=0x7200000\nnmbm=raw")

    def test_nmbm(self):
        self.write("boot", LOG + ATTACHED)
        self.detect()  # log only
        self.write(SPI / "mediatek,nmbm", b"")
        self.detect("nmbm=default\nnmbm_params=\n")
        self.write(SPI / "mediatek,bmt-max-ratio", cells(1))
        self.write(SPI / "mediatek,bmt-max-reserved-blocks", cells(128))
        self.write(SPI / "mediatek,bmt-remap-range", cells(0, 0x580000, 0x600000, 0x1000000))
        self.write(SPI / "mediatek,bmt-mtd-overridden-oobsize", cells(128))
        self.detect("nmbm=custom\nnmbm_params=ratio=1,blocks=128,range=0x0-0x580000+0x600000-0x1000000,oob=128")
        for key, value in [("max-ratio", cells(16)), ("max-reserved-blocks", b"123"),
                           ("remap-range", cells(0, 0x580000, 0x20000, 0x30000)),
                           ("mtd-overridden-oobsize", cells(64)), ("force-create", b"")]:
            with self.subTest(key=key):
                self.reject(SPI / ("mediatek,bmt-" + key), value)
        self.write("boot", LOG + "Signature not found")
        self.detect()

    def reject(self, path, value):
        file = self.root / path
        old = file.read_bytes() if file.exists() else None
        self.write(path, value)
        try:
            self.detect()
        finally:
            if old is None:
                file.unlink()
            else:
                file.write_bytes(old)

    def test_refuse_ambiguous_and_unhealthy(self):
        for path, value in [
            ("boot", ""), ("tmp/sysinfo/board_name", "other,device"),
            (DT / "memory@40000000/reg", cells(0, 0x40000000, 0, 256 << 20)),
            (DT / "chosen/rootdisk", cells(1)), (SPI / "mediatek,nmbm", b""),
            (SPI / "mediatek,bmt-v2", b""), (SPI / "mediatek,bbt", b""),
            (MTD / "mtd3/offset", 0), (MTD / "mtd4/type", "nor"),
            (MTD / "mtd4/ecc_failures", 1), (UBI / "ubi0/ro_mode", 1),
            (UBI / "ubi0/mtd_num", 0), (UBI / "ubi0_1/corrupted", 1),
            (UBI / "ubi0_0/upd_marker", 1), ("proc/mounts", "ubi0:rootfs_data /overlay ubifs ro"),
        ]:
            with self.subTest(path=path):
                self.reject(path, value)

    def check_image(self, layout, match):
        run = self.run_over_stdin(checker(layout))
        self.assertEqual(run.returncode, 0 if match else 1, run.stdout + run.stderr)
        self.assertEqual("与本镜像的 NAND 布局匹配" in run.stdout, match)

    def test_checker_exact_match(self):
        raw = Layout("1024", "490MiB")
        default = Layout("1024", "490MiB", "default")
        self.check_image(raw, True)
        self.check_image(Layout("512", "490MiB"), False)
        self.check_image(Layout("1024", "498MiB"), False)
        self.check_image(default, False)

        self.write(SPI / "mediatek,nmbm", b"")
        self.check_image(default, False)  # no successful attach in log yet
        self.write("boot", LOG + ATTACHED)
        self.check_image(default, True)
        self.check_image(raw, False)

        self.write(SPI / "mediatek,bmt-max-ratio", cells(1))
        self.write(SPI / "mediatek,bmt-max-reserved-blocks", cells(128))
        self.write(SPI / "mediatek,bmt-remap-range", cells(0, 0x580000, 0x600000, 0x1000000))
        self.write(SPI / "mediatek,bmt-mtd-overridden-oobsize", cells(128))
        params = "blocks=128,oob=128,ratio=1,range=0x0-0x580000+0x600000-0x1000000"
        custom = Layout("1024", "1ea00000", "custom", params)
        self.check_image(custom, True)
        self.check_image(default, False)
        self.write(SPI / "mediatek,bmt-max-reserved-blocks", cells(64))
        self.check_image(custom, False)

    def test_checker_refuses_other_boards(self):
        for board in ("cudy,tr3000-256mb-v1", "other,device"):
            with self.subTest(board=board):
                self.write("tmp/sysinfo/board_name", board)
                self.check_image(Layout("1024", "490MiB"), False)


if __name__ == "__main__":
    unittest.main()
