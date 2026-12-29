# GA102 RTX 3080 Ti FE Research, Unlocks & Reproducible A/B Benchmarks

Hardware research archive, reproducible same-boot A/B benchmarks, and diagnostic patches from deep silicon/firmware testing on an **NVIDIA GeForce RTX 3080 Ti Founders Edition (`GA102`, `10de:2208`, SUBSYS `153510DE`, VBIOS `94.02.71.00.ca`)**.

![RTX 3080 Ti FE Verified Zero-Flash Unlock Stack](results/ga102-3080ti-fe-results.svg)

> **Zero NVIDIA binaries:** This repository contains **only** text reports, sanitized JSON telemetry, Python benchmark scripts, SVG charts, and source-code patches. No `.rom`, `.bin`, `.efi`, `.sys`, or NVIDIA firmware artifacts are included. All experiments were strictly volatile (zero `CMD_WRITE`, zero `FUSEPS18_CTRL`, zero OTP writes, zero EEPROM flashing).

---

## Headline Wins & Power Limit Increase (`350 W / 400 W → 500 W` + Stage-2 `330 A` OCP + `1.125 V`)

> **Zero-Flash Power & Voltage Ceiling Breakthrough:** Raising the RTX 3080 Ti FE's factory power wall from **`350 W` default / `400 W` max → `500 W`** via zero-flash VIX (`ampere-relocated-v1`, keeping PCIe slot stock `66/78 W`), then lifting Stage-2 NVVDD BA OCP (**`243/270 A → 300/330 A`**), NVVDD power threshold (**`93.75/107 W → 110/125 W`**), and per-connector current (**`16.0/19.2 A → 19.0/21.5 A`**) alongside pure-NVAPI **`1.125 V`** (`0x87C55C8A`) unlocked sustained **`2,115–2,235 MHz`** gaming (`456.5 W`, 85 min continuous with `0` crashes) and **`498.8 W` / `352.0 A`** Full 4-Way Stack compute (**`147.11 TF`** peak / **`138.13 TF`** `2×` BF16).

