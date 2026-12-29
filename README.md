# GA102 RTX 3080 Ti FE Research, Unlocks & Reproducible A/B Benchmarks

Hardware research archive, reproducible same-boot A/B benchmarks, and diagnostic patches from deep silicon/firmware testing on an **NVIDIA GeForce RTX 3080 Ti Founders Edition (`GA102`, `10de:2208`, SUBSYS `153510DE`, VBIOS `94.02.71.00.ca`)**.

![RTX 3080 Ti FE Verified Same-Boot A/B Results](results/ga102-3080ti-fe-results.svg)

> **Zero NVIDIA binaries:** This repository contains **only** text reports, sanitized JSON telemetry, Python benchmark scripts, SVG charts, and source-code patches. No `.rom`, `.bin`, `.efi`, `.sys`, or NVIDIA firmware artifacts are included. All experiments were strictly volatile (zero `FUSE_WDATA`, zero `CMD_WRITE`, zero OTP writes, zero EEPROM flashing).

---

## Upstream Contributions

1. **`physicsdolphin/nv-uefi-unlocker` — Pull Request `#372`:**
   https://github.com/physicsdolphin/nv-uefi-unlocker/pull/372
   Adds opt-in, default-OFF Ampere/Ada Quadro hardware-graphics override (`quadro` in `\tx.ini` / `\tx-quadro.txt`, `0x823808 = 0x03900888` behind the already-opened `FEAT_OVR_PLM 0x823804`), `sim` behavioral model + 7 scenario tests (`t49`–`t55`), and read-only `ssdiag` `FEAT_READOUT_0` (`0x823814`) decode.
2. **`physicsdolphin/nv-uefi-unlocker` — Issue `#169` Comment:**
   https://github.com/physicsdolphin/nv-uefi-unlocker/issues/169#issuecomment-8168575759
   GA102 Windows OVR probe (`ssdiag --ovr-race`), deep fuse-controller Rounds 3–9 (`DEBUGCTRL` 11-bit mask `0x0001f89d`, selective `0x821058=1` resense gating, 24 KiB window diff, raw OTP/FF/IFF & downstream `PGRAPH` audit), and live Quadro `0x823808` discovery.
3. **`physicsdolphin/nv-uefi-unlocker` — Hardware Report `#373`:**
   https://github.com/physicsdolphin/nv-uefi-unlocker/issues/373
   Full compatibility report for Gigabyte X570 AORUS ELITE WIFI (`F41a`) + Ryzen 7 5800X3D + Win11 26H2 (`621.47` LEGACY) + Secure Boot ON (MOK) + ReBAR 16 GiB, same-boot `2×` Tensor & Quadro A/B benchmarks, and sanitized `compat-profile.json`.
4. **`Panchovix/nvidia-vbios-vix-editor` — Ampere Hardware Validation `#51`:**
   https://github.com/Panchovix/nvidia-vbios-vix-editor/issues/51
   First desktop Ampere (`GA102`) hardware validation of `ampere-relocated-v1`, raised `power_max_w` (`450 W` / `500 W`), and `connector_1/2/sum` policies under controlled cuBLAS load (`497.5 W` peak, `0 ms` HW thermal/power braking) and HWiNFO64 per-rail gaming telemetry.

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

---

## Repository Contents

| Path | Description |
|---|---|
| `benchmarks/bench_opengl_quadro.py` | Zero-dependency Windows Python + OpenGL 4.6 FBO (`1920×1080`) benchmark for `0x823808` Quadro paths (`GL_LINE_SMOOTH`, `GL_LIGHT_MODEL_TWO_SIDE`, wireframe, controls) |
| `benchmarks/bench_cublas_gemm.py` | Standalone Windows Python + `cublas64_12.dll` `8192×8192` GEMM benchmark (`FP32`, `TF32`, `BF16`, `FP16`) with `nvidia-smi` telemetry & throttle counters |
| `results/ab-gap-proofs-20261228.json` | Complete same-boot A/B proof JSON (OpenGL Quadro, Tensor LOCKED vs UNLOCKED, `350–500 W` VIX scaling) |
| `results/bench-unlocked-500w-20261228.json` | `500 W` peak cuBLAS run (`497.4 W` peak, `0 us` HW slowdown) |
| `results/compat-profile-3080ti-fe-sanitized.json` | Sanitized `tools/collect_compat.py` profile (89 fields, 16 verdicts) |
| `results/ssdiag-ovr-probe-20261228.txt` | Sanitized Windows `ssdiag 0.9.12 --ovr-race` readback output |
| `reports/` | Exact submitted copies of the `#169` comment, `#373` hardware report, and VIX `#51` hardware report |
| `patches/ga102-rounds5-9-diag.patch` | Reference diagnostic patch (against `nv-uefi-unlocker` `8b52895`) used for GA102 Rounds 5–9 read/sense controller probing |

---

## Running the Benchmarks (Windows)

```powershell
# 1. OpenGL 4.6 Quadro CAD A/B benchmark (uses built-in Windows opengl32.dll, zero pip installs)
python benchmarks/bench_opengl_quadro.py

# 2. cuBLAS 12 Tensor / Power benchmark (auto-detects CUDA_DLL_DIR, CUDA_PATH\bin, or Ollama cuda_v12)
python benchmarks/bench_cublas_gemm.py tensor
python benchmarks/bench_cublas_gemm.py power
```

---

## License & Disclosure

- **License:** `GPL-2.0-only` (matching `physicsdolphin/nv-uefi-unlocker`).
- **Disclosure:** AI-assisted experiment scripting, register analysis, benchmark authoring, and documentation drafting; all hardware runs, readbacks, and benchmarks were executed directly on physical hardware by the card owner (`hawtmale-oss`).
