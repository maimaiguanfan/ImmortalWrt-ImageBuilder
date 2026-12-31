"""Exercise both sysupgrade stages with synthetic sysfs and mocked flash operations."""

from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import split_runtime as rt
from scripts.layout import Layout


def preset(ram="1024", size="490MiB", mode="custom", params="1,64"):
    return Layout(ram, size, mode, params, volume_layout="split")


STOCK = r'''RAMFS_COPY_BIN='fitblk fit_check_sign'
platform_do_upgrade() {
	local board=$(board_name)

	case "$board" in
	cmcc,rax3000m|\
	cmcc,rax3000me) fit_do_upgrade "$1" ;;
	esac
}
platform_check_image() {
	local board=$(board_name)

	[ "$#" -gt 1 ] && return 1

	case "$board" in
	cmcc,rax3000m|\
	cmcc,rax3000me) fit_check_image "$1" ;;
	esac
}
platform_copy_config() {
	case "$(board_name)" in
	cmcc,rax3000m|\
	cmcc,rax3000me) emmc_copy_config ;;
	esac
}
'''

MOCKS = r'''
board_name() { echo cmcc,rax3000m; }
hexdump() { od -An -tx1 -v "$4" | tr -d ' \n'; }
fwtool() { echo metadata; }
jsonfilter() {
	case "$4" in
	'@.supported_devices[0]') echo cmcc,rax3000m ;;
	'@.rax3000m_layout') echo "$tag" ;;
	esac
}
identify_tar() { [ "$(tar xOf "$1" "$3")" = hsqs ] && echo squashfs; }
fit_check_sign() { [ "$1" = -f ] && [ "$(cat "$2")" = FIT ]; }
nand_do_upgrade() { echo "writer $CI_UBIPART $CI_KERNPART $CI_ROOTPART $CI_SKIP_KERNEL_MTD"; }
nand_do_upgrade_failed() { echo refused; }
tag=$2
platform_check_image "$1"
echo "status $?"
platform_do_upgrade "$1"
exit 0
'''


class SplitRuntime(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dt = self.tmp / "sys/firmware/devicetree/base"
        self.spi = self.dt / "soc/spi@1100a000/spi_nand@0"
        self.spi.mkdir(parents=True)
        self.mtd = self.tmp / "sys/class/mtd/mtd4"
        self.ubi = self.tmp / "sys/class/ubi"
        for path, value in ((self.mtd / "size", 490 << 20), (self.mtd / "offset", 0x580000),
                            (self.mtd / "name", "ubi"), (self.ubi / "ubi0/mtd_num", 4),
                            (self.ubi / "ubi0/ro_mode", 0), (self.ubi / "ubi0_0/name", "kernel"),
                            (self.ubi / "ubi0_1/name", "rootfs"), (self.ubi / "ubi0_2/name", "rootfs_data")):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(str(value))
        mem = self.dt / "memory@40000000"
        mem.mkdir()
        (mem / "reg").write_bytes(bytes.fromhex("00000000400000000000000040000000"))
        self.board = self.tmp / "sysupgrade-cmcc_rax3000m"
        self.board.mkdir()
        for name, value in (("CONTROL", "BOARD=cmcc_rax3000m\n"), ("kernel", "FIT"), ("root", "hsqs")):
            (self.board / name).write_text(value)

    def check(self, layout, *, mapping=None, tag=None, reject=False, bare=False):
        for path in self.spi.iterdir():
            path.unlink()
        for prop, cells in (layout.mapping if mapping is None else mapping).items():
            (self.spi / prop).write_bytes(b"".join(v.to_bytes(4, "big") for v in cells))
        image = self.tmp / "image.bin"
        subprocess.run(["tar", "--sort=name", "-cf", image, self.board.name], cwd=self.tmp, check=True)
        if bare:
            image = self.board / "kernel"
        script = rt._platform(STOCK, layout).replace("/sys/", f"{self.tmp}/sys/") + MOCKS
        result = subprocess.run(["sh", "-s", "--", image, layout.tag if tag is None else tag],
                                text=True, input=script, capture_output=True, check=True)
        expected = "status 74\nrefused\n" if reject else "status 0\nwriter ubi kernel rootfs 1\n"
        self.assertEqual(result.stdout, expected, result.stderr)

    def test_modes_and_active_mapping(self):
        for mode, params in (("raw", ""), ("default", ""),
                             ("custom", "ratio=1,blocks=64,range=0x0-0x580000,oob=128")):
            with self.subTest(mode=mode):
                layout = preset(mode=mode, params=params)
                self.check(layout)
                self.check(layout, mapping=preset().mapping, reject=True)
                self.check(layout, tag="", reject=True)

    def test_wrong_device_or_image_blocks_both_stages(self):
        self.check(preset())
        self.check(preset(), tag="", reject=True)
        self.check(preset(), bare=True, reject=True)
        self.check(preset(), tag="wrong", reject=True)
        self.check(preset(ram="512"), reject=True)
        self.check(preset(size="256MiB"), reject=True)
        (self.ubi / "ubi0_0/name").write_text("fit")
        self.check(preset(), reject=True)
        (self.ubi / "ubi0_0/name").write_text("kernel")
        (self.board / "kernel").write_text("damaged")
        self.check(preset(), reject=True)

    def test_apk_extraction_and_final_verification(self):
        ib, files = self.tmp / "ib", self.tmp / "files"
        run = subprocess.run

        def extract(args, **kwargs):
            if args[0] == "sh":
                return run(args, **kwargs)
            self.assertIn("--no-network", args)
            self.assertIn("--no-scripts", args)
            self.assertNotIn("--allow-untrusted", args)
            self.assertIn(ib / "keys", args)
            self.assertIn(ib / "repositories", args)
            root = args[args.index("--root") + 1]
            for path in (rt.PLATFORM, rt.ENVTOOLS, rt.NETWORK, "usr/bin/fwtool", "usr/bin/jsonfilter",
                         "usr/bin/hexdump", "usr/bin/fit_check_sign", "bin/mktemp", "usr/sbin/ubimkvol"):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).touch()
            (root / "lib/upgrade/stage2").write_text("hexdump cat tar sort /usr/bin/fwtool $RAMFS_COPY_BIN")
            (root / rt.PLATFORM).write_text(STOCK)
            (root / rt.ENVTOOLS).write_text('case "$board" in\n' + rt.STOCK_CASE +
                                             'cmcc,rax3000me) ubootenv_add_ubi_default ;;\nesac\n')
            (root / rt.NETWORK).write_text('case "$board" in\n' + rt.STOCK_CASE +
                                            'other) ucidef_set_interfaces_lan_wan "lan1 lan2 lan3" eth1 ;;\nesac\n')

        with patch.object(rt.subprocess, "run", side_effect=extract):
            rt.prepare(ib, files, preset())
        self.assertIn('cmcc,rax3000me) fit_do_upgrade', (files / rt.PLATFORM).read_text())
        self.assertIn('"/dev/mtd1" "0x0" "0x80000" "0x20000"', (files / rt.ENVTOOLS).read_text())
        self.assertFalse((files / rt.NETWORK).exists())

    def test_reject_ambiguous_upstream_or_inapplicable_layout(self):
        with self.assertRaises(ValueError):
            rt._platform(STOCK.replace(rt.STOCK_CASE, "", 1), preset())
        with self.assertRaises(ValueError):
            rt._guard(Layout())
