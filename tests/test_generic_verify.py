"""Small Filogic fixtures for FIT storage modes and both .bin containers."""
import hashlib
import io
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify


def sample_fit(external=False):
    parts = {"kernel-1": b"kernel", "fdt-1": b"dtb"}
    if external:
        parts.update({"fdt-extra": b"overlay", "rootfs-1": b"hsqs"})
    extra = b""
    nodes = []
    for name, data in parts.items():
        if external:
            location = f"data-offset = <{len(extra)}>; data-size = <{len(data)}>;"
            extra += data
        else:
            location = f"data = [{data.hex(' ')}];"
        nodes.append(f"""
            {name} {{
                {location}
                hash-1 {{ algo = "crc32"; value = <{zlib.crc32(data):#x}>; }};
                hash-2 {{ algo = "sha256"; value = [{hashlib.sha256(data).digest().hex(' ')}]; }};
            }};
        """)
    src = "/dts-v1/; / { images { " + "".join(nodes) + " }; };"
    tree = subprocess.check_output(["dtc", "-I", "dts", "-O", "dtb"], input=src.encode())
    return tree + b"\x00" * (-len(tree) % 4) + extra


class GenericVerification(unittest.TestCase):
    profile = "mediatek_mt7986a-rfb-nand"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)

    def test_compatibility_uses_signed_aliases(self):
        ids = ["mediatek,mt7986a-rfb-snand"]
        release = SimpleNamespace(version="25.12.3", profiles={
            "version_code": "r1", "profiles": {self.profile: {"supported_devices": ids}}})
        meta = {"version": {"dist": "ImmortalWrt", "version": release.version, "revision": "r1",
                            "target": "mediatek/filogic", "board": self.profile},
                "compat_version": "1.0", "supported_devices": ids}
        verify.verify_metadata(meta, self.profile, release)
        meta.update(compat_version="1.2", supported_devices=["upgrade warning"], new_supported_devices=ids)
        verify.verify_metadata(meta, self.profile, release)
        meta["new_supported_devices"] = ids + ["other,router"]
        with self.assertRaises(ValueError):
            verify.verify_metadata(meta, self.profile, release)
        del meta["new_supported_devices"]
        with self.assertRaises(ValueError):
            verify.verify_metadata(meta, self.profile, release)

    def test_external_fit_relative_offsets(self):
        image = self.tmp / "test.itb"
        data = sample_fit(external=True)
        image.write_bytes(data)
        required = {"fdt-1", "fdt-extra", "kernel-1", "rootfs-1"}
        parts = verify.fit(image, required, lambda _: None)
        self.assertEqual(parts["rootfs-1"], b"hsqs")
        for corrupted in (data[:-1], data.replace(b"overlay", b"changed")):
            image.write_bytes(corrupted)
            with self.assertRaises(ValueError):
                verify.fit(image, required, lambda _: None)

    def get_root(self, image, limits=None):
        return verify.bin_root(image, self.profile, self.tmp, limits or {}, self.tmp, lambda _: None)

    def test_raw_bin(self):
        image = self.tmp / "test.bin"
        kernel = sample_fit()
        (self.tmp / f"{self.profile}-kernel.bin").write_bytes(kernel)
        image.write_bytes(kernel.ljust(128 * 1024, b"\xff") + b"hsqs")
        self.assertEqual(self.get_root(image), b"hsqs")
        with self.assertRaises(ValueError):
            self.get_root(image, {"kernel": len(kernel) - 1})
        image.write_bytes(verify.FDT_MAGIC + b"wrong")
        with self.assertRaises(ValueError):
            self.get_root(image)

    def test_tar_bin(self):
        image = self.tmp / "test.bin"
        kernel = sample_fit()
        (self.tmp / f"{self.profile}-kernel.bin").write_bytes(kernel)
        for board in (self.profile, self.profile + "-other"):
            with tarfile.open(image, "w") as archive:
                for name, data in (("CONTROL", f"BOARD={board}\n".encode()),
                                   ("kernel", kernel), ("root", b"hsqs")):
                    entry = tarfile.TarInfo(f"sysupgrade-{self.profile}/{name}")
                    entry.size = len(data)
                    archive.addfile(entry, io.BytesIO(data))
            if board == self.profile:
                self.assertEqual(self.get_root(image), b"hsqs")
            else:
                with self.assertRaises(ValueError):
                    self.get_root(image)
        image.write_bytes(b"unrecognized")
        with self.assertRaises(ValueError):
            self.get_root(image)
