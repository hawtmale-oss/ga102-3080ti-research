### Summary

- **EFI execution:** `FINAL: transaction complete`, `POST-FLR: verified (selectors survive AON)`, `HANDOFF-OUT: ss0=0x88888888 ss1=0x8 readout1=0x00000000 feat_plm=0xffffffff canary=intact(0x0164c0de/0x0165cafe)` on Secure Boot ON (Ubuntu shim + self-signed MOK) with ReBAR 16 GiB active.
- **In-OS verification:** Windows 11 26H2 (`621.47` LEGACY) booted cleanly with no Recovery Mode (`v2.3.0-rc-ampere-diag` 344 UEFI descriptors resolved the Windows Recovery loop seen with `v2.2.1` 981 descriptors on this X570 board). `ssdiag 0.9.12` confirms `VERDICT [ampere]: UNLOCKED`, `CANARY intact`, and `0x823808=0x03900888 -> FEAT_READOUT_0=0x00000300` (Quadro hardware graphics), surviving both cold boot and warm restart with `disable-rtd3.ps1` + Fast Startup off.
- **Same-boot A/B performance:** `1.54×–1.65×` raw (`1.88×–2.05×` per clock) on `TF32` / `BF16_FP32acc` / `FP16_FP32acc` cuBLAS GEMM; **`25.68×–30.50×` raw** (`~32.5×–38.6×` control-normalized) on OpenGL 4.6 `GL_LINE_SMOOTH` / `GL_LIGHT_MODEL_TWO_SIDE` CAD paths on consumer driver `621.47`.
- **What this report adds:** New Gigabyte X570 AORUS ELITE WIFI (`F41a`) + Ryzen 7 5800X3D (no iGPU) + Secure Boot ON (MOK) + ReBAR 16G compatibility entry, descriptor-count Recovery fix confirmation (`v2.2.1` → `v2.3.0-rc-ampere-diag`), and first same-boot A/B proof of `0x823808 = 0x03900888` Quadro hardware graphics unlock behind `FEAT_PLM` alongside `SS0/SS1`.

---

### 工具版本 / Tool version

- Loader EFI: `v2.3.0-rc-ampere-diag` (`BOOTX64.EFI.2.3.0-rc-ampere-diag`, SHA-256 `0635107235f375eabd9343f6bdaf4472357aa06ac194e8a51996bd577de4e0e3`, signed locally with self-signed MOK as `grubx64.efi` behind Ubuntu `shimx64.efi`)
- Local custom payload: 5-write SEC2 L3 payload generated via `falcgen --family ga102 --gate pivot` (`64,000` B, `fnv1a32 = 0x2553c734`, SHA-256 `080ce95d82b27a7f21d8b5bbe6e41684aed80681b4e143a3ea9239c4e9933e4e`) adding `0x823808 = 0x03900888` alongside `FEAT_PLM` + `SS0/SS1` + `WITNESS`
- Diagnostics: `ssdiag 0.9.12`, `tools/collect_compat.py` (from repo commit `8b52895`)

---

### GPU 与平台 / GPU and platform

```text
===== ssdiag inventory v0.9.12 (read-only; no admin, no driver; disk GUIDs redacted) =====
OS:      Windows 11 26H2 build 26300.10251
CPU:     AMD Ryzen 7 5800X3D 8-Core Processor (family 25 model 0x21 stepping 2, 8 cores / 16 threads)
BOARD:   Gigabyte Technology Co., Ltd. X570 AORUS ELITE WIFI
BIOS:    F41a (04/14/2026)
CHASSIS: desktop/tower (SMBIOS chassis type 3)
RAM:     32688 MiB physical (2 × 16384 MiB DDR4-3600 CMK32GX4M2D3600C18)
GPU 1:   NVIDIA GeForce RTX 3080 Ti (Founders Edition, 12 GiB GDDR6X, stock hardware, no PCB mod)
GPU 1 PCI: 10de:2208 SUBSYS 153510DE BDF 0a:00.0 (PMC_BOOT_0 = 0xb72000a1)
GPU 1 family: ga102 (Ampere) - IN-SCOPE (unlock transaction family)
GPU 1 VBIOS: 94.02.71.00.ca (nvapi)
GPU 1 driver: 32.0.16.2147 (621.47), dated 11-28-2026; EnableGpuFirmware unset (LEGACY mode)
GPU 1 RTD3: EnableRuntimePowerManagement = 0 (suppressed via tools/disable-rtd3.ps1)
GPU 1 power mapping: S0->D0 S1->unspecified S2->unspecified S3->D3 S4->D3 S5->D3; caps=0x00000019
===== end inventory =====
```

