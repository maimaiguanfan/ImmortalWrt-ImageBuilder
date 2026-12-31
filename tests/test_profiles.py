"""Custom dispatch/CLI parity and exact device selection from release metadata."""
from contextlib import redirect_stderr
import io
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build
import packages as pk
import profiles


class CustomProfiles(unittest.TestCase):
    def cli(self, *args):
        with patch.object(sys, "argv", ["build.py", *args]), redirect_stderr(io.StringIO()):
            return build.arguments()

    def test_defaults_and_overrides(self):
        tr = self.cli("tr3000")
        custom = self.cli("custom", "--profile", " glinet_gl-mt3000 ")
        self.assertEqual(custom.profile, "glinet_gl-mt3000")
        self.assertEqual(custom.packages, pk.preset("tr3000"))
        for name in ("version", "packages", "maofan", "lucky"):
            self.assertEqual(getattr(custom, name), getattr(tr, name))
        self.assertTrue(tr.usb)
        self.assertFalse(custom.usb)
        explicit = self.cli("custom", "--profile=foo_bar", "--usb", "--packages=", "--no-maofan")
        self.assertTrue(explicit.usb)
        self.assertEqual(explicit.packages, "")
        self.assertFalse(explicit.maofan)

    def test_dispatch_inputs(self):
        def fields(name):
            text = (ROOT / ".github/workflows" / (name + ".yml")).read_text()
            fields = text.split("    inputs:\n", 1)[1].split("\npermissions:", 1)[0]
            return dict(re.findall(r"^      (\w+):\n((?:        .+\n)+)", fields, re.M))

        tr = fields("tr3000")
        custom = fields("custom")
        field = custom.pop("profile")
        self.assertIn("required: true", field)
        self.assertIn("docs/filogic-profiles.md", field)
        self.assertIn("glinet_gl-mt3000", field)
        self.assertIn("default: true", tr.pop("usb"))
        self.assertIn("default: false", custom.pop("usb"))
        self.assertEqual(set(custom), {"version", "packages", "maofan", "lucky"})
        self.assertEqual(custom, tr)

    def test_no_layout_override_or_implicit_device(self):
        for args in (["custom"], ["custom", "--profile="], ["custom", "--profile=a_b", "--ram=1024"],
                     ["custom", "--profile=cmcc_rax3000m", "--nmbm=default"],
                     ["tr3000", "--profile=foo_bar"], ["rax3000m", "--profile=foo_bar"]):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.cli(*args)
        for invalid in ("", "../foo", "$(make)", "a b", "a;b", "foo,bar", "a*b", "-bad", "a\nb"):
            with self.subTest(profile=invalid), self.assertRaises(ValueError):
                profiles.profile_id(invalid)

    def test_exact_supported_profile_only(self):
        data = {"version_number": "25.12.3", "version_code": "r-test", "profiles": {}}
        for suffix, ext in [("stock", "bin"), ("ubootmod", "itb")]:
            key = "foo_model-" + suffix
            data["profiles"][key] = {
                "images": [{"name": f"wrt-{key}-squashfs-sysupgrade.{ext}", "type": "sysupgrade",
                            "filesystem": "squashfs"}],
                "titles": [{"vendor": "Foo", "model": "Model", "variant": suffix}],
            }
            self.assertEqual(profiles.select(data, key), ext)
        data["profiles"]["foo_model-stock"]["file_size_limits"] = {"image": 15794176}
        guide = profiles.table(data)
        self.assertIn("`foo_model-stock` | `.bin` | 15.0625 |", guide)
        self.assertIn("`foo_model-ubootmod` | `.itb` | — |", guide)
        with self.assertRaisesRegex(ValueError, "相近名称"):
            profiles.select(data, "foo_model")
        images = data["profiles"]["foo_model-stock"]["images"]
        images.append(dict(images[0]))
        with self.assertRaises(ValueError):
            profiles.select(data, "foo_model-stock")
        images[0]["type"] = "factory"
        images[1]["filesystem"] = "ext4"
        with self.assertRaises(ValueError):
            profiles.select(data, "foo_model-stock")
        guide = profiles.table(data)
        self.assertNotIn("foo_model-stock", guide)
        self.assertIn("foo_model-ubootmod", guide)