| Verified Unlock Layer | Stock Ceiling | Unlocked Ceiling / Setting | Verified Real-World Impact (Zero Flash · `0 ms` HW Slowdown) |
| --- | --- | --- | --- |
| **Zero-Flash Power + Stage-2 OCP + `1.125 V` NVAPI** | `350 W` def / `400 W` max · `243/270 A` OCP · `93.75/107 W` NVVDD · `16/19.2 A` 8-pin · `1.081 V` VRel | **`500 W` TGP** · **`300/330 A` OCP** · **`110/125 W` NVVDD** · **`19/21.5 A` 8-pin** · **`1.125 V`** (`0x87C55C8A`, `0.5 s` watchdog; PCIe slot stock `66/78 W`) | **Gaming (GTA 6):** `~1,950 MHz @ 400 W` → **`2,115–2,160 MHz` sustained (`2,235 MHz` peak)**, `456.5 W` (`HV0 393.3 W`, `8-pin #2 208.0 W`); **85-min continuous @ ≤`1.125 V`** (`10,185` polls, `3,439 >1.081 V`, `3,186 >1.100 V`, peaks `85.5/91.8/89.5 °C`, `0` crashes, `0` trips) · **Compute:** `498.8 W` sustained, `ch19 = 352.03 A`, `ch18 = 97.70 W`, `ch6 = 19.70 A`, **`147.11 TF`** Stage-2 peak (`+17.5%`) / **`30.37 TF`** FP32 (`+20.4%`) |
| **Full 4-Way Stack `cuBLAS 13` (`8192×8192`)** | Pre-Stage2 `270 A` OCP (`-300 MHz` V/F trough) | `2×` Tensor + Quadro `0x823808` + Stage-2 `500 W / 330 A` + `1.125 V` (stock `9501 MHz` VRAM) | **`139.69 TF`** `const FP16` (`+11.6%`), **`138.13 TF`** `const BF16 2×` (`+16.3%`), **`131.78 TF`** `const FP16_FP32acc 2×` (`+14.0%`, `ch19=352.03 A`), **`130.56 TF`** `rand FP16 @ 498.3 W` (`+8.3%`), **`65.10 TF`** `rand TF32 2×` (`+14.6%` vs Step 1) |
| **`2×` Tensor Core Unlock (`SS0/SS1`)** | Half-rate FP32-acc (`READOUT_1 = 0x00400080`) | `SS0 = 0x88888888`, `SS1 = 0x8` (`READOUT_1 = 0x0`) | Same-boot A/B (`500 W`): **`BF16 68.5 → 113.2 TF` (`2.05×/clk`)**, **`FP16 68.4 → 105.5 TF` (`1.88×/clk`)**, **`TF32 39.3 → 60.8 TF` (`2.01×/clk`)** |
| **Quadro Hardware OpenGL (`0x823808`)** | `READOUT_0 = 0x233` (`SMOOTHLINE=C3`, `TWOSIDED=C3`) | `quadro = true` (`0x823808 = 0x03900888`, `READOUT_0 = 0x300`, consumer `621.47`) | **`27.95×`** `GL_LINE_SMOOTH`, **`25.68×`** `GL_LIGHT_MODEL_TWO_SIDE`, **`30.50×`** combined CAD wireframe (upstream PR `#372` merged + extended to Turing `0x409654`) |
| **Hidden `XBARCLK` / L2 / `SYSCLK` / `VIDCLK` Unlock (`0xD14B69CF`)** | Stranded at `1,860 MHz` (`SYS 1,650`, hidden in Afterburner) | **`XBAR +210 MHz`** (`2,055–2,060.55 MHz` HW, Rail 1 `MSVDD` stock `1.08125 V`, zero VBIOS edit) | **6 MiB L2 Read `+7.4–12.4%`** (`2,080–2,163 GB/s`), **L2 Latency `-11.3%`** (`275.43 ns`), **pure-`XBAR` `cuBLAS 13` `+3.28–3.30%`** (`+3.92 TF`, `<5 W` delta), `MSVDD <= 83.46 A` (`<62%` of `135 A` Row 18), `0` errors |
| **EDCC-Safe GDDR6X `>1 TB/s` & `thermPol[2] 90 °C`** | Stock `9,502 MHz` (`912.2 GB/s` theo) · `83 °C` acoustic cap | **`+1,050 MHz` daily** (`1,012.9 GB/s` theo; peak clean `+1,200 MHz`) · **`thermPol[2] 90 °C`** (`0x34C0B13D`) | **Peak clean `+16.0%` real BW** (`721.5–741.7 GB/s`; 6-way Triad **`762.76 GB/s`, `+18.8%`**); caught **silent `-70%` to `-73%` PAM4/EDCC cliff at `+1,500 MHz`** (`192.6–227.5 GB/s`, `0` CRC errors!); removes `83 °C` clipping (`93/95/98 °C` untouched) |
| **`621.47` Kernel-RM Registry Tweaks *(REVERTED — DO NOT USE `RMForceStaticBar1 = 2`)*** | Stock `nvlddmkm.sys` defaults | **Reverted to stock** *(do NOT set `RMForceStaticBar1 = 2`)* | Applying the 3-key batch (`RML2MaxWaysSysmem = 0`, `RmSetPCIERelaxedOrdering = 1`, `RMForceStaticBar1 = 2`) caused a **boot crash** on Win11 `26H2` (`26300.10251`) + Driver `621.47` + 16 GiB ReBAR; removing all 3 keys immediately restored clean normal boot |

> [!CAUTION]
> **Do NOT set `RMForceStaticBar1 = 2` (Reverted Kernel-RM Registry Batch):** On the first normal boot after adding the 3 `621.47` Kernel-RM registry keys (`RML2MaxWaysSysmem = 0`, `RmSetPCIERelaxedOrdering = 1`, `RMForceStaticBar1 = 2`), Windows 11 `26H2` (`26300.10251`) + Driver `621.47` + 16 GiB ReBAR crashed on boot and required Safe Mode / Linux `hivexsh` BCD recovery. Removing those 3 registry keys immediately restored clean normal Windows boot on the first try. Keep `RMForceStaticBar1` unset (stock).

---

## Upstream Contributions