- **Display connections / multi-GPU:** Single dGPU (RTX 3080 Ti FE), no iGPU on Ryzen 7 5800X3D, primary display connected directly to the 3080 Ti.
- **Boot / firmware settings:** UEFI-only (CSM OFF), Secure Boot ON (Ubuntu `shimx64.efi` + self-signed MOK for `grubx64.efi`), Above 4G Decoding ON, ReBAR ON (live BAR1 = `16384 MiB`, `size_idx 14`), Windows Fast Startup OFF (`HiberbootEnabled = 0`), Core Isolation / HVCI OFF.

---

### 操作过程 / Procedure

1. **Earlier baseline (`v2.2.1`):** Initial runs with `v2.2.1` executed the TX and unlocked `SS0/SS1`, but chaining to `\EFI\Microsoft\Boot\bootmgfw.efi` consistently entered Windows Recovery Mode (981 UEFI memory descriptors on this Gigabyte X570 BIOS).
2. **Upgraded EFI (`v2.3.0-rc-ampere-diag`):** Replaced `grubx64.efi` with MOK-signed `BOOTX64.EFI.2.3.0-rc-ampere-diag` (344 UEFI descriptors). Windows chained directly to the desktop with **zero Recovery Mode** across every subsequent boot.
3. **Production run (separate clean cold boot):**
   - Staged the 5-write payload (`fnv1a32 = 0x2553c734`: `0x823804=0xffffffff`, `0x823808=0x03900888`, `0x82381c=0x88888888`, `0x823820=0x8`, `0x1480=0xc0de5501`) at USB root as `v67-ga102-four-plm.bin`.
   - `tx.ini`: `chain_target = \EFI\Microsoft\Boot\bootmgfw.efi`, `output = quiet`, `flush_lines = 0` (no `tpc_unlock` markers).
   - Ran `tools/disable-rtd3.ps1` (`EnableRuntimePowerManagement = 0`) and disabled Fast Startup (`HiberbootEnabled = 0`).
   - Cold-booted from USB (`F12` boot menu) → EFI unlocked and chained straight into Windows 11.
   - Verified in-OS with elevated `ssdiag-x86_64-windows-0.9.12.exe`, then tested warm restart survival and ran controlled same-boot A/B benchmarks (toggling `0x823808` and `0x82381c/20` live via `ssdiag --raw-io` while `FEAT_PLM=0xffffffff` remained open, restoring unlocked state afterward).

*(Note: During the later performance A/B session, a registry VBIOS power-limit override from `nvidia-vbios-vix-editor` raising `power_max_w` to `500 W` was also active; both A and B arms ran on the exact same boot and power cap.)*

---

### EFI 执行结果 / EFI execution result

From `loader-prod-ss-quadro-20261228.log` (clean cold boot):
- Pre-boot sample: `FEAT_PLM = 0xffffff8f`, `FEAT 0x823808 = 0x01000182`, `FEAT_READOUT_0 (0x823814) = 0x00000233`, `SS0 = 0x71320175`, `SS1 = 0x7`, `FEAT_READOUT_1 (0x823818) = 0x00400080`.
- Booter fire & execution: `PLM flip 0xffffff8f -> 0xffffffff after ~23325us`.
- Post-boot pre-FLR readback:
  - `POST-BOOT: FEAT_PLM=0xffffffff SS0=0x88888888 SS1=0x8`
  - `POST-BOOT: FACTORY FEAT_READOUT_1=0x00000000`
  - `POST-BOOT: WITNESS 0x1480=0xc0de5501`
- Post-FLR & handoff:
  - `POST-FLR: GFW halted the cores`, `POST-FLR: WPR2=0x1ffffe00/0x0`, `POST-FLR: verified (selectors survive AON)`
  - `FINAL: transaction complete, all DMA released, bridge BME restored`
  - `HANDOFF-OUT: ss0=0x88888888 ss1=0x8 readout1=0x00000000 feat_plm=0xffffffff wpr2_lo=0x1ffffe00 wpr2_hi=0x0 dbg_ctl=0x00000000 canary=intact(0x0164c0de/0x0165cafe) pmcsr=0x0008 dstate=D0`

---

### 系统内验证 / In-OS verification

