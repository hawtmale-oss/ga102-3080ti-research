# Stage-2 Zero-Flash VIX OCP + Pure-NVAPI `1.125 V` Unlock & 85-Minute Gaming Validation

Hardware validation on **NVIDIA GeForce RTX 3080 Ti Founders Edition** (`GA102`, PCI `10de:2208`, SUBSYS `153510DE`, stock VBIOS `94.02.71.00.ca`, Windows 11 26H2 build `26300.10251`, NVIDIA driver `621.47` LEGACY, Gigabyte X570 AORUS ELITE WIFI `F41a`, Ryzen 7 5800X3D, Secure Boot ON via MOK, ReBAR 16 GiB).

All telemetry and benchmark payloads for this report are archived in [`results/bench-cublas13-stage2-ocp-20261229.json`](../results/bench-cublas13-stage2-ocp-20261229.json); the reusable voltage-rail utility + thermal watchdog lives at [`tools/nvapi_volt_unlock.py`](../tools/nvapi_volt_unlock.py).

> **Zero flashing, 100% volatile:** VIX overrides live purely in the Windows registry (`ampere-relocated-v1`, `vbios-loader 0.5.1`) and NVAPI voltage-rail deltas revert automatically to `[0, 0, 0, 0, 0, 0]` on exit, thermal trip, or reboot.

---

## 1. Stage-2 Zero-Flash VIX `ampere-relocated-v1` Overrides

Building on the initial `500 W` Stage-1 power override ([`reports/vix-editor-ampere-hardware-report.md`](vix-editor-ampere-hardware-report.md)), Stage 2 lifts the remaining NVVDD Block-Activity (BA) OCP, NVVDD power-threshold, and per-connector current policies via `nvbios 0.1.54` + `vbios-loader 0.5.1` while keeping PCIe slot limits (`66/78 W`, `11.35/12.5 A`), `power_default_w` (`350 W`), fan curves, and VBIOS voltage tables untouched:

| Policy Row | VIX Field | Stock | Stage-1 (`500 W`) | Stage-2 (`500 W` + OCP) |
| --- | --- | --- | --- | --- |
| Row 2 | `power_max_w` | `400 W` | `500 W` | **`500 W`** |
| Row 5 / 8 | `slot_power` / `slot_current` | `66 / 78 W`, `11.35 / 12.5 A` | Stock | **Stock (untouched)** |
| Row 6 / 7 | `connector_1/2_power_rated/max_w` | `162 / 175 W` | `220 / 230 W` | **`220 / 230 W`** |
| Row 9 / 10 | `connector_1/2_current_threshold_rated/max_ma` | `16.0 / 19.2 A` | Stock | **`19.0 / 21.5 A`** |
| Row 11 | `connector_sum_power_rated/max_w` | `300 / 350 W` | `435 / 455 W` | **`435 / 455 W`** |
| **Row 13** | **`nvvdd_output_ocp_rated/max_ma`** | `243 / 270 A` | Stock | **`300 / 330 A`** |
| **Row 16** | **`nvvdd_power_threshold_rated/max_w`** | `93.75 / 107.0 W` | Stock | **`110.0 / 125.0 W`** |

- **Byte diff (`stock` → Stage-2 ROM):** `40` changed bytes across `16` spans (`15` affected fields, `0` fan/voltage fields); **`19` changed bytes** delta vs the Stage-1 `500 W` normalized payload.
- **Normalized payload (`ampere-relocated-v1`, `470,528` B):** SHA-256 `80504a08fe5af20cd838a8ad8ec74c3e89c99d0354ed16d523607f34f0859143` (source ROM SHA-256 `61966ca4e9ab9abfea8e56743d3377ae21d0c8b6d48662ae09d48489d8fce40f`).
- **Live post-reboot readback (`NvAPI_GPU_PowerPolicyGetInfo` `0x67F31384` v8):** confirmed `row2 max = 500 W`, `row13 = 300 / 330 A`, `row16 = 110 / 125 W`, `row9/10 = 19.0 / 21.5 A`.

---

## 2. Empirical Proof of BA-Estimator Clamping & OCP "Fake-Pass" (`#237 #115`)

Two concrete hardware findings explain why raising TGP alone (`500 W`) left significant performance on the table — and why `physicsdolphin`'s warning in [`nv-uefi-unlocker#237` comment #115](https://github.com/physicsdolphin/nv-uefi-unlocker/issues/237) about OCP "fake-pass" holds verbatim on GA102:

1. **On-die Block Activity (`BA`) OCP clamping at low board power:** Even on constant-fill (`0x3C`/`0x3D`) `8192×8192` matrices drawing only `~330–355 W` total board power, GA102's on-die BA estimator (`ch19`) hit **`278.93 A`** (against stock Row 13 `243 / 270 A`), triggering `SW Power Cap` and pulling clocks down despite `~150 W` of unused TGP headroom. Under random high-power `500 W` loads, `ch6` (8-pin #2 current) hit `18.05–18.24 A` (against stock `16.0 / 19.2 A`) and `ch19` hit `269.38 A`.
2. **OCP "fake-pass" directly reproduced live:** An aggressive V/F curve (`+231 MHz` @ `1075–1081 mV` → `2175 MHz`) appeared stable while stock `270 A` OCP quietly throttled heavy loads back down. The instant Stage-2 `330 A` OCP lifted that wall, the exact same `random_high_power` suite threw **`CUDA error 700` / TDR**, proving the clock/voltage pair was only "fake-passing" under OCP throttling. Retuning to a monotonic B2 curve (`+75 MHz` `pt[0..95]`, `+150 MHz` = `2100 MHz` @ `1.081 V`, `+210 MHz` = `2190 MHz` @ `1.125 V`, thermal-binned to `2160 MHz` under load, `+1231 MHz` MEM) eliminated all instability across all Stage-2 and `1.125 V` suites.

---

## 3. Verified cuBLAS 13 (`8192×8192`) Progression

> **Experimental transparency note:** Stage-1 runs (Baseline and Step 1) had volatile `nv-uefi-unlocker` `SS0`/`SS1` `2×` Tensor active; Stage-2 runs (`1.081 V` and `1.125 V`) executed after a normal Windows restart to load the Stage-2 VIX registry payload (without USB EFI replay, so FP32-accumulate Tensor paths ran at stock half-rate). Cross-stage comparisons below therefore track the **factory-full-rate `FP16_FP16acc` and `FP32_CUDA` paths**, which are invariant to `SS0`/`SS1`.

### Clean Unmodified Runs (`cublas64_13.dll`, `8192×8192`)

| Workload (`8192×8192`) | Baseline (Stage-1 `500 W` + `-300 MHz` V/F trough) | Step 1 (V/F fixed + P2 Off, Stock OCP `270 A`) | Stage-2 OCP (`330 A / 125 W / 21.5 A`, `1.081 V`) | Stage-2 OCP + NVAPI `1.125 V` | Net Gain vs Baseline |
| --- | --- | --- | --- | --- | --- |
| **`const FP16_FP16acc`** | `125.22 TF` (`1597.5 MHz`) | `135.35 TF` (`1972.5 MHz`) | **`147.11 TF`** (`2032.5 MHz`) | `145.30 TF` (`2160.0 MHz`) | **`+17.5%`** *(peak `147.11 TF`)* |
| **`const FP32_CUDA`** | `25.23 TF` (`1713.0 MHz`) | `27.63 TF` (`1875.0 MHz`) | **`30.37 TF`** (`1968.8 MHz`) | `29.12 TF` (`2160 MHz` max; `29.92 TF` telem) | **`+20.4%`** *(peak `30.37 TF`)* |
| **`rand FP16_FP16acc`** | `120.51 TF` (`497.8 W`) | `118.91 TF` (`482.9 W`) | `125.45 TF` (`499.9 W`) | **`130.82 TF`** (`498.8 W`; `133.71 TF` telem) | **`+8.6%`** *(clean)* |
| **`rand FP32_CUDA`** | `25.07 TF` (`467.8 W`) | `23.07 TF` (`463.7 W`) | `27.75 TF` (`499.0 W`) | **`28.46 TF`** (`498.4 W`) | **`+13.5%`** |

### Live NVAPI Power-Monitor Channel Proof (`ch19`, `ch6`, `ch18`, `ch20`)

- **`ch19` (`NVVDD` BA OCP, stock max `270 A` → Stage-2 `300 / 330 A`):** reached **`313.32 A`** on `const FP16_FP16acc` (`1.081 V`), **`304.57 A`** on `const FP32` (`1.081 V`), **`328.50 A`** (`317.24 A` avg) on `const FP32` (`1.125 V`), and **`332.18 A`** on `N=4096` voltage-bound FP32 (`1.125 V`).
- **`ch6` (`8-pin #2` current, stock max `19.2 A` → Stage-2 `19.0 / 21.5 A`):** reached **`19.53 A`** (`1.081 V`) and **`19.70 A`** (`1.125 V`) on `rand FP16_FP16acc` (and **`19.48–19.54 A`** on `rand FP32`), cleanly exceeding the stock `19.2 A` cap.
- **`ch18` (`NVVDD` BA power, stock `93.75 / 107 W` → Stage-2 `110 / 125 W`):** peaked at **`94.57 W`** (`N=4096` FP32 @ `1.125 V`), above stock `93.75 W` rated with zero Row 16 clamping.
- **`ch20` (`MSVDD` BA OCP, kept stock `121.5 / 135 A`):** remained `<= 89.57 A` across all stages (`<= 87.50 A` in Stage 2), confirming Row 18 needed no modification.

---

## 4. Pure-NVAPI Voltage-Rail Unlock (`0x87C55C8A`)

Driver `621.47` (LEGACY mode) has **zero GA102 lockout** on `NvAPI_GPU_VoltVoltRailsSetControl` (`0x87C55C8A`, RM control `0x2080F214`, struct `NV_GPU_VOLT_VOLT_RAILS_CONTROL_V1`, version word `0x00010AC8`).

