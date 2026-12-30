#!/bin/sh
# 在当前正常启动的路由器上运行，或从电脑执行 ssh root@路由器 'sh -s' < detect-hardware.sh
# 仅读取 Linux 的设备树、sysfs、挂载状态及内核日志。不会读写裸闪存。
set -eu
export LC_ALL=C
root=''
dt="$root/sys/firmware/devicetree/base"
mtd="$root/sys/class/mtd"
ubi="$root/sys/class/ubi"

stop() {
    printf '无法生成可靠的打包参数，%s\n' "$1" >&2
    exit 1
}
attr() {
    cat "$1" 2>/dev/null || printf Unknown
}
dt_string() {
    tr -d '\000' < "$1"
}
# 设备树中的 cell 是大端 32 位整数。OpenWrt 默认提供 hexdump。
cells() {
    if command -v hexdump >/dev/null; then
        hexdump -v -e '1/1 "%u\n"' "$1"
    else
        od -An -v -tu1 "$1"
    fi | awk '{
        for (i = 1; i <= NF; i++) {
            v = v * 256 + $i
            if (++n % 4 == 0) { printf "%.0f\n", v; v = 0 }
        }
    } END { if (!n || n % 4) print "Unknown" }'
}
bounded() {
    case "$1" in ''|*[!0-9]*) return 1 ;; esac
    [ "$1" -ge "$2" ] && [ "$1" -le "$3" ]
}

board=$(attr "$root/tmp/sysinfo/board_name")
mem=$(awk '/^MemTotal:/ {print $2}' "$root/proc/meminfo")
printf '设备 %s，Linux MemTotal %s KiB\n' "$board" "${mem:-Unknown}"
case "$board" in
    cmcc,rax3000m) ;;
    cudy,tr3000-256mb-v1) echo '请使用 Cudy TR3000 256MB 工作流，无需填写 RAX3000M 硬件参数。'; exit 0 ;;
    *) stop '不支持此设备。' ;;
esac
printf '仅检查当前 Linux。刷机前仍需确认 U-Boot 和恢复环境使用相同的映射方式、分区及 fit 卷。\n'
tr '\000' '\n' < "$dt/compatible" | grep -qx 'cmcc,rax3000m' ||
    stop '运行设备树与 RAX3000M 不匹配。'
ram_cells=$(cells "$dt/memory@40000000/reg" | tr '\n' ' ')
case "$ram_cells" in
    '0 1073741824 0 536870912 ') ram=512 ;;
    '0 1073741824 0 1073741824 ') ram=1024 ;;
    *) stop '设备树内存范围未知。' ;;
esac
bounded "$mem" "$((ram * 896))" "$((ram * 1024))" ||
    stop 'Linux 可用内存与设备树不符，请检查 BL2 和 U-Boot。'

# 通过 rootdisk 的 phandle 确认当前引导的 NAND，不能单凭 mtd 编号判断。
part=''
[ -s "$dt/chosen/rootdisk" ] || stop '设备树缺少 rootdisk。'
for p in "$mtd"/mtd[0-9]*; do
    [ "$(attr "$p/name")" = ubi ] || continue
    [ "$(attr "$p/type")" = nand ] || continue
    vol="$p/of_node/volumes/ubi-volume-fit"
    cmp -s "$dt/chosen/rootdisk" "$vol/phandle" || continue
    [ "$(dt_string "$vol/volname")" = fit ] || continue
    [ -z "$part" ] || stop '发现多个活动 NAND。'
    part=$p
done
[ -n "$part" ] || stop '未找到 rootdisk 指向的 NAND fit 卷，可能是 eMMC 或其他分区布局。'
parts=$(readlink -f "$part/of_node/..")
spi=${parts%/*}
[ "$(dt_string "$spi/compatible")" = spi-nand ] || stop '未确认 SPI NAND。'
[ "$(dt_string "$parts/compatible")" = fixed-partitions ] || stop '分区格式不匹配。'
[ "$(dt_string "$part/of_node/compatible")" = linux,ubi ] || stop '未确认 linux,ubi。'
size=$(attr "$part/size")
offset=$(attr "$part/offset")
page=$(attr "$part/writesize")
erase=$(attr "$part/erasesize")
oob=$(attr "$part/oobsize")
printf '%s  offset=%s size=%s page=%s erase=%s oob=%s，单位均为字节\n' "${part##*/}" "$offset" "$size" "$page" "$erase" "$oob"
printf '坏块 %s，已纠正位错误 %s，ECC 失败 %s\n' "$(attr "$part/bad_blocks")" "$(attr "$part/corrected_bits")" "$(attr "$part/ecc_failures")"
[ "$page/$erase" = 2048/131072 ] || stop '仅支持 2 KiB 页和 128 KiB 擦除块。'
[ "$(attr "$part/ecc_failures")" = 0 ] || stop 'ECC 失败计数异常或缺失。'