- **OS boot & driver state:** Chained straight into Windows 11 26H2 desktop, full display output, NVIDIA driver `621.47` loaded cleanly (`PnP Status = OK`, `CM_PROB_NONE`), ReBAR 16 GiB intact.
- **In-OS `ssdiag 0.9.12` readback (cold boot and re-verified after warm restart):**
  - `CANARY_A/B = 0x0164c0de / 0x0165cafe -> intact`
  - `0x00823804 (FEAT_PLM) = 0xffffffff (OPEN)`
  - `0x00823808 (QUADRO) = 0x03900888`
  - `0x00823814 (FEAT_READOUT_0) = 0x00000300` (`SMOOTHLINE=QUADRO`, `POLYMODE=QUADRO`, `TWOSIDED_LIGHT=QUADRO`, `TFQ=ENABLED`, `SM_TTU=ENABLED`)
  - `0x0082381c (SS0) = 0x88888888`, `0x00823820 (SS1) = 0x00000008`, `0x00823818 (READOUT_1) = 0x00000000 [full speed]`
  - `CRC_STATUS (0x820070) = 0x00004555`, `FUSE_CTRL (0x820000) = 0xe0040000`
  - `VERDICT [ampere]: UNLOCKED`
- **Sleep / resume (`S3`) survival:** Not verified.

---

### 原始证据 / Raw evidence

<details>
<summary>Key lines from loader-prod-ss-quadro-20261228.log</summary>

```text
[   6886ms] INFO : loader::sample: SAMPLE FEAT_READOUT_0 0x823814 = 0x00000233 [ok]
[   6886ms] INFO : loader::sample: SAMPLE FEAT 0x823808 = 0x01000182 [ok]
[   7163ms] INFO : loader: TX: V67 present - unlock mode (family-specific write chain), payload 64000 bytes fnv1a32=0x2553c734
[  13093ms] INFO : loader::tx_booter: BOOTER wait_plm: first-read FEAT_PLM=0xffffff8f
[  13121ms] INFO : loader::tx_booter: BOOTER wait_plm: PLM flip 0xffffff8f -> 0xffffffff after ~23325us - payload executed
[  13131ms] INFO : loader::tx_booter: POST-BOOT: FEAT_PLM=0xffffffff SS0=0x88888888 SS1=0x8
[  13134ms] INFO : loader::tx_booter: POST-BOOT: FACTORY FEAT_READOUT_1=0x00000000 (0 = full speed; badf5040 = PLM still closed)
[  13141ms] INFO : loader::tx_booter: POST-BOOT: WITNESS 0x1480=0xc0de5501 0x1484=0x00000000 0x1488=0x00000000 0x148c=0x00000000
[  13680ms] INFO : loader::tx_booter: POST-FLR: GFW halted the cores
[  13683ms] INFO : loader::tx_booter: POST-FLR: WPR2=0x1ffffe00/0x0
[  13704ms] INFO : loader::tx: POST-FLR: verified (selectors survive AON)
[  14412ms] INFO : loader::tx: FINAL: transaction complete, all DMA released, bridge BME restored
[  14449ms] INFO : loader::tx: HANDOFF-OUT: ss0=0x88888888 ss1=0x8 readout1=0x00000000 feat_plm=0xffffffff wpr2_lo=0x1ffffe00 wpr2_hi=0x0 dbg_ctl=0x00000000 canary=intact(0x0164c0de/0x0165cafe) pmcsr=0x0008 dstate=D0 | tu10x: plm=0xbadf5040 ss0=0xbadf5040 ss1=0xbadf5040 readout=0xbadf5040 | tu10x:unlock=false ga/ada:ss0_unlock=true ss1_unlock=true plm_open=true
```
</details>

<details>
<summary>Sanitized in-OS ssdiag 0.9.12 readback excerpt (PDI & disk GUIDs redacted)</summary>

```text
PLATFORM: vulnerable-driver blocklist = ON | HVCI = OFF | Secure Boot = ON
transport: pmxdrv
config-space ReBAR (bus 10 dev 0 fn 0): BAR1 current 16384 MiB (size_idx 14)
POWER: card PMCSR = D0 (0x0008) | RTD3 policy = 0 (suppressed)
CANARY_A/B (loader-written)  = 0x0164c0de/0x0165cafe -> intact
  0x823xxx amp/ada/gb  PLM       0x00823804= 0xffffffff (OPEN)
  0x823xxx amp/ada/gb  SS0       0x0082381c= 0x88888888 [0* 0* 0* 0* 0* 0* 0* 0*]
  0x823xxx amp/ada/gb  SS1       0x00823820= 0x00000008 [0*]
  0x823xxx amp/ada/gb  READOUT_1 0x00823818= 0x00000000 [full speed]
--- ampere/ada FEAT sweep (M1 cluster) ---
  0x00823800=0xffffff8f  0x00823808=0x03900888  0x0082380c=0x00888888
  0x00823810=0x002aaaaa  0x00823814=0x00000300  0x00823824=0x00000001
  0x00823828=0x00000000  0x0082382c=0x00000008  0x00823b00=0x00004b8f
```
</details>