1. **`physicsdolphin/nv-uefi-unlocker` — Pull Request `#372` (Merged `70bea33d`, extended to Turing `0x409654` in `842e9fb9`):**
   https://github.com/physicsdolphin/nv-uefi-unlocker/pull/372
   Adds opt-in, default-OFF Ampere/Ada Quadro hardware-graphics override (`quadro` in `\tx.ini` / `\tx-quadro.txt`, `0x823808 = 0x03900888` behind the already-opened `FEAT_OVR_PLM 0x823804`), `sim` behavioral model + 7 scenario tests (`t49`–`t55`), and read-only `ssdiag` `FEAT_READOUT_0` (`0x823814`) decode. Upstream subsequently extended this path to Turing 20-series (`0x409654`, RTX 2070 `26–36×`) and credited `#373`/`#372` in `docs/credits.md`.
2. **`physicsdolphin/nv-uefi-unlocker` — Issue `#169` Comments:**
   - Rounds 3–9 + Quadro `0x823808` discovery: https://github.com/physicsdolphin/nv-uefi-unlocker/issues/169#issuecomment-8168575759
   - GA102 fuse/PLM follow-up: https://github.com/physicsdolphin/nv-uefi-unlocker/issues/169#issuecomment-8173854297
   - Round 10 clean `SW-IFF` (`0x820088`) falsification at `DSOV = 1`: https://github.com/physicsdolphin/nv-uefi-unlocker/issues/169#issuecomment-8177155243
3. **`physicsdolphin/nv-uefi-unlocker` — Hardware Report `#373`:**
   https://github.com/physicsdolphin/nv-uefi-unlocker/issues/373
   Full compatibility report for Gigabyte X570 AORUS ELITE WIFI (`F41a`) + Ryzen 7 5800X3D + Win11 26H2 (`621.47` LEGACY) + Secure Boot ON (MOK) + ReBAR 16 GiB, same-boot `2×` Tensor & Quadro A/B benchmarks, and sanitized `compat-profile.json`.
4. **`Panchovix/nvidia-vbios-vix-editor` — Ampere Hardware Validation `#51`:**
   - Stage-1 `450 W / 500 W` + `connector_1/2/sum` validation: https://github.com/Panchovix/nvidia-vbios-vix-editor/issues/51
   - Stage-2 OCP (`300/330 A`, `110/125 W`, `19.0/21.5 A`) + Pure-NVAPI `1.125 V` follow-up: https://github.com/Panchovix/nvidia-vbios-vix-editor/issues/51#issuecomment-8176088929

---

## Key Verified Results (Same-Boot A/B on RTX 3080 Ti FE, Driver `621.47` LEGACY)

### 1. Quadro Hardware Graphics (`0x823808 = 0x03900888`, Consumer GeForce Driver)
`NV_FUSE_FEATURE_OVERRIDE_QUADRO (0x823808)` sits behind `FEAT_OVR_PLM (0x823804)`. Flipping `FEAT_READOUT_0 (0x823814)` from `0x00000233` → `0x00000300` unlocks hardware-accelerated OpenGL CAD primitives with **no Quadro driver and no PCI ID spoof** (`benchmarks/bench_opengl_quadro.py`, `1920×1080` FBO):

| Workload | Stock (`READOUT_0=0x233`) | Quadro (`READOUT_0=0x300`) | Raw Speedup |
|---|---|---|---|
| `smooth_lines_960k` (`GL_LINE_SMOOTH`) | `48.0 fps` (`46.0 M/s`) | **`1,341.6 fps` (`1,287.9 M/s`)** | **`27.95×`** |
| `twosided_lit_640k` (`GL_LIGHT_MODEL_TWO_SIDE`) | `169.5 fps` (`108.5 M/s`) | **`4,353.1 fps` (`2,786.0 M/s`)** | **`25.68×`** |
| `cad_twosided_smooth_wire` | `29.8 fps` (`19.0 M/s`) | **`908.8 fps` (`581.6 M/s`)** | **`30.50×`** |
| `baseline_flat_tris` *(control)* | `5,582.2 fps` | `4,395.3 fps` | `0.79×` *(pass-order clock delta)* |
| `polymode_wire_640k` *(control; already `QUADRO` in `0x233`)* | `1,703.7 fps` | `1,371.4 fps` | `0.80×` |

