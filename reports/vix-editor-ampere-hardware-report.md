## Setup

- **GPU:** NVIDIA GeForce RTX 3080 Ti Founders Edition (`GA102`, PCI `10de:2208`, SUBSYS `153510DE`, `0a:00.0`)
- **Stock VBIOS:** `94.02.71.00.ca` (`563,200` B, `pci-bit-npds-v3x`, SHA-256 `2922d016f00abece4cdc1b1cd069a4c4ad4297dff07f7f2d909aadcbd493a4ab`)
- **Platform:** Gigabyte X570 AORUS ELITE WIFI (BIOS `F41a`), AMD Ryzen 7 5800X3D, 32 GiB DDR4-3600, Secure Boot ON, ReBAR 16 GiB
- **OS / Driver:** Windows 11 26H2 (`build 26300.10251`), NVIDIA driver `621.47` (`32.0.16.2147`, LEGACY mode, `EnableGpuFirmware` unset)
- **Tools:** `nvbios 0.1.54`, `vbios-loader 0.5.1`, normalized with `--representation ampere-relocated-v1` (`470,528` B payload)

This tests two things currently marked `experimental` / untested in `nvbios 0.1.54` on a desktop Ampere GA102 card:
1. Transporting an edited Ampere ROM via **`ampere-relocated-v1`** through `vbios-loader 0.5.1` on Windows `621.47` (LEGACY mode).
2. Raising **`power_max_w`** (`400 W → 450 W` and `500 W`) together with **`connector_1_power_rated/max_w`**, **`connector_2_power_rated/max_w`**, and **`connector_sum_power_rated/max_w`** while keeping `power_default_w` (`350 W`), PCIe slot limits (`66/78 W`, `11.35/12.5 A`), per-connector current limits (`16.0/19.2 A`), `nvvdd_output_ocp` (`243/270 A`), and `nvvdd_power_threshold` (`93.75/107.0 W`) 100% stock.

---

## Edits & Verification

Both edited ROMs passed `nvbios verify` (`valid: true`, `duplicate_image_chains_identical: true`, all checksums `0`) and changed **22 bytes** (`7` fields × `3` LSB bytes + `1` additive checksum byte at offset `563199`):

| Field | Offset (`mW`) | Stock | 450 W Profile | 500 W Profile | Status in `0.1.54` |
|---|---|---|---|---|---|
| `power_default_w` | *(unchanged)* | `350 W` | `350 W` | `350 W` | `supported` |
| `power_max_w` | `553484` | `400 W` | **`450 W`** | **`500 W`** | `supported` (previously only lowered on Ampere) |
| `connector_1_power_rated_w` | `553764` | `162 W` | **`195 W`** | **`220 W`** | `experimental` (SET/enforcement untested) |
| `connector_1_power_max_w` | `553768` | `175 W` | **`205 W`** | **`230 W`** | `experimental` (SET/enforcement untested) |
| `connector_2_power_rated_w` | `553835` | `162 W` | **`195 W`** | **`220 W`** | `experimental` (SET/enforcement untested) |
| `connector_2_power_max_w` | `553839` | `175 W` | **`205 W`** | **`230 W`** | `experimental` (SET/enforcement untested) |
| `connector_sum_power_rated_w` | `554119` | `300 W` | **`390 W`** | **`435 W`** | `experimental` (SET/enforcement untested) |
| `connector_sum_power_max_w` | `554123` | `350 W` | **`410 W`** | **`455 W`** | `experimental` (SET/enforcement untested) |

Post-restart loader verification (`vbios-loader.exe verify --gpu 0 --json`, 500 W payload):
```json
{
  "readback": { "size": 470528, "sha256": "9c874f66453162c698ffdabafb130dc84e197c384dd3ac5394ba3f5f28937e20", "truncated": false },
  "configured": { "size": 470528, "sha256": "9c874f66453162c698ffdabafb130dc84e197c384dd3ac5394ba3f5f28937e20" },
  "match": true,
  "compared": "full",
  "state": "override-active",
  "ok": true
}
```