<details>
<summary>Sanitized compat-profile-3080ti-fe.json (generated via tools/collect_compat.py; disk GUIDs & local paths redacted)</summary>

```json
{
  "schema": "nvuu-compat-profile/2",
  "created_utc": "2026-12-28T23:33:38Z",
  "sources": [
    {
      "file": "loader-prod-ss-quadro-20261228.log",
      "sha256": "b241634d58ec5d75aec6286303b5562d3f1cc92dea814a60d437e9512c9ed0cd"
    },
    {
      "file": "ssdiag-post-450w-quadro-20261228.txt",
      "sha256": "9bd5fc1c628c763d57c33e4156835634e9e468a2a7142681103165116fe8dbfe"
    }
  ],
  "platform": {
    "os": "Windows 11 26H2 build 26300.10251",
    "cpu": "AMD Ryzen 7 5800X3D 8-Core Processor            (family 25 model 0x21 stepping 2, 8 cores / 16 threads)",
    "board": "Gigabyte Technology Co., Ltd. X570 AORUS ELITE WIFI (board: Gigabyte Technology Co., Ltd. X570 AORUS ELITE WIFI)",
    "bios": "F41a (04/14/2026)",
    "chassis": "desktop/tower (SMBIOS chassis type 3)",
    "ram": "32688 MiB physical, 4 SMBIOS slots",
    "ram_slots": [
      "DIMM 1 16384 MiB @ 3600 MT/s (Unknown CMK32GX4M2D3600C18)",
      "DIMM 1 16384 MiB @ 3600 MT/s (Unknown CMK32GX4M2D3600C18)"
    ],
    "disks": [
      "#0 KINGSTON SA400S37480G - 447.1 GiB  GUID=<redacted>",
      "#1 Samsung SSD 990 PRO 1TB - 931.5 GiB  GUID=<redacted>",
      "#2 Sabrent - 953.8 GiB  GUID=<redacted>",
      "#3 SanDisk Ultra USB Device - 115.6 GiB  MBR-SIG=<redacted>"
    ],
    "partitions": [
      "disk 0 @ 16 MiB size 447.1 GiB E: NTFS \"Games\" free 404.3 GiB / 447.1 GiB  part2 GUID=<redacted>",
      "disk 1 @ 1 MiB size 200 MiB (no letter) FAT32 free 163 MiB / 196 MiB  part1 GUID=<redacted>",
      "disk 1 @ 217 MiB size 930.3 GiB C: NTFS free 165.2 GiB / 930.3 GiB  part3 GUID=<redacted>",
      "disk 1 @ 930.6 GiB size 930 MiB (no letter) NTFS free 63 MiB / 929 MiB  part4 GUID=<redacted>",
      "disk 2 @ 1 MiB size 953.8 GiB D: NTFS free 574.8 GiB / 953.8 GiB  part1 GUID=<redacted>",
      "disk 3 @ 1 MiB size 16.0 GiB G: FAT32 \"GPU_UNLOCK\" free 15.9 GiB / 15.9 GiB  part1",
      "disk 3 @ 16.0 GiB size 99.6 GiB H: exFAT \"USB_STORAGE\" free 99.6 GiB / 99.6 GiB  part2"
    ],
    "pci_devices": [
      "AMD PCI (1022:1485)",
      "AMD PCI (1022:148a)",
      "AMD PSP 11.0 Device (1022:1486)",
      "AMD SMBus (1022:790b)",
      "High Definition Audio Controller (1022:1487)",
      "High Definition Audio Controller (10de:1aef)",
      "Intel(R) I211 Gigabit Network Connection (8086:1539)",
      "Intel(R) Wireless-AC 9260 160MHz (8086:2526)",
      "NVIDIA GeForce RTX 3080 Ti (10de:2208)",
      "PCI Express Downstream Switch Port (1022:57a3)",
      "PCI Express Downstream Switch Port (1022:57a4)",
      "PCI Express Root Port (1022:1483)",
      "PCI Express Root Port (1022:1484)",
      "PCI Express Upstream Switch Port (1022:57ad)",
      "PCI standard ISA bridge (1022:790e)",
      "PCI standard host CPU bridge (1022:1440)",
      "PCI standard host CPU bridge (1022:1441)",
      "PCI standard host CPU bridge (1022:1442)",
      "PCI standard host CPU bridge (1022:1443)",
      "PCI standard host CPU bridge (1022:1444)",
      "PCI standard host CPU bridge (1022:1445)",
      "PCI standard host CPU bridge (1022:1446)",
      "PCI standard host CPU bridge (1022:1447)",
      "PCI standard host CPU bridge (1022:1480)",
      "PCI standard host CPU bridge (1022:1482)",
      "Standard NVM Express Controller (144d:a80c)",
      "Standard NVM Express Controller (1987:5012)",
      "Standard SATA AHCI Controller (1022:7901)",
      "USB xHCI Compliant Host Controller (1022:149c)"
    ]
  },
  "platform_note": "",
  "gpus": [
    {
      "device_id": "10de:2208",
      "family": "ga102 (Ampere)",
      "family_verdict": "IN-SCOPE",
      "desc": "NVIDIA GeForce RTX 3080 Ti",
      "subsys": "153510DE",
      "vbios": "94.02.71.00.ca",
      "driver": "621.47",
      "bdf": "0a:00.0",
      "fields": {
        "PMC_BOOT_0 chip-id": {
          "value": 3072327841,
          "bucket": "ok"
        },
        "FB_SIZE_MIB 0x1183a4": {
          "value": 12288,
          "bucket": "ok"
        },
        "VGA_WORKSPACE 0x625f04": {
          "value": 1,
          "bucket": "ok"
        },
        "GFW_PLM 0x118128": {
          "value": 35727,
          "bucket": "ok"
        },
        "GFW_SCRATCH 0x118234": {
          "value": 1023,
          "bucket": "ok"
        },
        "GSP_CPUCTL 0x110100": {
          "value": 16,
          "bucket": "ok"
        },
        "WPR2_LO 0x1fa824": {
          "value": 536870400,
          "bucket": "ok"
        },
        "WPR2_HI 0x1fa828": {
          "value": 0,
          "bucket": "ok"
        },
        "SEC2_CPUCTL 0x840100": {
          "value": 3135198752,
          "bucket": "BADF_VARIANT"
        },
        "FUSE_OPT_FEAT_OVR_DISABLE 0x8203f0": {
          "value": 0,
          "bucket": "ok"
        },
        "SECURE_FEAT_OVR_QUADRO_WR 0x82038c": {
          "value": 1,
          "bucket": "ok"
        },
        "FEAT_OVR_ECC 0x82380c": {
          "value": 8947848,
          "bucket": "ok"
        },
        "FEAT_OVR_ECC_1 0x823810": {
          "value": 2796202,
          "bucket": "ok"
        },
        "FEAT_READOUT_0 0x823814": {
          "value": 563,
          "bucket": "ok"
        },
        "AD1xx CYA 0x88724": {
          "value": 40,
          "bucket": "ok"
        },
        "AD1xx CFG 0x88dcc": {
          "value": 2147483656,
          "bucket": "ok"
        },
        "AD1xx BAR1_CAP_MIRROR 0x88bbc": {
          "value": 523264,
          "bucket": "ok"
        },
        "ADA WPRCFG_PLM 0x1fa7cc": {
          "value": 314255,
          "bucket": "ok"
        },
        "TU10x FEAT_PLM 0x409650": {
          "value": 3135197248,
          "bucket": "PRIV_VIOLATION"
        },
        "TU10x FEAT_SS0 0x409664": {
          "value": 3135197248,
          "bucket": "PRIV_VIOLATION"
        },
        "TU10x FEAT_READOUT 0x409668": {
          "value": 3135197248,
          "bucket": "PRIV_VIOLATION"
        },
        "XP3G PLM0 0x8e1b0": {
          "value": 4294967183,
          "bucket": "ok"
        },
        "XP3G PLMC 0x8e1bc": {
          "value": 4294967247,
          "bucket": "ok"
        },
        "XP3G OVR0 0x8e110": {
          "value": 0,
          "bucket": "ok"
        },
        "XP3G VAL0 0x8e120": {
          "value": 0,
          "bucket": "ok"
        },
        "XVE LNKCAP 0x88084": {
          "value": 4541700,
          "bucket": "ok"
        },
        "XVE LNKCTL 0x88088": {
          "value": 285474880,
          "bucket": "ok"
        },
        "XVE LNKCAP2 0x880a4": {
          "value": 25165854,
          "bucket": "ok"
        },
        "XVE LNKCTL2 0x880a8": {
          "value": 2031620,
          "bucket": "ok"
        },
        "LNK MISC_1 0x8841c": {
          "value": 540411136,
          "bucket": "ok"
        },
        "LNK VSEC_HIER 0x88610": {
          "value": 4097,
          "bucket": "ok"
        },
        "LNK LTSSM_KICK 0x8872c": {
          "value": 0,
          "bucket": "ok"
        },
        "LNK LINK_CONFIG_0 0x8c040": {
          "value": 2147506176,
          "bucket": "ok"
        },
        "LNK PL_LINK_RATE 0x8c1c0": {
          "value": 262144,
          "bucket": "ok"
        },
        "LNK CYA_DISG2 0x8c2c0": {
          "value": 1,
          "bucket": "ok"
        },
        "FEAT 0x823800": {
          "value": 4294967183,
          "bucket": "ok"
        },
        "FEAT 0x823804": {
          "value": 4294967183,
          "bucket": "ok"
        },
        "FEAT 0x823808": {
          "value": 16777602,
          "bucket": "ok"
        },
        "FEAT 0x82380c": {
          "value": 8947848,
          "bucket": "ok"
        },
        "FEAT 0x823810": {
          "value": 2796202,
          "bucket": "ok"
        },
        "FEAT 0x823814": {
          "value": 563,
          "bucket": "ok"
        },
        "FEAT 0x823818": {
          "value": 4194432,
          "bucket": "ok"
        },
        "FEAT 0x82381c": {
          "value": 1899102581,
          "bucket": "ok"
        },
        "FEAT 0x823820": {
          "value": 7,
          "bucket": "ok"
        },
        "FEAT 0x823824": {
          "value": 1,
          "bucket": "ok"
        },
        "FEAT 0x823828": {
          "value": 0,
          "bucket": "ok"
        },
        "FEAT 0x82382c": {
          "value": 8,
          "bucket": "ok"
        },
        "FEAT 0x823b00": {
          "value": 19343,
          "bucket": "ok"
        },
        "FEAT_READOUT_1": {
          "value": 4194432,
          "bucket": ""
        },
        "PSTRAPS SET0 0x101000": {
          "value": 4194432,
          "bucket": "ok"
        },
        "PMC_BOOT_0": {
          "value": 3072327841,
          "bucket": ""
        },
        "PSTRAPS_SET0": {
          "value": 4194432,
          "bucket": ""
        },
        "PSTRAPS_SET1": {
          "value": 33632256,
          "bucket": ""
        },
        "FB_SIZE_MIB": {
          "value": 12288,
          "bucket": ""
        },
        "GFW_PLM": {
          "value": 35727,
          "bucket": ""
        },
        "GFW_SCRATCH": {
          "value": 1023,
          "bucket": ""
        },
        "VGA_WORKSPACE": {
          "value": 1,
          "bucket": ""
        },
        "WPR2_LO": {
          "value": 536870400,
          "bucket": ""
        },
        "WPR2_HI": {
          "value": 0,
          "bucket": ""
        },
        "GSP_CPUCTL": {
          "value": 32,
          "bucket": ""
        },
        "SEC2_CPUCTL": {
          "value": 32,
          "bucket": ""
        },
        "turing 0x4096xx      SS0": {
          "value": 3135197248,
          "bucket": ""
        },
        "turing 0x4096xx      READOUT": {
          "value": 3135197248,
          "bucket": ""
        },
        "turing 0x4096xx      SS1": {
          "value": 3135197248,
          "bucket": ""
        },
        "ada 4-write     WPR_CFG_PLM": {
          "value": 314255,
          "bucket": ""
        },
        "ad1x 64g-bar1   AD1X_CYA": {
          "value": 40,
          "bucket": ""
        },
        "ad1x 64g-bar1   AD1X_CFG": {
          "value": 2147483656,
          "bucket": ""
        },
        "ad1x 64g-bar1   AD1X_BAR1_CAP_MIRROR": {
          "value": 523264,
          "bucket": ""
        },
        "LNKCAP": {
          "value": 4541700,
          "bucket": ""
        },
        "LNKCTL_LNKSTA": {
          "value": 285474880,
          "bucket": ""
        },
        "LNKCAP2": {
          "value": 25165854,
          "bucket": ""
        },
        "LNKCTL2_LNKSTA2": {
          "value": 2031620,
          "bucket": ""
        },
        "CYA_0_DISG2": {
          "value": 0,
          "bucket": ""
        },
        "XP3G_STATUS0": {
          "value": 1,
          "bucket": ""
        },
        "XP3G_STATUS3": {
          "value": 279445504,
          "bucket": ""
        },
        "XP3G_OVR0": {
          "value": 0,
          "bucket": ""
        },
        "XP3G_OVR3": {
          "value": 0,
          "bucket": ""
        },
        "XP3G_VAL0": {
          "value": 0,
          "bucket": ""
        },
        "XP3G_VAL3": {
          "value": 0,
          "bucket": ""
        },
        "XP3G_PLM0": {
          "value": 4294967183,
          "bucket": ""
        },
        "XP3G_PLM4": {
          "value": 4294967247,
          "bucket": ""
        },
        "XP3G_PLM8": {
          "value": 4294967247,
          "bucket": ""
        },
        "XP3G_PLMC": {
          "value": 4294967247,
          "bucket": ""
        },
        "FUSE_OPT_FEATURE_OVR": {
          "value": 0,
          "bucket": ""
        },
        "sec-alias  DEBUG_FEAT_SW_OVR_EN": {
          "value": 0,
          "bucket": ""
        },
        "sec-alias  SECURED_BURN_FEAT_EN": {
          "value": 0,
          "bucket": ""
        },
        "TPC_RECFG_G100": {
          "value": 8521608,
          "bucket": ""
        },
        "TPC_RECFG_ADA": {
          "value": 8529920,
          "bucket": ""
        },
        "DEBUG_FEAT_SW_OVR_EN": {
          "value": 0,
          "bucket": ""
        }
      }
    }
  ],
  "loader_verdicts": [
    "[  13131ms] INFO : loader::tx_booter: POST-BOOT: FEAT_PLM=0xffffffff SS0=0x88888888 SS1=0x8",
    "[  13134ms] INFO : loader::tx_booter: POST-BOOT: FACTORY FEAT_READOUT_1=0x00000000 (0 = full speed; badf5040 = PLM still closed)",
    "[  13138ms] INFO : loader::tx_booter: POST-BOOT: SEC2 MAILBOX0=0xb9305000 WPR2_HI=0x2ffee00",
    "[  13141ms] INFO : loader::tx_booter: POST-BOOT: WITNESS 0x1480=0xc0de5501 0x1484=0x00000000 0x1488=0x00000000 0x148c=0x00000000 (pre-FLR; 0x1488/0x148c = the six-recipes-ctrl probe's A/V targets - planted 0xC0DE00xx values = the walk reached that slot with the right alignment)",
    "[  13145ms] INFO : loader::tx_booter: POST-BOOT: WPRCFG=0x4cb8f FBPA=0xffffff0f WPR=0x4cb8f",
    "[  13152ms] INFO : loader::tx: SELECTOR RESULT: SS0=0x88888888 SS1=0x8",
    "[  13680ms] INFO : loader::tx_booter: POST-FLR: GFW halted the cores",
    "[  13683ms] INFO : loader::tx_booter: POST-FLR: WPR2=0x1ffffe00/0x0",
    "[  13704ms] INFO : loader::tx: POST-FLR: verified (selectors survive AON)",
    "[  13709ms] INFO : loader::pci: HANDOFF-PCI gpu cfg00-1f: 220810de 00100003 030000a1 00800010 fb000000 0000000c 00000078 0000000c",
    "[  13712ms] INFO : loader::pci: HANDOFF-PCI gpu cfg20-3f: 0000007c 0000e001 00000000 153510de 00000000 00000060 00000000 00000100",
    "[  13719ms] INFO : loader::pci: HANDOFF-PCI cap MSI@0x68: mc=0x0080",
    "[  13722ms] INFO : loader::pci: HANDOFF-PCI cap PCIe@0x78: devcap=0x8de1 devctl=0x2930 devsta=0x0000 lnkcap=0x454d04 lnkctl=0x0040 lnksta=0x1104",
    "[  14412ms] INFO : loader::tx: FINAL: transaction complete, all DMA released, bridge BME restored",
    "[  14431ms] INFO : loader: SELECTOR RESULT: transaction complete",
    "[  14449ms] INFO : loader::tx: HANDOFF-OUT: ss0=0x88888888 ss1=0x8 readout1=0x00000000 feat_plm=0xffffffff wpr2_lo=0x1ffffe00 wpr2_hi=0x0 dbg_ctl=0x00000000 canary=intact(0x0164c0de/0x0165cafe) pmcsr=0x0008 dstate=D0 | tu10x: plm=0xbadf5040 ss0=0xbadf5040 ss1=0xbadf5040 readout=0xbadf5040 | tu10x:un"
  ],
  "note": ""
}
```
</details>

