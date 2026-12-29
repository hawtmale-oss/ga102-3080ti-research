# GA102 Hidden `XBARCLK` / L2 / `SYSCLK` / `VIDCLK` Unlock, GDDR6X PAM4/EDCC Rollover Study & Bit-Exact Silicon-Forensics Closure

Hardware breakthroughs, reproducible live telemetry, and bit-exact silicon forensics closure on an **NVIDIA GeForce RTX 3080 Ti Founders Edition (`GA102`, `PG133 SKU 18`, PCI `10de:2208`, SUBSYS `1535:10DE`, `PMC_BOOT_0 = 0xb72000a1`, stock VBIOS `94.02.71.00.ca`, Windows 11 26H2, NVIDIA Driver `621.47` LEGACY, Secure Boot ON [MOK], ReBAR 16 GiB)**.

All live tests were executed on top of our zero-flash `2×` Tensor (`SS0/SS1`) + Quadro (`0x823808`) + Stage-2 VIX OCP (`500 W / 330 A / 125 W / 21.5 A`, PCIe slot untouched `66/78 W`) stack using **100% volatile NVAPI calls only** (`0` OTP writes, `0` SPI flashes, `0` fan/registry mutations, `0` watchdog trips across `112` polls, and verified exact stock restore). Sanitized telemetry is archived in [`results/bench-xbarclk-gddr6x-6way-20261229.json`](../results/bench-xbarclk-gddr6x-6way-20261229.json) and the unified thermal-guarded tuner is published at [`tools/ga102_silicon_tuner.py`](../tools/ga102_silicon_tuner.py).

> **Active Malware Warning (`nv-uefi-unlocker#368`):** An active malware campaign is posting comments on Ampere unlock issues claiming `"34 → 36 TPC"` software SM unlocks via obfuscated PowerShell (`iex (irm ...)` → `logsys[.]sbs`). Do **not** execute any PowerShell script or unverified binary claiming a software SM unlock on retail Ampere cards — Section 5 below proves with bit-exact silicon evidence that re-enabling fused-off TPCs on retail `DSOV = 1` GA102 silicon is physically impossible in software or firmware.

> [!CAUTION]
> **Do NOT Set `RMForceStaticBar1 = 2` (Reverted `621.47` Kernel-RM Registry Batch):** On the first normal boot after adding the 3 `621.47` Kernel-RM registry tweaks documented in the earlier Round 10 static audit (`RML2MaxWaysSysmem = 0`, `RmSetPCIERelaxedOrdering = 1`, **`RMForceStaticBar1 = 2`**), Windows 11 `26H2` (`26300.10251`) + Driver `621.47` + 16 GiB ReBAR crashed on boot and required Safe Mode / Linux `hivexsh` BCD recovery. Removing those 3 registry keys immediately restored clean normal Windows boot on the first try. Leave `RMForceStaticBar1` unset (stock) and rely strictly on the volatile NVAPI stack (`tools/ga102_silicon_tuner.py`).

---

## 1. Pure-NVAPI `XBARCLK` / 6 MiB L2 Cache / `SYSCLK` / `VIDCLK` Unlock (`0xD14B69CF`)

### 1.1 Why `XBARCLK` Was Hidden & Why Rail 1 `MSVDD` Matters
Static parsing of stock VBIOS `94.02.71.00.ca` clock-domain tables (`BIT C+0x08 @ 0x88A6A`, `ver=0x40, ecnt=10, stride=19 B`; `BIT C+0x0C @ 0x269D7`, entries `@ 0x269DF`, `stride=27 B`) solved why HWiNFO64 always showed `XBAR = 1,860 MHz` and `SYS = 1,650 MHz` even when `GPC` ran `2,235 MHz`:

- **`prog[12]` `GPC` (`@ 0x26B23`, `fmax = 2,400 MHz`, `equ[29]`):** Runs on **Rail 0 `NVVDD`** (`01 0c 0c / 00 ff ff`), has no slaved domains, and is exposed to consumer tools (`ClientClkVfPointsSetControl 0x0733E009` / MSI Afterburner, `dom[0]`).
- **`prog[13]` `XBAR` (`@ 0x26B3E`, `fmax = 2,400 MHz`, `equ[108] = 0.9500×` stock `GPC`):** Runs on **Rail 1 `MSVDD`** (`00 ff ff / 01 0d 0d`; stock `VRel = 1.08125 V`, `VAlt/VOV = 1.100 V`) and is the **hardware master clock** for:
  - **`VID` (`dom[5]`): `93%` of `XBAR`** (`1,725 MHz` @ `1,860 MHz` `XBAR`)
  - **`SYS` (`dom[3]`): `89%` of `XBAR`** (`1,650 MHz` @ `1,860 MHz` `XBAR`)
  - **`HOST` (`dom[9]`): `99%` of `XBAR`** (capped at `1,350 MHz` ceiling)
  - Plus the entire **6 MiB L2 cache and GPC↔FBP crossbar fabric**.
- **Two key architectural consequences:**
  1. Consumer NVAPI completely hides `XBAR` (`dom[1]` and internal VF curve `pt[127..253]`). Even raising `NVVDD` to `1.125 V` does **not** raise Rail 1 `MSVDD`, leaving `XBAR` stranded at `1,800–1,875 MHz` (`81–84%` of an overclocked `GPC`).
  2. `XBAR` overclocking loads **Rail 1 `MSVDD` (`ch[20]`)** rather than `NVVDD` (`ch[19]`), so stability and current headroom depend on stock `MSVDD = 1.08125 V` and VBIOS Row 18 (`121.5 / 135.0 A` BA OCP).

### 1.2 Zero-VBIOS-Edit Internal NVAPI Path (`621.47` LEGACY)
1. `BIT C+0x08` (`@ 0x88A6A`) **already permits `[-1,000 .. +1,000 MHz]`** deltas on `XBAR`, `SYS`, and `VID` (`DRAM` permits `[-1,000 .. +3,000 MHz]`, `HOST` permits `[-1,000 .. 0 MHz]`) — **zero VIX clock-table edits are needed**.
2. Live read-only `IntVfGetInfo (0x8895B510, v2:0x000267FC, stride=0x68)` exposes all `254` internal VF points: `pt[0..126]` (`GPC`, `0x008C..0x33BC`, `450 .. 1,237.5 mV`; `1.08125 V @ 0x2994`) and **`pt[127..253]` (`XBAR`, `0x3424..0x6754`, `450 .. 1,237.5 mV`; `1.08125 V @ 0x5D2C`)** *(note: both curves start at `450 mV`, while `500 mV` sits at `pt[8]` / `pt[135]`)*.
3. In installed `621.47` `nvlddmkm.sys`, **`ClkDomainsSetControl (NVAPI 0xD14B69CF → RM 0x2080D01C, paramSize = 0x83C)`** and **`ClkVfPointsSetControl (NVAPI 0xFEC00D04 → RM 0x2080D024, paramSize = 0x1020C)`** both carry **`flags = 0x44`** — identical to proven `VoltVoltRailsSetControl (0x2080F214)`.
4. **Safe read-modify-write protocol:** Allocate a `128 KiB` (`0x20000`) buffer, call `ClkDomainsGetControl (0xF58938F5, v2:0x000261A4)` with `mask = 1 << 1` at **`+0x08`** twice (confirming identical snapshots and `mode == 10`), mutate **only the single signed `int32` kHz dword at byte offset `0x534`** (`0x124 + 1 × 0x304 + 0x10C`), assert a single-dword diff `[0x534]`, and commit via `0xD14B69CF`.

