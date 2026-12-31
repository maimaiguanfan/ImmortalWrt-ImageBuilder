"""Run the workflow argument step with a capture stub, without network access."""

from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import textwrap
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build
from layout import Layout, MODIFIED
import split_image


def cli(*args):
    with patch.object(sys, "argv", ["build.py", *args]), redirect_stderr(io.StringIO()):
        return build.arguments()


def hardware(args):
    return Layout(args.ram, args.ubi_size, args.nmbm, args.nmbm_params, args.volume_layout)


class RaxWorkflow(unittest.TestCase):
    def dispatch(self, **inputs):
        workflows = ROOT / ".github/workflows"
        form = (workflows / "rax3000m.yml").read_text()
        step = (workflows / "build.yml").read_text().split("        id: build\n", 1)[1]
        env = dict(os.environ, DEVICE="rax3000m", PROFILE="", PACKAGE_TEXT="bash curl")
        for key, name in re.findall(r"^          (\w+): \$\{\{ inputs\.(\w+) \}\}", step, re.M):
            if key in ("DEVICE", "PROFILE", "PACKAGE_TEXT"):
                continue
            block = form.split(f"      {name}:\n", 1)[1]
            env[key] = inputs.get(name, block.split("        default: ", 1)[1].splitlines()[0].strip('"'))
        commands = textwrap.dedent(step.split("        run: |\n", 1)[1].split("\n          (\n", 1)[0])
        with TemporaryDirectory() as temp:
            stub = Path(temp) / "scripts/build.py"
            stub.parent.mkdir()
            stub.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n")
            argv = subprocess.check_output(["bash", "-ec", commands], env=env, cwd=temp, text=True)
        return cli(*json.loads(argv))

    def test_off_ignores_prefilled_and_edited_values(self):
        args = self.dispatch(ubi_size="invalid", nmbm_params="invalid", volume_layout="split")
        self.assertFalse(args.modified)
        self.assertEqual(hardware(args).tag, "stock")
        self.assertEqual(hardware(args).fields, hardware(cli("rax3000m")).fields)
        self.assertIn("sysupgrade.itb", hardware(args).report)

    def test_switch_uses_same_preset_as_cli(self):
        args = self.dispatch(modified="true")
        local = cli("rax3000m", "--modified")
        self.assertTrue(args.modified)
        self.assertEqual(args.version, local.version)
        self.assertEqual(hardware(args).fields, hardware(local).fields)
        self.assertEqual(args.packages, "bash curl")
        self.assertEqual(args.packages, self.dispatch().packages)
        self.assertEqual({k: getattr(local, k) for k in MODIFIED}, MODIFIED)

    def test_custom_fit_ignores_unused_mapping_params(self):
        args = self.dispatch(modified="true", ram="1024", volume_layout="fit",
                             ubi_size="230MiB", nmbm="raw", nmbm_params="unused")
        self.assertEqual(hardware(args).tag, "1024m-ubie600000-raw")
        self.assertEqual(args.nmbm_params, "")
        self.assertEqual(hardware(cli("rax3000m", "--ram=1024")).volume_layout, "fit")

    def test_known_split_tag_and_different_layouts(self):
        args = self.dispatch(modified="true", ram="1024", volume_layout="split",
                             ubi_size="1ea00000", nmbm="custom", nmbm_params="blocks=64,ratio=1")
        layout = hardware(args)
        self.assertEqual(layout.tag, "512rom-490m-nmbm")
        self.assertIn("sysupgrade.bin", layout.report)
        self.assertIn("IMAGE_SIZE := 501760k", split_image.recipe(layout))
        for key, value in (("ram", "512"), ("volume_layout", "fit"), ("ubi_size", "230MiB"),
                           ("nmbm_params", "1,128")):
            with patch.object(args, key, value):
                self.assertNotEqual(hardware(args).tag, layout.tag)
        with self.assertRaises(ValueError):
            layout.prepare(Path("nonexistent"))
        with self.assertRaises(ValueError):
            Layout(volume_layout="unsupported")

    def test_other_devices_cannot_use_rax_overrides(self):
        for command in (["tr3000"], ["custom", "--profile=cmcc_rax3000m"]):
            for flag in ("--modified", "--volume-layout=split"):
                with self.assertRaises(SystemExit):
                    cli(*command, flag)