### 2. `2×` Tensor Core Unlock (`SS0=0x88888888`, `SS1=0x8`, `500 W`)
Measured via `benchmarks/bench_cublas_gemm.py` (random `8192 × 8192` `cublasGemmEx`):

| Precision | Stock (`READOUT_1=0x00400080`) | Unlocked (`READOUT_1=0x0`) | Raw | Per-Clock (`TFLOPS/GHz`) |
|---|---|---|---|---|
| **TF32** | `39.31 TFLOPS` (`2100.0 MHz`) | **`60.82 TFLOPS`** (`1613.6 MHz`) | **`1.55×`** | **`2.01×`** |
| **BF16 (FP32 acc)** | `68.47 TFLOPS` (`1876.4 MHz`) | **`113.15 TFLOPS`** (`1511.8 MHz`) | **`1.65×`** | **`2.05×`** |
| **FP16 (FP32 acc)** | `68.43 TFLOPS` (`1830.7 MHz`) | **`105.50 TFLOPS`** (`1500.0 MHz`) | **`1.54×`** | **`1.88×`** |
| FP16 (FP16 acc) *(control)* | `106.09 TFLOPS` | `99.25 TFLOPS` | `0.94×` | `0.92×` |
| FP32 *(control)* | `23.12 TFLOPS` | `24.80 TFLOPS` | `1.07×` | `1.12×` |

### 3. Zero-Flash VIX Power Scaling (`350 W → 500 W`, `ampere-relocated-v1`)
Same-boot `nvidia-smi -pl` sweep under `500 W` override (`0 us` HW Thermal Slowdown & `0 us` HW Power Braking at all 4 steps):
- `350 W` → `400 W` → `450 W` → `500 W` (`FP16_FP32acc`): `346.6 W` (`90.48 TFLOPS`) → `395.7 W` (`97.11 TFLOPS`) → `441.4 W` (`102.75 TFLOPS`) → `475.7 W` (`102.43 TFLOPS`, peaks **`497.5 W`** on `TF32` / **`497.4 W`** on `FP16_FP16acc`).
- Real gaming (GTA 6, HWiNFO64): sustained `2,115–2,160 MHz` (`2,235 MHz` peak), `456.471 W` peak, `8-pin #1 = 185.757 W`, `8-pin #2 = 207.958 W`, `HV0 sum = 393.311 W` (proving `connector_1/2/sum` VIX limits took effect well above stock `162/175 W` & `300/350 W`).

### 4. Stage-2 VIX OCP (`330 A / 125 W / 21.5 A`) + Pure-NVAPI `1.125 V` & 85-Minute Gaming Validation
Full write-up in [`reports/stage2-ocp-and-nvapi-1125mv.md`](reports/stage2-ocp-and-nvapi-1125mv.md) and sanitized telemetry in [`results/bench-cublas13-stage2-ocp-20261229.json`](results/bench-cublas13-stage2-ocp-20261229.json):
- **Stage-2 VIX overrides (`ampere-relocated-v1`, `40 B` vs stock ROM, PCIe slot untouched `66/78 W`):** `Row 13 nvvdd_output_ocp` `243/270 → 300/330 A`, `Row 16 nvvdd_power_threshold` `93.75/107 → 110/125 W`, `Rows 9–10 connector_1/2_current` `16.0/19.2 → 19.0/21.5 A`, `power_max_w = 500 W`.
- **cuBLAS 13 (`8192×8192`) progression & OCP "fake-pass" proof:**
  - `const FP16_FP16acc`: `125.22 → 135.35 →` **`147.11 TFLOPS` (`+17.5%`, `ch19 = 313.32 A`)**
  - `const FP32_CUDA`: `25.23 → 27.63 →` **`30.37 TFLOPS` (`+20.4%`, `ch19 = 304.57–328.50 A`)**
  - `rand FP16_FP16acc`: `120.51 →` **`130.82 TFLOPS` (`+8.6%` @ `498.8 W`, `ch6 = 19.53–19.70 A`)**
  - `rand FP32_CUDA`: `25.07 →` **`28.46 TFLOPS` (`+13.5%` @ `498.4 W`)**
  - Lifting stock `270 A` BA OCP to `330 A` immediately exposed an unstable `+231 MHz` V/F curve (`CUDA error 700`/TDR), empirically confirming `physicsdolphin` `#237 #115` OCP "fake-pass" clamping before retuning to a rock-solid monotonic curve.
