# Round 10 (`TEST-SWIFF-CANARY`), Red-Team Silicon Audit & `621.47` Kernel Driver (`nvlddmkm.sys`) Audit

Complete closure of all non-destructive software, firmware, and kernel-driver pathways for GA102 TPC/SM floorsweeping (`80 → 84 SM`) on **NVIDIA GeForce RTX 3080 Ti Founders Edition** (`GA102`, PCI `10de:2208`, SUBSYS `153510DE`, `PMC_BOOT_0 = 0xb72000a1`, stock VBIOS `94.02.71.00.ca`, Windows 11 26H2, NVIDIA driver `621.47` LEGACY).

> **Zero OTP / Zero Flashing:** Round 10 executed strictly volatile `CMD_READ (0x1)` + `IFF_SW_FUSING (0x820088)` checks with **zero `CMD_WRITE (0x2)`** and **zero `FUSEPS18_CTRL (0x11802c)`** writes, restoring stock `IFF_RECORD = 0x023f021e` and handing off cleanly to Windows with `2×` Tensor (`SS0/SS1`) + Quadro (`0x823808`) intact.

---

## 1. Round 10 (`TEST-SWIFF-CANARY`): Clean `SW-IFF` (`0x820088`) Falsification at `DSOV = 1`

### 1.1 Why Prior Community `SW-IFF` Tests (`nvlight/cmp70hx-unlock` Phase 4) Were Invalid
Cross-auditing `nvlight/cmp70hx-unlock` (`src/unlock_v2.c`, `out/usb-log-sm48-swiffarm-r4/r5.txt`) against the field-proven GA100 `SW-IFF` SRAM-overlay protocol (`scrameta/iff_apply`) uncovered **three concrete bugs** in Phase 4 on GA104:
1. **`DEBUGCTRL_PLM (0x8200e0)` and `FUSEWDATA_PLM (0x8200f4)` were left locked (`0xffffff8f`):** `NV_FUSE_IFF_SW_FUSING (0x820088)` is protected by `0x8200e0`, so host PL0 writes to `0x820088 = 1` were silently dropped (`swf = 0x00000000`, misread as auto-clear; with `0x8200e0 = 0xffffffff`, `0x820088` genuinely latches `0x1`).
2. **`do_flr()` fired 63 times inside the staging loop:** `swiff2_bendy_shot()` reset the GPU on every slot write instead of staging a contiguous `START..LAST` window into volatile SRAM before a single FLR.
3. **No pre-FLR `CMD_READ` verification:** The real `iff_apply` protocol verifies every staged slot via `CMD_READ` before touching FLR (the volatile SRAM merge buffer shadows `CMD_READ` over `START..LAST`).

Meanwhile, decoding this card's own 15 factory IFF ops (`IFF_RECORD = 0x023f021e`, rows `0x21e..0x23f`, 11 `WRITE_IMM 0x3D` + 4 `RMW 0x3C`) proved the hardware `FUSE2PRIV` IFF interpreter runs pre-FWSEC at Level 3 with wider reach than SEC2 L3 (writing `0x118388 = 0x00044b8f`, `0x11838c = 0x00048b8f`, `0x122670`, `0x21068`, `PTRIM`, `PMC`, and `PJTAG` on other GA102/GA104 SKUs). Round 10 was built specifically to close this final untested non-destructive gap cleanly.

### 1.2 Live Round 10 Hardware Readback (GA102 `10de:2208`, UEFI Pre-Driver)
Using a 13-write GA102 SEC2 L3 payload (`v67-ga102-round10-swiff.bin`, SHA-256 `540088c108a8db676e317bf66f5a65d47b26fc98bb6e9d741906ba5f110f3add`) that opened `0x823804`, `0x8200d0/d4/d8/dc/e0/f4/f8/fc = 0xffffffff`, set `SS0=0x88888888`, `SS1=0x8`, `0x823808=0x03900888`, and planted witness `0x1480=0xc0de1010`, the host executed `TEST-SWIFF-CANARY` before FLR:

