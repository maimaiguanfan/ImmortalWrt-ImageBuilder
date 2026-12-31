"""No network, SDK or Image Builder required."""
import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from scripts import addons


def archive(files, commit=""):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz", pax_headers={"comment": commit}) as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            if isinstance(data, str):
                info.type = tarfile.SYMTYPE
                info.linkname = data
                tar.addfile(info)
            else:
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    return stream.getvalue()


class Addons(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)

    def test_disabled(self):
        with patch.object(addons, "_read", side_effect=AssertionError):
            self.assertEqual({}, addons.prepare(None, self.temp, self.temp, self.temp,
                                               maofan=False, easytier=False, chinese=False))

    def test_cache_validation(self):
        data = b"trusted"
        digest = addons._sha(data)
        (self.temp / digest).write_bytes(b"bad cache entry")
        with patch.object(addons, "_read", return_value=b"bad download"):
            with self.assertRaises(ValueError):
                addons._checked(self.temp, "url", digest)
        with patch.object(addons, "_read", return_value=data) as read:
            self.assertEqual(data, addons._checked(self.temp, "url", digest))
            self.assertEqual(data, addons._checked(self.temp, "url", digest))
            read.assert_called_once()

    def test_maofan_asset_must_match_both_digests(self):
        name = "luci-app-maofan_1.3.6-r1_all.ipk"
        checksums = f"{'0' * 64}  {name}\n".encode()
        release = {"tag_name": "v1.3.6", "published_at": "2026-12-30T00:00:00Z", "assets": [
            {"name": name, "digest": "sha256:" + "a" * 64},
            {"name": "SHA256SUMS.txt", "digest": "sha256:" + addons._sha(checksums)},
        ]}
        with patch.object(addons, "_read", side_effect=[json.dumps(release), checksums]), \
                self.assertRaisesRegex(ValueError, "Conflicting SHA256"):
            addons.prepare(None, self.temp, self.temp, self.temp,
                           maofan=True, easytier=False, chinese=False)

    def test_maofan_packages_independently_versioned_stun(self):
        stun = b"\x7fELF\x02\x01" + bytes(12) + b"\xb7\x001.3.1\0"
        assets = {"maofan-stun-linux-arm64": stun, "maofan-screen_1.3.6-r1_aarch64.ipk": b"unused"}
        ipks = ("luci-app-maofan", "luci-theme-maofan", "maofan-data")
        for name in ipks:
            control = (f"Package: {name}\nVersion: 1.3.6-r1\nArchitecture: all\n"
                       "License: Apache-2.0\nDepends: luci-base\n")
            assets[f"{name}_1.3.6-r1_all.ipk"] = archive({
                "control.tar.gz": archive({"control": control.encode()}),
                "data.tar.gz": archive({"usr/share/maofan/file": b"ok"}),
            })
        assets["SHA256SUMS.txt"] = "".join(f"{addons._sha(v)}  {k}\n" for k, v in assets.items()).encode()
        release = {"tag_name": "v1.3.6", "published_at": "2026-12-30T00:00:00Z", "assets": [
            {"name": k, "digest": "sha256:" + addons._sha(v)} for k, v in assets.items()
        ]}
        for payload in assets.values():
            (self.temp / addons._sha(payload)).write_bytes(payload)
        raw = f"https://raw.githubusercontent.com/{addons.MAOFAN}/v1.3.6"
        responses = {
            f"https://api.github.com/repos/{addons.MAOFAN}/releases/latest": json.dumps(release).encode(),
            f"{raw}/LICENSE": b"license", f"{raw}/NOTICE": b"notice",
            f"{raw}/packages/maofan-stun/Makefile":
                b"PKG_NAME:=maofan-stun\nPKG_VERSION:=1.3.1\nPKG_RELEASE:=1\n",
        }
        with patch.object(addons, "_read", side_effect=responses.__getitem__), \
                patch.object(addons, "_package") as pack:
            sources = addons.prepare(None, self.temp, self.temp, self.temp,
                                     maofan=True, easytier=False, chinese=False)["maofan"]
        self.assertEqual(sources["version"], "1.3.6-r1")
        self.assertEqual(sources["stun_version"], "1.3.1-r1")
        self.assertEqual(len(sources["assets"]), 4)
        self.assertEqual([call.args[3:5] for call in pack.call_args_list],
                         [(name, "1.3.6-r1") for name in ipks] + [("maofan-stun", "1.3.1-r1")])
        self.assertEqual(pack.call_args.args[7], {"usr/libexec/maofan-stun": stun})

    def test_maofan_stun_version_must_match_the_binary(self):
        makefile = "PKG_NAME:=maofan-stun\nPKG_VERSION:=2.0.0\nPKG_RELEASE:=3\n"
        binary = b"\0" + b"2.0.0\0"
        self.assertEqual(addons._stun_version(makefile, binary), "2.0.0-r3")
        with self.assertRaisesRegex(ValueError, "versions differ"):
            addons._stun_version(makefile, b"\0v2.0.0\0")
        for bad in (makefile + "PKG_RELEASE:=4", makefile.replace(":=3", ":=$(shell false)"),
                    makefile.replace("maofan-stun", "maofan-screen")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                addons._stun_version(bad, binary)

    def test_tar_validation(self):
        for member in ({"/etc/config": b""}, {"./usr/../x": b""}, {"usr/x": "/etc"},
                       {"./etc//init.d/test": b""}):
            with self.subTest(member=member), self.assertRaises(ValueError):
                addons._untar(archive(member))
        with self.assertRaises(ValueError):
            addons._untar(archive({"version.mk": b"..."}, "one"), "other")
        files = {"test/po/zh-cn": "./zh_Hans", "test/po/zh_Hans/a.po": b"ok"}
        self.assertEqual(addons._untar(archive(files, "one"), "one"), {"test/po/zh_Hans/a.po": b"ok"})

    def test_no_target_code_during_host_build(self):
        target = b"#!/bin/sh /etc/rc.common\nSTART=99\nSTOP=11\nexit 91\n"
        init = self.temp / "init"
        init.write_bytes(addons._init(target))
        cmd = ['sh', '-c', '. "$1"; echo "$START/$STOP"', 'test', init]
        self.assertEqual(subprocess.check_output(cmd, env={"IPKG_INSTROOT": "/tmp"}), b"99/11\n")
        hooks = {"postinst": "exit 92", "prerm": "exit 93"}
        for hook in addons._scripts("test", hooks).values():
            subprocess.run(["sh", "-c", hook], env={"IPKG_INSTROOT": "/tmp"}, check=True)
        with self.assertRaises(ValueError):
            addons._init(b"#!/bin/sh /etc/rc.common\nSTART=invalid")

    def test_easytier_source_pinned_and_frontend_only(self):
        sha = "a" * 40
        commit = {"sha": sha, "commit": {"committer": {"date": "2026-01-01T00:00:00Z"}}}
        top = f"luci-app-easytier-{sha}/"
        app = top + "luci-app-easytier/"
        definitions = "".join(f"define Package/$(PKG_NAME)/{key}\nbody\nendef\n"
                              for key in ("postinst", "prerm", "conffiles"))
        src = {
            top + "version.mk": b"EASYTIER_VERSION=2.7.0\n",
            top + "LICENSE": b"license",
            top + "easytier/core": b"do not ship",
            app + "Makefile": ("LUCI_DEPENDS:=+kmod-tun +luci-compat\n" + definitions).encode(),
            app + "root/etc/init.d/easytier": b"service",
            app + "root/usr/share/rpcd/acl.d/luci-app-easytier.json": b"{}",
            app + "luasrc/controller/easytier.lua": b"-- frontend",
        }
        with patch.object(addons, "_read", side_effect=[json.dumps(commit), archive(src, sha)]) as read, \
                patch.object(addons, "_package") as pack:
            metadata = addons._easytier(None, self.temp, self.temp, self.temp, False)
        self.assertTrue(read.call_args.args[0].endswith(sha))
        self.assertEqual(metadata["version"], "2.7.0-r1767225600")
        pack.assert_called_once()
        self.assertNotIn(b"do not ship", pack.call_args.args[7].values())
        self.assertIn("luci-lua-runtime", pack.call_args.args[8])
