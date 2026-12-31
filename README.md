# ImmortalWrt Image Builder · Filogic

使用官方 ImmortalWrt Image Builder 为 MediaTek Filogic 路由器制作 SquashFS 系统升级镜像。GitHub Actions 和本地构建共用 [同一个入口](scripts/build.py)，无需完整固件源码、SDK 或 ARM 交叉编译工具链。

| 工作流 | 官方 Profile | 默认配置 | 产物 |
| --- | --- | --- | --- |
| [CMCC RAX3000M](.github/workflows/rax3000m.yml) | `cmcc_rax3000m` | 默认原版硬件，可勾选魔改，含 GRE | 原版 `.itb`，魔改按启动布局输出 `.bin` 或 `.itb` |
| [Cudy TR3000 256MB v1](.github/workflows/tr3000.yml) | `cudy_tr3000-256mb-v1` | OpenClash、USB 5G CPE、物理拨动开关，无 GRE | `sysupgrade.bin` |
| [自定义型号](.github/workflows/custom.yml) | [查表填写](docs/filogic-profiles.md) | 沿用 TR3000 选包，默认关闭 USB 5G CPE | 依机型输出 `.bin` 或 `.itb` |

三个工作流均默认包含 Maofan、EasyTier 前端、WireGuard、BBR、ttyd 和常用 GNU 工具，默认关闭 Lucky。TR3000 专用工作流仅适用于 256 MB v1 对应布局。**扩容版 RAX3000M 应使用专用工作流，先按下文检测硬件，再选参数。**

## 在 GitHub 上打包