---

### 性能对比 / Performance comparison

All measurements below were collected **in the same boot** (`621.47` LEGACY, `500 W` power cap, zero HW thermal slowdown / zero HW power braking), toggling `SS0/SS1` and `0x823808` live via `ssdiag --raw-io` with immediate readback verification before and after each arm.

#### 1. `2×` Tensor Core A/B (`cublas64_12.dll` random `8192 × 8192` GEMM, `nvidia-smi` telemetry)

| Precision | Stock (`SS0=0x71320175`, `SS1=0x7`, `READOUT_1=0x00400080`) | Unlocked (`SS0=0x88888888`, `SS1=0x8`, `READOUT_1=0x0`) | Raw Speedup | Clock-Normalized (`TFLOPS/GHz`) |
|---|---|---|---|---|
| **TF32** | `39.31 TFLOPS` (`2100.0 MHz`, `460.0 W`) | **`60.82 TFLOPS`** (`1613.6 MHz`, `486.2 W`) | **`1.55×`** | **`2.01×`** |
| **BF16 (FP32 acc)** | `68.47 TFLOPS` (`1876.4 MHz`, `478.0 W`) | **`113.15 TFLOPS`** (`1511.8 MHz`, `476.9 W`) | **`1.65×`** | **`2.05×`** |
| **FP16 (FP32 acc)** | `68.43 TFLOPS` (`1830.7 MHz`, `480.8 W`) | **`105.50 TFLOPS`** (`1500.0 MHz`, `463.0 W`) | **`1.54×`** | **`1.88×`** |
| FP16 (FP16 acc) *(control)* | `106.09 TFLOPS` (`1599.0 MHz`, `467.6 W`) | `99.25 TFLOPS` (`1621.0 MHz`, `455.5 W`) | `0.94×` | `0.92×` |
| FP32 *(control)* | `23.12 TFLOPS` (`1661.1 MHz`, `467.3 W`) | `24.80 TFLOPS` (`1595.3 MHz`, `463.9 W`) | `1.07×` | `1.12×` |