`nvidia-smi` immediately reported:
```text
NVIDIA GeForce RTX 3080 Ti, 94.02.71.00.ca, 500.00 W, 500.00 W, 350.00 W
```
(Default at boot stayed `350.00 W`; `nvidia-smi -pl 450` and `nvidia-smi -pl 500` were both accepted without error, and MSI Afterburner's power slider scaled accordingly.)

---

## Same-Boot Power Scaling Under Load (`cublas64_12.dll` `8192×8192` GEMM)

All 4 steps below were measured in the **same boot** with the `500 W` `ampere-relocated-v1` override active, stepping `nvidia-smi -pl` from `350 W → 400 W → 450 W → 500 W` and reading `nvidia-smi` telemetry + performance slowdown counters (`HW Thermal Slowdown` and `HW Power Braking` were **`0 us` on every single run**):

| `nvidia-smi -pl` | Workload | Avg Power | Peak Power | Avg / Max Clock | Throughput | `SW Power Capping` | Max Core Temp |
|---|---|---|---|---|---|---|---|
| `350 W` | `FP32` | `347.5 W` | `349.7 W` | `1432.8 / 1470 MHz` | `20.46 TFLOPS` | `6,439 ms` | `76 °C` |
| `400 W` | `FP32` | `396.9 W` | `401.4 W` | `1500.6 / 1545 MHz` | `21.60 TFLOPS` | `5,939 ms` | `76 °C` |
| `450 W` | `FP32` | `441.6 W` | `446.9 W` | `1557.6 / 1635 MHz` | `22.73 TFLOPS` | `5,917 ms` | `78 °C` |
| `500 W` | `FP32` | `470.0 W` | `476.1 W` | `1606.2 / 1725 MHz` | `23.15 TFLOPS` | `3,336 ms` | `80 °C` |
| `350 W` | `FP16_FP32acc` | `346.6 W` | `350.0 W` | `1266.5 / 1305 MHz` | `90.48 TFLOPS` | `5,439 ms` | `75 °C` |
| `400 W` | `FP16_FP32acc` | `395.7 W` | `400.5 W` | `1345.2 / 1395 MHz` | `97.11 TFLOPS` | `4,958 ms` | `76 °C` |
| `450 W` | `FP16_FP32acc` | `441.4 W` | `448.7 W` | `1414.3 / 1455 MHz` | `102.75 TFLOPS` | `4,640 ms` | `79 °C` |
| `500 W` | `FP16_FP32acc` | `475.7 W` | `490.0 W` | `1482.1 / 1515 MHz` | `102.43 TFLOPS` | `4,738 ms` | `81 °C` |

Additional `500 W` cuBLAS peak runs (same override):
- `TF32`: `486.2 W` avg / **`497.5 W` peak** (`0 us` HW thermal/power braking)
- `BF16_FP32acc`: `476.9 W` avg / **`493.0 W` peak** (`0 us` HW thermal/power braking)
- `FP16_FP16acc`: `473.2 W` avg / **`497.4 W` peak** (`0 us` HW thermal/power braking)

**Notable policy behavior for `connector_sum_power_rated_w`:** At `nvidia-smi -pl 500`, sustained heavy cuBLAS settled around `~475–486 W` avg with `SW Power Capping` still active (peaking `497.5 W`), which lines up cleanly with our edited **`connector_sum_power_rated_w = 435 W`** plus `~40–50 W` PCIe slot draw — strong evidence that `connector_sum_power_rated_w` is actively enforced on Ampere!

---

## Real Gaming Per-Rail Telemetry (HWiNFO64, GTA 6)

Per-rail HWiNFO64 capture directly confirms that the raised `connector_1`, `connector_2`, and `connector_sum` policies took effect well above stock (`162/175 W` per connector, `300/350 W` sum):

| Sensor (HWiNFO64 Peak) | Stock VBIOS Limit | 450 W Override (GTA 6) | 500 W Override (GTA 6) |
|---|---|---|---|
| **GPU Power** | `350 / 400 W` | **`441.869 W`** | **`456.471 W`** |
| **GPU HV0 Input Power (sum)** (`connector_sum`) | `300 / 350 W` | `370.456 W` | **`393.311 W`** *(+43 W over stock max!)* |
| **GPU 8-pin #1 Input Power** (`connector_1`) | `162 / 175 W` | *(collapsed)* | **`185.757 W`** *(+11 W over stock max!)* |
| **GPU 8-pin #2 Input Power** (`connector_2`) | `162 / 175 W` | *(collapsed)* | **`207.958 W`** *(+33 W over stock max!)* |
| **GPU PCIe +12V Input Power** (`slot_power`, kept stock) | `66 / 78 W` | *(collapsed)* | `73.573 W` *(within stock 78 W ceiling)* |
| **GPU Core (NVVDD) Output Power** (`row 16`, kept stock) | `93.75 / 107.0 W` | *(collapsed)* | `93.006 W` *(just below stock rated)* |
| **GPU Clock** | `~1,950 MHz` stable | `2,235.0 MHz` max | `2,115–2,160 MHz` sustained |
| **GPU Core Voltage** | `1.081 V` | `1.081 V` max | `1.050 V` current / `1.081 V` max |
| **Core / Hot Spot / Mem Junction Peak** | `90 °C` thermal | `79.0 / 85.0 / 92.0 °C` | `81.2 / 87.6 / 96.0 °C` |

---

## Limits of This Report

- **Removal back to stock** (`vbios-loader remove`) has not been tested yet — I tested upgrading in-place from the `450 W` payload to the `500 W` payload across restarts, plus lowering power back to stock `350 W` via `nvidia-smi -pl 350`.
- **Sleep/wake (`S3`) and RTD3** are untested (`EnableRuntimePowerManagement = 0` and Fast Startup OFF on this machine).
- **Concurrent volatile GPU unlock:** The card also had volatile `nv-uefi-unlocker` AON feature-override writes active (`SS0/SS1` + `0x823808`) during these runs; those touch `0x8238xx` only and do not modify VBIOS or PMU power tables, but are noted here for full experimental transparency.
- **Unedited fields not tested:** `nvvdd_rel_alt_follow_ov`, `slot_power_*`, `nvvdd_power_threshold_*`, and fan curves were left stock and not tested.

---

*(Disclosure: AI-assisted scripting and report drafting; all VBIOS edits, loader deployments, telemetry captures, and benchmarks were executed directly on physical hardware by the card owner. No NVIDIA VBIOS binaries are attached.)*