log=$(dmesg 2>/dev/null | grep -iv 'command line' | grep -iE 'spi[-_ ]?nand|nmbm|mtk.bmt|signature (not )?found|info table' || :)
chip=$(printf '%s\n' "$log" | sed -n 's/^.*: \(.*\) SPI NAND was found.*$/\1/p')
flash=$(printf '%s\n' "$log" | awk 'tolower($0) ~ /spi[-_ ]?nand.* mib, block size:/ {
    for (i=2; i<=NF; i++) if ($i=="MiB,") print $(i-1)
}')
printf 'SPI NAND 驱动识别为 %s，物理容量 %s MiB\n' "${chip:-Unknown}" "${flash:-Unknown}"
printf '%s\n' "$log" | grep -iE 'nmbm|mtk.bmt|signature (not )?found|info table' || :
case "$flash" in
    128|256|512) ;;
    *) stop '启动日志中的 SPI NAND 容量未知或不受支持，请查阅完整启动日志。' ;;
esac
limit=$((flash * 1048576))
[ "$offset" = "$((0x580000))" ] || stop 'UBI 起点不符。'
bounded "$size" "$((0x7200000))" "$((limit - offset))" || stop 'UBI 长度越界。'
[ "$((size % erase))" = 0 ] || stop 'UBI 长度未对齐。'
printf 'UBI 起点 0x%x，长度 0x%x，结束地址 0x%x（不含）\n' "$offset" "$size" "$((offset + size))"

# 对照相同设备树父节点下的全部分区，拒绝重叠、截断及其他分区方案。
count=0
seen=' '
for p in "$mtd"/mtd[0-9]*; do
    [ -d "$p/of_node" ] || continue
    [ "$(readlink -f "$p/of_node/..")" = "$parts" ] || continue
    name=$(attr "$p/name")
    case "$name" in
        bl2) start=0; len=$((0x100000)) ;;
        u-boot-env) start=$((0x100000)); len=$((0x80000)) ;;
        factory) start=$((0x180000)); len=$((0x200000)) ;;
        fip) start=$((0x380000)); len=$((0x200000)) ;;
        ubi) start=$offset; len=$size ;;
        *) stop "存在额外分区 $name。" ;;
    esac
    case "$seen" in *" $name "*) stop "分区 $name 重复。" ;; esac
    seen="$seen$name "
    [ "$(dt_string "$p/of_node/label")" = "$name" ] || stop "分区 $name 标记不符。"
    [ "$(attr "$p/offset")/$(attr "$p/size")" = "$start/$len" ] ||
        stop "分区 $name 的起点或长度不匹配。"
    [ "$(cells "$p/of_node/reg")" = "$(printf '%s\n%s' "$start" "$len")" ] ||
        stop "设备树与当前 MTD 分区 $name 不一致。"
    count=$((count + 1))
done
[ "$count" = 5 ] || stop '未找到完整的五个固定分区。'

# 设备树属性只表示请求启用 NMBM，驱动挂接失败时仍可能注册原始 MTD。
mode=raw
params=''
for prop in "$spi"/mediatek,bmt* "$spi"/mediatek,bbt* "$spi"/mediatek,nmbm* "$spi"/mediatek,empty-page-ecc*; do
    [ -e "$prop" ] || continue
    [ -e "$spi/mediatek,nmbm" ] || stop "发现不支持的映射属性 ${prop##*/}。"
    case "${prop##*/}" in
        mediatek,nmbm) [ ! -s "$prop" ] || stop 'NMBM 标志格式不符。' ;;
        mediatek,bmt-max-ratio|mediatek,bmt-max-reserved-blocks|mediatek,bmt-remap-range|mediatek,bmt-mtd-overridden-oobsize) mode=custom ;;
        *) stop "存在不支持或冲突的映射属性 ${prop##*/}。" ;;
    esac