- **Pure-NVAPI `1.125 V` rail-limit unlock (`tools/nvapi_volt_unlock.py`):** `NvAPI_GPU_VoltVoltRailsSetControl` (`0x87C55C8A`, RM `0x2080F214`, `NV_GPU_VOLT_VOLT_RAILS_CONTROL_V1 0x00010AC8`) has **zero GA102 lockout** on Driver `621.47` LEGACY; `+6,250 uV` single-slot canary verified `slot[0]=REL`, `slot[1]=ALT`, `slot[2]=OV`, `slot[3]=VMIN`.
- **85-minute GTA 6 gaming stability (`10,185` watchdog samples @ `0.5 s`):** peak **`1125.00 mV`**, **`3,439` samples `>1.081 V`** (~28.7 min), **`3,186` samples `>1.100 V`** (~26.6 min), thermal peaks **`85.5 °C` core / `91.8 °C` hotspot / `89.5 °C` GDDR6X**, **`0` crashes and `0` watchdog trips**.
- **First-ever Full 4-Way Stack `cuBLAS 13` (`8192×8192`) benchmark (`2×` Tensor + Quadro `0x823808` + Stage-2 `330 A` OCP + `1.125 V`, stock `9501 MHz` VRAM, [`results/bench-full-4way-stack-20261229.json`](results/bench-full-4way-stack-20261229.json)):**
  - `const BF16_FP32acc (2×)`: **`138.13 TFLOPS` (`+16.3%` vs baseline)** · `const FP16_FP32acc (2×)`: **`131.78 TFLOPS` (`+14.0%`, `ch19 = 352.03 A`, `ch18 = 97.70 W`)** · `const FP16_FP16acc`: **`139.69 TFLOPS` (`+11.6%`)** · `const FP32_CUDA`: **`28.77 TFLOPS` (`+14.0%`)**
  - `rand BF16_FP32acc (2×)`: **`122.63 TF`** clean (`126.63 TF` telem, `ch6 = 19.57 A`) · `rand FP16_FP32acc (2×)`: **`119.34 TF`** clean (`124.00 TF` telem, `ch19 = 272.93 A`) · `rand FP16_FP16acc`: **`130.56 TF` (`+8.3%`)** · `rand TF32_FP32acc (2×)`: **`65.10 TF`** clean (`67.36 TF` telem) · `rand FP32_CUDA`: **`26.54 TF`** (`0` watchdog trips, exact stock restore).

### 5. Round 10 (`TEST-SWIFF-CANARY`) & `621.47` Kernel Driver (`nvlddmkm.sys`) Audit
Full write-up in [`reports/round10-swiff-and-kernel-audit.md`](reports/round10-swiff-and-kernel-audit.md):
- **Clean GA102 `SW-IFF` (`0x820088`) falsification at `DSOV = 1`:** Caught 3 concrete bugs in prior community GA104 Phase 4 tests (`0x8200e0`/`0x8200f4` left locked, 63 premature FLRs, no pre-FLR `CMD_READ`), then executed a valid zero-OTP canary with all 4 `NV_FUSE` PLMs open (`0xffffffff`). `IFF_RECORD (0x820050)` accepted `0x023f021c` and `0x820088` latched `0x1`, yet all 3 latch orders returned `0x00000000` on `CMD_READ(540)` (`SRAM_BLOCKED_AT_DSOV1`) — closing `SW-IFF` definitively alongside decrypted stock `FWSEC`/`DEVINIT` (`0` fuse-override refs), all 22/22 `NV_FUSE` PLMs (`0` exclude SEC2 bit 2), and `PPRIV_GPC` combinational `0xbadf1300`.
- **Static audit of installed Windows `621.47` LEGACY `nvlddmkm.sys` (`1,099` `RM*` keys, `1,232` `NV2080` RM handlers):** Mapped `nvlddmkm.sys` registry consumers and busted kernel myths (`RMDisableFeatureDisablement`, `RmEmulationQuadro`, `0` `RMFloorsweep*` keys, `PAGE_K` TCC DevID whitelist blocking `0x2208`, and `0x2080e61b` enforcing VBIOS `limitMax`). **Boot-crash warning (reverted):** Applying the 3-key Kernel-RM batch (`RML2MaxWaysSysmem = 0`, `RmSetPCIERelaxedOrdering = 1`, **`RMForceStaticBar1 = 2`**) crashed Win11 `26H2` (`26300.10251`) + Driver `621.47` + 16 GiB ReBAR on first normal boot (requiring Safe Mode / Linux `hivexsh` BCD recovery); removing those 3 keys immediately restored clean normal boot — **do NOT set `RMForceStaticBar1 = 2`**.

