"""RAX3000M split UBI: adapt the selected release's own upgrade and env scripts."""

import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


PLATFORM = Path("lib/upgrade/platform.sh")
ENVTOOLS = Path("etc/uci-defaults/30_uboot-envtools")
NETWORK = Path("etc/board.d/02_network")
STOCK_CASE = "cmcc,rax3000m|\\\n"
RAMFS = "RAMFS_COPY_BIN='fitblk fit_check_sign jsonfilter mktemp'"

# nand_do_platform_check also accepts a raw FIT, a UBI dump or a tar containing
# only CONTROL. Require the canonical sysupgrade-tar and validate its inner FIT.
GUARD = r'''rax3000m_check_kernel() (
	local kernel
	kernel="$(mktemp /tmp/rax3000m-fit.XXXXXX)" || exit 1
	trap 'rm -f "$kernel"' EXIT
	tar xOf "$1" "$2" > "$kernel" && fit_check_sign -f "$kernel" >/dev/null
)

rax3000m_check_split() {
	local dt=/sys/firmware/devicetree/base mtd=/sys/class/mtd/mtd4 ubi=/sys/class/ubi/ubi0
	local spi="$dt/soc/spi@1100a000/spi_nand@0" prop active
	local dir=sysupgrade-cmcc_rax3000m members meta
	active="$(
		for prop in "$spi"/mediatek,bmt* "$spi"/mediatek,bbt* "$spi"/mediatek,nmbm* "$spi"/mediatek,empty-page-ecc*; do
			[ -e "$prop" ] || continue
			printf '%s=' "${prop##*/}"
			hexdump -v -e '1/1 "%02x"' "$prop"
			echo
		done | LC_ALL=C sort
	)" || return 74
	[ -d "$spi" ] &&
	[ "$active" = '@MAPPING@' ] &&
	[ "$(hexdump -v -e '1/1 "%02x"' "$dt/memory@40000000/reg")" = '@MEMORY@' ] &&
	[ "$(cat "$mtd/name")" = ubi ] &&
	[ "$(cat "$mtd/offset")" = "$((0x580000))" ] &&
	[ "$(cat "$mtd/size")" = '@SIZE@' ] &&
	[ "$(cat "$ubi/mtd_num")" = 4 ] &&
	[ "$(cat "$ubi/ro_mode")" = 0 ] &&
	[ "$(cat "${ubi}_0/name")" = kernel ] &&
	[ "$(cat "${ubi}_1/name")" = rootfs ] &&
	[ "$(cat "${ubi}_2/name")" = rootfs_data ] || {
		echo "Active RAM, NAND mapping or UBI volumes do not match @TAG@." >&2
		return 74
	}

	members="$(tar tf "$1" 2>/dev/null)" &&
	[ "$members" = "$dir/
$dir/CONTROL
$dir/kernel
$dir/root" ] &&
	[ "$(tar xOf "$1" "$dir/CONTROL")" = BOARD=cmcc_rax3000m ] &&
	[ "$(identify_tar "$1" cat "$dir/root")" = squashfs ] &&
	meta="$(fwtool -q -i - "$1")" &&
	[ "$(jsonfilter -s "$meta" -e '@.supported_devices[0]')" = cmcc,rax3000m ] &&
	rax3000m_check_kernel "$1" "$dir/kernel" || {
		echo "Expected RAX3000M sysupgrade tar with FIT kernel and SquashFS root." >&2
		return 74
	}
	[ "$(jsonfilter -s "$meta" -e '@.rax3000m_layout')" = '@TAG@' ] && return 0
	echo "Expected RAX3000M layout @TAG@." >&2
	return 74
}

'''

# The same guard must run after pivot_root, even on a forced upgrade.
UPGRADE_CASE = r'''	cmcc,rax3000m)
		rax3000m_check_split "$1" || { nand_do_upgrade_failed; return 1; }
		CI_UBIPART=ubi
		CI_KERNPART=kernel
		CI_ROOTPART=rootfs
		CI_SKIP_KERNEL_MTD=1
		# Keep volume IDs 0 and 1 reserved for kernel and rootfs.
		UPGRADE_OPT_ADD_PROVISIONING=0
		nand_do_upgrade "$1"
		;;
'''
CHECK_CASE = r'''	cmcc,rax3000m)
		rax3000m_check_split "$1"
		return $?
		;;
'''
ENV_CASE = r'''cmcc,rax3000m)
	ubootenv_add_uci_config "/dev/mtd1" "0x0" "0x80000" "0x20000"
	;;
'''


