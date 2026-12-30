# ImmortalWrt Image Builder · Filogic

使用官方 ImmortalWrt Image Builder 为两款路由器制作 SquashFS 系统升级镜像。GitHub Actions 和本地构建共用 [同一个入口](scripts/build.py)，无需完整固件源码、SDK 或 ARM 交叉编译工具链。

| 工作流 | 官方 Profile | 默认配置 | 产物 |
| --- | --- | --- | --- |
| [CMCC RAX3000M](.github/workflows/rax3000m.yml) | `cmcc_rax3000m` | 512 MiB、官方分区、Raw NAND，含 GRE | `sysupgrade.itb` |
| [Cudy TR3000 256MB v1](.github/workflows/tr3000.yml) | `cudy_tr3000-256mb-v1` | OpenClash、USB 5G CPE、物理拨动开关，无 GRE | `sysupgrade.bin` |

两套预设均包含 Maofan、EasyTier 前端、WireGuard、BBR、ttyd 和常用 GNU 工具，默认关闭 Lucky。TR3000 仅适用于 256 MB v1 对应布局。**扩容版 RAX3000M 应先按下文检测硬件，确认引导配置，再选参数。**

## 在 GitHub 上打包

1. Fork 仓库，在自己的仓库启用 Actions。
2. 进入 **Actions**，选择对应设备的 **Build** 工作流，点击 **Run workflow**。
3. 选择版本，直接编辑预填的软件包名称，按需选择主题、Lucky 和 USB 组件。RAX3000M 另有四个硬件字段。
4. 运行结束后在 **Summary** 查看校验结果，在 **Artifacts** 下载压缩包。产物默认保留 14 天。工作流只申请仓库读取权限，不自动发布 Release。