### 6. Hidden `XBARCLK` / L2 / `SYSCLK` / `VIDCLK` Unlock, GDDR6X PAM4/EDCC Rollover & Bit-Exact Silicon Closure
Full write-up in [`reports/xbarclk-gddr6x-and-silicon-closure.md`](reports/xbarclk-gddr6x-and-silicon-closure.md), sanitized telemetry in [`results/bench-xbarclk-gddr6x-6way-20261229.json`](results/bench-xbarclk-gddr6x-6way-20261229.json), and unified tuner in [`tools/ga102_silicon_tuner.py`](tools/ga102_silicon_tuner.py):
- **Pure-NVAPI `XBARCLK` unlock (`0xF58938F5 → 0xD14B69CF`, RM `0x2080D01C`, byte offset `0x534`, zero VBIOS edit):** `BIT C+0x0C` proves `XBAR` runs on **Rail 1 `MSVDD`** (stock `1.08125 V`, independent of `NVVDD`) and drives `VID (93%)`, `SYS (89%)`, `HOST (99%)`, and the 6 MiB L2 fabric. Direct HW counter `0x527FC458` confirmed `+30 MHz` canary (`XBAR 1,856.89 → 1,880.38 → 1,851.30 MHz`; `SYS 1,647.17 → 1,669.38 → 1,638.14 MHz`), scaling cleanly to **`2,055–2,060.55 MHz`** (`+204 MHz` HW) with `0` L2 errors and `MSVDD ch[20] <= 83.46 A` (`<62%` of stock `135 A` Row 18 OCP; exact payload offset `ROM 0x87678 / loader 0x70C78`). Pure-`XBAR` A/B (`+210 MHz`) delivered **L2 Read `+7.4–12.4%`** (`2,080–2,163 GB/s`), **L2 Latency `-4.7%` to `-11.3%`** (`275.43 ns` in 6-way), and strictly `GPC`-matched **`cuBLAS 13` `+3.28%` (`4096 BF16_FP32`) / `+3.30%` (`8192 FP16_FP16`, `+3.92 TF`)** for `<5 W` extra TGP.
- **Warm-`T_j` (`76–78 °C`) GDDR6X PAM4/EDCC rollover cliff:** Micron `MT61K256M32JE-19G` Band 6 holds flat Timing `idx 0` across all 9 present straps (`0..7, 9`), peaking cleanly at **`+1,200 MHz`** (`10,702 MHz`, `1,027.4 GB/s` theo → `721.5–741.7 GB/s`, `+16.0%`, `CRC = 0`), then suffering a **catastrophic `-70%` to `-73%` silent replay collapse at `+1,500 MHz`** (`192.62 / 215.33 / 227.46 GB/s`, **`0` CRC errors**) and `-88%` stall at `+1,600 MHz`. Conservative daily target **`+1,050 MHz`** (`1,012.9 GB/s` theo) beats `+1,500 MHz` by `3.2×–3.8×` in real bandwidth.
- **Acoustic target `thermPol[2]` (`83 → 90 °C`) & 6-Way Stack (`0` watchdog trips / `112` polls):** `0x34C0B13D` (`RM 0x2080C52D`) verified `83.0 → 90.0 → 83.0 °C` in NVAPI & `nvidia-smi` (`93/95/98 °C` untouched). Full 6-way L2 reached **`2,111.34 GB/s` (`+9.1%`) / `3,461.41 GB/s` Copy / `275.43 ns` (`-11.3%`)**; VRAM reached **`762.76 GB/s` Triad (`+18.8%`) / `754.07 GB/s` D2D (`+18.1%`)**; per-run `cuBLAS 13` `8192×8192` (`const`) hit `122.06 TF` `BF16` / `123.37 TF` `FP16_FP16` (`1.081 V`), `123.68 TF` `FP16_FP16` / `65.89 TF` `TF32` (`1.125 V` clean), and `118.28 TF` `FP16_FP32` / `66.36 TF` `TF32` (`1.125 V` in-proc).
- **Bit-exact GA102 silicon closure, Round 11b (`TEST-FPF-TOCTOU-v2`) & `#368` malware warning:** OTP Row `0x000 = 0x001 = 0x09AABD17` (all 29 defined bits `[28:0]` reconstructed) latches `R--4R` `DSOV (0x820084) = 1` and `RESENSE_DISABLE (0x821058) = 1` at `PERST#` before any firmware or `HULK` runs; 6,144-dword `NV_FUSE` census (`1,063` strict defs, `0` undocumented live dwords, `0x826000..0x8273fc = 0xbadf1100`, `14` PLMs in `29` diffs, `RESHIFT` Chains `3..16` only, no `NV_PTOP_FS_STATUS_*`) closes `80 → 84 SM` definitively. **Round 11b (`TEST-FPF-TOCTOU-v2`)** live on this FE confirmed **`PMGR I2C2 PLM @ 0x0000D7A8 = 0x8014ffcf`** (all other 9 I2C ports `0xffffffff`), proved `DEBUGCTRL (0x820060) = 0x1000` (`RESENSE_FPF_DATA`) **self-triggers** `FUSECTRL` directly into `0xe0060000` (`6,773` polls / `~40 ms`, private internal counter with `FUSEADDR` parked at `0x23f`), falsified all 4 mid-flight `DEBUGCTRL` TOCTOU injections (`0x3880/0x3000/0x1800/0x0080`) + mid-flight `FUSEADDR`/override hammer (`DSOV = 1`, `0x821058 = 1`, `OPT_TPC0 = 1` untouched), and showed `FUSETIME_RD1 = 0x00010000` stalls `0xe0050000` and cleanly recovers on `0x00010101` (`drain = 519`, exact `0x09aabd17`). Meanwhile, `OPT_FPF_SEC2_UCODE3_VERSION (0x824148) = 0x1` (`Booter Load`) never bumped even in `620.70.06` (keeping `nv-uefi-unlocker` permanently valid on `621.47+`). **Warning:** Do **not** run fake `"34 → 36 TPC"` PowerShell (`iex (irm ...)` → `logsys[.]sbs`) malware comments seen on `nv-uefi-unlocker#368`.