### 1.3 Live Hardware Proof — Phase 1A (`+30 MHz` Canary, `0x527FC458` Direct Counters)
Under `2.2 s` `.cg` bypass-L1 L2 load (`p1a_xbar_canary`, stock `MSVDD = 1.08125 V`):

| Domain | Pre-Canary `+0 MHz` | Canary `+30 MHz` (`rc=0`, rb `30000 kHz`) | Post-Restore `+0 MHz` | Behavior |
| --- | ---: | ---: | ---: | --- |
| **`XBAR` programmed** (`0x1BD69F49`) | `1,860.0 MHz` | **`1,890.0 MHz`** (`+30.0`) | `1,860.0 MHz` | Exact `+30 MHz` step & restore |
| **`XBAR` direct HW** (`0x527FC458`) | `1,856.89 MHz` | **`1,880.38 MHz`** (`+23.49`) | `1,851.30 MHz` | Direct silicon PLL confirmation |
| **`SYS` programmed** (`89%` slave) | `1,650.0 MHz` | **`1,680.0 MHz`** (`+30.0`) | `1,650.0 MHz` | Auto-scaled 1:1 with `XBAR` |
| **`SYS` direct HW** (`0x527FC458`) | `1,647.17 MHz` | **`1,669.38 MHz`** (`+22.21`) | `1,638.14 MHz` | Direct silicon PLL confirmation |
| **`VID` programmed** (`93%` slave) | `1,725.0 MHz` | **`1,755.0 MHz`** (`+30.0`) | `1,725.0 MHz` | Auto-scaled 1:1 (HW `B`: `1,721.89` max pre / `1,721.69` post → `1,748.30 MHz`) |
| `GPC` / `DRAM` / `HUB` / `HOST` prog | `2,115 / 9,502 / 450 / 1,350` | `2,115 / 9,502 / 450 / 1,350` | `2,115 / 9,502 / 450 / 1,350` | Completely untouched |

### 1.4 Live Stepped Ladder (`+0 .. +300 MHz`) & Pure-`XBAR` Head-to-Head (`cuBLAS 13`)
Stepping `XBAR` from `+0` to `+300 MHz` at fixed `GPC = 2,100 MHz`, stock `9,502 MHz` VRAM, and stock `MSVDD = 1.08125 V` (`p1b_xbar_ladder_bench`):

| `XBAR` Offset | `XBAR` Prog / HW (`MHz`) | `SYS` Prog / HW (`MHz`) | `VID` Prog (`MHz`) | 6 MiB L2 Read Med (`GB/s`) | 6 MiB L2 Copy Med / Max (`GB/s`) | L2 Random Lat Med (`ns`) | `MSVDD ch[20]` Max (`A`) | L2 Bit Errors |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `+0 MHz` | `1,860 / 1,852.37` | `1,650 / 1,642.18` | `1,725` | `1,924.01` | `2,977.47 / 3,173.55` | `306.46` | `65.45 A` | `0` |
| `+60 MHz` | `1,920 / 1,911.28` | `1,695 / 1,695.12` | `1,785` | `1,970.28` | `3,086.03 / 3,144.32` | `303.28` | `76.82 A` | `0` |
| `+120 MHz` | `1,980 / 1,970.30` | `1,755 / 1,744.29` | `1,830` | `2,028.62` | `3,042.57 / 3,123.61` | `298.35` | `68.23 A` | `0` |
| `+180 MHz` | `2,040 / 2,033.15` | `1,815 / 1,805.70` | `1,890` | `2,123.99` | **`3,343.67 / 3,884.92`** | **`291.73`** | `70.83 A` | `0` |
| **`+240 MHz`** | **`2,055 / 2,055.61`** | **`1,815 / 1,817.51`** | **`1,905`** | **`2,163.13` (`+12.4%`)** | `3,017.08 / 3,127.59` | `294.44` | `68.70 A` | `0` |
| `+300 MHz` | `2,055 / 2,052.38` | `1,815 / 1,813.88` | `1,905` | `2,088.38` | `3,087.66 / 3,165.38` | `296.01` | `63.29 A` | `0` *(VFE plateau)* |

**Head-to-head pure-`XBAR` A/B (`+0 MHz` vs safe peak `+210 MHz`, stock `1.08125 V`, stock `9,501 MHz` VRAM, `<5 W` TGP delta):**
- **6 MiB L2 (`.cg` bypass-L1):** Read `1,936.13 → 2,080.13 GB/s` (**`+7.4%`**), Random-Stride Latency `310.40 → 295.92 ns` (**`-4.7%`**), `XBAR` HW `1,842.60 → 2,057.98 MHz` (`+215.38 MHz`), `0` bit errors.
- **`cuBLAS 13` (pure `XBAR` scaling):**

| Workload | `+0 MHz` `XBAR` (`GPC` prog) | `+210 MHz` `XBAR` (`GPC` prog) | Delta | Notes |
| --- | ---: | ---: | ---: | --- |
| `4096×4096 FP16_FP32acc` | `113.69 TF` (`2,100.0`) | **`116.12 TF`** (`2,100.0`) | **`+2.14%`** | Strictly `GPC`-matched |
| `4096×4096 BF16_FP32acc` | `115.69 TF` (`2,100.0`) | **`119.49 TF`** (`2,100.0`) | **`+3.28%`** | Strictly `GPC`-matched |
| `4096×4096 FP16_FP16acc` | `119.65 TF` (`2,100.0`) | `119.53 TF` (`2,100.0`) | `-0.10%` | Strictly `GPC`-matched (compute-bound) |
| `4096×4096 FP32_CUDA` | `23.06 TF` (`2,100.0`) | **`23.58 TF`** (`2,100.0`) | **`+2.25%`** | Strictly `GPC`-matched |
| `8192×8192 FP16_FP32acc` | `115.43 TF` (`2,040.0`) | **`119.08 TF`** (`2,010.0`) | **`+3.16%`** | Gained `+3.16%` despite `GPC` `30 MHz` *lower* |
| `8192×8192 BF16_FP32acc` | `118.26 TF` (`2,100.0`) | **`121.34 TF`** (`2,115.0`) | **`+2.60%`** | Includes `+15 MHz` (`+0.71%`) `GPC` delta; **pure `XBAR` ≈ `+1.9%`** |
| `8192×8192 FP16_FP16acc` | `118.77 TF` (`2,115.0`) | **`122.69 TF`** (`2,115.0`) | **`+3.30%` (`+3.92 TF`)** | Strictly `GPC`-matched |
| `8192×8192 FP32_CUDA` | `24.80 TF` (`2,115.0`) | **`25.23 TF`** (`2,115.0`) | **`+1.73%`** | Strictly `GPC`-matched |