- **Pre-state (`ROUND10-SWIFF: PRE`):**
  - `plms = [e0=0xffffffff, f4=0xffffffff, f8=0xffffffff, fc=0xffffffff]` *(all 4 `NV_FUSE` PLMs confirmed open at PL0)*
  - `en_sw (0x820040) = 0x1`, `iff_rec (0x820050) = 0x023f021e`, `dsov (0x820084) = 0x1`, `iff_sw (0x820088) = 0x0`, `ctrl (0x820000) = 0xe0040000`, `addr (0x820004) = 0x23f`, `resense (0x821058) = 0x1`, `opt = [0x1, 0x1]`, `stat = [0x1, 0x1]`, `canary1480 = 0xc0de1010`.
- **Stock IFF readback (`ROUND10-SWIFF: STOCK`):**
  - `ok = true`, 34 stock rows `0x21e..0x23f` verified via `CMD_READ` (`row 0x21e = 0x0122673d`, `row 0x23f = 0x00000001`, `fnv1a = 0x547cfc1e`); empty target slots `pre_540 = 0x00000000`, `pre_541 = 0x00000000`.
- **Stage-A Arming (`ROUND10-SWIFF: STAGE-A ARMED`):**
  - `en_sw_rb = 0x1`, **`iff_rec_rb = 0x023f021c`** (`NV_FUSE_IFF_RECORD 0x820050` genuinely accepted and read back the extended `540..575` window!), `canary_op = 0x0001483d` (`WRITE_IMM 0x001480 = ((0x1480 >> 2) << 6) | 0x3D`).
- **All 3 Latch Orders Tested (Zero Intervening FLRs):**
  | Order | Sequence | `0x820088` / `0x820000` Behavior | `CMD_READ(540)` Readback |
  | --- | --- | --- | --- |
  | **Order 1** (`scrameta/iff_apply`) | `FUSEADDR=540 → FUSEWDATA=0x0001483d → IFF_SW_FUSING=1` (500 polls) | `iff_imm=0x1`, `iff_end=0x1`, `autoclr=false`, `ctrl_nonidle=false` | `r1_on = 0x00000000`, `r1_off = 0x00000000` |
  | **Order 2** (strobe-open-first) | `IFF_SW_FUSING=1 → FUSEADDR=540 → FUSEWDATA=0x0001483d` | `iff_end=0x1`, `ctrl_nonidle=false` | `r2_on = 0x00000000`, `r2_off = 0x00000000` |
  | **Order 3** (`EN_SW_OVERRIDE=0`) | `EN_SW_OVERRIDE=0 → CMD_READ(540)` | — | `r3_ensw0 = 0x00000000` |
- **Clean Restore & Verdict (`ROUND10-SWIFF: STAGE-A RESULT=SRAM_BLOCKED_AT_DSOV1`):**
  - Restored `iff_sw = 0x0`, `iff_rec = 0x023f021e`, `fuse_addr = 0x23f`, `en_sw = 0x1`, `stock0_rb = 0x0122673d` (`stock0_ok = true`).
  - Verified `feat_plm = 0xffffffff`, `ss0 = 0x88888888`, `ss1 = 0x8`, `quadro = 0x03900888`, `readout0 = 0x00000300` (`handoff_ok = true`), followed by clean normal FLR, native-GOP rebuild, and Windows boot (`344` descriptors).

**Conclusion:** Even with all 4 `NV_FUSE` PLMs open (`0xffffffff`), `EN_SW_OVERRIDE = 1`, `IFF_RECORD` live-extended to `0x023f021c`, and `IFF_SW_FUSING (0x820088)` genuinely latching `0x1`, the `SW-IFF` volatile SRAM merge buffer is **hardware-gated off at `DSOV = 1` (`0x820084 = 1`)** on production retail GA102 (never activates `FUSECTRL` and never stages into row `540`). This definitively closes Vector 1 (`SW-IFF`) without wasting further boots on GA102/GA104.

---

## 2. Red-Team Vectors 2, 3 & 4 Summary (Hard Silicon Walls)