默认使用 `25.12-SNAPSHOT`，另提供 `25.12.3` 和 `25.12.2`。版本出现在列表中仅代表构建器支持该版本号。需要等待 [官方 Filogic 目录](https://downloads.immortalwrt.org/releases/) 提供对应的签名清单、Image Builder、软件源和内核模块。资源缺失或签名不符时任务会失败，保留所选版本。

## 软件包和组件

- 软件包用空格分隔。文本框对应设备的显式选包，叠加到官方默认包上。清空后仅保留官方默认包和单独开启的组件。输入 `htop nano luci-app-ddns` 可增加应用，用 `-包名` 排除默认包。不能填写 shell 命令、文件路径或下载链接。
- 删除应用名称即可取消主动安装。依赖由 APK 解析，其他应用需要的共享依赖仍然保留。若用负号明确排除的包被依赖重新引入，构建会报错。
- 自动为显式选择的 `luci-app-*` 匹配可用的简体中文包。例如用 `-luci-i18n-ttyd-zh-cn` 关闭 ttyd 的中文包。
- **Maofan** 从[最新正式发布](https://github.com/huladabang/luci-theme-maofan/releases)取得三个 IPK 和 ARM64 STUN，核对 Release 文件摘要与 SHA256SUMS 后封装四个 APK。开启时加入首次启动主题设置。
- **Lucky** 提供 `off`、`stable` 和 `beta`。按[发布目录](https://release.66666.host/)内同一渠道的数字版本排序，读取该版本的两份清单，成套下载核心、前端、中文包。固定公钥指纹并验签。渠道之间不会回退或混用。
- **USB 5G CPE** 加入 [26 个驱动及工具](packages/usb-5g-cpe.txt)，支持 RNDIS、NCM、MBIM、QMI 和串口等。关闭后仍保留设备默认需要的 USB 驱动。开关不配置拨号和运营商参数。
- **EasyTier** 由文本框中的 `luci-app-easytier` 控制。每次解析[上游 main](https://github.com/EasyTier/luci-app-easytier) 的完整提交 SHA，用该次提交的文件生成 APK，修订号采用提交时间。使用固定源码和哈希在构建机生成 `po2lmo`，转换中文语言包。初始化脚本使用同次源码，以 0755 安装。默认不内置 core、cli、web，需在路由器上另行安装适用的程序。

第三方来源会随上游变化。检查 `build-info.json` 中实际解析到的版本、源码及 APK 摘要。清单用于追溯，无法保证滚动源仍保留旧文件。若需长期复现，另行留存构建输入。

长期修改默认选包时编辑 [RAX3000M](devices/rax3000m/packages.txt) 或 [TR3000](devices/tr3000/packages.txt)，再更新两个表单并一起提交。GitHub 原生表单从工作流文件读取静态默认值。

```sh
/usr/bin/python3 scripts/sync-workflows.py
/usr/bin/python3 scripts/sync-workflows.py --check
```

## RAX3000M 硬件检测

在电脑的项目根目录执行，替换地址。路由器应已正常启动，保留完整的内核启动日志。

```sh
ssh root@192.168.1.1 'sh -s' < detect-hardware.sh
```

也可以将 [detect-hardware.sh](detect-hardware.sh) 复制到路由器后运行 `sh /tmp/detect-hardware.sh`。脚本只读，不需要联网，不写闪存。它读取运行设备树、MTD、UBI、内存、挂载状态和启动日志。TR3000 会提示使用对应工作流。RAX3000M 检查通过后，输出末尾四项与 Actions 字段对应。

| 字段 | 选择方法 |
| --- | --- |
| `ram` | 仅 `512` 或 `1024` MiB。BL2 和 U-Boot 须已支持实际内存 |
| `ubi_size` | 以现有分区长度为准。留空保留官方 `0x7200000`。支持 `/proc/mtd` 的 8 位十六进制 size、带 `0x` 的字节数或整数 MiB。不要输入结束地址或 NAND 总容量 |
| `nmbm` | `raw` 为官方原始映射，`default` 适配仅声明 NMBM 的设备，`custom` 复用已有显式参数。按检测值选择 |
| `nmbm_params` | 仅 `custom` 填写。支持 `ratio=1,blocks=64` 或简写 `1,64`，按需附加 `range=0x0-0x580000`、`oob=64`。多个范围用 `+` 连接，终点不包含在内。示例仅演示语法 |

脚本遇到缺失的启动信息、eMMC、BMT V2、BBT、额外分区、异常 ECC 或只读 UBI 等情况会停止。NMBM 还必须在日志中确认现有映射表成功加载。请保留诊断输出并核对实际硬件，不要根据 UBI 长度猜测映射方式。

**适用边界**

- 仅调整 NAND DTBO，保留官方内核、基础 DTB 和 eMMC 覆盖层。自定义参数只用于 NAND。要求 UBI 起点 `0x580000`，页 2 KiB，擦除块 128 KiB，前置 BL2、环境区、Factory 和 FIP 位置不变，系统从 `fit` 卷启动。
- 构建端只检查 512 MiB 支持上限、对齐和已知布局，无法访问真实闪存。NMBM 要求已有兼容映射表，不使用 `bmt-force-create`。自定义布局须能容纳在实际映射后的逻辑空间内。
- 例如 `1ea00000` 表示 490 MiB。这个长度无法证明是否启用 NMBM，也无法证明与另一台设备兼容。
- 本项目不提供 BL2、FIP、恢复固件或分区迁移功能。刷写前请保留本机 Factory 和完整备份，核对 U-Boot 与恢复环境的映射、分区和启动卷。机型标记及 `sysupgrade -T` 无法区分所有魔改布局。

## 本地打包

建议使用 Ubuntu 24.04 x86_64 和无空格的普通用户工作目录。只在安装依赖时使用 sudo。

```sh
sudo apt-get update
sudo apt-get install -y build-essential libncurses-dev libssl-dev zlib1g-dev gawk gettext git \
  wget curl unzip rsync file bzip2 zstd xz-utils device-tree-compiler squashfs-tools fakeroot \
  python3-cryptography python3-setuptools python3-pyelftools
/usr/bin/python3 scripts/build.py rax3000m
/usr/bin/python3 scripts/build.py tr3000
```

单次修改选包示例。这里通过命令行保留原预设并加入 htop。

```sh
/usr/bin/python3 scripts/build.py rax3000m --version 25.12-SNAPSHOT \
  --packages="$(cat devices/rax3000m/packages.txt) htop" --no-maofan --lucky stable
/usr/bin/python3 scripts/build.py tr3000 --no-usb --lucky beta
/usr/bin/python3 scripts/build.py --help
```

硬件字段对应 `--ram`、`--ubi-size`、`--nmbm`、`--nmbm-params`。将已核实的检测值逐项传入。若第一个包以负号开头，请用 `--packages="-包名 其他包"`。

脚本将下载缓存放在 `.cache/`，每次在独立临时目录解包。首次需下载约 1 GiB Image Builder。默认刷新官方索引。加 `--cached-feeds` 可复用已有官方缓存，缺包就停止，第三方组件仍查询上游。请避免在同一个目录并发更新同一缓存。

## 校验和输出

构建器用 [25.12 发布公钥](keys/467a35c14d7fbc5c) 核对 usign 签名，校验 Image Builder 和 profiles.json，再用其中的 APK 公钥验证软件源。缓存命中也核对签名索引里的包摘要。第三方 APK 在隔离的临时目录中准备。本地签名索引使用临时密钥，构建结束后随临时目录清理。

`dist/` 中每次成功构建都有独立目录。除固件和 manifest 外，还包括选包清单、构建信息、`verify.log`、检测工具和 `SHA256SUMS`。RAX3000M 额外包含 `layout.txt` 与按本次参数生成的 `check-device.sh`。在解压后的产物目录中运行以下命令。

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