> **Row 18 (`MSVDD` BA OCP `121.5 / 135.0 A`) Headroom & Exact ROM Offset:** Across all ladder and 6-way tests, `MSVDD ch[20]` peaked at **`83.46 A`** (`<62%` of stock `135 A`), confirming Row 18 does **not** bottleneck maxed `XBAR` OC at stock `MSVDD`. For VIX reference on `94.02.71.00.ca`, the actual `<II` `121,500 / 135,000 mA` payload sits at **`ROM 0x87678` / `loader 0x70C78` (`rated`)** and **`ROM 0x8767C` / `loader 0x70C7C` (`max`)** — **not** `0x87672` (which is Row 18's 6-byte header `10 14 01 00 00 00`).

### 1.5 `ClkPropTopRels` (`0xCBFF71D0 → 0xEF3D20EA`) `GPC→XBAR` Ratio Unlock (`0.95× → 1.00× → 1.05×`)
Even with `XBAR +210/+240 MHz` via `ClkDomainsSetControl`, stock VBIOS clock-propagation relation `rel[0]` (`GPC→XBAR`, `UFXP16.16` at byte offset `+0x68` inside `ClkPropTopRelsGetControl 0xCBFF71D0` / `ClkPropTopRelsSetControl 0xEF3D20EA`, RM `0x2080D084`, `v1: 0x0001075C`) still scales `XBAR` at **`0.95×` (`0x0000F330`)** of `GPC` across power-limited clocks. Writing **only the single `+0x68` dword** (with strict single-dword diff guard) unlocks **`1.00×` (`0x00010000`)** and **`1.05×` (`0x00010CCC`)** live on Driver `621.47` (`results/bench-stock-vs-ultra-7way-20261229.json`, `isolated_clk_prop_top_rels_l2_sweep`, fixed `GPC = 2,010.0 MHz`, `NVVDD = 981.25 mV`, `XBAR +240 MHz`):

| `rel[0]` Ratio (`+0x68`) | `XBAR` Prog / HW (`MHz`) | `SYS` / `VID` Prog (`MHz`) | `MSVDD` (`mV` / `ch[20]` max) | 6 MiB L2 Read (`GB/s`) | 6 MiB L2 Copy (`GB/s`) | L2 Lat (`ns`) | L2 Bit Errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `0.95×` stock (`0x0000F330`) | `1,905.0 / 1,904.23` | `1,695 / 1,770` | `912.5 mV` / `60.01 A` | `2,382.22` | `3,605.11` | `138.63` | `0` |
| **`1.00×`** (`0x00010000`) | `2,010.0 / 2,007.08` | `1,785 / 1,860` | `981.25 mV` / `69.16 A` | **`2,516.83` (`+5.65%`)** | `3,613.07` (`+0.22%`) | **`128.62` (`-7.22%`)** | **`0`** |
| **`1.05×`** (`0x00010CCC`) | **`2,100.0 / 2,099.06`** | **`1,860 / 1,950`** | **`1,081.25 mV` / `82.22 A`** (`55.6 °C`) | **`2,644.32` (`+11.00%`)** | **`3,712.95` (`+2.99%`)** | `130.21` (`-6.07%`) | **`0`** |

> [!CAUTION]
> **Hard `XBAR` Silicon Wall (`1.08×` / `~2,175 MHz` TDR):** Pushing Step 4 to **`1.08×` (`0x0001147A`) + `XBAR +270 MHz` + `MSVDD 1,100 mV`** (targeting `~2,175 MHz XBAR`) immediately tripped **`CUDA Driver error 999 in dtoh` → Windows TDR → OS reboot (`Kernel-Power 41`)**. Keep **Rail 1 `MSVDD` strictly at stock `1,081.25 mV` (`pt[228]`)** and cap `--xbar-ratio <= 1.05` — stock `MSVDD` physically caps `XBAR <= 2,070 MHz` (`+210`) / `<= 2,100 MHz` (`+240`), preventing overshoot.

### 1.6 Same-Boot Stock `350 W` vs 7-Way Ultra Tier Comparison (`results/bench-stock-vs-ultra-7way-20261229.json`)
Controlled same-boot 4-tier sweep comparing true `0`-delta stock GPC VF & `350 W` PL (`T0_STOCK_350W`) against `T1_6WAY_MAX_095X` (`500 W / 1.125 V / XBAR +210 / 0.95× / MCLK +1050`), `T2_ULTRA_DAILY_100X` (`1.00×`), and `T3_ULTRA_PEAK_105X` (`XBAR +240 / 1.05× / MCLK +1200`), with **`MSVDD` strictly stock `1,081.25 mV` `[0]*6` across all tiers**, `0` crashes, `0` PAM4 bit errors, and verified `RESTORE: PASS` (`0x0000F330` restored). Boot-time `2×` Tensor + Quadro UEFI unlocks were active across `T0..T3`; the pre-UEFI factory locked baseline from [`results/ab-gap-proofs-20261228.json`](../results/ab-gap-proofs-20261228.json) is shown alongside for end-to-end gain vs stock retail silicon:

| Workload (`cuBLAS 13` Random High-Power / CUDA STREAM) | Pre-UEFI Factory Stock *(ref)* | `T0_STOCK_350W` (`350 W`, stock VF, `0.95×`) | `T1_6WAY_MAX_095X` (`500 W`, `0.95×`, `+1050`) | `T2_ULTRA_DAILY_100X` (`500 W`, `1.00×`, `+1050`) | `T3_ULTRA_PEAK_105X` (`500 W`, `1.05×`, `+1200`) | Peak Gain |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **VRAM STREAM Copy (`512 MiB`, `0` PAM4 err)** | — | `816.01 GB/s` | `910.44 GB/s` | `911.31 GB/s` | **`923.30 GB/s`** | **`+13.1%`** vs `T0` |
| **VRAM STREAM Triad (`512 MiB`, `0` PAM4 err)** | — | `824.93 GB/s` | `921.96 GB/s` | `920.88 GB/s` | **`924.13 GB/s`** | **`+12.0%`** vs `T0` |
| **6 MiB L2 Read (`3.0 MiB` buf)** | — | `1,982.85 GB/s` (`155.86 ns`) | `2,158.22 GB/s` (`142.83 ns`, `-8.4%`) | **`2,164.47 GB/s`** (`154.43 ns`) | `1,919.14` *(max `2,197.65`)* | **`+9.2%`** (`+11.0%` @ `2,644.3` isolated) |
| **`8192×8192 BF16_FP32acc` (`2×`)** | `68.47 TF` | `115.36 TF` | **`136.80 TF`** | `136.75 TF` *(XBAR `1,800` 1:1)* | `135.48 TF` | **`+18.6%`** vs `350 W` · **`+99.8% (2.00×)`** vs factory |
| **`8192×8192 FP16_FP32acc` (`2×`)** | `68.43 TF` | `112.42 TF` | **`134.01 TF`** | `133.11 TF` | `133.25 TF` | **`+19.2%`** vs `350 W` · **`+95.8% (1.96×)`** vs factory |
| **`8192×8192 FP16_FP16acc`** | `106.09 TF` | `119.11 TF` | **`138.77 TF`** | `138.27 TF` | `126.34 TF` | **`+16.5%`** vs `350 W` |
| **`8192×8192 TF32_FP32acc` (`2×`)** | `39.31 TF` | `62.29 TF` | **`72.56 TF`** | `72.11 TF` | `65.14 TF` | **`+16.5%`** vs `350 W` · **`+84.6% (1.85×)`** vs factory |
| **`8192×8192 FP32_CUDA`** | `23.12 TF` | `25.19 TF` | **`29.26 TF`** | `27.79 TF` | `29.13 TF` | **`+16.2%`** vs `350 W` |
| **`4096×4096 BF16_FP32acc` (`2×`)** | — | `117.04 TF` | **`136.69 TF`** (`GPC 2,175`) | `136.36 TF` (`XBAR 2,070`) | `121.59 TF` | **`+16.8%`** vs `350 W` |

- **Honest power-budget takeaway:** On `500 W` power-limited dense GEMM, **`T1 (0.95×)`** leads slightly because `1.00×` / `1.05×` raise `MSVDD` current (`ch[20]` up to `95.3–102.7 A`), trading `~20–30 W` inside the `500 W` TGP cap. On sub-`500 W` / L2-bound workloads (and `T2 1.00×` within `<0.5%` on dense compute), **`1.00×`** delivers true 1:1 `XBAR = GPC` (`+5.65%` L2 Read, `-7.22%` L2 Lat), while **`1.05×` (`T3`)** is strictly for L2-bound peak benchmarking (`2,644.32 GB/s` L2 Read `+11.00%`, `923.30 GB/s` VRAM Copy).

---

## 2. Warm-`T_j` (`76–78 °C`) GDDR6X PAM4/EDCC Rollover Discovery (`>1 TB/s` Safe Ceiling)

Static decoding of `stock-3080ti-fe-memory.json` proves Micron `MT61K256M32JE-19G` Band 6 (`8,500–16,383 MHz`) holds **flat Timing `idx 0`** (`CL=30 / tRAS=60 / tRC=96 / tRFC=262 / tRP=36 / tWR=38`) across all 9 present straps (`0..7, 9`; strap 8 absent) with zero loose-timing strap cliff, while VBIOS/NVAPI allow up to `+3,000 MHz`.

However, GDDR6X PAM4 links silently replay errored frames via Error Detection and Correction / Command-Address replay (EDCC) long before producing bit corruption or driver crashes. Pre-warming GDDR6X to realistic load temperature (`T_j = 76–78 °C`) and sweeping `512 MiB` `.cs` CUDA STREAM (`Copy`, `Triad`, `D2D`) + `256 MiB × 10` high-transition PAM4 bit-exact CRC checks (`p2_gddr6x_ecc_sweep` & `p2b_rollover_confirm`) exposed a massive silent cliff right above `+1,200 MHz`:

| `MCLK` Offset | Eff. Clock (`MHz`) | Theo BW (`GB/s`) | Run 2 Copy (`GB/s`) | Run 2 Triad (`GB/s`) | Run 2 D2D (`GB/s`) | Copy Eff | Copy `p99/med` | PAM4 CRC Errors | Status |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `+0 MHz` *(stock)* | `9,502` | `912.2` | `638.11` | `642.20` | `638.66` | `70.0%` | `+3.06%` | `0` | Baseline (`Run 1 Copy: 630.16`) |
| `+800 MHz` | `10,302` | `989.0` | `685.46` | `693.53` | `701.36` | `69.3%` | `+3.72%` | `0` | Clean scaling |
| `+1,000 MHz` | `10,502` | `1,008.2` | `709.69` | `723.43` | `723.65` | `70.4%` | `+4.67%` | `0` | Matches RTX 3090 Ti (`>1 TB/s`) |
| `+1,100 MHz` | `10,602` | `1,017.8` | `719.64` | `720.47` | `731.19` | `70.7%` | `+5.68%` | `0` | Clean scaling |
| **`+1,200 MHz`** | **`10,702`** | **`1,027.4`** | **`721.54`** *(R1: **`731.19`**)* | **`736.40`** | **`741.05`** *(R1: **`741.65`**)* | **`70.2%`** *(R1: **`71.2%`**)* | `+5.71%` | **`0`** | **PEAK CLEAN (`+16.0%` D2D / `+14.7%` Triad)** |
| `+1,300 MHz` | `10,802` | `1,037.0` | `729.23` *(R1: `711.90`)* | `706.18` | `710.78` | `70.3%` *(R1: `68.6%`)* | `+2.56%` | `0` | **EDCC retry onset** (`-4.1%` Triad/D2D; R1 stopped) |
| `+1,400 MHz` | `10,902` | `1,046.6` | `481.52` | `461.17` | `473.56` | `46.0%` | **`+8.24%`** | `0` | **Silent collapse (`-36%`, `0` CRC errors!)** |
| **`+1,500 MHz`** | **`11,002`** | **`1,056.2`** | **`192.62`** | **`215.33`** | **`227.46`** | **`18.2%`** | `+3.77%` | **`0`** | **CATASTROPHIC REPLAY STORM (`-70%` to `-73%`!)** |
| `+1,600 MHz` | `11,102` | `1,065.8` | `87.00` | `107.07` | `85.90` | `8.2%` | `+1.44%` | `0` | **`-88%` replay stall (`T_j` even drops to `69.6 °C`!)** |

- **Practical takeaway:** An unverified `+1,500 / +1,511 MHz` GDDR6X overclock passes visual/CRC checks while silently losing **`~70%`** of real VRAM bandwidth to PAM4 replays (and even looks "cool" because stalled memory controllers draw `93 W` less power!).
- **Recommended daily setting (`MCLK_peak - 150 MHz`):** **`+1,050 MHz`** (`10,551 MHz`, `21.10 Gbps`, **`1,012.9 GB/s` theoretical** — `250 MHz` below EDCC onset and **`3.2×–3.8×` faster in real bandwidth** than `+1,500 MHz`).

---

## 3. Acoustic Target `thermPol[2] (83 → 90 °C)` & Ultimate 6-Way Stack Showcase

### 3.1 Boost 4.0 VFE Telemetry, `PERF_CF`, & `thermPol[2]` Proof
- **Live Fused Silicon Quality (`PerfVfeVarGetInfo 0xB9DA41D6`):** `SPEEDO = 1873`, `SPEEDO2 = 1431`, factory bin `var[25] = -6` (`-10 MHz @ 1.08125 V`). Exact Boost 4.0 thermal slope from `BIT P+0x20` is `-2.46 MHz/°C` at `1.08125 V` (`-2.73 MHz/°C` at `1.125 V`). `PERF_CF` (`0xAFF54A75` / `0x153DE751`) confirms `16` active controllers (`mask 0x000FAE7F`) and `8` active policies (`mask 0xFF`).
- **`thermPol[2]` (`0xE9C425A1` → `0x34C0B13D → RM 0x2080C52D, flags=0x44`):** Verified live `83.0 → 90.0 → 83.0 °C` identically in NVAPI and `nvidia-smi` (`Max Operating = 93 °C`, `Slowdown = 95 °C`, `Shutdown = 98 °C`, and fan curve 100% untouched), eliminating premature `83 °C` acoustic boost clipping during `81–85.5 °C` gaming loads.

### 3.2 Ultimate 6-Way Stack Showcase (`p3_6way_showcase` & `p3b_6way_clean_cublas`)
All six verified layers active simultaneously (`2×` Tensor + Quadro `0x823808` + Stage-2 VIX `500 W / 330 A / 125 W / 21.5 A` + `1.125 V` NVVDD [stock `1.08125 V` MSVDD] + `XBAR +210 MHz` + `MCLK +1,200 MHz` + `thermPol[2] 90 °C`):

- **6 MiB L2 Cache (`p3`):** Read **`2,111.34 GB/s` (`+9.1%` vs `1,936.13`)**, Copy **`3,461.41 GB/s`** (max **`3,741.78 GB/s`**), Random-Stride Latency **`275.43 ns` (`-11.3%` vs `310.40 ns`)**, direct HW `XBAR = 2,060.55 MHz` (`SYS = 1,822.08 MHz`, `GPC = 2,154.14 MHz`), `0` bit errors.
- **GDDR6X VRAM (`p3`):** Copy **`752.30 GB/s`** (`p99 +3.01%`), Triad **`762.76 GB/s` (`+18.8%` vs `642.20`)**, D2D **`754.07 GB/s` (`+18.1%` vs `638.66`)**, `0` PAM4 bit errors.
- **`cuBLAS 13` `8192×8192` — Per-Run Verbatim Breakdown (Zero Cross-Run Merging):**

| Run (6-Way Stack, `XBAR +210`, `MCLK +1200`, `90 °C`) | `FP16_FP32acc` (`2×`) | `BF16_FP32acc` (`2×`) | `FP16_FP16acc` | `TF32_FP32acc` (`2×`) | `FP32_CUDA` |
| --- | ---: | ---: | ---: | ---: | ---: |
| **`p3b clean_6way_1081mv` (`1.08125 V`, `const`)** | `108.87 TF` *(1,665 MHz ramp)* | **`122.06 TF`** | `123.37 TF` | `64.15 TF` | **`25.29 TF`** |
| **`p3b clean_6way_1125mv` (`1.125 V`, `const`)** | `117.51 TF` | `121.68 TF` | **`123.68 TF`** | `65.89 TF` | `24.77 TF` |
| **`p3 showcase_cublas_8192` (`1.125 V` in-proc, `const`)** | **`118.28 TF`** | `120.87 TF` | `123.12 TF` | **`66.36 TF`** | `25.24 TF` |
| `p3b clean_6way_1081mv` (`1.08125 V`, `random_high_power`) | `109.23 TF` | `110.83 TF` | `113.47 TF` | `59.95 TF` | `24.30 TF` |
| `p3b clean_6way_1125mv` (`1.125 V`, `random_high_power`) | `107.74 TF` | `110.00 TF` | `111.43 TF` | `57.87 TF` | `23.55 TF` |
| `p3 showcase_cublas_8192` (`1.125 V` in-proc, `random_high_power`) | `108.53 TF` | `110.64 TF` | `113.28 TF` | `58.60 TF` | `23.96 TF` |

- **Combined Watchdog Peaks (`0` trips across `112` polls — `49` in `p3` + `63` in `p3b`):** `T_core = 72.34 °C`, `T_hot = 81.12 °C`, `T_j = 79.94 °C`, **`MSVDD ch[20] = 83.46 A`**, `NVVDD ch[19] = 296.56 A`, `TGP = 506.35 W`.
- **Verified Exact Stock Restore (`live_stock_restore`):** `all_stock_restored_exact = true` (`XBAR = +0 kHz`, `DRAM_dom = +0 kHz`, `MCLK pt[127..131] = [0]*5`, `NVVDD = 1,081.25 mV`, `MSVDD = 1,081.25 mV`, `thermPol[2] = 83.0 °C` in NVAPI & `nvidia-smi`, monotonic GPC VF curve).

---

## 4. Unified Thermal-Guarded Tuner (`tools/ga102_silicon_tuner.py`)

[`tools/ga102_silicon_tuner.py`](../tools/ga102_silicon_tuner.py) combines all five volatile NVAPI runtime layers (`XBARCLK`, opt-in `ClkPropTopRels` `--xbar-ratio`, EDCC-safe `MCLK`, `thermPol[2]`, and `NVVDD` rail limit) in one zero-dependency Windows Python CLI:
- **Hard-clamped input bounds:** `XBAR [0..240 MHz]`, opt-in `--xbar-ratio [0.95..1.05]` (stock `0.95×` default; hard-capped below the `1.08×` silicon wall), `MCLK [0..1,200 MHz]` (hard-capped below the `+1,300 MHz` EDCC cliff), `thermPol[2] [65..90 °C]`, `NVVDD [1,081..1,125 mV]` (`MSVDD` strictly untouched at stock `1,081.25 mV`).
- **Pre-flight & write guards:** Double-read + single-dword `0x534` diff guard on `ClkDomainsSetControl`, single-dword `+0x68` diff guard on `ClkPropTopRelsSetControl (0xEF3D20EA)` (`reset_all()` restores stock `0x0000F330`), GPC VF preservation check on `MCLK` writes, and Stage-2 VIX OCP (`>= 500 W` & `>= 300 A` Row 13) pre-flight enforcement before permitting `> 1,100 mV` `NVVDD`.
- **Hardened Win32 auto-revert:** Uses `kernel32.SetConsoleCtrlHandler` across all five console events (`CTRL_C`, `CTRL_BREAK`, `CTRL_CLOSE`, `CTRL_LOGOFF`, `CTRL_SHUTDOWN`) plus `SIGINT`/`SIGTERM` and a `0.5 s` safety watchdog (`T_core >= 87 °C`, `T_hot >= 95 °C`, `T_j >= 100 °C`, `MSVDD >= 118 A`, `NVVDD >= 340 A`) so closing the terminal window (`X`), pressing `Ctrl-C`, or hitting any thermal/current limit restores exact stock before exit.

---

## 5. Bit-Exact Silicon-Forensics Closure (`80 → 84 SM`, `NV_FUSE`, `HULK` & 2021–2026 CVEs)

An exhaustive 4-track audit cross-checked live `ssdiag` dumps (Rounds `1/2/5/9/10`, `ssdiag-fuserows`, `ssdiag-extra-ranges-stock`) against `ga102_dev_fuse.h` (`12,678` lines), `NVIDIA/open-gpu-kernel-modules` (`4,058` files), `OE4T/linux-nvgpu` (`2,641` files), mainline Linux `nouveau`, raw stock ROM `94.02.71.00.ca`, and all `225` `NVIDIA/product-security` bulletins (2021–2026):

### 5.1 OTP Row `0x000`/`0x001` (`0x09AABD17`) & Hardware Boot-Time Lockout
- **Bit-exact reconstruction:** Live `row 0x000 = row 0x001 = 0x09AABD17` accounts for **all `29` defined bits `[28:0]`** (`16` set bits: `0, 1, 2, 4, 8, 10, 11, 12, 13, 15, 17, 19, 21, 23, 24, 27` → exact sum `0x09AABD17`, `0` uncovered bits), including:
  - `NV_FUSE_DISABLE_SW_OVERRIDE_STATUS (0x820084)`: **`R--4R` hardware read-only** (`row 0/1[2:2] = 1`, no PRI write alias).
  - `NV_FUSE_OPT_SECURE_FUSE_RESENSE_DISABLE (0x821058)`: `row 0/1[27:27] = 1` (locks out Turing-style resense).
  - `PRIV_SEC_EN = 1`, `SOURCE_ISOLATION_EN = 1`, and all 6 `OPT_SECURE_*_DEBUG_DIS = 1`.
- **Pre-firmware hardware timing:** On `PERST#` release, the autonomous `NV_FUSE_FUSECTRL (0x820000)` hardware FSM runs `RESET → POST_RESET → STATE_LOAD_ROW0 → STATE_LOAD_ROW1 → OTP/FF/IFF sense → IDLE (0xE0040000)`, latching `DSOV = 1` and `RESENSE_DISABLE = 1` **before `IFR`, Boot ROM, `FWSEC-SB`, `DEVINIT`, `FWSEC-FRTS`, `Booter`, `HULK`, or `GSP-RM` ever execute**.
- **Chain-1 TPC cuts vs AON Feature Overrides:** The two disabled TPCs are Chain-1 FF records (`row 0x126 = 0x010002c1`, linear bit `126` → `GPC0.TPC0` `0x820760 = 1`; `row 0x127 = 0x00080301`, linear bit `132` → `GPC1.TPC0` `0x820764 = 1`) inside the `DSOV`-locked OPT bank. By contrast, `OPT_FEATURE_FUSES_OVERRIDE_DISABLE (0x8203F0, row 0x10/0x11[31]) = 0`, which is why AON `FEATURE_OVERRIDE_QUADRO (0x823808)` and `SM_SPEED_SELECT (0x823828/2c)` remain software-overridable.
- **Even an authentic signed `HULK` license cannot revive cut TPCs:** Public `open-gpu-kernel-modules` / `linux-nvgpu` / `nouveau` contain zero proprietary `cert20`/`nv_hulk` structs (only `NVDM_TYPE_HULK = 0x11`, `FALCON_UCODE_ENTRY_APPID_FIRMWARE_SEC_LIC = 0x05`, and `DMEM_MAPPER_V3` `CMD_FRTS`/`CMD_SB`). Hardware-wise, because `0x820084` is `R--4R` OTP-latched `1`, `0x821058 = 1`, and `CTRL_OPT_TPC_GPC(i) (0x820838+4i)` / `DISABLE_EXTEND (0x822800+4i)` are strictly **additive-disable (`STATUS = OPT | CTRL_OPT | RECONFIG`)**, clearing `OPT_TPC_DISABLE = 1` lies outside Level-3 firmware capability on retail `DSOV = 1` silicon.

### 5.2 Exhaustive 24 KiB `NV_FUSE` Census (`6,144` Dwords) & Control-Plane Closures
- **`NV_FUSE` (`0x820000..0x825ffc`) census:** Cross-checking all `1,063` strict `4R/4A` definitions (`1,311` unique BAR0 addresses) across Rounds `1/2/5/9` leaves **`0` undocumented live nonzero dwords** and **`0` undocumented non-`0xbadf5040` PRI errors**. Adjacent `0x826000..0x8273fc` (`1,280` dwords) and `0x828000..0x8283fc` (`256` dwords) are **100% `0xbadf1100`** (`0` live registers).
- **Exact `29` differing dwords across Rounds `1/2/5/9`:** **`14` PLMs** (`0x8200d4/e4/e8/ec/f0/f4`, `0x823800`, `0x823b00/04/08/0c/10/18/1c`) + `11` unmasked calibration fuses + `2` feature overrides (`0x823808`, `0x823830`) + `2` R9 probe side effects (`0x820070`, `0x825c14`) = `29` exact.
- **Hidden-command & reload closures:** `FUSECTRL_CMD` is strictly **2-bit `[1:0]` (`0..3` only)**; **`0` `NV_FUSE_RIR*`** and **`0` `NV_FUSE_FUSECLOCK*`** defines exist; `NV_FUSE_DEBUGCTRL (0x820060)` (not `0x8200F0`, which is `IDDQINFO_PRIV_LEVEL_MASK`) has **no Turing bit-5 resense**; **`RESHIFT_* (0x825808..8c)` covers Chains `3..16` only** (Chains `1` [floorsweeping] and `2` [DevID/SKU/speed-select] are physically excluded).
- **Floorsweeping propagation (`PPRIV` / `PTOP` / `PGRAPH` / `DECODE_TRAP` / `BSI` / `XVE` / `JTAG`):**
  - **`NV_PTOP_FS_STATUS_*` does not exist on GA102** (`NV_PTOP` exposes die maxima `0x22430..0x22460` and `NV_PTOP_DEVICE_INFO2 0x22800+4i`).
  - `NV_FUSE_STATUS_OPT_TPC_GPC(g) (0x820c38+4g)` feeds `PPRIV_GPC` combinational isolation (`0x506800 = 0xbadf1300` `"client floorswept"`), `PPRIV_MASTER` (`0x120078=7, 0x120074=6, 0x12006c=12`), and read-only `GPCCS_FS_GPC (0x502608 = 0x00440005)`. `OPT_SECURE_DECODE_TRAP_WR_SECURE (0x8205fc) = 1`, and `DECODE_TRAP` only filters PRI bus transactions — it cannot alter RTL wires from Chain-1 latches.
  - `PGC6_BSI` (`0x8201b8 = 1`), `XVE_RESET_CTRL (0x88700)` (re-senses Row `0/1` and re-locks `DSOV = 1`), and `PJTAG`/`HOST2JTAG`/`IST` (`OPT_CTRL_BLOCK_FUSE_RESET_JTAG_OVERRIDE 0x8207d0 = 1`, `OPT_IST_DISABLE 0x820e18 = 1`, and 8 JTAG/ScanDebug fuses) are all hard-locked.
- **Complete RTX 3080 Ti FE die inventory:** Already 100% full GA102 die on `7/7` GPC, `21/21` PES, `112/112` ROP, `6/6` FBP (`384-bit`), `48/48` L2 (`6 MiB`), `1/1` NVENC (unthrottled), `1/1` OFA, `4/4` Display, PCIe Gen4 x16, and `OPT_GPC2CLK_CAP = 0`. Disabled blocks are all non-defective SKU bins (`*_DEFECTIVE = 0`): `2/42` TPCs (`GPC0.TPC0`, `GPC1.TPC0`), `1/2` NVDEC (`0x820378 = 2`), `1/1` NVLink (`0x820684 = 1`, no FE bridge fingers), `NVJPG` (absent in GA102 RTL), `OPT_VGX_EN = 0`, `OPT_SW_SMC_DISABLE = 1`, and `DEVID_SW_OVERRIDE_DIS = 1`.

### 5.3 2021–2026 NVIDIA CVEs & Anti-Rollback Longevity on `621.47+`
Auditing all `225` `NVIDIA/product-security` bulletins (including Nov 2021 Notice `5263` and Sep 2026 Mega-Bulletin `2026/5861` with `114` CVEs following Jon Pry's *A Canary in the Crypto Mine*, Zenodo `10.5281/zenodo.20916111`) alongside raw `94.02.71.00.ca` ROM descriptors and `open-gpu-kernel-modules` Booter archives proves:
- **`Booter Load` (`ucodeId = 3`, SEC2) — Permanently Open on `621.47+`:** Live `OPT_FPF_SEC2_UCODE3_VERSION (0x824148) = 0x1` (`rev 1`). Across `610.43.02`, `615.71.09`, and rebuilt `620.70.06` (`60,928 B`), `PATCH_META = [fuseVer=1, engineId=1, ucodeId=3]` and `NUM_SIGS = 2` **never bumped** — keeping our SEC2 HS L3 `nv-uefi-unlocker` path valid indefinitely on `621.47+`.
- **`FWSEC` (`app = 0x85`, `ucodeId = 9`, GSP) — Early-2020 `rev 1` Blocked:** Live `OPT_FPF_GSP_UCODE9_VERSION (0x8241E0) = 0x3` (`rev 2`, stock ROM `PMU Lookup @ 0x895f1` `sigVers = 0x0007`) hardware-rejects early-2020 `rev 1`-only GA102 VBIOSes (`sigVers = 0x0001`).

### 5.4 Round 11b (`TEST-FPF-TOCTOU-v2`) Live Silicon Findings (GA102 `10de:2208`, UEFI Pre-Driver)
To close the final theoretical timing/TOCTOU hypotheses around `NV_FUSE_DEBUGCTRL (0x820060)` bit 12 (`RESENSE_FPF_DATA`), `FUSETIME_RD1/RD2`, and live `PMGR I2C` PLMs, **Round 11b (`TEST-FPF-TOCTOU-v2`)** executed strictly zero-OTP volatile probes (`ZERO CMD_WRITE`, `ZERO FUSEPS18_CTRL`, `ZERO FUSEWDATA`, `RD2` never `0`) with all 7 `NV_FUSE` PLMs open (`0x8200d0/dc/e0/e4/f4/f8/fc = 0xffffffff`, `canary1480 = 0xc0de1111`):

- **Live FE `PMGR I2C` PLM Readback (`0xd7a0..0xd7cc`):** `[0xffffffff, 0xffffffff, 0x8014ffcf, 0xffffffff, 0xffffffff, 0xffffffff, 0xffffffff, 0xffffffff, 0xffffffff, 0xffffffff, 0xbadf5040, 0xffffffff]` — directly confirming **`PMGR I2C2 PLM @ 0x0000D7A8 = 0x8014ffcf`** (`SOURCE_ENABLE[31:12] = 0x8014F`, enabling bit 2 = `SEC2`) on this exact RTX 3080 Ti FE while all other 9 I2C ports (`0, 1, 3..9`, plus `0xd7cc`) read `0xffffffff` (`0xd7c8 = 0xbadf5040`).
- **Stage `11-A` (`CALIB`) & Stage `11-B` (`FPF-TRACE` — `DEBUGCTRL` Bit 12 Self-Trigger Proof):**
  - Under stretched `FUSETIME_RD2 = 0x00002000` (calibrated in `11-A`: `polls = 234`, `seq = [0x6, 0x4]`, `rdata = 0x09aabd17`), writing `NV_FUSE_DEBUGCTRL (0x820060) = 0x00001000` (`RESENSE_FPF_DATA`) **self-triggered** `FUSECTRL` directly into `STATE_READ_STROBE (0x6)` (`ctrl_after_dbg = 0xe0060000`, `cmd_issued = false` — no `CMD_SENSE_CTRL (3)` required!).
  - The FPF resense ran **`6,773` polls (`~40 ms`; `polls = 6,788`, `bit12_clr_poll = 6,773`, `LAST-NI` at `poll = 6,772`)** alternating `STATE_READ_SETUP (0x5) <-> STATE_READ_STROBE (0x6)` (`state_mask = 0x00000070`) and auto-cleared bit 12 on return to `0xe0040000`.
  - Throughout the entire `~40 ms` window, host-visible **`FUSEADDR (0x820004)` stayed parked at `0x23f`** (`addr_ni = [0x23f..0x23f]`, `addr_chg = 0`, proving a private internal address counter) and **`drops = [init29=false, sense30=false, rec31=false, dsov=false, resense=false, tpc0=false]`** (zero transient drops in `DSOV`, `0x821058`, or `OPT_TPC0`).
- **Stage `11-C` (`CASE[C1..C4]` — All 4 Mid-Flight `DEBUGCTRL` TOCTOU Injections Blocked):** Injecting `0x3880`, `0x3000`, `0x1800`, and `0x0080` at `at_poll = 0` inside `0xe0060000` latched each mask mid-flight (`dbg_rb = 0x3880 / 0x3000 / 0x1800 / 0x0080`), yet every case ran the identical FPF-only duration (`6,783 / 6,779 / 6,778 / 6,776` polls), auto-cleared **only** bit 12 (`end dbg = 0x2880 / 0x2000 / 0x0800 / 0x0080`, `x_ec = false`, `wrap0 = false`), and kept `DSOV = 1`, `0x821058 = 1`, `OPT_TPC0 = 1`, and `STAT_TPC0 = 1`.
- **Stage `11-D` (`HIJACK` — Mid-Flight `FUSEADDR` Hijack & Override Hammer Blocked):** Writing `FUSEADDR = 0x000` and `0x126` at `at_poll = 0` inside `0xe0060000` (both accepted in `FUSEADDR` without deflecting the internal FPF counter) followed by a mid-flight override hammer (`0x821058 = 0`, `OPT_TPC0 = 0`, `OPT_NVDEC = 0`, `PRIV2INTFC = 1`, `IFF_SW_FUSING = 1`) was completely blocked (`mid_rb = [en_sw=0x1, res=0x1, tpc0=0x1, nvdec=0x2, priv2=0x0, iff_sw=0x1]`, `13,511` 3-reg polls = same `~40 ms`, `dsov_drop = false`).
- **Stage `11-E` / `11-F` (`RD1-GLITCH` & Clean Restore):** Setting `FUSETIME_RD1 = 0x00010000` (`TSUR_MAX = 0`, `TSUR_FUSEOUT = 0`) stalled `CMD_READ(0)` in `STATE_READ_SETUP (0x5)` (`0xe0050000`, `polls = 2,000`, `rec = false`, `wedged = true`), and unwedged during Stage `11-F` restore on `RD1 = 0x00010101` (`drain = 519`, `ctrl = 0xe0040000`, `restore_ok = true`, exact `0x09aabd17`, clean `2×` Tensor + Quadro `0x823808` handoff `handoff_ok = true`).

### 5.5 Round 12 (`TEST-R12-FINAL`) Live Silicon Results (Final Non-Destructive Closure)
To close the final remaining read-only BAR0 observations (`NV_PTRIM`, `PPRIV_SYS_PRI_DECODE_TRAP`), standalone `DEBUGCTRL` self-trigger paths, and non-stalling `FUSETIME_RD1` (`TSUR_MAX = 1`) × analog margin-read corners, **Round 12 (`TEST-R12-FINAL`)** executed strictly zero-OTP volatile probes (`ZERO CMD_WRITE`, `ZERO CMD_SENSE_CTRL`, `ZERO FUSEPS18`, `ZERO FUSEWDATA`, `ZERO PTRIM/PPRIV writes`, `RD2` never `0`, `canary1480 = 0xc0de1111`):

- **Stage `12-0` (First Live FE `NV_PTRIM` & `PPRIV_SYS_PRI_DECODE_TRAP` Read-Only Capture):**
  - **`NV_PTRIM` (`0x137000..=0x137ffc`):** `121` valid nonzero dwords and **`23` PLM-shaped registers** — only **3 open (`0xffffffff`)** at `0x137f30`, `0x137f5c`, `0x137f60`; `0x137f84 = 0x00044b8f` (SEC2+priv); 5× `0x0004eb8f` (`0x137f34/f38/f48/f50/f58`); and all `FMON`/`UTILSCLK`/`XTAL` PLMs locked (`0x137b00/bc0/f44 = 0xffffffcf`, `0x137b40/b80/c14/c54/c94/cd4/f3c/f40/f4c/f8c = 0xffffff8f`, `0x137800 = 0x00ffffff`).
  - **`PPRIV_MASTER` & `PPRIV_SYS_PRI_DECODE_TRAP` (`0x122400..=0x1226fc`):** `133` active words (`badf = 1`, `zero = 58`), exposing live decode traps targeting `0x82137c` (`0x122424`), `0x101fa800` (`0x12242c`), `0x137f64` (`0x12243c`), and `0x502100` (`0x122444`), plus `0x122670 = 0x8`, `0x12267c = 0x40`, `PPRIV_MASTER [a0, a4] = 0xffffff8f`.
  - **`RESHIFT` & `SECURITY_MONITOR`:** Confirmed `secmon = 0x0`, `rail = 0x2`, `cya = 0x1`, `clamp = 0x1`, `scpm_ctrl = 0x30000711`, `pod_mon = 0x0402ab21` (with `0x823b08/1c = 0xffffff8f`).
- **Stage `12-A` (Standalone `DEBUGCTRL` Self-Trigger Matrix, `RD2 = 0x2000`):** All **`7/7` non-bit-12 masks** (`0x0800`, `0x2000`, `0x4000`, `0x0080`, `0x0880`, `0x2080`, `0x4080`) stayed **`IDLE` (`0xe0040000`, `nonidle = false`, `polls = 64`, `crc = 0x4555`)**, proving **only bit 12 (`RESENSE_FPF_DATA = 0x1000`)** self-triggers `FUSECTRL`. Positive control **`0x7880`** self-triggered `0xe0060000` (`41,747` polls, `smask = 0x01f0`, `crc = 0x0000`), auto-clearing **only** bit 12 (`end dbg = 0x6880`) with `dsov = 1, res = 1, tpc0 = 1`.
- **Stage `12-B` (Non-Stalling `FUSETIME_RD1` × 5 Analog Margin Masks, `RD2 = 1`):**
  - **`RD1 = 0x00010001`** (`TSUR_MAX = 1`, `TSUR_FUSEOUT = 0`, `THR_MAX = 1`) completed **`10/10` reads** across all 5 margin masks (`0x0`, `0x8000`, `0x10000`, `0x18001`, `0x1c`) with **`0` stalls and `0` bit flips** (`0x09aabd17` / `0x010002c1` exact on every read).
  - Both **`THR_MAX = 0`** corners (`0x00000101` and `0x00000001`) stalled `CMD_READ(0)` in **`STATE_READ_HOLD (0x8)`** (`ctrl = 0xe0080000`) and recovered cleanly on restoring `RD1 = 0x00010101` (`rec = true` at `2,577` / `2,569` polls, `unrec_stall = false`, `any_bitflip = false`).
- **Stage `12-C` (Live `RESENSE_FPF_DATA` Under `RD1 = 0x00010001` × Margin, `RD2 = 1`):** All 3 masks (`0x01000`, `0x19001`, `0x0101c`) finished in **`46` polls** each (`ni = true`, `to = false`) with **`0` flickers** across all 3 high-popcount `OPT_FPF` canaries (`0x8241b8 = 0xffff`, `0x824138 = 0x7fff`, `0x8241e0 = 0x3`) and `dsov = 1, res = 1, opt0 = 1, stat0 = 1`.
- **Stage `12-F` (Clean Restore & Direct USB Handoff):** `restore_ok = true` (`drain = 1`, `ctrl = 0xe0040000`, `rd1 = 0x00010101`, `rd2 = 0x1`, `dbg = 0x0`, `wdata = 0x0`, `SUMMARY outcome = COMPLETED_NO_UNLOCK`, `handoff_ok = true`, `2×` Tensor + Quadro `0x823808` intact); direct USB boot (`BootOrder[0]`) kept `CHAIN-MEMMAP` at **`344` UEFI descriptors** with clean handoff straight into Windows.

> **Future Water/LN2 Lab Note (`PMGR I2C2 PLM 0x0000D7A8`):** Round 11b directly verified **`0x0000D7A8 = 0x8014ffcf`** (`SOURCE_ENABLE[31:12] = 0x8014F`, enabling **bit 2 = `SEC2`**) live on this RTX 3080 Ti FE (matching CMP 90HX), making zero-solder UEFI SEC2 L3 PMBus access to external MP288x VRM controllers theoretically interesting for water/LN2 hard-OCP/LLC experiments. On stock FE air cooling, Stage-2 VIX + pure-NVAPI remains strictly safer and higher ROI.