| Red-Team Vector | Primary Evidence Audited | Verdict |
| --- | --- | --- |
| **Vector 2 — Signed GA102 Falcons (`FWSEC`, `DEVINIT`, `FUB`, Non-SEC2 PLMs)** | Audited all **22/22 `NV_FUSE` PLMs** (`ga102_dev_fuse.h` + Round 1/5/9 logs) and directly decrypted `FWSEC_DBG_0x45` (`57,856 B` IMEM, GSP HS L3) and `DEVINIT_DBG_0x49` (`17,408 B` IMEM, PMU HS L3) from stock `94.02.71.00.ca` ROM. | **HARD SILICON WALL:** **0 `NV_FUSE` PLMs exclude SEC2 bit 2 (`SOURCE_ENABLE[31:12]`)** — owning GSP or PMU HS L3 grants zero extra fuse privilege over already-owned SEC2 L3 (`v67`). Both decrypted `FWSEC` and `DEVINIT` have **0 references** to `FUSECTRL`, `DSOV`, `0x821058`, `OPT_TPC_DISABLE`, or `FUSEPS18_CTRL`. `PJTAG` (`0x00c848`) has 6 blown security fuses (`0x8207d0/750/70c/170/218/638 = 1`). `FUB` only burns one-way `0→1` FPF rows (`0x824xxx`) when `SBFE = 1`. |
| **Vector 3 — `PPRIV_MASTER` / `PPRIV_GPC` (`0x120000..0x12ffff`) & `PTOP` Compaction** | Audited `open-gpu-kernel-modules` / `linux-nvgpu` (`dev_pri_ringstation_sys.h`, `priv_ring_ga10b_fusa.c`, `hw_pri_ringmaster_ga10b.h`, `gr_config.c`) + live `ssdiag` & Round 9 logs (`0x1200a0/a4` opened to `0xffffffff`). | **HARD SILICON WALL:** `0xbadf1300` (`FECS_PRI_FLOORSWEEP`) is generated **combinatorially inside `PPRIV_GPC`** straight from `NV_FUSE_STATUS_OPT_TPC_GPC(g)` (`0x820c38+4g`). No writable floorsweep-override register exists in `PPRIV` or `PGRAPH`; `GPC_RS_MAP` (`0x1200c0..d8`) only partitions active GPCs for SMC/MIG (`OPT_SW_SMC_DISABLE = 1`). Forging FECS/driver tables without un-floorsweeping `PPRIV_GPC` triggers `0xbadf1300` → `0x133` BSOD. |
| **Vector 4 — 2025–2026 CVEs & `GSP-RM` vs `LEGACY`** | Swept 2025–2026 NVIDIA security bulletins, public GA102/GA104/GA100 repos, and `GSP-RM` vs `LEGACY` architecture on Windows `621.47`. | **ZERO PUBLIC GA102 HS EXPLOITS BEYOND `FACEB13D` (`v67`):** `CVE-2026-47498`/`47497` are LS L2 (below SEC2 HS L3); `GSP-RM` unlocks zero silicon features on single-GPU Windows and adds a DevID SKU gate. Staying on Windows `621.47` LEGACY remains strictly optimal. |

---

## 3. Static Binary Audit of Installed `621.47` LEGACY `nvlddmkm.sys` (`102,285,544 B`)

Because Windows `621.47` LEGACY executes the entire NVIDIA Resource Manager as x86-64 CPU code inside `nvlddmkm.sys`, we statically audited the installed driver (`1,099` `RM*`/override registry strings, `251/281` `nvrm_registry.h` keys present, and all **`1,232` compiled `NV20_SUBDEVICE_0` (`0x2080xxxx`) RM control handlers** at `.rdata` file offset `0xedc090..0xee5a90`) cross-checked against `nvapi64_impl.dll` (`5,683,880 B`) and `NVIDIA/open-gpu-kernel-modules`:

### 3.1 Kernel Registry Audit (`HKLM\...\Class\{4d36e968-...}\0000`) — REVERTED (Do NOT Set `RMForceStaticBar1 = 2`)

> [!CAUTION]
> **DO NOT SET `RMForceStaticBar1 = 2` (Reverted 3-Key Kernel-RM Registry Batch):** On the first normal boot after adding the 3 `621.47` Kernel-RM registry tweaks below (`RML2MaxWaysSysmem = 0`, `RmSetPCIERelaxedOrdering = 1`, **`RMForceStaticBar1 = 2`**), Windows 11 `26H2` (`26300.10251`) + Driver `621.47` + 16 GiB ReBAR crashed on boot and required Safe Mode / Linux `hivexsh` BCD recovery. Removing all 3 registry keys immediately restored clean normal Windows boot on the first try. Keep `RMForceStaticBar1` unset (stock) — do **not** apply this batch on Windows 11 `26H2` + `621.47` + ReBAR!

