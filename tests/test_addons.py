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