---

## Repository Contents

| Path | Description |
|---|---|
| `benchmarks/bench_opengl_quadro.py` | Zero-dependency Windows Python + OpenGL 4.6 FBO (`1920×1080`) benchmark for `0x823808` Quadro paths (`GL_LINE_SMOOTH`, `GL_LIGHT_MODEL_TWO_SIDE`, wireframe, controls) |
| `benchmarks/bench_cublas_gemm.py` | Standalone Windows Python + `cublas64_12.dll` `8192×8192` GEMM benchmark (`FP32`, `TF32`, `BF16`, `FP16`) with `nvidia-smi` telemetry & throttle counters |
| `tools/ga102_silicon_tuner.py` | Unified pure-NVAPI runtime tuner (`XBARCLK` `0xD14B69CF` single-dword guard, EDCC-safe `MCLK <= +1200 MHz`, `thermPol[2] <= 90 °C`, `NVVDD <= 1.125 V` with `MSVDD` untouched, Win32 `SetConsoleCtrlHandler` + `0.5 s` thermal/OCP auto-revert watchdog) |
| `tools/nvapi_volt_unlock.py` | Pure-NVAPI (`0x87C55C8A`) NVVDD rail-limit unlocker (hard-clamped `<=1.125 V`, Stage-2 OCP pre-flight check, `0.5 s` thermal watchdog with auto-revert) |
| `results/ab-gap-proofs-20261228.json` | Complete same-boot A/B proof JSON (OpenGL Quadro, Tensor LOCKED vs UNLOCKED, `350–500 W` VIX scaling) |
| `results/bench-unlocked-500w-20261228.json` | `500 W` peak cuBLAS run (`497.4 W` peak, `0 us` HW slowdown) |
| `results/bench-cublas13-stage2-ocp-20261229.json` | Sanitized Stage-2 VIX OCP + Pure-NVAPI `1.125 V` cuBLAS 13 (`8192×8192`), NVVDD slot canary, per-channel telemetry (`ch18/19/20/6`), and 85-min GTA 6 summary |
| `results/bench-full-4way-stack-20261229.json` | Sanitized first-ever Full 4-Way Stack (`2×` Tensor + Quadro `0x823808` + Stage-2 `330 A` OCP + `1.125 V`) `cuBLAS 13` (`8192×8192`) benchmark & telemetry JSON |
| `results/bench-xbarclk-gddr6x-6way-20261229.json` | Sanitized `XBARCLK` canary & ladder, warm-`T_j` GDDR6X PAM4/EDCC rollover sweep (`+0..+1600 MHz`), `thermPol[2]` `83→90→83 °C` proof, 6-Way Stack L2/VRAM/`cuBLAS 13` runs, and stock-restore JSON |
| `results/compat-profile-3080ti-fe-sanitized.json` | Sanitized `tools/collect_compat.py` profile (89 fields, 16 verdicts) |
| `results/ssdiag-ovr-probe-20261228.txt` | Sanitized Windows `ssdiag 0.9.12 --ovr-race` readback output |
| `reports/` | Hardware reports & upstream write-ups (`#169`, `#373`, VIX `#51`, `stage2-ocp-and-nvapi-1125mv.md`, `round10-swiff-and-kernel-audit.md`, and `xbarclk-gddr6x-and-silicon-closure.md`) |
| `patches/ga102-rounds5-9-diag.patch` | Reference diagnostic patch (against `nv-uefi-unlocker` `8b52895`) used for GA102 Rounds 5–9 read/sense controller probing |