1. Fork 仓库，在自己的仓库启用 Actions。
2. 进入 **Actions**，选择对应设备的 **Build** 工作流，点击 **Run workflow**。
3. 选择版本，直接编辑预填的软件包名称，按需选择主题、Lucky 和 USB 组件。RAX3000M 可勾选 **启用魔改硬件**，详见[硬件设置](#rax-hardware)。
4. 运行结束后在 **Summary** 查看校验结果，在 **Artifacts** 下载压缩包。产物默认保留 14 天。工作流只申请仓库读取权限，不自动发布 Release。

RAX3000M 默认 `25.12.3`，其余工作流默认 `25.12-SNAPSHOT`。均可切换版本或选择 `25.12.2`。版本出现在列表中仅代表构建器支持该版本号。需要等待 [官方 Filogic 目录](https://downloads.immortalwrt.org/releases/) 提供对应的签名清单、Image Builder、软件源和内核模块。资源缺失或签名不符时任务会失败，保留所选版本。

<a id="custom-profile"></a>

## 自定义型号如何填写

1. 打开 [Filogic 型号对照表](docs/filogic-profiles.md)，按 Ctrl+F 或 ⌘F 搜索机身型号，核对硬件修订、闪存容量、引导布局和镜像上限。
2. 在 **Actions → Build 自定义型号 (MediaTek Filogic) → Run workflow** 选择版本。把表格第二列完整复制到 `profile`，每次只填一项，保留下划线、连字符和所有后缀。
3. 核对选包并运行。默认版本、[软件包清单](devices/tr3000/packages.txt)、Maofan 和 Lucky 与 TR3000 工作流相同，只有 **USB 5G CPE 默认关闭**。勾选后会追加同一套驱动和工具。机型自带的 USB 控制器驱动会按官方配置保留。
4. 在 Actions 运行列表按 `profile` 和版本找到任务，下载对应的 Artifact。固件使用所填机型的官方内核、设备树、分区和默认驱动。

| 设备和布局 | 应填的 `profile` |
| --- | --- |
| GL.iNet GL-MT3000 | `glinet_gl-mt3000` |
| 小米 WR30U 原厂分区 | `xiaomi_mi-router-wr30u-stock` |
| 小米 WR30U OpenWrt U-Boot 分区 | `xiaomi_mi-router-wr30u-ubootmod` |

**不要直接填写商品名、带逗号的板名或整个固件文件名。** 例如从 `…-mediatek-filogic-glinet_gl-mt3000-squashfs-sysupgrade.bin` 中取出 `glinet_gl-mt3000`。同一型号可能对应多种布局，无法确认时请先核实设备信息。

对照表是生成时的快照。若没有找到型号，可在官方对应版本的 `profiles.json` 中搜索型号，复制 `profiles` 下对应的键名（[25.12-SNAPSHOT](https://downloads.immortalwrt.org/releases/25.12-SNAPSHOT/targets/mediatek/filogic/profiles.json) · [25.12.3](https://downloads.immortalwrt.org/releases/25.12.3/targets/mediatek/filogic/profiles.json) · [25.12.2](https://downloads.immortalwrt.org/releases/25.12.2/targets/mediatek/filogic/profiles.json)）。

仅支持所选版本 `mediatek/filogic` 下提供唯一 SquashFS sysupgrade `.bin` 或 `.itb` 的 Profile。构建前按官方签名清单精确匹配，填错时停止，近似名称只供核对。产物用于兼容布局上的系统升级，不提供从原厂系统首次刷入或更改引导布局的功能。

**小容量示例**　`cudy_wr3000-v1` 的镜像上限约为 15 MiB。可先清空 `packages`、取消 Maofan，保持 Lucky 和 USB 5G CPE 关闭，使用官方默认选包验证构建，再按剩余空间添加软件。表内的镜像上限来自官方清单，不能用闪存标称容量替代。

## 软件包和组件

- 软件包用空格分隔。文本框对应设备的显式选包，叠加到官方默认包上。清空后仅保留官方默认包和单独开启的组件。输入 `htop nano luci-app-ddns` 可增加应用，用 `-包名` 排除默认包。不能填写 shell 命令、文件路径或下载链接。
- 删除应用名称即可取消主动安装。依赖由 APK 解析，其他应用需要的共享依赖仍然保留。若用负号明确排除的包被依赖重新引入，构建会报错。
- 自动为显式选择的 `luci-app-*` 匹配可用的简体中文包。例如用 `-luci-i18n-ttyd-zh-cn` 关闭 ttyd 的中文包。
- **Maofan** 从[最新正式发布](https://github.com/huladabang/luci-theme-maofan/releases)取得三个 IPK 和 ARM64 STUN，核对 Release 文件摘要与 SHA256SUMS 后封装四个 APK。开启时加入首次启动主题设置。
- **Lucky** 提供 `off`、`stable` 和 `beta`。按[发布目录](https://release.66666.host/)内同一渠道的数字版本排序，读取该版本的两份清单，成套下载核心、前端、中文包。固定公钥指纹并验签。渠道之间不会回退或混用。
- **USB 5G CPE** 加入 [26 个驱动及工具](packages/usb-5g-cpe.txt)，支持 RNDIS、NCM、MBIM、QMI 和串口等。关闭后仍保留设备默认需要的 USB 驱动。开关不配置拨号和运营商参数。
- **EasyTier** 由文本框中的 `luci-app-easytier` 控制。每次解析[上游 main](https://github.com/EasyTier/luci-app-easytier) 的完整提交 SHA，用该次提交的文件生成 APK，修订号采用提交时间。使用固定源码和哈希在构建机生成 `po2lmo`，转换中文语言包。初始化脚本使用同次源码，以 0755 安装。默认不内置 core、cli、web，需在路由器上另行安装适用的程序。

第三方来源会随上游变化。检查 `build-info.json` 中实际解析到的版本、源码及 APK 摘要。清单用于追溯，无法保证滚动源仍保留旧文件。若需长期复现，另行留存构建输入。

长期修改默认选包时编辑 [RAX3000M](devices/rax3000m/packages.txt) 或 [TR3000](devices/tr3000/packages.txt)，再更新表单并一起提交。自定义工作流与 TR3000 共用选包文件。GitHub 原生表单从工作流文件读取静态默认值。

```sh
/usr/bin/python3 scripts/sync-workflows.py
/usr/bin/python3 scripts/sync-workflows.py --check
```

<a id="rax-hardware"></a>

## RAX3000M 硬件设置

在 **Actions → Build CMCC RAX3000M → Run workflow** 中选择。硬件开关只决定设备树、镜像结构和配套升级逻辑。原版和魔改版共用同一份选包设置。

| 使用场景 | 操作 | 输出 |
| --- | --- | --- |
| 原版硬件 | 保持 `modified` 关闭。表单仍显示下方五项，构建时全部忽略 | `stock`，官方启动布局 `sysupgrade.itb` |
| 1 GiB 内存、W25N04KV 512 MiB 闪存，已有下表所列三卷布局 | 仅勾选 **启用魔改硬件** | `512rom-490m-nmbm`，`sysupgrade.bin` |
| 其他兼容的 NAND 改装 | 勾选后按实机修改下方参数 | `split` 生成 `.bin`，`fit` 生成 `.itb` |

**先核对启动卷。** 内存和闪存容量相同的设备可以采用不同的引导方式。`split` 和 `fit` 不能混刷。构建器不提供布局迁移、BL2、FIP 或恢复镜像。

在电脑的项目根目录运行只读检测，将 IP 换成路由器的地址。也可以将 [detect-hardware.sh](detect-hardware.sh) 复制到路由器，运行 `sh /tmp/detect-hardware.sh`。

```sh
ssh root@192.168.1.1 'sh -s' < detect-hardware.sh
```

RAX3000M NAND 检测成功后，末尾五行与表单一一对应。检测要求设备已正常启动且仍保留启动日志。

| 字段 | 魔改预设 | 修改依据 |
| --- | --- | --- |
| `volume_layout` | `split` | `split` 要求 UBI 卷 ID 0、1、2 分别为 `kernel`、`rootfs`、`rootfs_data`，U-Boot 从 `kernel` 卷加载内嵌 DTB 的 FIT。`fit` 要求从 `fit` 卷启动，根设备为 `/dev/fit0` |
| `ram` | `1024` | 仅支持 `512` 或 `1024` MiB。BL2 与 U-Boot 须已支持实际内存 |
| `ubi_size` | `490MiB` | 填 `/proc/mtd` 的 UBI 分区长度。`1ea00000`、`0x1ea00000` 与 `490MiB` 等价。不要填写闪存总容量或结束地址 |
| `nmbm` | `custom` | `raw` 无映射，`default` 仅声明已有 NMBM，`custom` 使用已有 NMBM 的显式参数 |
| `nmbm_params` | `ratio=1,blocks=64` | 表单仅在 `custom` 时读取。可简写 `1,64`，按需追加 `,range=0x0-0x580000,oob=64`。多段范围用 `+` 连接，终点不包含在内。只填实测值 |

- 支持的 NAND 页大小为 2 KiB，擦除块 128 KiB。前四个分区依次为 `bl2`、`u-boot-env`、`factory`、`fip`，位置和长度保持官方定义。UBI 固定从 `0x580000` 开始，长度至少 114 MiB，结束地址不超过 512 MiB，且必须在实际可用空间内。默认魔改布局的结束地址为 `0x1ef80000`，不包含该地址。
- `split` 使用 `/dev/mtd1` 的环境区，偏移 `0`、长度 `0x80000`。构建时合并 NAND 设备树并以 LZMA 封装官方 ARM64 内核。升级脚本检查当前硬件和镜像布局标记，仅接受相同标记的三卷升级包。`fit` 沿用官方内核、基础 DTB 和 eMMC 覆盖层，硬件参数只作用于 NAND 覆盖层。
- 检测遇到 eMMC、异常 ECC、只读 UBI、未知映射或不匹配的启动卷会停止。NMBM 必须已有可用映射表，构建器不会强制创建。修改其他分区位置、环境区或启动协议需要另外适配源码。
- 升级前保留本机完整备份和 Factory，运行产物中的 `check-device.sh`，并确认 U-Boot 和恢复环境的映射、分区及启动卷。检测失败时请先查明原因，不要强刷。

要在自己的 Fork 中长期调整魔改预设，修改 [scripts/layout.py](scripts/layout.py) 的 `MODIFIED`，再运行 `/usr/bin/python3 scripts/sync-workflows.py` 并一同提交生成的工作流。布局标记按实际参数产生。

## 本地打包

建议使用 Ubuntu 24.04 x86_64 和无空格的普通用户工作目录。只在安装依赖时使用 sudo。

```sh
sudo apt-get update
sudo apt-get install -y build-essential libncurses-dev libssl-dev zlib1g-dev gawk gettext git \
  wget curl unzip rsync file bzip2 zstd xz-utils device-tree-compiler squashfs-tools fakeroot \
  python3-cryptography python3-setuptools python3-pyelftools
# 原版硬件
/usr/bin/python3 scripts/build.py rax3000m
# 一键魔改预设
/usr/bin/python3 scripts/build.py rax3000m --modified
# 仅演示覆盖语法，实际值请按检测结果填写
/usr/bin/python3 scripts/build.py rax3000m --modified --volume-layout fit \
  --ram 1024 --ubi-size 230MiB --nmbm raw
/usr/bin/python3 scripts/build.py tr3000
/usr/bin/python3 scripts/build.py custom --profile glinet_gl-mt3000

# 按版本查看带签名校验的官方清单，仅下载元数据
/usr/bin/python3 scripts/profiles.py --version 25.12-SNAPSHOT | grep -i wr30u
# 维护者更新对照表
/usr/bin/python3 scripts/profiles.py --output docs/filogic-profiles.md
```

单次修改选包示例。这里通过命令行保留原预设并加入 htop。

```sh
/usr/bin/python3 scripts/build.py rax3000m --version 25.12-SNAPSHOT \
  --packages="$(cat devices/rax3000m/packages.txt) htop" --no-maofan --lucky stable
/usr/bin/python3 scripts/build.py tr3000 --no-usb --lucky beta
/usr/bin/python3 scripts/build.py --help
```

命令行的 `--modified` 加载表中预设，显式指定的参数优先。未用 `--modified` 时，手动参数以原版布局为基础，兼容旧命令。仅 `--nmbm custom` 可传 `--nmbm-params`。若第一个包以负号开头，请用 `--packages="-包名 其他包"`。

脚本将下载缓存放在 `.cache/`，每次在独立临时目录解包。首次需下载约 1 GiB Image Builder。默认刷新官方索引。加 `--cached-feeds` 可复用已有官方缓存，缺包就停止，第三方组件仍查询上游。请避免在同一个目录并发更新同一缓存。

## 校验和输出

构建器用 [25.12 发布公钥](keys/467a35c14d7fbc5c) 核对 usign 签名，校验 Image Builder 和 profiles.json，再用其中的 APK 公钥验证软件源。缓存命中也核对签名索引里的包摘要。第三方 APK 在隔离的临时目录中准备。本地签名索引使用临时密钥，构建结束后随临时目录清理。

`dist/` 中每次成功构建都有独立目录。除固件和 manifest 外，还包括选包清单、构建信息、`verify.log` 和 `SHA256SUMS`。RAX3000M 和 TR3000 256MB v1 附带检测工具。RAX3000M 额外包含 `layout.txt` 与按本次参数生成的 `check-device.sh`。在解压后的产物目录中运行以下命令。

```sh
sha256sum -c SHA256SUMS
# 仅 RAX3000M NAND，比较当前 Linux 布局与镜像要求
ssh root@192.168.1.1 'sh -s' < check-device.sh
```

静态校验包括元数据、FIT 哈希、设备树、SquashFS 包数据库、内核 ABI 和已选择的服务文件。TR3000 另查 sysupgrade tar、USB 控制器和物理开关。检查通过后仍需确认引导端及实际设备兼容性。

## 开发与许可

```sh
/usr/bin/python3 -m unittest discover -s tests -v
sh -n detect-hardware.sh
# 另行安装 actionlint 和 ShellCheck 后可运行
actionlint .github/workflows/*.yml
shellcheck detect-hardware.sh
```

项目自有脚本采用 [GPL-3.0](LICENSE)。ImmortalWrt、LuCI、Maofan、EasyTier、Lucky 等上游组件保留各自许可。公开分发自行打包的固件前，请核对所选组件的许可、署名和源码提供要求。