def _guard(layout):
    if not layout.split or not re.fullmatch(r"[a-z0-9_.-]+", layout.tag):
        raise ValueError("需要有效的 RAX3000M 分卷布局标记")
    properties = []
    for name, cells in sorted(layout.mapping.items()):
        if not re.fullmatch(r"mediatek,[a-z0-9-]+", name):
            raise ValueError("无效的 NAND 映射属性")
        properties.append(name + "=" + "".join(cell.to_bytes(4, "big").hex() for cell in cells))
    memory = (0x40000000).to_bytes(8, "big") + (layout.ram << 20).to_bytes(8, "big")
    return (GUARD.replace("@TAG@", layout.tag)
            .replace("@SIZE@", str(int(layout.size))).replace("@MEMORY@", memory.hex())
            .replace("@MAPPING@", "\n".join(properties)))


def _replace(text, needle, replacement, count=1):
    if text.count(needle) != count:
        raise ValueError(f"上游 Filogic 脚本结构变化，请核对 {needle!r}")
    return text.replace(needle, replacement)


def _platform(original, layout):
    script = _replace(original, "\t" + STOCK_CASE, "", 3)
    script = _replace(script, "RAMFS_COPY_BIN='fitblk fit_check_sign'", RAMFS)
    start = 'platform_do_upgrade() {\n\tlocal board=$(board_name)\n\n\tcase "$board" in\n'
    script = _replace(script, start, _guard(layout) + start + UPGRADE_CASE)
    start = '\t[ "$#" -gt 1 ] && return 1\n\n\tcase "$board" in\n'
    return _replace(script, start, start + CHECK_CASE)


def _envtools(original):
    script = _replace(original, STOCK_CASE, "")
    start = 'case "$board" in\n'
    return _replace(script, start, start + ENV_CASE)


def prepare(ib: Path, files: Path, layout):
    """Run after package resolution, using only the verified official feed cache."""
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run([
            ib / "staging_dir/host/bin/apk", "--usermode", "--root", root,
            "--arch", "aarch64_cortex-a53", "--no-cache", "--no-network",
            "--no-scripts", "--no-logfile", "--keys-dir", ib / "keys",
            "--repositories-file", ib / "repositories",
            "--initdb", "add", "-q", "base-files", "uboot-envtools", "fit-check-sign",
        ], check=True)
        (root / PLATFORM).write_text(_platform((root / PLATFORM).read_text(), layout))
        (root / ENVTOOLS).write_text(_envtools((root / ENVTOOLS).read_text()))
        verify(root, layout)
        for path in (PLATFORM, ENVTOOLS):
            dest = files / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes((root / path).read_bytes())
            dest.chmod(0o644)


def verify(root: Path, layout) -> str:
    """Verify the final SquashFS runtime and the unmodified DSA board setup."""
    for path in (PLATFORM, ENVTOOLS, NETWORK):
        subprocess.run(["sh", "-n", root / path], check=True)
    for path, blocks in ((PLATFORM, (_guard(layout), CHECK_CASE, UPGRADE_CASE, RAMFS)),
                         (ENVTOOLS, (ENV_CASE,))):
        script = (root / path).read_text()
        if STOCK_CASE in script or any(script.count(block) != 1 for block in blocks):
            raise ValueError(f"RAX3000M 分卷适配缺失或冲突，检查 {path}")
    network = (root / NETWORK).read_text().split(STOCK_CASE)
    setup = 'ucidef_set_interfaces_lan_wan "lan1 lan2 lan3" eth1'
    if len(network) != 2 or setup not in network[1].split(";;", 1)[0]:
        raise ValueError("RAX3000M LAN/WAN 端口配置异常")
    # These must survive the sysupgrade pivot, alongside our RAMFS_COPY_BIN.
    tools = (root / "lib/upgrade/stage2").read_text().split()
    for tool in ("hexdump", "cat", "tar", "sort", "/usr/bin/fwtool", "$RAMFS_COPY_BIN"):
        if tool not in tools:
            raise ValueError(f"升级临时系统缺少 {tool}")
    for binary in ("usr/bin/fwtool", "usr/bin/jsonfilter", "usr/bin/hexdump",
                   "usr/bin/fit_check_sign", "bin/mktemp", "usr/sbin/ubimkvol"):
        if not (root / binary).is_file():
            raise ValueError(f"缺少升级工具 {binary}")
    return (f"RAX3000M {layout.tag} split UBI checks, /dev/mtd1 0x0 0x80000 0x20000, "
            "LAN lan1/lan2/lan3 and WAN eth1 OK")