| Registry Key (`DWORD`) | Live Binary Verification (`621.47` `nvlddmkm.sys`) | Status & Observed Behavior |
| --- | --- | --- |
| `RML2MaxWaysSysmem = 0` | Xref `0x9dc472` → `0x86edb3..0x86ee2c`; writes `NV_PLTCG_LTCS_LTSS_TSTG_SET_MGMT_2` (LTC `0x2ac`, bits `[12:8]`); strictly accepts **`0` or `7`**. | **Reverted** (part of 3-key batch that crashed boot; not independently re-validated on `26H2` + ReBAR). |
| `RmSetPCIERelaxedOrdering = 1` | Live xref verified (`1` = safe, `2` = force). | **Reverted** (part of 3-key batch that crashed boot; not independently re-validated on `26H2` + ReBAR). |
| **`RMForceStaticBar1 = 2`** | Live xref verified (`2` = auto, `1` = force). | **DO NOT USE — BOOT CRASH RISK:** Part of the 3-key batch that broke normal Windows 11 `26H2` (`26300.10251`) + `621.47` + 16 GiB ReBAR boot until reverted via Safe Mode / Linux `hivexsh` BCD recovery. |
| `RMPowerFeature` / `RMPowerFeature2` / `RMElpg` | `.data` tables `0x1412141a0` / `0x1412144a0`: 2-bit encoding (`00=default`, **`01=DISABLE`**, `10=enable`, `11=force`). | Static documentation only (not recommended for general daily use). |
| `EnableNvencLowLatencyWfi = 1` | `PAGE_K:0x18bcc7e` (UTF-16LE) → `[rbx+0x6608] = 1`. | Static documentation only. |

### 3.2 Kernel Myths & Hard Walls Proven Directly in `621.47` Machine Code
- **`RMFloorsweep*`:** **`0` occurrences** in retail `621.47` (and even full Ring-0 source modification cannot bypass `PPRIV_GPC` combinational `0xbadf1300`).
- **`RMDisableFeatureDisablement` (`0x5c15f3`):** All 4 consumers (`0x377118/3b6/4e5/e27`) live solely inside `gpuPowerFeature*` — it only skips default *power-feature* disablement and does **not** unlock Quadro, P2P, or SKU gates.
- **`RmEmulationQuadro` (`0x2d8289`):** Dead on real silicon — both consumers gate on `PDB_PROP_GPU_IS_EMULATION` (`[pGpu+0xa4e] != 0`).
- **Windows TCC Mode (`AdapterType = 2`) on `10de:2208`:** Blocked by a hardcoded PCI DevID whitelist in `PAGE_K` `isTccSupported` (`RVA 0xec1750`, 356 × 16-B table: GA102 whitelist is `0x220d, 0x2230..2233, 0x2235..2238, 0x2272, 0x2273, 0x2278` — RTX A6000 `0x2230` = TRUE, RTX 3080 Ti `0x2208` = FALSE), independent of `0x823808`.
- **Direct `NV2080_CTRL_CMD_*` (`1,232` handlers via `D3DKMTEscape`):**
  - `VOLT` (`17/17`) and `THERMAL` SET (`6/6`) are already 100% exposed in `nvapi64_impl.dll` (including `0x2080f214` / `0x87C55C8A`).
  - `PMGR` `0x2080e61b` (`fn=0x4f5e30`) strictly clamps `limitMin <= req <= limitMax` (`0x1f` `NV_ERR_INVALID_ARGUMENT` above VBIOS `limitMax`), and `0x2080e634` (`fn=0x4f5890`) only writes a policy index — **cannot bypass VBIOS TGP or BA OCP ceilings (VIX remains mandatory)**.
  - `FUSE` has only `1` handler (`0x20808203`, `fn=0x5453b0`, read-only PMU fuse-state query) — **zero fuse-write RM controls**.