### Struct Layout & Single-Slot `+6,250 uV` Canary Verification

Header is `0x48` bytes (`+0x00` version `0x00010AC8`, `+0x04` railMask `0x3`, `+0x08` `u8 pct`). Each rail entry at `+0x48 + i*0x54` holds `u32 type` (`1 = NVVDD`, `3 = MSVDD`) followed by `int32_t voltDelta_uV[6]` at `+0x04..+0x1B`. Probing each NVVDD slot individually by `+6,250 uV` (`+6.25 mV`, one PWMVID step) and reading back `NvAPI_GPU_VoltVoltRailsGetStatus` (`0x5D0634EE`, v2 `0x00021620`) proved:

| Slot | Struct Offset | Stock Baseline | `+6,250 uV` Live Readback Diff | Meaning |
| --- | --- | --- | --- | --- |
| `slot[0]` | `+0x4C` | `1081.250 mV` | `rel_uv +6250`, `max_uv +6250` | **`REL`** (`VRel` reliability ceiling) |
| `slot[1]` | `+0x50` | `1100.000 mV` | `alt_uv +6250` | **`ALT`** (`VOp` alternate reliability ceiling) |
| `slot[2]` | `+0x54` | `1100.000 mV` | `ov_uv +6250` | **`OV`** (`VMax` overvoltage ceiling) |
| `slot[3]` | `+0x58` | `750.000 mV` | `vmin_uv +6250`, `noise_unaware_vmin_uv +6250` | **`VMIN`** (minimum voltage floor) |
| `slot[4..5]` | `+0x5C..+0x60` | — | *(no change)* | Unused on GA102 |

Applying `REL = +43,750 uV`, `ALT = +25,000 uV`, `OV = +25,000 uV` (MSVDD untouched `[0]*6`, `pct = 0`) cleanly raised `REL = ALT = OV = MAX = 1125.00 mV`:
- Under cuBLAS 13 `const_237_112` telemetry, live NVVDD reached **`1125.00 mV`** (`2130–2160 MHz` sustained).
- Under voltage-bound `N=2048` FP32, clocks rose from `1920.7` avg / `2040` max MHz (`1050.0 mV` max) at stock `1.081 V` to **`2022.3` avg / `2130` max MHz** (`1118.75 mV` max); on `N=4096` FP32, peak clock rose from `2100 MHz` to **`2145 MHz`** (`14` samples `>1.081 V`).
- During the B3 validation suite (`87` watchdog polls @ `0.5 s`), peaks stayed at `77.66 °C` core / `85.16 °C` hotspot / `83.97 °C` GDDR6X with `0` trips, and `--reset` verified exact restoration (`stock_restored_exact: true`, `REL = MAX = 1081.25 mV`, `deltas = [0, 0, 0, 0, 0, 0]`).

---

## 5. Real-World 85-Minute GTA 6 Gaming Stability Validation

Running `tools/nvapi_volt_unlock.py --target-mv 1125` continuously alongside Stage-2 VIX OCP during an extended **~85-minute GTA 6 gaming session** confirmed sustained real-world operation well above the stock `1.081 V` VRel wall:

| Metric (`0.5 s` Watchdog Telemetry) | Verified Result |
| --- | --- |
| Total watchdog samples | **`10,185`** (~84.9 min) |
| Peak live NVVDD voltage | **`1125.00 mV`** |
| Samples `> 1.081 V` | **`3,439`** (~28.7 min) |
| Samples `> 1.100 V` | **`3,186`** (~26.6 min) |
| Peak Core / Hotspot / GDDR6X temp | **`85.5 °C` / `91.8 °C` / `89.5 °C`** *(guardrails: `87 / 95 / 100 °C`)* |
| Crashes / TDRs / Watchdog trips | **`0` crashes · `0` watchdog trips** |

---

## 6. Usage & Safety Prerequisites (`tools/nvapi_volt_unlock.py`)

> **Warning — Read before running:** Raising NVVDD past stock `1.081 V` increases die power density and VRM current substantially. On stock Founders Edition air cooling, do **not** exceed `1.125 V` (hard-clamped in code), always keep the `0.5 s` thermal watchdog active (do not pass `--no-watchdog` during gaming or stress testing), and ensure Stage-2 OCP (`Row 13 > 270 A`) is active first so heavy loads do not fake-pass under OCP throttling.

```powershell
# Read-only status dump (live NVVDD rails, deltas, temps, active VIX OCP rows)
python tools/nvapi_volt_unlock.py --status

# Unlock NVVDD up to 1.125 V with continuous 0.5 s thermal watchdog (auto-reverts on trip or Ctrl+C)
python tools/nvapi_volt_unlock.py --target-mv 1125

# Manually revert all NVAPI rail deltas back to stock (1081.25 mV)
python tools/nvapi_volt_unlock.py --reset
```