---

## Running the Benchmarks & NVAPI Voltage Tool (Windows)

```powershell
# 1. OpenGL 4.6 Quadro CAD A/B benchmark (uses built-in Windows opengl32.dll, zero pip installs)
python benchmarks/bench_opengl_quadro.py

# 2. cuBLAS 12 Tensor / Power benchmark (auto-detects CUDA_DLL_DIR, CUDA_PATH\bin, or Ollama cuda_v12)
python benchmarks/bench_cublas_gemm.py tensor
python benchmarks/bench_cublas_gemm.py power

# 3. Unified GA102 Silicon Tuner (XBAR +210 / EDCC-safe MCLK +1050 / 90 C / optional 1.125 V NVVDD + 0.5 s watchdog)
python tools/ga102_silicon_tuner.py --status
python tools/ga102_silicon_tuner.py --profile daily
python tools/ga102_silicon_tuner.py --profile max
python tools/ga102_silicon_tuner.py --reset

# 4. Standalone Pure-NVAPI NVVDD rail-limit status / 1.125 V unlock / reset
python tools/nvapi_volt_unlock.py --status
python tools/nvapi_volt_unlock.py --target-mv 1125
python tools/nvapi_volt_unlock.py --reset
```

> **Thermal & OCP safety warning (`tools/nvapi_volt_unlock.py`):** Raising NVVDD above stock `1.081 V` increases die power density and VRM current. Always pair `>1.100 V` with a raised Stage-2 NVVDD OCP limit (`Row 13 > 270 A`) so workloads do not fake-pass under OCP throttling, keep the default `0.5 s` thermal watchdog active (`87 °C` core / `95 °C` hotspot / `100 °C` GDDR6X auto-revert), and stay within `<=1.125 V` on stock Founders Edition air cooling.

---

## License & Disclosure

- **License:** `GPL-2.0-only` (matching `physicsdolphin/nv-uefi-unlocker`).
- **Disclosure:** AI-assisted experiment scripting, register analysis, benchmark authoring, and documentation drafting; all hardware runs, readbacks, and benchmarks were executed directly on physical hardware by the card owner (`hawtmale-oss`).
