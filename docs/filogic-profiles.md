# MediaTek Filogic 型号对照表

来自 [ImmortalWrt 25.12-SNAPSHOT r38521-8ad73ba681](https://downloads.immortalwrt.org/releases/25.12-SNAPSHOT/targets/mediatek/filogic/profiles.json)，列出 188 个提供 SquashFS 升级镜像的 Profile。清单随版本变化，构建时会重新核对所选版本。

按 Ctrl+F 或 ⌘F 搜索型号，确认硬件修订、闪存规格和引导布局，复制第二列到自定义工作流的 `profile`。同名机型请保留完整后缀。例如 GL.iNet GL-MT3000 填 `glinet_gl-mt3000`。

镜像上限取自该版本 `profiles.json` 的 `file_size_limits.image`，与闪存总容量不同。破折号表示官方清单未列出该值。小容量设备建议先清空 `packages`、关闭 Maofan，再按需加包。[返回填写说明](../README.md#custom-profile)

| 设备及变体 | Profile | 升级镜像 | 镜像上限（MiB） |
| --- | --- | --- | ---: |
| ABT ASR3000 | `abt_asr3000` | `.itb` | — |
| Acelink EW-7886CAX | `acelink_ew-7886cax` | `.bin` | 64 |
| Acer Predator Connect W6 | `acer_predator-w6` | `.bin` | — |
| Acer Predator Connect W6d | `acer_predator-w6d` | `.bin` | — |
| Acer Predator Connect W6x (Stock Layout) | `acer_predator-w6x-stock` | `.bin` | — |
| Acer Predator Connect W6x (OpenWrt U-Boot Layout) | `acer_predator-w6x-ubootmod` | `.itb` | — |
| Acer Connect Vero W6m | `acer_vero-w6m` | `.bin` | — |
| Airtel AirFiber AAP4221ZY / Zyxel EX3310-T0 | `airtel_aap4221zy` | `.bin` | 128 |
| Arcadyan Mozart | `arcadyan_mozart` | `.itb` | 364 |
| AsiaRF AP7986 003 | `asiarf_ap7986-003` | `.bin` | 64 |
| ASUS RT-AX52 / ASUS RT-AX52 PRO | `asus_rt-ax52` | `.bin` | — |
| ASUS RT-AX57M / ASUS RT-AX54HP V2 / ASUS RT-AX1800HP V2 / ASUS RT-AX1800S V2 / ASUS RT-AX3000S | `asus_rt-ax57m` | `.bin` | — |
| ASUS RT-AX59U | `asus_rt-ax59u` | `.bin` | — |
| ASUS TUF-AX4200 | `asus_tuf-ax4200` | `.bin` | — |
| ASUS TUF-AX4200Q | `asus_tuf-ax4200q` | `.bin` | — |
| ASUS TUF-AX6000 | `asus_tuf-ax6000` | `.bin` | — |
| ASUS ZenWiFi BT8 | `asus_zenwifi-bt8` | `.bin` | — |
| ASUS ZenWiFi BT8 U-Boot mod | `asus_zenwifi-bt8-ubootmod` | `.itb` | — |
| Bananapi BPi-R3 | `bananapi_bpi-r3` | `.itb` | 364 |
| Bananapi BPi-R3 Mini | `bananapi_bpi-r3-mini` | `.itb` | 364 |
| Bananapi BPi-R4 | `bananapi_bpi-r4` | `.itb` | 364 |
| Bananapi BPi-R4 Lite | `bananapi_bpi-r4-lite` | `.itb` | 364 |
| Bananapi BPi-R4 2.5GE | `bananapi_bpi-r4-poe` | `.itb` | 364 |
| Bazis AX3000WM / Shenzhen Jia Yan Technology WD-R3000N-G2A | `bazis_ax3000wm` | `.itb` | — |
| Buffalo WSR-6000AX8 / Buffalo WSR-6000AX8P | `buffalo_wsr-6000ax8` | `.bin` | 26 |
| Cetron CT3003 (stock layout) | `cetron_ct3003` | `.bin` | 32 |
| Cetron CT3003 (OpenWrt U-Boot layout) | `cetron_ct3003-ubootmod` | `.itb` | — |
| CMCC A10 (stock layout) / SuperElectron ZN-M5 (stock layout) / SuperElectron ZN-M8 (stock layout) | `cmcc_a10-stock` | `.bin` | 64 |
| CMCC A10 (OpenWrt U-Boot layout) / SuperElectron ZN-M5 (OpenWrt U-Boot layout) / SuperElectron ZN-M8 (OpenWrt U-Boot layout) | `cmcc_a10-ubootmod` | `.itb` | — |
| CMCC RAX3000M | `cmcc_rax3000m` | `.itb` | 364 |
| CMCC RAX3000Me | `cmcc_rax3000me` | `.itb` | 364 |
| COMFAST CF-E393AX / COMFAST CF-E395AX | `comfast_cf-e393ax` | `.bin` | 64 |
| COMFAST CF-WR632AX | `comfast_cf-wr632ax` | `.bin` | 64 |
| COMFAST CF-WR632AX (UBI) | `comfast_cf-wr632ax-ubi` | `.itb` | — |
| COMFAST CF-WR632AX (OpenWrt U-Boot layout) | `comfast_cf-wr632ax-ubootmod` | `.itb` | — |
| Confiabits MT7981 | `confiabits_mt7981` | `.bin` | 64 |
| CreatLentem CLT-R30B1 / EDUP RT2980 / Dragonglass DGX21 / Livinet Li228 | `creatlentem_clt-r30b1` | `.bin` | 64 |
| CreatLentem CLT-R30B1 112M / EDUP RT2980 112M / Dragonglass DGX21 112M / Livinet Li228 112M | `creatlentem_clt-r30b1-112m` | `.bin` | 112 |
| CreatLentem CLT-R30B1 (UBI) / EDUP RT2980 (UBI) / Dragonglass DGX21 (UBI) / Livinet Li228 (UBI) | `creatlentem_clt-r30b1-ubi` | `.itb` | — |
| Cudy AP3000 v1 | `cudy_ap3000-v1` | `.bin` | 64 |
| Cudy AP3000 Outdoor v1 | `cudy_ap3000outdoor-v1` | `.bin` | 64 |
| Cudy AP3000 Wall v1 | `cudy_ap3000wall-v1` | `.bin` | 64 |
| Cudy M3000 v1/v2 | `cudy_m3000-v1` | `.bin` | 64 |
| Cudy M3000 v1/v2 (OpenWrt U-Boot layout) | `cudy_m3000-v1-ubootmod` | `.itb` | — |
| Cudy M3000 v2 with Motorcomm YT8821 | `cudy_m3000-v2-yt8821` | `.bin` | 64 |
| Cudy M3000 v2 with Motorcomm YT8821 (OpenWrt U-Boot layout) | `cudy_m3000-v2-yt8821-ubootmod` | `.itb` | — |
| Cudy RE3000 v1 | `cudy_re3000-v1` | `.bin` | 15.0625 |
| Cudy TR3000 256mb v1 | `cudy_tr3000-256mb-v1` | `.bin` | 230 |
| Cudy TR3000 v1 | `cudy_tr3000-v1` | `.bin` | 64 |
| Cudy TR3000 v1 (OpenWrt U-Boot layout) | `cudy_tr3000-v1-ubootmod` | `.itb` | — |
| Cudy WBR3000UAX v1 | `cudy_wbr3000uax-v1` | `.bin` | 64 |
| Cudy WBR3000UAX v1 (OpenWrt U-Boot layout) | `cudy_wbr3000uax-v1-ubootmod` | `.itb` | — |
| Cudy WR3000 v1 | `cudy_wr3000-v1` | `.bin` | 15.0625 |
| Cudy WR3000E v1 | `cudy_wr3000e-v1` | `.bin` | 64 |
| Cudy WR3000E v1 (OpenWrt U-Boot layout) | `cudy_wr3000e-v1-ubootmod` | `.itb` | — |
| Cudy WR3000H v1 | `cudy_wr3000h-v1` | `.bin` | 64 |
| Cudy WR3000H v1 (OpenWrt U-Boot layout) | `cudy_wr3000h-v1-ubootmod` | `.itb` | — |
| Cudy WR3000P v1 | `cudy_wr3000p-v1` | `.bin` | 64 |
| Cudy WR3000P v1 (OpenWrt U-Boot layout) | `cudy_wr3000p-v1-ubootmod` | `.itb` | — |
| Cudy WR3000S v1 | `cudy_wr3000s-v1` | `.bin` | 64 |
| Cudy WR3000S v1 (OpenWrt U-Boot layout) | `cudy_wr3000s-v1-ubootmod` | `.itb` | — |
| Cudy WR3000U v1 | `cudy_wr3000u-v1` | `.bin` | 230 |
| D-Link AQUILA PRO AI E30 A1 | `dlink_aquila-pro-ai-e30-a1` | `.bin` | 50 |
| D-Link AQUILA PRO AI M30 A1 | `dlink_aquila-pro-ai-m30-a1` | `.bin` | 50 |
| D-Link AQUILA PRO AI M60 A1 | `dlink_aquila-pro-ai-m60-a1` | `.bin` | 50 |
| Edgecore EAP111 | `edgecore_eap111` | `.bin` | 64 |
| ELECOM WRC-X3000GS3 | `elecom_wrc-x3000gs3` | `.bin` | — |
| GatoNetworks gdsp | `gatonetworks_gdsp` | `.itb` | 32 |
| GL.iNet GL-MT2500 MaxLinear PHY | `glinet_gl-mt2500` | `.bin` | — |
| GL.iNet GL-MT2500 Airoha PHY | `glinet_gl-mt2500-airoha` | `.bin` | — |
| GL.iNet GL-MT3000 | `glinet_gl-mt3000` | `.bin` | 240.5 |
| GL.iNet GL-MT3600BE | `glinet_gl-mt3600be` | `.bin` | 472 |
| GL.iNet GL-MT6000 | `glinet_gl-mt6000` | `.bin` | — |
| GL.iNet GL-X3000 | `glinet_gl-x3000` | `.bin` | — |
| GL.iNet GL-XE3000 | `glinet_gl-xe3000` | `.bin` | — |
| Globitel BT-R320 | `globitel_bt-r320` | `.itb` | 364 |
| H3C Magic NX30 Pro (OpenWrt U-Boot layout) | `h3c_magic-nx30-pro` | `.itb` | 64 |
| Hiveton H5000M / Airpi H5000M | `hiveton_h5000m` | `.bin` | — |
| Huasifei WH3000 eMMC / Fudy MT3000 | `huasifei_wh3000-emmc` | `.bin` | — |
| Huasifei WH3000 Pro eMMC | `huasifei_wh3000-pro-emmc` | `.bin` | — |
| Huasifei WH3000 Pro NAND | `huasifei_wh3000-pro-nand` | `.bin` | 226.5 |
| Huasifei WH3000R NAND | `huasifei_wh3000r-nand` | `.bin` | 226.5 |
| Imou HX21 / Imou LC-HX3001 | `imou_hx21` | `.itb` | — |
| ipTIME AX3000M | `iptime_ax3000m` | `.bin` | 32 |
| ipTIME AX3000Q | `iptime_ax3000q` | `.bin` | 32 |
| ipTIME AX3000SE | `iptime_ax3000se` | `.bin` | 32 |
| ipTIME AX3000SM | `iptime_ax3000sm` | `.bin` | 32 |
| ipTIME AX7800M-6E | `iptime_ax7800m-6e` | `.bin` | 32 |
| JCG Q30 PRO / JCG Q30 / CMCC MR3000D-CIq | `jcg_q30-pro` | `.itb` | — |
| JDCloud RE-CP-03 | `jdcloud_re-cp-03` | `.itb` | 364 |
| JioRouter AX6000 JIDU6101 | `jiorouter_ax6000-jidu6101` | `.bin` | — |
| JioRouter AX6000 JIDU6J01 / JioRouter AX6000 JIDU6201 / JioRouter AX6000 JIDU6401 / JioRouter AX6000 JIDU6601 / JioRouter AX6000 JIDU6701 | `jiorouter_ax6000-jidu6j01` | `.bin` | — |
| Kebidumei AX3000-U22 | `kebidumei_ax3000-u22` | `.bin` | 14.5 |
| Keenetic KAP-630 | `keenetic_kap-630` | `.bin` | 106 |
| Keenetic KN-1812 | `keenetic_kn-1812` | `.bin` | 224.5 |
| Keenetic KN-3711 | `keenetic_kn-3711` | `.bin` | 106 |
| Keenetic KN-3811 | `keenetic_kn-3811` | `.bin` | 228.5 |
| Keenetic KN-3911 | `keenetic_kn-3911` | `.bin` | 106 |
| Konka KOMI A31 / E-Life ETR631-T / E-Life ETR635-U | `konka_komi-a31` | `.itb` | — |
| Livinet Li320 | `livinet_li320` | `.bin` | — |
| Livinet ZR-3020 (stock layout) | `livinet_zr-3020` | `.bin` | 64 |
| Livinet ZR-3020 (OpenWrt U-Boot layout) | `livinet_zr-3020-ubootmod` | `.itb` | — |
| MediaTek MT7981 rfb | `mediatek_mt7981-rfb` | `.itb` | 364 |
| MediaTek MT7986 rfba AP (NAND) | `mediatek_mt7986a-rfb-nand` | `.bin` | 64 |
| MediaTek MTK7986 rfbb AP | `mediatek_mt7986b-rfb` | `.bin` | 64 |
| MediaTek MT7987A rfb | `mediatek_mt7987a-rfb` | `.itb` | 364 |
| MediaTek MT7988A rfb | `mediatek_mt7988a-rfb` | `.itb` | 364 |
| MERCUSYS MR80X v3 | `mercusys_mr80x-v3` | `.bin` | — |
| MERCUSYS MR85X | `mercusys_mr85x` | `.bin` | — |
| MERCUSYS MR90X v1 | `mercusys_mr90x-v1` | `.bin` | 50 |
| MERCUSYS MR90X v1 (UBI) | `mercusys_mr90x-v1-ubi` | `.itb` | — |
| Netcore N60 | `netcore_n60` | `.itb` | — |
| Netcore N60 Pro | `netcore_n60-pro` | `.itb` | — |
| Netcraze NAP-630 | `netcraze_nap-630` | `.bin` | 106 |
| Netcraze NC-1812 | `netcraze_nc-1812` | `.bin` | 224.5 |
| NETGEAR EAX17 / NETGEAR EAX11 v3 / NETGEAR EAX15 v3 / NETGEAR EAX14 v3 / NETGEAR EAX12 v2 / NETGEAR EAX16 / NETGEAR EAX19 | `netgear_eax17` | `.bin` | 80 |
| NETGEAR WAX220 | `netgear_wax220` | `.bin` | 32 |
| netis EAP930 V1 | `netis_eap930-v1` | `.itb` | — |
| netis N6 V2 | `netis_n6-v2` | `.itb` | — |
| netis NX30 V2 / Netcore POWER 30AX / Netcore N30 Pro / GWBN GW3001 / GLC W7 / netis MEX605 | `netis_nx30v2` | `.itb` | 114.5 |
| netis NX31 | `netis_nx31` | `.itb` | — |
| netis NX32U | `netis_nx32u` | `.itb` | — |
| Nokia EA0326GMP | `nokia_ea0326gmp` | `.itb` | — |
| NRadio C8-668GL | `nradio_c8-668gl` | `.bin` | 128 |
| OpenEmbed SOM7981 | `openembed_som7981` | `.bin` | 238.5 |
| OpenFi 6C | `openfi_6c` | `.bin` | — |
| OpenWrt One | `openwrt_one` | `.itb` | 364 |
| Qihoo 360T7 | `qihoo_360t7` | `.itb` | — |
| Qihoo 360T7 (UBI) | `qihoo_360t7-ubi` | `.itb` | — |
| Routerich AX3000 | `routerich_ax3000` | `.bin` | — |
| Routerich AX3000 (OpenWrt U-Boot layout) | `routerich_ax3000-ubootmod` | `.itb` | — |
| Routerich AX3000 v1 | `routerich_ax3000-v1` | `.bin` | — |
| Routerich BE7200 | `routerich_be7200` | `.itb` | — |
| Ruijie RG-X60 | `ruijie_rg-x60` | `.bin` | — |
| Ruijie RG-X60 Pro | `ruijie_rg-x60-pro` | `.bin` | — |
| Adtran SDG-8612 | `smartrg_sdg-8612` | `.bin` | — |
| Adtran SDG-8614 | `smartrg_sdg-8614` | `.bin` | — |
| Adtran SDG-8622 | `smartrg_sdg-8622` | `.bin` | — |
| Adtran SDG-8632 | `smartrg_sdg-8632` | `.bin` | — |
| Adtran SDG-8733 | `smartrg_sdg-8733` | `.bin` | — |
| Adtran SDG-8733A | `smartrg_sdg-8733a` | `.bin` | — |
| Adtran SDG-8734 | `smartrg_sdg-8734` | `.bin` | — |
| SNR SNR-CPE-AX2 | `snr_snr-cpe-ax2` | `.itb` | — |
| Teltonika RUTC50 | `teltonika_rutc50` | `.bin` | — |
| Tenbay WR3000K | `tenbay_wr3000k` | `.bin` | 48 |
| Teralink TL3020 256mb | `teralink_tl3020-256mb` | `.itb` | — |
| TOTOLINK X6000R | `totolink_x6000r` | `.bin` | 14 |
| TP-Link Archer AX80 v1 | `tplink_archer-ax80-v1` | `.bin` | 50 |
| TP-Link Archer AX80 v1 (EU) | `tplink_archer-ax80-v1-eu` | `.bin` | 50 |
| TP-Link BE450 | `tplink_be450` | `.bin` | 50 |
| TP-Link EAP683-LR / TP-Link EAP683-UR | `tplink_eap683-lr` | `.bin` | 38.5 |
| TP-Link F65 v1 | `tplink_f65-v1` | `.bin` | — |
| TP-Link FR365 v1 | `tplink_fr365-v1` | `.bin` | 32 |
| TP-Link RE6000XD | `tplink_re6000xd` | `.bin` | 50 |
| TP-Link TL-7DR7230 v1 | `tplink_tl-7dr7230-v1` | `.itb` | — |
| TP-Link TL-7DR7230 v2 | `tplink_tl-7dr7230-v2` | `.itb` | — |
| TP-Link TL-7DR7250 v1 | `tplink_tl-7dr7250-v1` | `.itb` | — |
| TP-Link TL-XDR4288 | `tplink_tl-xdr4288` | `.itb` | — |
| TP-Link TL-XDR6086 | `tplink_tl-xdr6086` | `.itb` | — |
| TP-Link TL-XDR6088 | `tplink_tl-xdr6088` | `.itb` | — |
| TP-Link TL-XTR8488 | `tplink_tl-xtr8488` | `.itb` | — |
| Ubiquiti UniFi U6+ | `ubnt_unifi-6-plus` | `.bin` | — |
| Unielec U7981-01 (EMMC) | `unielec_u7981-01-emmc` | `.bin` | — |
| Unielec U7981-01 (NAND) | `unielec_u7981-01-nand` | `.bin` | — |
| WAVLINK WL-WN536AX6 Rev a | `wavlink_wl-wn536ax6-a` | `.bin` | 64 |
| WAVLINK WL-WN551X3 | `wavlink_wl-wn551x3` | `.bin` | 64 |
| WAVLINK WL-WN586X3 | `wavlink_wl-wn586x3` | `.bin` | 15.0625 |
| WAVLINK WL-WN586X3B | `wavlink_wl-wn586x3b` | `.bin` | 64 |
| WAVLINK WL-WNT100X3 | `wavlink_wl-wnt100x3` | `.bin` | 64 |
| WAVLINK WL-WNT100X3 (OpenWrt U-Boot layout) | `wavlink_wl-wnt100x3-ubootmod` | `.itb` | — |
| Widelantech WAP430X / UeeVii UAP200 | `widelantech_wap430x` | `.bin` | 14.4375 |
| Xiaomi Mi Router AX3000T (stock layout) | `xiaomi_mi-router-ax3000t` | `.bin` | — |
| Xiaomi Mi Router AX3000T (OpenWrt U-Boot layout) | `xiaomi_mi-router-ax3000t-ubootmod` | `.itb` | — |
| Xiaomi Mi Router WR30U (stock layout) | `xiaomi_mi-router-wr30u-stock` | `.bin` | — |
| Xiaomi Mi Router WR30U (OpenWrt U-Boot layout) | `xiaomi_mi-router-wr30u-ubootmod` | `.itb` | — |
| Xiaomi Redmi Router AX6000 (stock layout) | `xiaomi_redmi-router-ax6000-stock` | `.bin` | — |
| Xiaomi Redmi Router AX6000 (OpenWrt U-Boot layout) | `xiaomi_redmi-router-ax6000-ubootmod` | `.itb` | — |
| Zbtlink ZBT-Z8102AX | `zbtlink_zbt-z8102ax` | `.bin` | 64 |
| Zbtlink ZBT-Z8102AX-V2 | `zbtlink_zbt-z8102ax-v2` | `.bin` | 64 |
| Zbtlink ZBT-Z8103AX | `zbtlink_zbt-z8103ax` | `.bin` | 64 |
| Zbtlink ZBT-Z8103AX-C / Zbtlink ZBT-Z8103AX-D | `zbtlink_zbt-z8103ax-c` | `.bin` | 64 |
| Zbtlink ZBT-Z8106AX-S | `zbtlink_zbt-z8106ax-s` | `.bin` | 64 |
| Zbtlink ZBT-Z8106AX-T / Zbtlink ZBT-Z8106AX-M2-T | `zbtlink_zbt-z8106ax-t` | `.bin` | 64 |
| Zyxel EX5601-T0 (stock layout) / Zyxel EX5601-T1 / Zyxel T-56 | `zyxel_ex5601-t0-stock` | `.bin` | 64 |
| Zyxel EX5601-T0 (OpenWrt U-Boot layout) / Zyxel EX5601-T1 / Zyxel T-56 | `zyxel_ex5601-t0-ubootmod` | `.itb` | — |
| Zyxel EX5700 (Telenor) | `zyxel_ex5700-telenor` | `.bin` | 64 |
| Zyxel NWA50AX Pro / Zyxel NWA90AX Pro | `zyxel_nwa50ax-pro` | `.bin` | 50 |
| Zyxel WX5600-T0 (OpenWrt U-Boot layout) | `zyxel_wx5600-t0-ubootmod` | `.itb` | — |