#### 2. Quadro `0x823808` OpenGL 4.6 A/B (`1920×1080` FBO, VBO, `4.6.0 NVIDIA 621.47`)

| OpenGL Workload | Stock (`0x823808=0x01000182`, `READOUT_0=0x233`) | Quadro (`0x823808=0x03900888`, `READOUT_0=0x300`) | Raw Speedup |
|---|---|---|---|
| `smooth_lines_960k` (`GL_LINE_SMOOTH`) | `48.0 fps` (`46.0 M/s`) | **`1,341.6 fps` (`1,287.9 M/s`)** | **`27.95×`** |
| `twosided_lit_640k` (`GL_LIGHT_MODEL_TWO_SIDE`) | `169.5 fps` (`108.5 M/s`) | **`4,353.1 fps` (`2,786.0 M/s`)** | **`25.68×`** |
| `cad_twosided_smooth_wire` | `29.8 fps` (`19.0 M/s`) | **`908.8 fps` (`581.6 M/s`)** | **`30.50×`** |
| `baseline_flat_tris` *(control)* | `5,582.2 fps` | `4,395.3 fps` | `0.79×` *(pass-order clock delta)* |
| `polymode_wire_640k` *(control; already `QUADRO` in `0x233`)* | `1,703.7 fps` | `1,371.4 fps` | `0.80×` *(matches flat control)* |

---

### 限制条件与相关记录 / Limitations and related reports

- **Untested:** `S3` sleep/resume survival; GSP-RM mode (`EnableGpuFirmware=1`); Linux driver behavior.
- **Required settings on this host:** `v2.3.0-rc-ampere-diag` (or newer low-descriptor build) to avoid Windows Recovery Mode on Gigabyte X570 BIOS `F41a`; `tools/disable-rtd3.ps1` + Fast Startup off to keep `CANARY` and overrides intact across warm restarts.
- **Related issues:** #169 ([GA102 Rounds 3–9 + Windows OVR + Quadro discovery comment](https://github.com/physicsdolphin/nv-uefi-unlocker/issues/169#issuecomment-8168575759)), PR #372 (opt-in `quadro` support), `#254`/`#266` (RTD3 retention), `#210` (Secure Boot ON + Ubuntu shim + self-signed MOK).

---

*(Disclosure: AI-assisted experiment scripting, register analysis, and report drafting; all hardware runs, readbacks, and benchmarks were executed directly on physical hardware by the card owner.)*