done
if [ -e "$spi/mediatek,nmbm" ]; then
    if ! printf '%s\n' "$log" | grep -q 'NMBM has been successfully attached' ||
        printf '%s\n' "$log" | grep -qiE 'Signature not found|NMBM configuration mismatch|not creating NMBM|NMBM has been successfully created'; then
        stop '设备树声明了 NMBM，但日志无法确认已有映射表成功挂接。'
    fi
    [ "$((offset + size + 4 * erase))" -le "$limit" ] || stop 'NMBM 管理空间不足。'
    if [ "$mode" = custom ]; then
        ratio=1
        blocks=256
        [ ! -e "$spi/mediatek,bmt-max-ratio" ] || ratio=$(cells "$spi/mediatek,bmt-max-ratio")
        [ ! -e "$spi/mediatek,bmt-max-reserved-blocks" ] || blocks=$(cells "$spi/mediatek,bmt-max-reserved-blocks")
        bounded "$ratio" 1 15 || stop 'NMBM ratio 超出支持范围。'
        bounded "$blocks" 1 "$((limit / erase))" || stop 'NMBM blocks 超出支持范围。'
        params="ratio=$ratio,blocks=$blocks"
        if [ -e "$spi/mediatek,bmt-remap-range" ]; then
            ranges=$(cells "$spi/mediatek,bmt-remap-range" | awk -v limit="$limit" -v erase="$erase" '
                $1 !~ /^[0-9]+$/ || $1 % erase || $1 > limit {exit 1}
                NR % 2 == 1 {if ($1 < prev) exit 1; start=$1; next}
                {if ($1 <= start) exit 1; printf "%s0x%x-0x%x", NR==2?"":"+", start, $1; prev=$1}
                END {if (!NR || NR%2) exit 1}') || stop 'NMBM remap 范围不受支持。'
            params="$params,range=$ranges"
        fi
        if [ -e "$spi/mediatek,bmt-mtd-overridden-oobsize" ]; then
            override=$(cells "$spi/mediatek,bmt-mtd-overridden-oobsize")
            case "$override" in 64|128) ;; *) stop '不支持该 OOB 覆盖值。' ;; esac
            [ "$override" = "$oob" ] || stop 'OOB 覆盖值与 MTD 不一致。'
            params="$params,oob=$override"
        fi
    else
        mode=default
    fi
elif printf '%s\n' "$log" | grep -qiE 'nmbm|mtk.bmt|signature (not )?found'; then
    stop '设备树与坏块映射日志冲突。'
fi

# 只接受由该 MTD 挂接的 UBI 和对应的可写 rootfs_data 卷。
for dev in "$ubi"/ubi[0-9]*; do
    [ "$(attr "$dev/mtd_num")" = "${part##*mtd}" ] || continue
    [ "$(attr "$dev/ro_mode")" = 0 ] || stop 'UBI 状态异常或只读。'
    fit=''
    data=''
    for v in "$dev"_*; do
        case "$(attr "$v/name")" in
            fit) fit=${v##*/} ;;
            rootfs_data) data=${v##*/} ;;
            *) continue ;;
        esac
        [ "$(attr "$v/corrupted")/$(attr "$v/upd_marker")" = 0/0 ] ||
            stop "UBI 卷 ${v##*/} 损坏或更新未完成。"
    done
    [ -n "$fit" ] || stop '缺少 fit 卷。'
    [ -n "$data" ] || stop '缺少 rootfs_data 卷。'
    awk -v vol="$data" -v dev="${dev##*/}" '
        $2=="/overlay" && $3=="ubifs" && $4 ~ /(^|,)rw(,|$)/ &&
        ($1=="/dev/"vol || $1==dev":rootfs_data" || (dev=="ubi0" && $1=="ubi:rootfs_data")) {ok=1}
        END {exit !ok}' "$root/proc/mounts" || stop '未确认 /overlay 挂载自可写的 rootfs_data。'
    printf '%s 已挂接，fit=%s，rootfs_data=%s，/overlay 可读写\n' "${dev##*/}" "$fit" "$data"
    echo 'GitHub Actions 建议值（仅依据当前 Linux，请另行确认 U-Boot）'
    printf 'ram=%s\nubi_size=0x%x\nnmbm=%s\nnmbm_params=%s\n' "$ram" "$size" "$mode" "$params"
    exit 0
done
stop '未找到对应的 UBI 设备。'
