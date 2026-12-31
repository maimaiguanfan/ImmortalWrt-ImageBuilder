"""Layout tests use small, generated DTs. No network, router or Image Builder required."""

import gzip
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import layout as dt


class Inputs(unittest.TestCase):
    def test_defaults_and_units(self):
        self.assertEqual(dt.Layout().tag, "stock")
        self.assertEqual(dt.Layout(ubi_size="07200000").tag, "stock")
        for size in ("1ea00000", "0x1EA00000", "490MiB"):
            self.assertEqual(dt.Layout("1024", size).tag, "1024m-ubi1ea00000-raw")
        self.assertEqual(dt.Layout(ubi_size="10000000").size, 256 << 20)
        self.assertEqual(dt.Layout(mode="default").mapping, {"mediatek,nmbm": ()})
        self.assertEqual(dt.Layout(mode="custom", params="1,64").tag,
                         dt.Layout(mode="custom", params="blocks=64,ratio=1").tag)
        self.assertNotEqual(dt.Layout(mode="custom", params="1,64").tag,
                            dt.Layout(mode="custom", params="1,128").tag)

    def test_hardware_fields(self):
        for mode in ("raw", "default"):
            self.assertEqual(dt.Layout(mode=mode).fields, {
                "volume_layout": "fit", "ram": "512", "ubi_size": "0x7200000",
                "nmbm": mode, "nmbm_params": ""})
        self.assertEqual(dt.Layout(mode="custom", params="1,64").fields["nmbm_params"],
                         "ratio=1,blocks=64")
        params = "oob=64,range=0x0000-0x580000+0x600000-0xA00000,blocks=128,ratio=1"
        self.assertEqual(dt.Layout("1024", "490MiB", "custom", params).fields, {
            "volume_layout": "fit", "ram": "1024", "ubi_size": "0x1ea00000", "nmbm": "custom",
            "nmbm_params": "ratio=1,blocks=128,range=0x0-0x580000+0x600000-0xa00000,oob=64"})

    def test_unsafe_layout_rejected(self):
        for options in ({"ram": "256"}, {"mode": "bmt"}, {"params": "1,64"},
                        {"mode": "default", "params": "ratio=1"},
                        {"mode": "default", "ubi_size": "0x1fa20000"},
                        {"mode": "default", "ubi_size": "0x1fa80000"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                dt.Layout(**options)
        for size in ("490", "0x1ea00001", "-1", "512MiB", "5MiB", "0x1faa0000", "0x100000001"):
            with self.subTest(size=size), self.assertRaises(ValueError):
                dt.Layout(ubi_size=size)

    def test_invalid_nmbm(self):
        for params in ("", "1", "ratio=1", "0,64", "16,1", "1,4097", "1,-1", "1,0", "1,64;sh",
                       "ratio=1,blocks=64,blocks=64", "ratio=1,blocks=64,bmt-force-create=1",
                       "ratio=1,blocks=64,oob=0", "ratio=1,blocks=64,range=0x0-0x3",
                       "ratio=1,blocks=64,range=0x0-0x580000+0x500000-0x600000",
                       "ratio=1,blocks=64,range=0x0-0x20020000"):
            with self.subTest(params=params), self.assertRaises(ValueError):
                dt.Layout(mode="custom", params=params)


def compile_dts(text):
    return subprocess.check_output(["dtc", "-q", "-@", "-I", "dts", "-O", "dtb"], input=text.encode())


@unittest.skipUnless(all(map(shutil.which, ("fdtget", "fdtput", "fdtoverlay", "dtc"))), "requires dtc")
class DeviceTrees(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.k = Path(tmp.name)
        self.overlay = self.k / dt.NAND_FILE
        (self.k / dt.BASE_FILE).write_bytes(compile_dts("""
        /dts-v1/;
        / {
            compatible = "cmcc,rax3000m";
            memory@40000000 { reg = <0 0x40000000 0 0x20000000>; };
            soc { spi@1100a000 {}; };
            chosen { rootdisk = <1>; bootargs-override = "root=/dev/fit0 rootwait"; };
        };"""))
        self.overlay.write_bytes(compile_dts("""
        /dts-v1/;
        /plugin/;
        / { fragment@4 { target-path = "/soc/spi@1100a000"; __overlay__ {
            spi_nand@0 { compatible = "spi-nand"; partitions {
                compatible = "fixed-partitions";
                partition@0 { label = "bl2"; reg = <0 0x100000>; };
                partition@100000 { label = "u-boot-env"; reg = <0x100000 0x80000>; };
                partition@180000 { label = "factory"; reg = <0x180000 0x200000>; };
                partition@380000 { label = "fip"; reg = <0x380000 0x200000>; };
                partition@580000 { label = "ubi"; reg = <0x580000 0x7200000>;
                    compatible = "linux,ubi";
                    volumes { ubi-volume-fit { volname = "fit"; phandle = <1>; }; };
                };
            }; };
        }; }; };"""))
        (self.k / dt.KERNEL_FILE).write_bytes(gzip.compress(b"W25N04KV"))
        (self.k / dt.EMMC_FILE).write_bytes(b"test emmc")

    def test_forbidden_upstream_mapping(self):
        dt._put(self.overlay, dt.OVERLAY_SPI, "mediatek,bmt-force-create", ())
        with self.assertRaises(ValueError):
            dt.Layout(mode="default").prepare(self.k)

    def test_stock_and_custom_overlay(self):
        before = self.overlay.read_bytes()
        dt.Layout().prepare(self.k)
        self.assertEqual(self.overlay.read_bytes(), before)
        custom = "ratio=1,blocks=128,range=0x0-0x580000+0x600000-0xa00000,oob=64"
        dt.Layout("1024", "490MiB", "custom", custom).prepare(self.k)
        self.assertEqual(dt._cells(self.overlay, dt.OVERLAY_SPI, "mediatek,nmbm"), ())
        self.assertEqual(dt._cells(self.overlay, dt.OVERLAY_SPI, dt.RANGES),
                         (0, 0x580000, 0x600000, 0xa00000))
        self.assertEqual(dt._cells(self.overlay, dt.OVERLAY_SPI, dt.OOB), (64,))
        self.assertEqual(dt._cells(self.overlay, dt.OVERLAY_SPI + dt.UBI), (0x580000, 0x1ea00000))
        self.assertEqual(dt._cells(self.k / dt.BASE_FILE, dt.MEM)[-1], 512 << 20)

    def test_fit_round_trip_and_wrong_overlay(self):
        layout = dt.Layout("1024", "490MiB")
        layout.prepare(self.k)
        payload = b""
        entries = []
        for key, name in (("kernel-1", dt.KERNEL_FILE), ("fdt-1", dt.BASE_FILE),
                          ("fdt-" + dt.NAND, dt.NAND_FILE), ("fdt-" + dt.EMMC, dt.EMMC_FILE)):
            data = (self.k / name).read_bytes()
            entries.append(f"{key} {{ data-position = <{4096+len(payload)}>; data-size = <{len(data)}>; }};")
            payload += data
        tree = compile_dts(f"""
        /dts-v1/;
        / {{ images {{ {" ".join(entries)} }};
             configurations {{
                 default = "config-1";
                 config-1 {{ kernel = "kernel-1"; fdt = "fdt-1"; loadables = "rootfs-1"; }};
                 {dt.NAND} {{ fdt = "fdt-{dt.NAND}"; }};
                 {dt.EMMC} {{ fdt = "fdt-{dt.EMMC}"; }};
             }};
        }};""")
        image = self.k / "test.itb"
        image.write_bytes(tree.ljust(4096, b"\x00") + payload)
        layout.verify(image, self.k)
        image.write_bytes(image.read_bytes()[:-1] + b"X")
        with self.assertRaises(ValueError):
            layout.verify(image, self.k)
