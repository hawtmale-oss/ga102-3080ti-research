# Zero-Flash TDP & Stage-2 OCP Companion Guide (Ampere + `nv-uefi-unlocker`)

[README](../README.md) · [Stage-2 OCP & `1.125 V` Report](stage2-ocp-and-nvapi-1125mv.md) · [`XBARCLK` / GDDR6X / Silicon Closure](xbarclk-gddr6x-and-silicon-closure.md) · Guided Wizard: [`tools/vix_tdp_wizard.py`](../tools/vix_tdp_wizard.py) · Runtime Tuner: [`tools/ga102_silicon_tuner.py`](../tools/ga102_silicon_tuner.py)

> **Scope & Safety Philosophy:** [`physicsdolphin/nv-uefi-unlocker`](https://github.com/physicsdolphin/nv-uefi-unlocker) intentionally keeps its UEFI binary free of board-specific power/VRM overrides. This companion guide walks through pairing `nv-uefi-unlocker` (`2×` Tensor + Default-ON Quadro) with [`Panchovix/nvidia-vbios-vix-editor`](https://github.com/Panchovix/nvidia-vbios-vix-editor) via our safety-checked wrapper [`tools/vix_tdp_wizard.py`](../tools/vix_tdp_wizard.py) and optional volatile runtime tuner [`tools/ga102_silicon_tuner.py`](../tools/ga102_silicon_tuner.py) — **100% volatile, zero SPI/EEPROM flashing, zero NVIDIA binaries shipped**.

---

## 1. Why Factory `350 W / 270 A` Leaves `+16.2% to +19.2%` on the Table

`nv-uefi-unlocker` removes the consumer half-rate FP32-accumulate Tensor clamp (`~2×` issue rate), not the card's power or current ceiling. Once Tensor Cores run at full rate, dense compute and high-load gaming hit two factory limits:

1. **Board TGP limit** (`350 W` default / `400 W` max on RTX 3080 Ti FE).
2. **Stage-2 NVVDD BA OCP & connector limits** (`Row 13 nvvdd_output_ocp = 243/270 A`, `Row 16 nvvdd_power_threshold = 93.75/107 W`, `Rows 9–10 connector_1/2_current = 16.0/19.2 A`) — which clamp dense kernels (`-300 MHz` V/F troughs) even below `400–500 W` and cause unstable V/F curves to "fake-pass" under OCP throttling.

**Verified same-boot `cuBLAS 13` (`8192³` random high-power) scaling on RTX 3080 Ti FE (`GA102`, `10de:2208`, `2×` Tensor + Quadro active on both tiers, `0 ms` HW slowdown; full JSON in [`results/bench-stock-vs-ultra-7way-20261229.json`](../results/bench-stock-vs-ultra-7way-20261229.json)):**

| Workload | `T0` Factory `350 W / 270 A` | `T1` Zero-Flash `500 W / 330 A` + `1.125 V` + `XBAR +210` + `MCLK +1,050` | Uplift Above `350 W` Unlock | Total vs Locked `#373` |
| --- | ---: | ---: | ---: | ---: |
| **`8192³ BF16_FP32acc` (`2×`)** | `115.36 TF` | **`136.80 TF`** | **`+18.6%`** | **`2.00×`** (`68.47 TF`) |
| **`8192³ FP16_FP32acc` (`2×`)** | `112.42 TF` | **`134.01 TF`** | **`+19.2%`** | **`1.96×`** (`68.43 TF`) |
| **`8192³ FP16_FP16acc`** | `119.11 TF` | **`138.77 TF`** *(const peak `147.11 TF`)* | **`+16.5%`** | **`1.31×`** (`106.09 TF`) |
| **`8192³ TF32_FP32acc` (`2×`)** | `62.29 TF` | **`72.56 TF`** | **`+16.5%`** | **`1.85×`** (`39.31 TF`) |
| **`8192³ FP32_CUDA`** | `25.19 TF` | **`29.26 TF`** *(const peak `30.37 TF`)* | **`+16.2%`** | **`1.27×`** (`23.12 TF`) |
| **VRAM STREAM Copy / Triad (`512 MiB`)** | `816.01 / 824.93 GB/s` | `910.44 / 921.96 GB/s` *(T3 `+1,200`: **`923.30 / 924.13`**)* | **`+11.6%` to `+13.1%`** | `0` PAM4 errors |
| **6 MiB L2 Read** | `1,982.85 GB/s` (`155.86 ns`) | `2,158.22 GB/s` (`142.83 ns`, `-8.4%`) *(1.05× isolated: **`2,644.32`**)* | **`+8.8%` to `+11.0%`** | `0` bit errors |

---

## 2. Guided Step-by-Step Workflow (`tools/vix_tdp_wizard.py`)

1. **Boot unlocked first:** Boot via [`physicsdolphin/nv-uefi-unlocker`](https://github.com/physicsdolphin/nv-uefi-unlocker) (`v2.3.0-rc6+`, Default-ON Quadro + `2×` Tensor) and confirm `ssdiag` reports `UNLOCKED`.
2. **Download official VIX binaries:** Obtain `nvbios.exe`, `vbios-loader.exe`, and official `SHA256SUMS.txt` files directly from [`Panchovix/nvidia-vbios-vix-editor` Releases](https://github.com/Panchovix/nvidia-vbios-vix-editor/releases).
3. **Inspect active live NVAPI power/OCP policy (100% read-only):**
   ```powershell
   python tools/vix_tdp_wizard.py --inspect --vix-dir .\vix-tools --verify-sha256
   ```
   Reports live NVAPI `0x67F31384` TGP max, Row 13 NVVDD BA OCP (`A`), Row 16 NVVDD power (`W`), and Row 9 connector current (`A`), explicitly flagging stock `<= 400 W / <= 270 A` bottlenecks.
4. **Dump your card's own stock ROM (double-read SHA-256 verified via read-only NVAPI `0xFC13EE11`):**
   ```powershell
   python tools/vix_tdp_wizard.py --dump-rom stock.rom
   python tools/vix_tdp_wizard.py --inspect --rom stock.rom --vix-dir .\vix-tools
   ```
5. **Preview a safe lockstep preset (`--dry-run` is the default — zero writes):**
   ```powershell
   # Built-in presets & custom --tdp-pct <100..150> (hard-clamped [100, 150], connector-guarded):
   #   mild           : ~430 W TGP / 265-290 A OCP /  98-112 W NVVDD / 17.0-19.8 A per 8-pin
   #   daily          : ~450 W TGP / 280-305 A OCP / 102-115 W NVVDD / 17.5-20.2 A per 8-pin
   #   stage2-max     :  500 W TGP (143% on 350 W FE) / 300-330 A OCP / 110-125 W NVVDD / 19.0-21.5 A per 8-pin
   #   extreme-150pct : up to 150% TDP (requires --allow-150pct on 2x8-pin; capped <=125% on 1x8-pin, <=600 W on 3+ conn)
   python tools/vix_tdp_wizard.py --preset daily --rom stock.rom --vix-dir .\vix-tools --dry-run
   ```
6. **Apply with automatic registry backup + 1-click rollback (Administrator PowerShell, then reboot):**
   ```powershell
   python tools/vix_tdp_wizard.py --preset daily --rom stock.rom --vix-dir .\vix-tools --apply --yes
   ```
   Exports the active `{4d36e968-e325-11ce-bfc1-08002be10318}\000x` display registry subkey via `reg export` first, runs `nvbios edit → verify → normalize (ampere-relocated-v1) → vbios-loader load`, and writes **`UNLOAD-VIX-OVERRIDE.bat`** next to the output.
7. **Optional volatile runtime tuning (`tools/ga102_silicon_tuner.py`):**
   ```powershell
   python tools/ga102_silicon_tuner.py --status
   python tools/ga102_silicon_tuner.py --profile daily                    # XBAR +210, MCLK +1050, 90 C, stock 1.081 V
   python tools/ga102_silicon_tuner.py --profile max                      # adds 1.125 V NVVDD (requires Stage-2 OCP >=500 W / >=300 A)
   python tools/ga102_silicon_tuner.py --profile max --xbar-ratio 1.00    # optional 1:1 GPC:XBAR for sub-500 W / L2-bound workloads
   ```

---

## 3. Hard Safety Guardrails & Verified Failure Modes

> [!CAUTION]
> **1. PCIe Slot & MSVDD Row 18 Hard-Locked Stock:** Keep PCIe slot power (`66/78 W`), slot current (`11.35/12.5 A`), and `Row 18 MSVDD BA OCP` (`121.5/135 A`, peaked `<= 102.7 A` even at `1.00×` `XBAR`) 100% untouched. `tools/vix_tdp_wizard.py` programmatically refuses any manifest containing those keys.

> [!CAUTION]
> **2. Connector-Count Guard & Dedicated PSU Cables:** Never push `> 375 W` / `> +12%` on 1-connector or laptop VBIOSes (`vix_tdp_wizard.py` auto-detects connector count and hard-refuses `daily`/`stage2-max` on 1-connector/laptop/unknown ROMs). Always use separate dedicated PSU cables per 8-pin leg (`<= 21.5 A / 220 W` per 8-pin).

> [!CAUTION]
> **3. Stage-2 OCP Lockstep & V/F Re-Tuning:** Raising TGP without lifting `Row 13 NVVDD BA OCP` leaves dense compute throttled at `270 A`, and lifting OCP afterwards can expose unstable V/F curves that previously "fake-passed" under OCP clamping (documented in [`stage2-ocp-and-nvapi-1125mv.md`](stage2-ocp-and-nvapi-1125mv.md)). Re-test your V/F curve after enabling Stage-2 OCP.

> [!CAUTION]
> **4. Do NOT Set `RMForceStaticBar1 = 2` (Win11 `26H2` Boot Crash):** Applying the 3-key `621.47` Kernel-RM registry batch (`RML2MaxWaysSysmem = 0`, `RmSetPCIERelaxedOrdering = 1`, `RMForceStaticBar1 = 2`) caused a **Windows 11 `26H2` (`26300.10251`) + Driver `621.47` + 16 GiB ReBAR boot crash** requiring Safe Mode / Linux `hivexsh` BCD recovery until all 3 keys were removed. Keep `RMForceStaticBar1` unset (stock).

> [!CAUTION]
> **5. GDDR6X PAM4/EDCC Silent Rollover Cliff (`+1,500 MHz` = `-70%` Real BW with `0` CRC Errors):** Micron `MT61K256M32JE-19G` peaks cleanly at **`+1,200 MHz`** (`10,702 MHz`, `923.3 GB/s`) and stays safe daily at **`+1,050 MHz`** (`10,551 MHz`, `911.3 GB/s`), while `+1,500 MHz` silently loses **`-70%` to `-73%`** real bandwidth (`-88%` at `+1,600 MHz`) with **`0` CRC bit errors**.

> [!CAUTION]
> **6. `ClkPropTopRels` Hard Silicon Wall (`<= 1.05×` Only; `1.08×` Causes TDR Reboot):** Keep Rail 1 **`MSVDD` strictly at stock `1,081.25 mV`** and cap `--xbar-ratio <= 1.05` (`2,100.0 MHz` XBAR, `2,644.32 GB/s` L2 Read `+11.00%`, `0` err). Step 4 (`1.08× = 0x1147A` + `XBAR +270 MHz` + `MSVDD 1,100 mV`, targeting `~2,175 MHz`) immediately tripped `CUDA Driver error 999` → Windows TDR → OS reboot (`Kernel-Power 41`). On `500 W`-capped dense GEMM, stock `0.95×` (`T1`) slightly leads because higher ratios trade `~20–30 W` inside `500 W` on `MSVDD`; reserve `1.00×` for sub-`500 W` / L2-bound workloads and `1.05×` for isolated L2 peaks.

---

## 4. Clean Rollback

- **Runtime tuner:** Press `Ctrl-C`, close the terminal (`SetConsoleCtrlHandler` auto-reverts), or run `python tools/ga102_silicon_tuner.py --reset`.
- **VIX overlay:** Run the generated **`UNLOAD-VIX-OVERRIDE.bat`** (or `vbios-loader.exe unload --gpu 0`) as Administrator and reboot — physical SPI flash is never written.
- **`nv-uefi-unlocker`:** Cold power-off and boot without the USB stick.
