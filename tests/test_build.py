"""Regression tests for editable inputs, provenance and independent update channels."""
import base64
from pathlib import Path
import sys
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import downloads
import lucky
import packages as pk
import verify


class Packages(unittest.TestCase):
    def test_presets(self):
        self.assertEqual(len(set(pk.USB)), 26)
        for device in pk.PROFILES:
            tr = device == "tr3000"
            add, remove = pk.tokens(pk.preset(device), True, "off", tr, device)
            self.assertFalse(remove)
            self.assertTrue(set(pk.MAOFAN) <= add)
            self.assertTrue(set(lucky.NAMES).isdisjoint(add))
            self.assertIn(pk.ET, add)
            self.assertEqual(set(pk.USB) <= add, tr)
            self.assertEqual("luci-app-openclash" in add, tr)
            self.assertEqual("luci-proto-gre" in add, not tr)

    def test_language_and_removal(self):
        lang = "luci-i18n-ttyd-zh-cn"
        add, exclude = pk.tokens("luci-app-ttyd " + pk.ET, False, "off", False, "rax3000m")
        pk.languages(add, exclude, {lang})
        self.assertIn(lang, add)
        self.assertIn(pk.ET_ZH, add)
        add, exclude = pk.tokens("luci-app-ttyd -" + lang, False, "off", False, "rax3000m")
        pk.languages(add, exclude, {lang})
        self.assertNotIn(lang, add)
        for device in pk.PROFILES:
            add, exclude = pk.tokens(pk.preset(device).replace("luci-app-ttyd", ""), True, "off", False, device)
            pk.languages(add, exclude, {lang})
            self.assertNotIn(lang, add)

    def test_empty_and_negative(self):
        self.assertEqual(pk.tokens("", False, "off", False, "rax3000m"), (set(), set()))
        pos, neg = pk.tokens("-dnsmasq-full dnsmasq", False, "stable", False, "rax3000m")
        self.assertTrue(set(lucky.NAMES) <= pos)
        self.assertEqual(neg, {"dnsmasq-full"})

    def test_reject_invalid_tokens(self):
        for text in ("$(id)", ";pwd", "foo/bar", "a.apk", "--force", "x=y", "a -a", "-kernel",
                     "kmod-input-gpio-keys", "luci-app-maofan", "lucky", "easytier-noweb", "-kmod-usb3"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                pk.tokens(text, False, "off", True, "tr3000")

    def test_lucky(self):
        html = "".join(f'<a href="./{v}/">download</a>' for v in (
            "v3.8.1", "v3.7.1", "v3.10.0beta", "v3.9.2beta", "v3.10.0beta2", "v3.10.0beta11",
            "v3.11.1rc", "../v5.0.0", "https://example.org/v4.0.0"))
        self.assertEqual(lucky.latest(html, "stable"), "v3.8.1")
        self.assertEqual(lucky.latest(html, "beta"), "v3.10.0beta11")
        with self.assertRaises(ValueError):
            lucky.latest('<a href="v3.8.1/">stable</a>', "beta")

    def test_package_list(self):
        self.assertEqual(verify.manifest("abc - 1.9-r1\n"), {"abc": "1.9-r1"})
        for text in ("abc", "x - 1\nx - 2\n", ""):
            with self.assertRaises(ValueError):
                verify.manifest(text)

    def test_release_signatures(self):
        # Synthetic usign Ed packet. No repository, network or key files needed.
        signer = Ed25519PrivateKey.generate()
        header = b"Ed12345678"
        key = header + signer.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        message = b"test manifest\n"
        signature = b"untrusted comment: fixture\n" + base64.b64encode(header + signer.sign(message))
        with patch.object(downloads, "KEY") as pub:
            pub.read_bytes.return_value = b"untrusted comment: fixture\n" + base64.b64encode(key)
            downloads.verify_usign(message, signature)
            with self.assertRaises(ValueError):
                downloads.verify_usign(message + b"changed", signature)
            with self.assertRaises(ValueError):
                downloads.verify_usign(message, signature[:-4])
