"""Select an exact, signed Filogic sysupgrade profile or generate the lookup table."""
import argparse
from difflib import get_close_matches
from pathlib import Path
import re

from downloads import MIRRORS, ROOT, TARGET, VERSIONS, Release, require


def profile_id(value):
    # This string reaches make, file matching and artifact names. No globs or wildcards.
    value = value.strip()
    require(re.fullmatch(r"[a-z0-9][a-z0-9_.+-]{0,126}", value),
            "请填写完整的 Filogic Profile，例如 glinet_gl-mt3000。参见 docs/filogic-profiles.md")
    return value


def extension(profile, entry):
    suffixes = [ext for image in entry["images"]
                if image["type"] == "sysupgrade" and image.get("filesystem") == "squashfs"
                for ext in ("bin", "itb")
                if image["name"].endswith(f"-{profile}-squashfs-sysupgrade.{ext}")]
    return suffixes[0] if len(suffixes) == 1 else None


def select(data, profile):
    profile = profile_id(profile)
    entries = data["profiles"]
    if profile not in entries:
        available = [name for name, entry in entries.items() if extension(name, entry)]
        near = get_close_matches(profile, available, n=5, cutoff=0.5)
        hint = "。相近名称请核对 " + "、".join(near) if near else ""
        raise ValueError(f"{data['version_number']} {TARGET} 未收录 {profile}{hint}。"
                         "请核对 docs/filogic-profiles.md 和所选版本的 profiles.json")
    ext = extension(profile, entries[profile])
    require(ext, f"{profile} 在所选版本中没有唯一的 SquashFS sysupgrade.bin 或 .itb")
    return ext


def table(data):
    version = data["version_number"]
    url = f"{MIRRORS[0]}/releases/{version}/targets/{TARGET}/profiles.json"
    rows = []
    for profile, entry in sorted(data["profiles"].items()):
        ext = extension(profile, entry)
        if not ext:
            continue
        labels = [" ".join(t[k] for k in ("vendor", "model", "variant") if t.get(k))
                  for t in entry["titles"]]
        title = " / ".join(labels).replace("|", "\\|")
        limit = entry.get("file_size_limits", {}).get("image")
        size = f"{limit / 2**20:g}" if limit else "—"
        rows.append(f"| {title} | `{profile}` | `.{ext}` | {size} |")
    return "\n".join([
        "# MediaTek Filogic 型号对照表", "",
        f"来自 [ImmortalWrt {version} {data['version_code']}]({url})，列出 {len(rows)} 个"
        "提供 SquashFS 升级镜像的 Profile。清单随版本变化，构建时会重新核对所选版本。", "",
        "按 Ctrl+F 或 ⌘F 搜索型号，确认硬件修订、闪存规格和引导布局，"
        "复制第二列到自定义工作流的 `profile`。同名机型请保留完整后缀。"
        "例如 GL.iNet GL-MT3000 填 `glinet_gl-mt3000`。", "",
        "镜像上限取自该版本 `profiles.json` 的 `file_size_limits.image`，与闪存总容量不同。"
        "破折号表示官方清单未列出该值。小容量设备建议先清空 `packages`、关闭 Maofan，再按需加包。"
        "[返回填写说明](../README.md#custom-profile)", "",
        "| 设备及变体 | Profile | 升级镜像 | 镜像上限（MiB） |",
        "| --- | --- | --- | ---: |", *rows, ""
    ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=VERSIONS, default="25.12-SNAPSHOT")
    parser.add_argument("--cached-feeds", action="store_true")
    parser.add_argument("--output", type=Path, help="写入 Markdown 对照表")
    args = parser.parse_args()
    release = Release(args.version, ROOT / ".cache/downloads", args.cached_feeds)
    result = table(release.metadata())
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result)
    else:
        print(result, end="")
