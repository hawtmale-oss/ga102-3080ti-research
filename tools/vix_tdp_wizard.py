#!/usr/bin/env python3
"""
vix_tdp_wizard.py - Guided, Safety-Checked Zero-Flash Ampere TDP + Stage-2 OCP Wizard.

Wraps the user-downloaded official VIX toolchain (`nvbios.exe` & `vbios-loader.exe`
from Panchovix/nvidia-vbios-vix-editor) with strict hardware-safety guardrails:

  1. Read-only live NVAPI inspection (`0x67F31384` PowerPolicyGetInfo) detecting
     whether an unlocked Ampere GPU is sitting on a stock <=400 W / <=270 A
     power or NVVDD BA OCP ceiling.
  2. Read-only double-read SHA-256 verified VBIOS dump (`0xFC13EE11`).
  3. Connector-count & mobile/laptop auto-detection from `nvbios fields --json`:
     - 0-connector / unknown-connector VBIOS: HARD REFUSED across all modes.
     - Laptop / mobile VBIOS: HARD REFUSED for `daily`, `stage2-max`,
       `extreme-150pct`, and any `--tdp-pct > 112`.
     - 1-connector desktop VBIOS: HARD REFUSES `daily`, `stage2-max`, and
       `extreme-150pct`; `--tdp-pct` hard-capped <= 125% (<= 270 W TGP,
       <= 195 W / 20.0 A connector); `mild` capped <= +12% / <= 375 W.
     - 2-connector desktop VBIOS: verified safe up to 143% (`500 W` on 3080 Ti FE,
       <= 220 W / 21.5 A per 8-pin); 144..150% (`extreme-150pct` or `--tdp-pct`)
       requires explicit `--allow-150pct` with loud cooling/PSU warning
       (<= 225 W / 22.0 A per 8-pin, <= 450 W connector sum).
     - 3+-connector desktop VBIOS: up to 150% within <= 220 W / 21.5 A per
       connector and <= 600 W absolute TGP ceiling.
  4. HARD-LOCKS PCIe slot power (66/78 W), PCIe slot current (11.35/12.5 A),
     MSVDD Row 18 OCP (121.5/135 A), and all voltage/fan rails UNTOUCHED via
     programmatic whitelist + forbidden-key assertions before any edit.
  5. Lockstep Stage-2 OCP scaling (`mild`, `daily`, `stage2-max`, `extreme-150pct`,
     or custom `--tdp-pct 100..150`).
  6. `--dry-run` is the DEFAULT. Applying requires explicit `--apply --yes`,
     auto-exports a timestamped registry backup of the active NVIDIA display
     class key BEFORE touching anything, verifies `nvbios verify` + `normalize`,
     and writes a 1-click `UNLOAD-VIX-OVERRIDE.bat` rollback script.

Zero third-party dependencies (Python 3.9+ stdlib + Windows `nvapi64.dll`).
Zero proprietary binaries shipped. 100% zero-flash (volatile registry override).
"""

from __future__ import annotations

import argparse
import ctypes
import datetime
import hashlib
import json
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

__version__ = "1.1.0"

# =============================================================================
# NVAPI CONSTANTS (100% READ-ONLY INTERFACES ONLY)
# =============================================================================
NVAPI_INITIALIZE            = 0x0150E828
NVAPI_UNLOAD                = 0xD22BDD7E
NVAPI_ENUM_PHYSICAL_GPUS    = 0xE5AC921F
NVAPI_GPU_GET_FULL_NAME     = 0xCEEE8E9F
NVAPI_GPU_GET_VBIOS_VER     = 0xA561FD7D
NVAPI_GPU_GET_VBIOS_IMAGE   = 0xFC13EE11
NVAPI_POWER_POLICY_GET_INFO = 0x67F31384  # v8: 0x00082FEC

SAFE_BUF_SZ = 0x20000        # 128 KiB safe allocation for internal NVAPI structs
VBIOS_MAX_READ_SZ = 0xFA000  # 1000 KiB buffer matching dump_vbios_ro.py

# =============================================================================
# HARD HARDWARE SAFETY INVARIANTS
# =============================================================================
# Standard per-8-pin physical ceilings (up to 143% on 2-conn, up to 150% on 3+-conn)
HARD_MAX_CONN_RATED_W       = 210
HARD_MAX_CONN_MAX_W         = 220
HARD_MAX_CONN_RATED_MA      = 19000   # 19.0 A
HARD_MAX_CONN_MAX_MA        = 21500   # 21.5 A

# Explicit --allow-150pct opt-in ceilings on 2-connector cards (144..150% only)
EXTREME_2CONN_CONN_RATED_W  = 215
EXTREME_2CONN_CONN_MAX_W    = 225
EXTREME_2CONN_CONN_RATED_MA = 19500   # 19.5 A
EXTREME_2CONN_CONN_MAX_MA   = 22000   # 22.0 A
EXTREME_2CONN_SUM_MAX_W     = 450     # 450 W conn sum (+ 66/78 W untouched slot)
EXTREME_2CONN_TGP_CAP_W     = 525     # 150% of 350 W FE; scaled proportionally

# Board-level and connector-tier hard caps
HARD_MIN_TDP_PCT            = 100
HARD_MAX_TDP_PCT            = 150
HARD_MAX_1CONN_TDP_PCT      = 125
HARD_MAX_1CONN_TGP_W        = 270     # 1x 8-pin hard TGP cap
HARD_MAX_1CONN_CONN_MAX_W   = 195     # 1x 8-pin connector cap
HARD_MAX_1CONN_CONN_MAX_MA  = 20000   # 20.0 A
HARD_MAX_MOBILE_MILD_PCT    = 112     # Max +12% on mobile/laptop mild
HARD_MAX_MOBILE_TGP_W       = 375
HARD_MAX_2CONN_VERIFIED_PCT = 143     # 500 W on 350 W FE = 142.86%
HARD_MAX_2CONN_VERIFIED_W   = 500
HARD_MAX_TOTAL_TGP_W        = 600     # Absolute ceiling across 3x8-pin Ampere
HARD_MAX_NVVDD_OCP_MA       = 360000  # Hard absolute cap across 3x8-pin Ampere
HARD_MAX_2CONN_OCP_MA       = 330000  # Hard Stage-2 cap on 2-connector Ampere

# Keys that MUST NEVER appear in any patch manifest (PCIe slot, MSVDD, voltage, fan)
FORBIDDEN_KEY_EXACT = frozenset({
    "slot_power_max_w",
    "slot_power_rated_w",
    "slot_current_threshold_max_ma",
    "slot_current_threshold_rated_ma",
    "msvdd_output_ocp_max_ma",
    "msvdd_output_ocp_rated_ma",
    "msvdd_power_threshold_max_w",
    "msvdd_power_threshold_rated_w",
    "power_default_w",
    "power_min_w",
})

FORBIDDEN_KEY_SUBSTRINGS = (
    "slot_",
    "msvdd",
    "vmin",
    "rel_fixed",
    "alt_fixed",
    "rel_alt_follow",
    "voltage",
    "fan_",
)

ALLOWED_STATIC_KEYS = frozenset({
    "power_max_w",
    "connector_sum_power_rated_w",
    "connector_sum_power_max_w",
    "nvvdd_output_ocp_rated_ma",
    "nvvdd_output_ocp_max_ma",
    "nvvdd_power_threshold_rated_w",
    "nvvdd_power_threshold_max_w",
})

ALLOWED_CONN_KEY_RE = re.compile(
    r"^connector_([1-6])_(power_(rated|max)_w|current_threshold_(rated|max)_ma)$"
)

MOBILE_KEYWORDS = ("laptop", "mobile", "max-q", "max q", "notebook")

# Verified RTX 3080 Ti FE (2x8-pin / 12-pin dual-channel, 350 W default / 400 W
# stock ceiling, 270 A NVVDD OCP, 175 W / 19.2 A per connector, 107 W NVVDD pwr)
# reference baselines for proportional lockstep scaling.
REF_STOCK = {
    "power_default_w": 350.0,
    "power_max_w": 400.0,
    "conn_rated_w": 162.0,
    "conn_max_w": 175.0,
    "conn_sum_rated_w": 300.0,
    "conn_sum_max_w": 350.0,
    "conn_cur_rated_ma": 16000.0,
    "conn_cur_max_ma": 19200.0,
    "nvvdd_ocp_rated_ma": 243000.0,
    "nvvdd_ocp_max_ma": 270000.0,
    "nvvdd_pwr_rated_w": 93.75,
    "nvvdd_pwr_max_w": 107.0,
}

PRESET_SPECS: Dict[str, Dict[str, Any]] = {
    "mild": {
        "desc": "Conservative +7.5% ceiling & lockstep Stage-2 OCP headroom (430 W / 290 A on 3080 Ti FE)",
        "allow_single_connector": True,
        "allow_mobile": True,
        "requires_allow_150pct_on_2conn": False,
        "ref_targets": {
            "power_max_w": 430,
            "conn_rated_w": 185,
            "conn_max_w": 195,
            "conn_sum_rated_w": 370,
            "conn_sum_max_w": 390,
            "conn_cur_rated_ma": 17000,
            "conn_cur_max_ma": 19800,
            "nvvdd_ocp_rated_ma": 265000,
            "nvvdd_ocp_max_ma": 290000,
            "nvvdd_pwr_rated_w": 98,
            "nvvdd_pwr_max_w": 112,
        },
        "conn_rated_cap_w": 190,
        "conn_max_cap_w": 200,
        "conn_cur_rated_cap_ma": 17500,
        "conn_cur_max_cap_ma": 20000,
    },
    "daily": {
        "desc": "Balanced +12.5% daily TGP & Stage-2 OCP headroom (450 W / 305 A on 3080 Ti FE)",
        "allow_single_connector": False,
        "allow_mobile": False,
        "requires_allow_150pct_on_2conn": False,
        "ref_targets": {
            "power_max_w": 450,
            "conn_rated_w": 195,
            "conn_max_w": 205,
            "conn_sum_rated_w": 390,
            "conn_sum_max_w": 410,
            "conn_cur_rated_ma": 17500,
            "conn_cur_max_ma": 20200,
            "nvvdd_ocp_rated_ma": 280000,
            "nvvdd_ocp_max_ma": 305000,
            "nvvdd_pwr_rated_w": 102,
            "nvvdd_pwr_max_w": 115,
        },
        "conn_rated_cap_w": 200,
        "conn_max_cap_w": 210,
        "conn_cur_rated_cap_ma": 18000,
        "conn_cur_max_cap_ma": 20500,
    },
    "stage2-max": {
        "desc": "Verified 143% Stage-2 500 W / 330 A OCP unlock (2x/3x-connector desktop Ampere only)",
        "allow_single_connector": False,
        "allow_mobile": False,
        "requires_allow_150pct_on_2conn": False,
        "ref_targets": {
            "power_max_w": 500,
            "conn_rated_w": 210,
            "conn_max_w": 220,
            "conn_sum_rated_w": 420,
            "conn_sum_max_w": 450,
            "conn_cur_rated_ma": 19000,
            "conn_cur_max_ma": 21500,
            "nvvdd_ocp_rated_ma": 300000,
            "nvvdd_ocp_max_ma": 330000,
            "nvvdd_pwr_rated_w": 110,
            "nvvdd_pwr_max_w": 125,
        },
        "conn_rated_cap_w": HARD_MAX_CONN_RATED_W,
        "conn_max_cap_w": HARD_MAX_CONN_MAX_W,
        "conn_cur_rated_cap_ma": HARD_MAX_CONN_RATED_MA,
        "conn_cur_max_cap_ma": HARD_MAX_CONN_MAX_MA,
    },
    "extreme-150pct": {
        "desc": "Extreme 150% TDP scalar (525 W on 350 W FE; requires --allow-150pct on 2-conn; <=600 W on 3-conn)",
        "allow_single_connector": False,
        "allow_mobile": False,
        "requires_allow_150pct_on_2conn": True,
        "ref_targets": {
            "power_max_w": 525,
            "conn_rated_w": 215,
            "conn_max_w": 225,
            "conn_sum_rated_w": 435,
            "conn_sum_max_w": 450,
            "conn_cur_rated_ma": 19500,
            "conn_cur_max_ma": 22000,
            "nvvdd_ocp_rated_ma": 300000,
            "nvvdd_ocp_max_ma": 330000,
            "nvvdd_pwr_rated_w": 110,
            "nvvdd_pwr_max_w": 125,
        },
        "conn_rated_cap_w": EXTREME_2CONN_CONN_RATED_W,
        "conn_max_cap_w": EXTREME_2CONN_CONN_MAX_W,
        "conn_cur_rated_cap_ma": EXTREME_2CONN_CONN_RATED_MA,
        "conn_cur_max_cap_ma": EXTREME_2CONN_CONN_MAX_MA,
    },
}


class SafetyRefusalError(RuntimeError):
    """Raised whenever a hardware-safety guardrail refuses an unsafe operation."""


# =============================================================================
# UTILITY HELPERS
# =============================================================================
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def round_to(val: float, step: int) -> int:
    return int(round(val / float(step)) * step)


def parse_sha256sums_file(path: Path) -> Dict[str, str]:
    sums: Dict[str, str] = {}
    if not path.is_file():
        return sums
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            fname = parts[-1].lstrip("*")
            sums[fname.lower()] = parts[0].lower()
    return sums


def locate_tool(name: str, vix_dir: Optional[Path] = None) -> Optional[Path]:
    candidates: List[Path] = []
    if vix_dir is not None:
        candidates.append(vix_dir / name)
    script_dir = Path(__file__).resolve().parent
    candidates.append(script_dir / name)
    candidates.append(Path.cwd() / name)
    for c in candidates:
        if c.is_file():
            return c.resolve()
    found = shutil.which(name)
    return Path(found).resolve() if found else None


def verify_vix_binaries_sha256(
    nvbios_path: Optional[Path],
    loader_path: Optional[Path],
    search_dirs: Sequence[Path],
) -> Dict[str, Dict[str, Any]]:
    """Verify nvbios.exe & vbios-loader.exe against official SHA256SUMS files."""
    expected: Dict[str, str] = {}
    loaded_files: List[str] = []
    for d in search_dirs:
        for sum_name in ("editor-SHA256SUMS.txt", "loader-SHA256SUMS.txt", "SHA256SUMS.txt"):
            p = d / sum_name
            if p.is_file():
                parsed = parse_sha256sums_file(p)
                if parsed:
                    expected.update(parsed)
                    loaded_files.append(str(p))
    if not expected:
        raise SafetyRefusalError(
            "No SHA-256 manifest (editor-SHA256SUMS.txt / loader-SHA256SUMS.txt) "
            "found in search directories; cannot satisfy --verify-sha256."
        )

    results: Dict[str, Dict[str, Any]] = {}
    for label, bin_path in (("nvbios.exe", nvbios_path), ("vbios-loader.exe", loader_path)):
        if bin_path is None:
            continue
        actual = sha256_file(bin_path)
        want = expected.get(bin_path.name.lower())
        if want is None:
            raise SafetyRefusalError(
                f"Binary '{bin_path.name}' not listed in SHA256SUMS ({loaded_files}); refusing."
            )
        if actual != want:
            raise SafetyRefusalError(
                f"SHA-256 MISMATCH for {bin_path}: got {actual}, expected {want}!"
            )
        results[label] = {
            "path": str(bin_path),
            "sha256": actual,
            "verified": True,
        }
    return results


# =============================================================================
# READ-ONLY WINDOWS NVAPI CLIENT
# =============================================================================
class _NvGpuVbiosImage(ctypes.Structure):
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("size", ctypes.c_uint32),
        ("buffer", ctypes.c_void_p),
    ]


class ReadOnlyNvapi:
    """Strictly read-only Windows NVAPI session (zero write/set calls exist)."""

    def __init__(self, gpu_index: int = 0) -> None:
        if platform.system() != "Windows":
            raise RuntimeError("Live NVAPI inspection/dump requires Windows with nvapi64.dll")
        dll_path = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvapi64.dll")
        self._dll = ctypes.WinDLL(dll_path)
        self._qi = self._dll.nvapi_QueryInterface
        self._qi.argtypes = [ctypes.c_uint32]
        self._qi.restype = ctypes.c_void_p

        self._f_init = self._req(NVAPI_INITIALIZE, [])
        self._f_unload = self._req(NVAPI_UNLOAD, [])
        self._f_enum = self._req(
            NVAPI_ENUM_PHYSICAL_GPUS,
            [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32)],
        )
        self._f_name = self._opt(NVAPI_GPU_GET_FULL_NAME, [ctypes.c_void_p, ctypes.c_char_p])
        self._f_vbios_ver = self._opt(NVAPI_GPU_GET_VBIOS_VER, [ctypes.c_void_p, ctypes.c_char_p])
        self._f_vbios_img = self._opt(NVAPI_GPU_GET_VBIOS_IMAGE, [ctypes.c_void_p, ctypes.c_void_p])
        self._f_pwrinfo = self._opt(NVAPI_POWER_POLICY_GET_INFO, [ctypes.c_void_p, ctypes.c_void_p])

        self._initialized = False
        self.gpu_index = gpu_index
        self.gpu_handle: Optional[ctypes.c_void_p] = None

    def _opt(self, qid: int, argtypes: Sequence[Any]) -> Any:
        addr = self._qi(qid)
        if not addr:
            return None
        return ctypes.CFUNCTYPE(ctypes.c_int32, *argtypes)(addr)

    def _req(self, qid: int, argtypes: Sequence[Any]) -> Any:
        fn = self._opt(qid, argtypes)
        if fn is None:
            raise RuntimeError(f"Required NVAPI interface 0x{qid:08X} unavailable")
        return fn

    def __enter__(self) -> "ReadOnlyNvapi":
        rc = self._f_init()
        if rc != 0:
            raise RuntimeError(f"NvAPI_Initialize failed rc={rc}")
        self._initialized = True
        handles = (ctypes.c_void_p * 64)()
        count = ctypes.c_uint32(0)
        rc = self._f_enum(handles, ctypes.byref(count))
        if rc != 0 or count.value < 1:
            raise RuntimeError(f"NvAPI_EnumPhysicalGPUs failed rc={rc}, count={count.value}")
        if self.gpu_index < 0 or self.gpu_index >= count.value:
            raise RuntimeError(
                f"Requested --gpu {self.gpu_index} out of range (detected {count.value} GPU(s))"
            )
        self.gpu_handle = handles[self.gpu_index]
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._initialized:
            self._f_unload()
            self._initialized = False

    def get_gpu_identity(self) -> Dict[str, Optional[str]]:
        name = None
        if self._f_name is not None:
            buf = ctypes.create_string_buffer(128)
            if self._f_name(self.gpu_handle, buf) == 0:
                name = buf.value.decode("utf-8", errors="replace").strip()
        vbios_ver = None
        if self._f_vbios_ver is not None:
            buf = ctypes.create_string_buffer(128)
            if self._f_vbios_ver(self.gpu_handle, buf) == 0:
                vbios_ver = buf.value.decode("utf-8", errors="replace").strip()
        return {"name": name, "vbios_version": vbios_ver}

    def get_power_policy_info(self) -> Optional[Dict[str, Any]]:
        """Read-only NVAPI 0x67F31384 (PowerPolicyGetInfo v8) decoder."""
        if self._f_pwrinfo is None:
            return None
        b = ctypes.create_string_buffer(SAFE_BUF_SZ)
        struct.pack_into("<I", b, 0, 0x00082FEC)
        rc = self._f_pwrinfo(self.gpu_handle, b)
        if rc != 0:
            return {"error_rc": rc}

        def row_vals(r: int) -> Dict[str, float]:
            w = struct.unpack_from("<10I", b, 0x70 + r * 0xA8)
            return {
                "min": round(w[5] / 1000.0, 3),
                "rated": round(w[6] / 1000.0, 3),
                "max": round(w[7] / 1000.0, 3),
            }

        r2 = row_vals(2)    # Total GPU Power (W)
        r9 = row_vals(9)    # Connector 1 current threshold (A)
        r13 = row_vals(13)  # NVVDD BA OCP (A)
        r16 = row_vals(16)  # NVVDD power threshold (W)
        r18 = row_vals(18)  # MSVDD BA OCP (A) - read-only sanity check

        tgp_bottleneck = r2["max"] <= 400.0
        ocp_bottleneck = r13["max"] > 0.0 and r13["max"] <= 270.0
        stage2_ready = r2["max"] >= 450.0 and r13["rated"] >= 280.0 and r13["max"] >= 305.0

        return {
            "row2_tgp_w": r2,
            "row9_conn1_cur_a": r9,
            "row13_nvvdd_ocp_a": r13,
            "row16_nvvdd_pwr_w": r16,
            "row18_msvdd_ocp_a": r18,
            "stock_tgp_bottleneck": tgp_bottleneck,
            "stock_ocp_bottleneck": ocp_bottleneck,
            "bottlenecked": tgp_bottleneck or ocp_bottleneck,
            "stage2_ocp_ready": stage2_ready,
        }

    def dump_vbios_verified(self) -> Tuple[bytes, str]:
        """Double-read SHA-256 verified read-only VBIOS dump via 0xFC13EE11."""
        if self._f_vbios_img is None:
            raise RuntimeError("NVAPI 0xFC13EE11 (GetVbiosImage) unavailable")
        assert ctypes.sizeof(_NvGpuVbiosImage) == 16

        def read_once() -> bytes:
            buf = (ctypes.c_ubyte * VBIOS_MAX_READ_SZ)()
            req = _NvGpuVbiosImage(0x00020010, VBIOS_MAX_READ_SZ, ctypes.addressof(buf))
            rc = self._f_vbios_img(self.gpu_handle, ctypes.byref(req))
            if rc != 0:
                raise RuntimeError(f"NvAPI GetVbiosImage (0xFC13EE11) failed rc={rc}")
            if req.size < 0x10000 or req.size > VBIOS_MAX_READ_SZ:
                raise RuntimeError(f"Unexpected VBIOS image size: {req.size} bytes")
            return bytes(buf[: req.size])

        b1 = read_once()
        b2 = read_once()
        if b1 != b2:
            raise RuntimeError("Two consecutive NVAPI VBIOS reads differed; aborting dump")
        if b1[:2] != b"\x55\xaa":
            raise RuntimeError(f"Dumped VBIOS lacks PCI ROM signature 0x55AA (got {b1[:2].hex()})")
        return b1, hashlib.sha256(b1).hexdigest().lower()


# =============================================================================
# SUBPROCESS WRAPPERS FOR USER-DOWNLOADED VIX TOOLS
# =============================================================================
def _run_json_cmd(cmd: Sequence[str]) -> Tuple[int, Optional[Any], str, str]:
    proc = subprocess.run(
        list(cmd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    parsed: Optional[Any] = None
    out = proc.stdout.strip()
    if out:
        try:
            parsed = json.loads(out)
        except json.JSONDecodeError:
            for ch in ("{", "["):
                idx = out.find(ch)
                if idx != -1:
                    try:
                        parsed = json.loads(out[idx:])
                        break
                    except json.JSONDecodeError:
                        pass
    return proc.returncode, parsed, proc.stdout, proc.stderr


def query_nvbios_fields(nvbios_exe: Path, rom_path: Path) -> Dict[str, Any]:
    rc, data, stdout, stderr = _run_json_cmd([str(nvbios_exe), "fields", "--json", str(rom_path)])
    if rc != 0 or not isinstance(data, dict) or not data.get("ok"):
        raise RuntimeError(
            f"nvbios fields failed (rc={rc}): {stderr.strip() or stdout[:300]}"
        )
    return data["result"]


def query_vbios_loader_status(loader_exe: Path) -> Optional[List[Dict[str, Any]]]:
    rc, data, _, _ = _run_json_cmd([str(loader_exe), "status", "--json"])
    if rc != 0 or not isinstance(data, list):
        return None
    return data


# =============================================================================
# FIELD PARSING, CONNECTOR DETECTION & SAFETY-CHECKED PRESET / TDP-PCT ENGINE
# =============================================================================
def index_fields(fields_result: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for entry in fields_result.get("fields", []):
        key = entry.get("key") or entry.get("name")
        if isinstance(key, str) and key:
            out[key] = entry
    return out


def _num(fields_map: Dict[str, Dict[str, Any]], key: str) -> Optional[float]:
    entry = fields_map.get(key)
    if not entry:
        return None
    val = entry.get("current")
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def detect_connector_indices(fields_map: Dict[str, Dict[str, Any]]) -> List[int]:
    """Detect active external power connector indices from nvbios fields JSON."""
    indices: List[int] = []
    for n in range(1, 7):
        p_max = _num(fields_map, f"connector_{n}_power_max_w")
        p_rated = _num(fields_map, f"connector_{n}_power_rated_w")
        if (p_max is not None and p_max > 0.0) or (p_rated is not None and p_rated > 0.0):
            indices.append(n)
    return indices


def is_mobile_or_laptop_rom(fields_result: Dict[str, Any]) -> bool:
    arch = fields_result.get("architecture") or {}
    product = str(arch.get("product") or "").lower()
    return any(kw in product for kw in MOBILE_KEYWORDS)


def assert_patch_safety(
    changes: Dict[str, str],
    fields_map: Dict[str, Dict[str, Any]],
    n_conn: int,
    is_mobile: bool,
    stock_power_default_w: float,
    stock_power_max_w: float,
    allow_150pct: bool = False,
) -> None:
    """
    Programmatic hard-safety gate executed BEFORE any dry-run or real edit.
    Raises SafetyRefusalError on ANY violation.
    """
    if not changes:
        raise SafetyRefusalError("Empty patch manifest generated; refusing.")

    extreme_2conn = (n_conn == 2 and allow_150pct and not is_mobile)
    conn_rated_lim_w = EXTREME_2CONN_CONN_RATED_W if extreme_2conn else HARD_MAX_CONN_RATED_W
    conn_max_lim_w = EXTREME_2CONN_CONN_MAX_W if extreme_2conn else HARD_MAX_CONN_MAX_W
    conn_rated_lim_ma = EXTREME_2CONN_CONN_RATED_MA if extreme_2conn else HARD_MAX_CONN_RATED_MA
    conn_max_lim_ma = EXTREME_2CONN_CONN_MAX_MA if extreme_2conn else HARD_MAX_CONN_MAX_MA
    if n_conn == 1:
        conn_max_lim_w = min(conn_max_lim_w, HARD_MAX_1CONN_CONN_MAX_W)
        conn_max_lim_ma = min(conn_max_lim_ma, HARD_MAX_1CONN_CONN_MAX_MA)

    for key, raw_val in changes.items():
        k_low = key.lower()
        if k_low in FORBIDDEN_KEY_EXACT:
            raise SafetyRefusalError(
                f"HARD SAFETY LOCK: forbidden key '{key}' (PCIe slot / MSVDD / power floor) "
                "must NEVER be modified!"
            )
        for bad_sub in FORBIDDEN_KEY_SUBSTRINGS:
            if bad_sub in k_low:
                raise SafetyRefusalError(
                    f"HARD SAFETY LOCK: forbidden substring '{bad_sub}' in key '{key}'; refusing!"
                )
        if key not in ALLOWED_STATIC_KEYS and not ALLOWED_CONN_KEY_RE.match(key):
            raise SafetyRefusalError(
                f"HARD SAFETY LOCK: key '{key}' is outside the strict TDP/OCP whitelist!"
            )
        fmeta = fields_map.get(key)
        if fmeta is None or not fmeta.get("editable", False):
            raise SafetyRefusalError(
                f"Field '{key}' is absent or not editable in this VBIOS; refusing."
            )

        val = float(raw_val)
        if val <= 0:
            raise SafetyRefusalError(f"Non-positive target value {raw_val} for '{key}'.")

        m = ALLOWED_CONN_KEY_RE.match(key)
        if m:
            kind = m.group(2)
            if kind == "power_rated_w" and val > conn_rated_lim_w:
                raise SafetyRefusalError(
                    f"Per-connector rated power {val} W exceeds hard limit {conn_rated_lim_w} W"
                )
            if kind == "power_max_w" and val > conn_max_lim_w:
                raise SafetyRefusalError(
                    f"Per-connector max power {val} W exceeds hard limit {conn_max_lim_w} W"
                )
            if kind == "current_threshold_rated_ma" and val > conn_rated_lim_ma:
                raise SafetyRefusalError(
                    f"Per-connector rated current {val} mA exceeds hard limit {conn_rated_lim_ma} mA"
                )
            if kind == "current_threshold_max_ma" and val > conn_max_lim_ma:
                raise SafetyRefusalError(
                    f"Per-connector max current {val} mA exceeds hard limit {conn_max_lim_ma} mA"
                )

    if n_conn == 2 and "connector_sum_power_max_w" in changes:
        sum_max = float(changes["connector_sum_power_max_w"])
        if sum_max > EXTREME_2CONN_SUM_MAX_W:
            raise SafetyRefusalError(
                f"2-connector sum power {sum_max:.0f} W exceeds hard limit {EXTREME_2CONN_SUM_MAX_W} W."
            )

    tgp_new = float(changes["power_max_w"])
    ref_base = stock_power_default_w if stock_power_default_w > 0 else stock_power_max_w
    if tgp_new > ref_base * (HARD_MAX_TDP_PCT / 100.0) + 1.0 and tgp_new > stock_power_max_w:
        raise SafetyRefusalError(
            f"Target power_max_w {tgp_new:.0f} W exceeds hard 150% ceiling over {ref_base:.0f} W base."
        )

    if is_mobile:
        if tgp_new > HARD_MAX_MOBILE_TGP_W or tgp_new > stock_power_max_w * (HARD_MAX_MOBILE_MILD_PCT / 100.0) + 0.5:
            raise SafetyRefusalError(
                f"HARD SAFETY LOCK: mobile/laptop target {tgp_new:.0f} W exceeds "
                f"+12% / {HARD_MAX_MOBILE_TGP_W} W ceiling (stock {stock_power_max_w:.0f} W)."
            )
    elif n_conn == 1:
        if tgp_new > HARD_MAX_1CONN_TGP_W or tgp_new > ref_base * (HARD_MAX_1CONN_TDP_PCT / 100.0) + 1.0:
            raise SafetyRefusalError(
                f"HARD SAFETY LOCK: 1-connector target {tgp_new:.0f} W exceeds "
                f"{HARD_MAX_1CONN_TDP_PCT}% / {HARD_MAX_1CONN_TGP_W} W cap (base {ref_base:.0f} W)."
            )
    elif n_conn == 2:
        tgp_cap = EXTREME_2CONN_TGP_CAP_W if allow_150pct else HARD_MAX_2CONN_VERIFIED_W
        if tgp_new > tgp_cap:
            raise SafetyRefusalError(
                f"Target power_max_w {tgp_new:.0f} W exceeds 2-connector cap {tgp_cap} W "
                "(pass --allow-150pct for 144..150% opt-in)."
            )
    else:
        if tgp_new > HARD_MAX_TOTAL_TGP_W:
            raise SafetyRefusalError(
                f"Target power_max_w {tgp_new:.0f} W exceeds {n_conn}-connector absolute hard cap {HARD_MAX_TOTAL_TGP_W} W."
            )

    if "nvvdd_output_ocp_max_ma" in changes:
        ocp_max = float(changes["nvvdd_output_ocp_max_ma"])
        ocp_cap = HARD_MAX_2CONN_OCP_MA if n_conn <= 2 else HARD_MAX_NVVDD_OCP_MA
        if ocp_max > ocp_cap:
            raise SafetyRefusalError(
                f"Target nvvdd_output_ocp_max_ma {ocp_max:.0f} mA exceeds hard cap {ocp_cap} mA."
            )


def _finalize_changes_output(
    mode_label: str,
    changes: Dict[str, str],
    fields_result: Dict[str, Any],
    fields_map: Dict[str, Dict[str, Any]],
    conn_indices: List[int],
    is_mobile: bool,
    stock_tgp_default: float,
    stock_tgp_max: float,
    allow_150pct: bool,
    extreme_warning: bool,
) -> Tuple[Dict[str, str], List[Dict[str, Any]], Dict[str, Any]]:
    arch = fields_result.get("architecture") or {}
    assert_patch_safety(
        changes,
        fields_map,
        len(conn_indices),
        is_mobile,
        stock_tgp_default,
        stock_tgp_max,
        allow_150pct=allow_150pct,
    )
    diff_rows: List[Dict[str, Any]] = []
    for k, after_str in changes.items():
        fm = fields_map[k]
        before_val = float(fm["current"])
        after_val = float(after_str)
        delta_pct = ((after_val - before_val) / before_val * 100.0) if before_val else 0.0
        diff_rows.append({
            "key": k,
            "units": fm.get("units", ""),
            "before": before_val,
            "after": after_val,
            "delta_pct": round(delta_pct, 2),
            "label": fm.get("label", ""),
        })
    tgp_after = float(changes["power_max_w"])
    pct_of_default = round((tgp_after / stock_tgp_default) * 100.0, 1) if stock_tgp_default > 0 else 0.0
    meta = {
        "preset": mode_label,
        "product": str(arch.get("product") or "unknown"),
        "family": str(arch.get("family") or "unknown"),
        "connector_count": len(conn_indices),
        "connector_indices": conn_indices,
        "is_mobile": is_mobile,
        "stock_tgp_default_w": stock_tgp_default,
        "stock_tgp_max_w": stock_tgp_max,
        "target_tdp_pct_of_default": pct_of_default,
        "extreme_warning": extreme_warning,
        "source_sha256": fields_result.get("sha256"),
        "pcie_slot_locked": {
            "slot_power_rated_w": _num(fields_map, "slot_power_rated_w"),
            "slot_power_max_w": _num(fields_map, "slot_power_max_w"),
            "slot_current_threshold_rated_ma": _num(fields_map, "slot_current_threshold_rated_ma"),
            "slot_current_threshold_max_ma": _num(fields_map, "slot_current_threshold_max_ma"),
        },
        "msvdd_locked": True,
    }
    return changes, diff_rows, meta


def _validate_rom_common(
    fields_result: Dict[str, Any],
) -> Tuple[Dict[str, Dict[str, Any]], List[int], bool, float, float, str]:
    arch = fields_result.get("architecture") or {}
    family = str(arch.get("family") or "unknown").lower()
    product = str(arch.get("product") or "unknown")
    is_mobile = is_mobile_or_laptop_rom(fields_result)

    if family not in ("ampere",):
        raise SafetyRefusalError(
            f"Unsupported VBIOS architecture family '{family}' ({product}). "
            "vix_tdp_wizard.py targets desktop Ampere (GA102/GA104/GA106) VBIOSes only."
        )

    fields_map = index_fields(fields_result)
    conn_indices = detect_connector_indices(fields_map)
    if len(conn_indices) == 0:
        raise SafetyRefusalError(
            f"HARD REFUSAL: 0 external power connectors detected in VBIOS ({product}). "
            "Slot-powered, unknown-connector, or unrecognized mobile VBIOSes are refused across all modes."
        )

    stock_tgp_max = _num(fields_map, "power_max_w")
    if stock_tgp_max is None or stock_tgp_max <= 0:
        raise SafetyRefusalError("Could not read editable stock power_max_w from VBIOS fields.")
    stock_tgp_default = _num(fields_map, "power_default_w") or stock_tgp_max
    return fields_map, conn_indices, is_mobile, stock_tgp_default, stock_tgp_max, product


def build_preset_changes(
    preset: str,
    fields_result: Dict[str, Any],
    allow_150pct: bool = False,
) -> Tuple[Dict[str, str], List[Dict[str, Any]], Dict[str, Any]]:
    """
    Compute lockstep TDP + Stage-2 OCP changes for a named preset (`mild`,
    `daily`, `stage2-max`, `extreme-150pct`) from `fields_result`.
    """
    if preset not in PRESET_SPECS:
        raise ValueError(f"Unknown preset '{preset}' (choose from: {', '.join(PRESET_SPECS)})")
    spec = PRESET_SPECS[preset]
    fields_map, conn_indices, is_mobile, stock_tgp_default, stock_tgp_max, product = (
        _validate_rom_common(fields_result)
    )
    n_conn = len(conn_indices)

    if is_mobile and not spec["allow_mobile"]:
        raise SafetyRefusalError(
            f"HARD REFUSAL: Preset '{preset}' is FORBIDDEN on mobile/laptop VBIOS ({product})."
        )
    if n_conn == 1 and not spec["allow_single_connector"]:
        raise SafetyRefusalError(
            f"HARD REFUSAL: Preset '{preset}' (> +12% / > 375 W) is FORBIDDEN on "
            f"1-connector VBIOS ({product}). Use '--preset mild' or '--tdp-pct <= 125'."
        )
    if n_conn == 2 and spec["requires_allow_150pct_on_2conn"] and not allow_150pct:
        raise SafetyRefusalError(
            f"HARD REFUSAL: Preset '{preset}' (144..150% TDP) on a 2-connector card ({product}) "
            "requires explicit '--allow-150pct' opt-in (strong cooling + >=850 W PSU required). "
            "Use '--preset stage2-max' (143% / 500 W verified) for standard 2-connector safety."
        )

    ref = spec["ref_targets"]
    extreme_2conn = (n_conn == 2 and spec["requires_allow_150pct_on_2conn"] and allow_150pct)

    # On 3+-connector cards, keep per-connector strictly <= 220 W / 21.5 A even at 150%!
    conn_rated_cap_w = min(spec["conn_rated_cap_w"], HARD_MAX_CONN_RATED_W if n_conn >= 3 else spec["conn_rated_cap_w"])
    conn_max_cap_w = min(spec["conn_max_cap_w"], HARD_MAX_CONN_MAX_W if n_conn >= 3 else spec["conn_max_cap_w"])
    conn_cur_rated_cap_ma = min(spec["conn_cur_rated_cap_ma"], HARD_MAX_CONN_RATED_MA if n_conn >= 3 else spec["conn_cur_rated_cap_ma"])
    conn_cur_max_cap_ma = min(spec["conn_cur_max_cap_ma"], HARD_MAX_CONN_MAX_MA if n_conn >= 3 else spec["conn_cur_max_cap_ma"])
    if n_conn == 1:
        conn_max_cap_w = min(conn_max_cap_w, HARD_MAX_1CONN_CONN_MAX_W)
        conn_cur_max_cap_ma = min(conn_cur_max_cap_ma, HARD_MAX_1CONN_CONN_MAX_MA)

    changes: Dict[str, str] = {}

    def scale_field(stock_val: float, ref_stock_key: str, ref_target_key: str, step: int, cap: int) -> int:
        ratio = float(ref[ref_target_key]) / REF_STOCK[ref_stock_key]
        scaled = round_to(stock_val * ratio, step)
        clamped = min(scaled, cap)
        return max(int(round(stock_val)), clamped)

    # 1. Board TGP ceiling (power_max_w)
    if is_mobile:
        tgp_cap = min(int(stock_tgp_max * (HARD_MAX_MOBILE_MILD_PCT / 100.0)), HARD_MAX_MOBILE_TGP_W)
        tgp_target = scale_field(stock_tgp_max, "power_max_w", "power_max_w", step=5, cap=tgp_cap)
    elif n_conn == 1:
        tgp_cap = min(
            int(stock_tgp_max * (HARD_MAX_MOBILE_MILD_PCT / 100.0)),
            int(stock_tgp_default * (HARD_MAX_1CONN_TDP_PCT / 100.0)),
            HARD_MAX_1CONN_TGP_W,
        )
        tgp_target = scale_field(stock_tgp_max, "power_max_w", "power_max_w", step=5, cap=tgp_cap)
    elif n_conn == 2:
        if extreme_2conn:
            tgp_cap = min(round_to(stock_tgp_default * 1.50, 5), EXTREME_2CONN_TGP_CAP_W)
            tgp_target = max(int(round(stock_tgp_max)), tgp_cap)
        else:
            tgp_cap = min(round_to(stock_tgp_default * 1.43, 5), HARD_MAX_2CONN_VERIFIED_W)
            tgp_target = scale_field(stock_tgp_max, "power_max_w", "power_max_w", step=5, cap=tgp_cap)
    else:
        if preset == "extreme-150pct":
            tgp_cap = min(round_to(stock_tgp_default * 1.50, 5), HARD_MAX_TOTAL_TGP_W)
            tgp_target = max(int(round(stock_tgp_max)), tgp_cap)
        else:
            tgp_cap = min(round_to(stock_tgp_default * 1.50, 5), HARD_MAX_TOTAL_TGP_W)
            tgp_target = scale_field(stock_tgp_max, "power_max_w", "power_max_w", step=5, cap=tgp_cap)
    changes["power_max_w"] = str(tgp_target)

    # 2. Per-connector power limits
    for n in conn_indices:
        k_rated = f"connector_{n}_power_rated_w"
        k_max = f"connector_{n}_power_max_w"
        cur_r = _num(fields_map, k_rated)
        cur_m = _num(fields_map, k_max)
        if cur_r is not None and fields_map[k_rated].get("editable"):
            changes[k_rated] = str(scale_field(cur_r, "conn_rated_w", "conn_rated_w", 5, conn_rated_cap_w))
        if cur_m is not None and fields_map[k_max].get("editable"):
            changes[k_max] = str(scale_field(cur_m, "conn_max_w", "conn_max_w", 5, conn_max_cap_w))

    # 3. Connector sum power limits
    sum_rated_cap = min(n_conn * conn_rated_cap_w, 435 if n_conn == 2 else 560)
    sum_max_cap = EXTREME_2CONN_SUM_MAX_W if n_conn == 2 else min(n_conn * (conn_max_cap_w + 5), HARD_MAX_TOTAL_TGP_W)
    cur_sr = _num(fields_map, "connector_sum_power_rated_w")
    cur_sm = _num(fields_map, "connector_sum_power_max_w")
    if cur_sr is not None and fields_map["connector_sum_power_rated_w"].get("editable"):
        changes["connector_sum_power_rated_w"] = str(
            scale_field(cur_sr, "conn_sum_rated_w", "conn_sum_rated_w", 5, sum_rated_cap)
        )
    if cur_sm is not None and fields_map["connector_sum_power_max_w"].get("editable"):
        changes["connector_sum_power_max_w"] = str(
            scale_field(cur_sm, "conn_sum_max_w", "conn_sum_max_w", 5, sum_max_cap)
        )

    # 4. Per-connector current thresholds (mA)
    for n in conn_indices:
        k_cr = f"connector_{n}_current_threshold_rated_ma"
        k_cm = f"connector_{n}_current_threshold_max_ma"
        cur_cr = _num(fields_map, k_cr)
        cur_cm = _num(fields_map, k_cm)
        if cur_cr is not None and fields_map[k_cr].get("editable"):
            changes[k_cr] = str(scale_field(cur_cr, "conn_cur_rated_ma", "conn_cur_rated_ma", 100, conn_cur_rated_cap_ma))
        if cur_cm is not None and fields_map[k_cm].get("editable"):
            changes[k_cm] = str(scale_field(cur_cm, "conn_cur_max_ma", "conn_cur_max_ma", 100, conn_cur_max_cap_ma))

    # 5. Lockstep Stage-2 NVVDD BA OCP (Row 13, mA)
    ocp_cap = HARD_MAX_2CONN_OCP_MA if n_conn <= 2 else HARD_MAX_NVVDD_OCP_MA
    ocp_rated_cap = ocp_cap - 30000
    cur_or = _num(fields_map, "nvvdd_output_ocp_rated_ma")
    cur_om = _num(fields_map, "nvvdd_output_ocp_max_ma")
    if cur_or is not None and fields_map["nvvdd_output_ocp_rated_ma"].get("editable"):
        changes["nvvdd_output_ocp_rated_ma"] = str(
            scale_field(cur_or, "nvvdd_ocp_rated_ma", "nvvdd_ocp_rated_ma", 1000, ocp_rated_cap)
        )
    if cur_om is not None and fields_map["nvvdd_output_ocp_max_ma"].get("editable"):
        changes["nvvdd_output_ocp_max_ma"] = str(
            scale_field(cur_om, "nvvdd_ocp_max_ma", "nvvdd_ocp_max_ma", 1000, ocp_cap)
        )

    # 6. Lockstep Stage-2 NVVDD Power Threshold (Row 16, W)
    pwr_cap = 125 if n_conn <= 2 else 140
    pwr_rated_cap = 110 if n_conn <= 2 else 125
    cur_pr = _num(fields_map, "nvvdd_power_threshold_rated_w")
    cur_pm = _num(fields_map, "nvvdd_power_threshold_max_w")
    if cur_pr is not None and fields_map["nvvdd_power_threshold_rated_w"].get("editable"):
        changes["nvvdd_power_threshold_rated_w"] = str(
            scale_field(cur_pr, "nvvdd_pwr_rated_w", "nvvdd_pwr_rated_w", 1, pwr_rated_cap)
        )
    if cur_pm is not None and fields_map["nvvdd_power_threshold_max_w"].get("editable"):
        changes["nvvdd_power_threshold_max_w"] = str(
            scale_field(cur_pm, "nvvdd_pwr_max_w", "nvvdd_pwr_max_w", 1, pwr_cap)
        )

    return _finalize_changes_output(
        preset, changes, fields_result, fields_map, conn_indices, is_mobile,
        stock_tgp_default, stock_tgp_max, allow_150pct, extreme_warning=extreme_2conn
    )


def build_tdp_pct_changes(
    tdp_pct: int,
    fields_result: Dict[str, Any],
    allow_150pct: bool = False,
) -> Tuple[Dict[str, str], List[Dict[str, Any]], Dict[str, Any]]:
    """
    Compute lockstep TDP + Stage-2 OCP changes for a custom `--tdp-pct <100..150>`
    scalar relative to `power_default_w` (stock rated TDP).
    """
    if tdp_pct < HARD_MIN_TDP_PCT or tdp_pct > HARD_MAX_TDP_PCT:
        raise SafetyRefusalError(
            f"HARD REFUSAL: --tdp-pct {tdp_pct}% is outside hard-clamped "
            f"[{HARD_MIN_TDP_PCT}%, {HARD_MAX_TDP_PCT}%] range."
        )

    fields_map, conn_indices, is_mobile, stock_tgp_default, stock_tgp_max, product = (
        _validate_rom_common(fields_result)
    )
    n_conn = len(conn_indices)

    if is_mobile and tdp_pct > HARD_MAX_MOBILE_MILD_PCT:
        raise SafetyRefusalError(
            f"HARD REFUSAL: --tdp-pct {tdp_pct}% exceeds mobile/laptop hard limit "
            f"{HARD_MAX_MOBILE_MILD_PCT}% ({product})."
        )
    if n_conn == 1 and tdp_pct > HARD_MAX_1CONN_TDP_PCT:
        raise SafetyRefusalError(
            f"HARD REFUSAL: --tdp-pct {tdp_pct}% exceeds 1-connector hard limit "
            f"{HARD_MAX_1CONN_TDP_PCT}% ({product})."
        )
    if n_conn == 2 and tdp_pct > HARD_MAX_2CONN_VERIFIED_PCT and not allow_150pct:
        raise SafetyRefusalError(
            f"HARD REFUSAL: --tdp-pct {tdp_pct}% (> {HARD_MAX_2CONN_VERIFIED_PCT}% verified limit) "
            f"on 2-connector card ({product}) requires explicit '--allow-150pct' opt-in "
            "(strong cooling + >=850 W PSU required)."
        )

    extreme_2conn = (n_conn == 2 and tdp_pct > HARD_MAX_2CONN_VERIFIED_PCT and allow_150pct)

    # Progress fraction f in [0.0, 1.0] from 100% -> 143% (verified Stage-2)
    # and excess e in [0.0, 1.0] from 143% -> 150%
    f_std = max(0.0, min(1.0, (tdp_pct - 100.0) / 43.0))
    f_ext = max(0.0, min(1.0, (tdp_pct - 143.0) / 7.0))

    def interp_ratio(ref_stock_key: str, std_max_target: float, ext_max_target: float) -> float:
        s0 = REF_STOCK[ref_stock_key]
        val = s0 + f_std * (std_max_target - s0) + f_ext * (ext_max_target - std_max_target)
        return val / s0

    def scale_custom(stock_val: float, ratio: float, step: int, cap: int) -> int:
        return max(int(round(stock_val)), min(round_to(stock_val * ratio, step), cap))

    conn_rated_cap_w = EXTREME_2CONN_CONN_RATED_W if extreme_2conn else HARD_MAX_CONN_RATED_W
    conn_max_cap_w = EXTREME_2CONN_CONN_MAX_W if extreme_2conn else HARD_MAX_CONN_MAX_W
    conn_cur_rated_cap_ma = EXTREME_2CONN_CONN_RATED_MA if extreme_2conn else HARD_MAX_CONN_RATED_MA
    conn_cur_max_cap_ma = EXTREME_2CONN_CONN_MAX_MA if extreme_2conn else HARD_MAX_CONN_MAX_MA
    if n_conn == 1:
        conn_max_cap_w = min(conn_max_cap_w, HARD_MAX_1CONN_CONN_MAX_W)
        conn_cur_max_cap_ma = min(conn_cur_max_cap_ma, HARD_MAX_1CONN_CONN_MAX_MA)

    changes: Dict[str, str] = {}

    # 1. Board TGP target = round_to(stock_tgp_default * tdp_pct / 100, 5), clamped to tier cap
    if is_mobile:
        board_cap = min(int(stock_tgp_max * (HARD_MAX_MOBILE_MILD_PCT / 100.0)), HARD_MAX_MOBILE_TGP_W)
    elif n_conn == 1:
        board_cap = min(round_to(stock_tgp_default * (HARD_MAX_1CONN_TDP_PCT / 100.0), 5), HARD_MAX_1CONN_TGP_W)
    elif n_conn == 2:
        board_cap = EXTREME_2CONN_TGP_CAP_W if extreme_2conn else HARD_MAX_2CONN_VERIFIED_W
    else:
        board_cap = HARD_MAX_TOTAL_TGP_W

    raw_tgp = round_to(stock_tgp_default * (tdp_pct / 100.0), 5)
    tgp_target = max(int(round(stock_tgp_max)), min(raw_tgp, board_cap))
    changes["power_max_w"] = str(tgp_target)

    # 2. Per-connector power limits
    r_cr = interp_ratio("conn_rated_w", 210.0, 215.0 if extreme_2conn else 210.0)
    r_cm = interp_ratio("conn_max_w", 220.0, 225.0 if extreme_2conn else 220.0)
    for n in conn_indices:
        k_r, k_m = f"connector_{n}_power_rated_w", f"connector_{n}_power_max_w"
        if _num(fields_map, k_r) is not None and fields_map[k_r].get("editable"):
            changes[k_r] = str(scale_custom(float(fields_map[k_r]["current"]), r_cr, 5, conn_rated_cap_w))
        if _num(fields_map, k_m) is not None and fields_map[k_m].get("editable"):
            changes[k_m] = str(scale_custom(float(fields_map[k_m]["current"]), r_cm, 5, conn_max_cap_w))

    # 3. Connector sum power limits
    sum_rated_cap = min(n_conn * conn_rated_cap_w, 435 if n_conn == 2 else 560)
    sum_max_cap = EXTREME_2CONN_SUM_MAX_W if n_conn == 2 else min(n_conn * (conn_max_cap_w + 5), HARD_MAX_TOTAL_TGP_W)
    r_sr = interp_ratio("conn_sum_rated_w", 420.0, 435.0)
    r_sm = interp_ratio("conn_sum_max_w", 450.0, 450.0)
    if _num(fields_map, "connector_sum_power_rated_w") is not None and fields_map["connector_sum_power_rated_w"].get("editable"):
        changes["connector_sum_power_rated_w"] = str(
            scale_custom(float(fields_map["connector_sum_power_rated_w"]["current"]), r_sr, 5, sum_rated_cap)
        )
    if _num(fields_map, "connector_sum_power_max_w") is not None and fields_map["connector_sum_power_max_w"].get("editable"):
        changes["connector_sum_power_max_w"] = str(
            scale_custom(float(fields_map["connector_sum_power_max_w"]["current"]), r_sm, 5, sum_max_cap)
        )

    # 4. Per-connector current thresholds
    r_cur_r = interp_ratio("conn_cur_rated_ma", 19000.0, 19500.0 if extreme_2conn else 19000.0)
    r_cur_m = interp_ratio("conn_cur_max_ma", 21500.0, 22000.0 if extreme_2conn else 21500.0)
    for n in conn_indices:
        k_cr, k_cm = f"connector_{n}_current_threshold_rated_ma", f"connector_{n}_current_threshold_max_ma"
        if _num(fields_map, k_cr) is not None and fields_map[k_cr].get("editable"):
            changes[k_cr] = str(scale_custom(float(fields_map[k_cr]["current"]), r_cur_r, 100, conn_cur_rated_cap_ma))
        if _num(fields_map, k_cm) is not None and fields_map[k_cm].get("editable"):
            changes[k_cm] = str(scale_custom(float(fields_map[k_cm]["current"]), r_cur_m, 100, conn_cur_max_cap_ma))

    # 5. Lockstep Stage-2 NVVDD BA OCP (Row 13)
    ocp_cap = HARD_MAX_2CONN_OCP_MA if n_conn <= 2 else HARD_MAX_NVVDD_OCP_MA
    ocp_rated_cap = ocp_cap - 30000
    r_or = interp_ratio("nvvdd_ocp_rated_ma", 300000.0, 300000.0)
    r_om = interp_ratio("nvvdd_ocp_max_ma", 330000.0, 330000.0)
    if _num(fields_map, "nvvdd_output_ocp_rated_ma") is not None and fields_map["nvvdd_output_ocp_rated_ma"].get("editable"):
        changes["nvvdd_output_ocp_rated_ma"] = str(
            scale_custom(float(fields_map["nvvdd_output_ocp_rated_ma"]["current"]), r_or, 1000, ocp_rated_cap)
        )
    if _num(fields_map, "nvvdd_output_ocp_max_ma") is not None and fields_map["nvvdd_output_ocp_max_ma"].get("editable"):
        changes["nvvdd_output_ocp_max_ma"] = str(
            scale_custom(float(fields_map["nvvdd_output_ocp_max_ma"]["current"]), r_om, 1000, ocp_cap)
        )

    # 6. Lockstep Stage-2 NVVDD Power Threshold (Row 16)
    pwr_cap = 125 if n_conn <= 2 else 140
    pwr_rated_cap = 110 if n_conn <= 2 else 125
    r_pr = interp_ratio("nvvdd_pwr_rated_w", 110.0, 110.0)
    r_pm = interp_ratio("nvvdd_pwr_max_w", 125.0, 125.0)
    if _num(fields_map, "nvvdd_power_threshold_rated_w") is not None and fields_map["nvvdd_power_threshold_rated_w"].get("editable"):
        changes["nvvdd_power_threshold_rated_w"] = str(
            scale_custom(float(fields_map["nvvdd_power_threshold_rated_w"]["current"]), r_pr, 1, pwr_rated_cap)
        )
    if _num(fields_map, "nvvdd_power_threshold_max_w") is not None and fields_map["nvvdd_power_threshold_max_w"].get("editable"):
        changes["nvvdd_power_threshold_max_w"] = str(
            scale_custom(float(fields_map["nvvdd_power_threshold_max_w"]["current"]), r_pm, 1, pwr_cap)
        )

    return _finalize_changes_output(
        f"tdp-{tdp_pct}pct", changes, fields_result, fields_map, conn_indices, is_mobile,
        stock_tgp_default, stock_tgp_max, allow_150pct, extreme_warning=extreme_2conn
    )


# =============================================================================
# REGISTRY BACKUP & ROLLBACK HELPERS (ONLY INVOKED UNDER --apply --yes)
# =============================================================================
def detect_active_nvidia_driver_key(loader_exe: Optional[Path], gpu_index: int) -> str:
    """Detect active HKLM display class subkey `{4d36e968-...}\\000x`."""
    if loader_exe is not None:
        status = query_vbios_loader_status(loader_exe)
        if status:
            for item in status:
                if item.get("index") == gpu_index and item.get("driver_key"):
                    return str(item["driver_key"])
            if status[0].get("driver_key"):
                return str(status[0]["driver_key"])

    if platform.system() == "Windows":
        import winreg
        base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        found_keys: List[str] = []
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
            idx = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, idx)
                    idx += 1
                except OSError:
                    break
                if not re.fullmatch(r"\d{4}", sub):
                    continue
                try:
                    with winreg.OpenKey(root, sub) as sk:
                        prov, _ = winreg.QueryValueEx(sk, "ProviderName")
                        if "nvidia" in str(prov).lower():
                            found_keys.append(rf"{{4d36e968-e325-11ce-bfc1-08002be10318}}\{sub}")
                except OSError:
                    continue
        if found_keys:
            chosen = found_keys[gpu_index] if gpu_index < len(found_keys) else found_keys[0]
            return chosen

    raise RuntimeError("Could not auto-detect active NVIDIA display driver registry subkey.")


def export_registry_backup(driver_key: str, backup_path: Path) -> Path:
    full_key = rf"HKLM\SYSTEM\CurrentControlSet\Control\Class\{driver_key}"
    proc = subprocess.run(
        ["reg", "export", full_key, str(backup_path), "/y"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0 or not backup_path.is_file() or backup_path.stat().st_size < 128:
        raise RuntimeError(
            f"Mandatory registry backup FAILED for {full_key} (rc={proc.returncode}): "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )
    return backup_path


def write_unload_batch(out_dir: Path, loader_exe: Path, gpu_index: int) -> Path:
    bat_path = out_dir / "UNLOAD-VIX-OVERRIDE.bat"
    if loader_exe.parent.resolve() == out_dir.resolve():
        loader_ref = f'"%~dp0{loader_exe.name}"'
    else:
        loader_ref = f'"{loader_exe}"'
    content = (
        "@echo off\r\n"
        f"{loader_ref} unload --gpu {gpu_index}\r\n"
        "echo.\r\n"
        "echo Reboot Windows to return to stock VBIOS limits.\r\n"
        "pause\r\n"
    )
    bat_path.write_bytes(content.encode("ascii"))
    return bat_path


def is_windows_admin() -> bool:
    if platform.system() != "Windows":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# =============================================================================
# PRETTY PRINTING
# =============================================================================
def print_power_rom_summary(fields_result: Dict[str, Any]) -> None:
    arch = fields_result.get("architecture") or {}
    fields_map = index_fields(fields_result)
    conns = detect_connector_indices(fields_map)
    print("\n=== Offline VBIOS Power & OCP Fields (nvbios fields) ===")
    print(f"  Product        : {arch.get('product', 'unknown')} (family={arch.get('family', 'unknown')})")
    print(f"  ROM SHA-256    : {fields_result.get('sha256', 'unknown')}")
    print(f"  Connectors     : {len(conns)} detected ({conns}) | mobile={is_mobile_or_laptop_rom(fields_result)}")

    ordered_keys = [
        "power_min_w",
        "power_default_w",
        "power_max_w",
        "slot_power_rated_w",
        "slot_power_max_w",
        "slot_current_threshold_rated_ma",
        "slot_current_threshold_max_ma",
    ]
    for n in conns:
        ordered_keys.extend([
            f"connector_{n}_power_rated_w",
            f"connector_{n}_power_max_w",
            f"connector_{n}_current_threshold_rated_ma",
            f"connector_{n}_current_threshold_max_ma",
        ])
    ordered_keys.extend([
        "connector_sum_power_rated_w",
        "connector_sum_power_max_w",
        "nvvdd_output_ocp_rated_ma",
        "nvvdd_output_ocp_max_ma",
        "nvvdd_power_threshold_rated_w",
        "nvvdd_power_threshold_max_w",
        "msvdd_output_ocp_rated_ma",
        "msvdd_output_ocp_max_ma",
    ])
    for k in ordered_keys:
        if k in fields_map and fields_map[k].get("current") is not None:
            fm = fields_map[k]
            lock_tag = " [HARD-LOCKED UNTOUCHED]" if (k in FORBIDDEN_KEY_EXACT or "slot_" in k or "msvdd" in k) else ""
            print(f"  {k:<40s} = {str(fm['current']):>10s} {str(fm.get('units','')):<4s}{lock_tag}")


def print_diff_table(diff_rows: Sequence[Dict[str, Any]], meta: Dict[str, Any]) -> None:
    if meta.get("extreme_warning"):
        print("\n" + "!" * 80)
        print("  [EXTREME 144..150% OPT-IN WARNING — 2-CONNECTOR CARD]")
        print("  You enabled --allow-150pct (> 143% / > 500 W verified envelope).")
        print("  * Ensure >=850 W quality PSU with 2 separate 8-pin PCIe cables (NO daisy-chain).")
        print("  * Ensure strong cooling (monitor core < 85 C, hotspot < 95 C, GDDR6X < 96 C).")
        print("  * Connector caps strictly enforced <= 225 W / 22.0 A, sum <= 450 W.")
        print("  * PCIe slot (66/78 W) & MSVDD Row 18 OCP remain HARD-LOCKED UNTOUCHED.")
        print("!" * 80)
    print(
        f"\n=== Diff Table: '{meta['preset']}' ({meta['product']}, {meta['connector_count']}x connector, "
        f"{meta['target_tdp_pct_of_default']:.1f}% of {meta['stock_tgp_default_w']:.0f} W default) ==="
    )
    print(f"  {'Field':<40s} {'Before':>10s} -> {'After':>10s} {'Unit':<4s} {'Delta':>8s}")
    print("  " + "-" * 78)
    for row in diff_rows:
        print(
            f"  {row['key']:<40s} {row['before']:>10.2f} -> {row['after']:>10.2f} "
            f"{row['units']:<4s} {row['delta_pct']:>+7.1f}%"
        )
    slot = meta["pcie_slot_locked"]
    print("\n  [SAFETY LOCKS VERIFIED]")
    print(
        f"  * PCIe Slot Power   : UNTOUCHED ({slot['slot_power_rated_w']} / {slot['slot_power_max_w']} W)"
    )
    print(
        f"  * PCIe Slot Current : UNTOUCHED ({slot['slot_current_threshold_rated_ma']} / "
        f"{slot['slot_current_threshold_max_ma']} mA)"
    )
    print("  * MSVDD Row 18 OCP  : UNTOUCHED (stock 121.5 / 135 A preserved)")
    print("  * Voltage & Fans    : UNTOUCHED")


# =============================================================================
# COMMAND HANDLERS
# =============================================================================
def cmd_inspect(args: argparse.Namespace, nvbios_exe: Optional[Path], loader_exe: Optional[Path]) -> int:
    print(f"vix_tdp_wizard v{__version__} - 100% Read-Only GPU Power & OCP Inspection")
    live_info: Dict[str, Any] = {}
    if platform.system() == "Windows":
        try:
            with ReadOnlyNvapi(args.gpu) as nv:
                ident = nv.get_gpu_identity()
                pol = nv.get_power_policy_info()
                live_info = {"identity": ident, "power_policy": pol}
                print("\n=== Live NVAPI GPU & Power Policy State (0x67F31384, Read-Only) ===")
                print(f"  GPU [{args.gpu}]       : {ident.get('name')} | VBIOS {ident.get('vbios_version')}")
                if pol and "error_rc" not in pol:
                    r2 = pol["row2_tgp_w"]
                    r9 = pol["row9_conn1_cur_a"]
                    r13 = pol["row13_nvvdd_ocp_a"]
                    r16 = pol["row16_nvvdd_pwr_w"]
                    r18 = pol["row18_msvdd_ocp_a"]
                    print(f"  Row  2 TGP Power     : min={r2['min']:.1f} W | rated={r2['rated']:.1f} W | max={r2['max']:.1f} W")
                    print(f"  Row 13 NVVDD BA OCP  : min={r13['min']:.1f} A | rated={r13['rated']:.1f} A | max={r13['max']:.1f} A")
                    print(f"  Row 16 NVVDD Power   : min={r16['min']:.1f} W | rated={r16['rated']:.1f} W | max={r16['max']:.1f} W")
                    print(f"  Row  9 Conn1 Current : min={r9['min']:.2f} A | rated={r9['rated']:.2f} A | max={r9['max']:.2f} A")
                    print(f"  Row 18 MSVDD BA OCP  : min={r18['min']:.1f} A | rated={r18['rated']:.1f} A | max={r18['max']:.1f} A (locked stock)")
                    if pol["bottlenecked"]:
                        print(
                            "\n  [!] STOCK POWER / OCP BOTTLENECK DETECTED: "
                            f"TGP max={r2['max']:.0f} W (<=400 W) / NVVDD OCP max={r13['max']:.0f} A (<=270 A)."
                        )
                        print(
                            "      An unlocked Ampere GPU running at stock 350-400 W / 270 A OCP leaves "
                            "+16% to +19% dense compute on the table."
                        )
                    elif pol["stage2_ocp_ready"]:
                        print(
                            "\n  [OK] Stage-2 Power + NVVDD OCP headroom ACTIVE "
                            f"(TGP max={r2['max']:.0f} W, NVVDD OCP={r13['rated']:.0f}/{r13['max']:.0f} A)."
                        )
                    else:
                        print(
                            "\n  [INFO] Partial power limit raised, but Stage-2 NVVDD BA OCP is below 305 A."
                        )
                else:
                    print(f"  PowerPolicyGetInfo (0x67F31384): unavailable ({pol})")
        except Exception as exc:
            print(f"\n[WARN] Live NVAPI query skipped/failed: {exc}")

    if loader_exe is not None:
        st = query_vbios_loader_status(loader_exe)
        if st:
            print("\n=== Active VIX Registry Override Status (vbios-loader status) ===")
            for item in st:
                ov = (item.get("override") or {}).get("vbios")
                ov_str = (
                    f"ACTIVE ({ov.get('size')} B, sha256={str(ov.get('sha256',''))[:16]}...)"
                    if ov else "NONE (stock ROM)"
                )
                print(
                    f"  GPU [{item.get('index')}] {item.get('name')} ({item.get('pci_id')}) | "
                    f"driver {item.get('nvidia_driver_version')} | key={item.get('driver_key')} | VIX={ov_str}"
                )

    rom_result: Optional[Dict[str, Any]] = None
    if args.rom:
        rom_path = Path(args.rom).resolve()
        if not rom_path.is_file():
            print(f"ERROR: ROM not found: {rom_path}", file=sys.stderr)
            return 2
        if nvbios_exe is None:
            print("ERROR: --rom inspection requires nvbios.exe (pass --vix-dir).", file=sys.stderr)
            return 2
        rom_result = query_nvbios_fields(nvbios_exe, rom_path)
        print_power_rom_summary(rom_result)

    if args.json:
        print(json.dumps({"live": live_info, "rom_fields_summary": bool(rom_result)}, indent=2))
    return 0


def cmd_dump_rom(args: argparse.Namespace) -> int:
    out_path = Path(args.dump_rom).resolve()
    if out_path.exists() and not args.force:
        print(f"ERROR: Refusing to overwrite existing file {out_path} (pass --force to overwrite).", file=sys.stderr)
        return 2
    with ReadOnlyNvapi(args.gpu) as nv:
        ident = nv.get_gpu_identity()
        data, digest = nv.dump_vbios_verified()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    print(f"DUMP OK (double-read verified): {out_path}")
    print(f"  GPU     : {ident.get('name')} | VBIOS {ident.get('vbios_version')}")
    print(f"  Size    : {len(data)} bytes")
    print(f"  SHA-256 : {digest}")
    return 0


def cmd_edit(
    args: argparse.Namespace,
    nvbios_exe: Optional[Path],
    loader_exe: Optional[Path],
) -> int:
    if nvbios_exe is None:
        print("ERROR: nvbios.exe not found. Download from Panchovix/nvidia-vbios-vix-editor and pass --vix-dir.", file=sys.stderr)
        return 2
    if not args.rom:
        print("ERROR: --preset / --tdp-pct requires --rom <stock.rom> (use --dump-rom first).", file=sys.stderr)
        return 2
    if args.preset and args.tdp_pct is not None:
        print("ERROR: Specify either --preset OR --tdp-pct, not both.", file=sys.stderr)
        return 2
    rom_path = Path(args.rom).resolve()
    if not rom_path.is_file():
        print(f"ERROR: ROM file not found: {rom_path}", file=sys.stderr)
        return 2

    if args.apply and not args.yes:
        print(
            "REFUSED: --apply requires explicit --yes confirmation after reviewing the dry-run diff table.\n"
            "Run without --apply (default --dry-run) first to inspect exact changes.",
            file=sys.stderr,
        )
        return 2

    fields_result = query_nvbios_fields(nvbios_exe, rom_path)
    src_sha = str(fields_result.get("sha256") or sha256_file(rom_path)).lower()
    disk_sha = sha256_file(rom_path)
    if src_sha != disk_sha:
        raise SafetyRefusalError(f"ROM SHA-256 mismatch: nvbios={src_sha} vs disk={disk_sha}")

    if args.preset:
        changes, diff_rows, meta = build_preset_changes(args.preset, fields_result, allow_150pct=args.allow_150pct)
        tag = args.preset
    else:
        changes, diff_rows, meta = build_tdp_pct_changes(args.tdp_pct, fields_result, allow_150pct=args.allow_150pct)
        tag = f"tdp-{args.tdp_pct}pct"

    print_diff_table(diff_rows, meta)

    # Always validate against real nvbios.exe --dry-run first!
    with tempfile.TemporaryDirectory(prefix="vix_wizard_") as tmpdir:
        changes_json = Path(tmpdir) / "changes.json"
        changes_json.write_text(json.dumps(changes, indent=2) + "\n", encoding="utf-8")

        rc, dry_data, stdout, stderr = _run_json_cmd([
            str(nvbios_exe),
            "edit",
            "--changes", str(changes_json),
            "--expect-sha256", src_sha,
            "--dry-run",
            "--json",
            str(rom_path),
        ])
        if rc != 0 or not isinstance(dry_data, dict) or not dry_data.get("ok"):
            raise RuntimeError(
                f"nvbios edit --dry-run failed (rc={rc}): {stderr.strip() or stdout[:400]}"
            )
        res_obj = dry_data.get("result") if isinstance(dry_data.get("result"), dict) else dry_data
        edits_list = res_obj.get("edits", []) if isinstance(res_obj, dict) else []
        print(
            f"\n  [DRY-RUN PASS] nvbios.exe validated {len(edits_list)} byte-exact edit(s) "
            f"(requested {len(changes)}) against SHA-256 {src_sha[:16]}..."
        )

        if not args.apply:
            print("\nMode: --dry-run (DEFAULT). ZERO files written, ZERO registry changes made.")
            print("To build, verify, back up registry, and load this override, re-run with: --apply --yes")
            return 0

        # ---- LIVE APPLY PATH (strictly requires --apply --yes) ----
        if loader_exe is None:
            print("ERROR: --apply requires vbios-loader.exe in --vix-dir (or PATH).", file=sys.stderr)
            return 2
        if not is_windows_admin():
            print("ERROR: --apply --yes requires an elevated Administrator terminal (for reg export & vbios-loader).", file=sys.stderr)
            return 2

        out_dir = Path(args.out_dir).resolve() if args.out_dir else rom_path.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        stem = f"{rom_path.stem}-{tag}"
        patched_rom = out_dir / f"{stem}.rom"
        loader_bin = out_dir / f"{stem}-loader.bin"
        reg_backup = out_dir / f"backup-nv-class-before-vix-{ts}.reg"

        # 1. Mandatory registry backup BEFORE touching anything
        driver_key = detect_active_nvidia_driver_key(loader_exe, args.gpu)
        export_registry_backup(driver_key, reg_backup)
        print(f"\n  [1/5] Registry backup exported : {reg_backup} ({reg_backup.stat().st_size} bytes)")

        # 2. Write 1-click rollback script BEFORE loading override
        unload_bat = write_unload_batch(out_dir, loader_exe, args.gpu)
        print(f"  [2/5] 1-click rollback written : {unload_bat}")

        # 3. Run nvbios edit
        rc, ed_data, stdout, stderr = _run_json_cmd([
            str(nvbios_exe),
            "edit",
            "--changes", str(changes_json),
            "--expect-sha256", src_sha,
            "--json",
            str(rom_path),
            str(patched_rom),
        ])
        if rc != 0 or not patched_rom.is_file() or (isinstance(ed_data, dict) and not ed_data.get("ok")):
            raise RuntimeError(f"nvbios edit failed (rc={rc}): {stderr.strip() or stdout[:400]}")
        print(f"  [3/5] Patched ROM created      : {patched_rom} (sha256={sha256_file(patched_rom)[:16]}...)")

        # 4. Run nvbios verify + normalize --representation ampere-relocated-v1
        rc_v, v_data, v_out, v_err = _run_json_cmd([str(nvbios_exe), "verify", str(patched_rom)])
        if rc_v != 0 or not isinstance(v_data, dict) or not v_data.get("ok"):
            raise RuntimeError(f"nvbios verify FAILED on {patched_rom}: {v_err.strip() or v_out[:400]}")
        rc_n, _, n_out, n_err = _run_json_cmd([
            str(nvbios_exe),
            "normalize",
            "--representation", "ampere-relocated-v1",
            "--json",
            str(patched_rom),
            str(loader_bin),
        ])
        if rc_n != 0 or not loader_bin.is_file():
            raise RuntimeError(f"nvbios normalize failed (rc={rc_n}): {n_err.strip() or n_out[:400]}")
        print(f"  [4/5] Verified & normalized    : {loader_bin} ({loader_bin.stat().st_size} B, sha256={sha256_file(loader_bin)[:16]}...)")

        # 5. Load via vbios-loader
        proc = subprocess.run(
            [str(loader_exe), "load", "--gpu", str(args.gpu), str(loader_bin)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"vbios-loader load failed (rc={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            )
        print(f"  [5/5] Loaded VIX override on GPU {args.gpu}!")
        print(f"\nDONE! Reboot Windows to activate '{tag}'.")
        print(f"To revert anytime, run: {unload_bat} (or restore {reg_backup}).")
    return 0


# =============================================================================
# BUILT-IN OFFLINE SAFETY SELF-TEST (ZERO GPU / ZERO REGISTRY WRITES)
# =============================================================================
def _make_synthetic_fields(
    product: str,
    stock_default_w: float,
    stock_max_w: float,
    conn_count: int,
    conn_rated_w: float = 150.0,
    conn_max_w: float = 165.0,
    ocp_rated_ma: float = 243000.0,
    ocp_max_ma: float = 270000.0,
    nvvdd_pwr_rated_w: float = 93.75,
    nvvdd_pwr_max_w: float = 107.0,
) -> Dict[str, Any]:
    fields: List[Dict[str, Any]] = [
        {"key": "power_default_w", "current": stock_default_w, "units": "W", "editable": True, "label": "Boot default board power"},
        {"key": "power_max_w", "current": stock_max_w, "units": "W", "editable": True, "label": "Board power ceiling"},
        {"key": "slot_power_rated_w", "current": 66.0, "units": "W", "editable": True, "label": "PCIe slot rated"},
        {"key": "slot_power_max_w", "current": 78.0, "units": "W", "editable": True, "label": "PCIe slot max"},
        {"key": "slot_current_threshold_rated_ma", "current": 11350.0, "units": "mA", "editable": True, "label": "Slot cur rated"},
        {"key": "slot_current_threshold_max_ma", "current": 12500.0, "units": "mA", "editable": True, "label": "Slot cur max"},
        {"key": "nvvdd_output_ocp_rated_ma", "current": ocp_rated_ma, "units": "mA", "editable": True, "label": "NVVDD OCP rated"},
        {"key": "nvvdd_output_ocp_max_ma", "current": ocp_max_ma, "units": "mA", "editable": True, "label": "NVVDD OCP max"},
        {"key": "nvvdd_power_threshold_rated_w", "current": nvvdd_pwr_rated_w, "units": "W", "editable": True, "label": "NVVDD pwr rated"},
        {"key": "nvvdd_power_threshold_max_w", "current": nvvdd_pwr_max_w, "units": "W", "editable": True, "label": "NVVDD pwr max"},
        {"key": "msvdd_output_ocp_max_ma", "current": 135000.0, "units": "mA", "editable": True, "label": "MSVDD OCP max"},
        {"key": "nvvdd_rel_fixed_mv", "current": 1081.25, "units": "mV", "editable": True, "label": "NVVDD REL"},
    ]
    for n in range(1, conn_count + 1):
        fields.extend([
            {"key": f"connector_{n}_power_rated_w", "current": conn_rated_w, "units": "W", "editable": True, "label": f"Conn {n} rated"},
            {"key": f"connector_{n}_power_max_w", "current": conn_max_w, "units": "W", "editable": True, "label": f"Conn {n} max"},
            {"key": f"connector_{n}_current_threshold_rated_ma", "current": 16000.0, "units": "mA", "editable": True, "label": f"Conn {n} cur rated"},
            {"key": f"connector_{n}_current_threshold_max_ma", "current": 19200.0, "units": "mA", "editable": True, "label": f"Conn {n} cur max"},
        ])
    if conn_count >= 1:
        fields.extend([
            {"key": "connector_sum_power_rated_w", "current": conn_rated_w * conn_count, "units": "W", "editable": True, "label": "Sum rated"},
            {"key": "connector_sum_power_max_w", "current": conn_max_w * conn_count, "units": "W", "editable": True, "label": "Sum max"},
        ])
    return {
        "architecture": {"family": "ampere", "product": product},
        "sha256": "0" * 64,
        "fields": fields,
    }


def _expect_refusal(fn: Any, label: str) -> None:
    try:
        fn()
    except SafetyRefusalError:
        return
    raise AssertionError(f"Expected SafetyRefusalError for: {label}")


def run_self_tests() -> int:
    print("Running offline vix_tdp_wizard safety self-tests (ZERO GPU / ZERO registry writes)...")

    # 1. Synthetic 1-connector desktop VBIOS
    one_conn = _make_synthetic_fields("NVIDIA GeForce RTX 3060 Ti", 200.0, 220.0, conn_count=1)
    for fp in ("daily", "stage2-max", "extreme-150pct"):
        _expect_refusal(lambda p=fp: build_preset_changes(p, one_conn), f"1-conn preset {fp}")
    _expect_refusal(lambda: build_tdp_pct_changes(126, one_conn), "1-conn --tdp-pct 126")
    ch_1m, _, _ = build_preset_changes("mild", one_conn)
    assert float(ch_1m["power_max_w"]) <= 220.0 * 1.12 and float(ch_1m["power_max_w"]) <= HARD_MAX_1CONN_TGP_W
    ch_1p, _, _ = build_tdp_pct_changes(125, one_conn)
    assert float(ch_1p["power_max_w"]) == 250.0 and float(ch_1p["connector_1_power_max_w"]) <= HARD_MAX_1CONN_CONN_MAX_W
    print("  [PASS] 1. 1-connector desktop caps (daily/stage2/extreme & >125% refused; <=125% bounded)")

    # 2. Synthetic Laptop GPU
    laptop = _make_synthetic_fields("NVIDIA GeForce RTX 3080 Laptop GPU", 150.0, 165.0, conn_count=2)
    for fp in ("daily", "stage2-max", "extreme-150pct"):
        _expect_refusal(lambda p=fp: build_preset_changes(p, laptop), f"laptop preset {fp}")
    _expect_refusal(lambda: build_tdp_pct_changes(113, laptop), "laptop --tdp-pct 113")
    print("  [PASS] 2. Laptop/mobile GPU refusals (daily/stage2/extreme & >112% blocked)")

    # 3. Synthetic 0-connector / unknown-connector VBIOS
    zero_conn = _make_synthetic_fields("NVIDIA GeForce RTX 3050", 75.0, 75.0, conn_count=0)
    for fp in ("mild", "daily", "stage2-max", "extreme-150pct"):
        _expect_refusal(lambda p=fp: build_preset_changes(p, zero_conn), f"0-conn preset {fp}")
    _expect_refusal(lambda: build_tdp_pct_changes(110, zero_conn), "0-conn --tdp-pct 110")
    print("  [PASS] 3. 0-connector / unknown-connector refusal (all presets & --tdp-pct blocked)")

    # 4. Synthetic 2-connector FE (350 W default / 400 W max): 143% safe, 144..150% gated by --allow-150pct
    fe_2c = _make_synthetic_fields("NVIDIA GeForce RTX 3080 Ti", 350.0, 400.0, conn_count=2, conn_rated_w=162.0, conn_max_w=175.0)
    ch_143, _, _ = build_tdp_pct_changes(143, fe_2c, allow_150pct=False)
    assert float(ch_143["power_max_w"]) == 500.0
    assert float(ch_143["connector_1_power_max_w"]) <= 220.0
    assert float(ch_143["connector_1_current_threshold_max_ma"]) <= 21500.0
    _expect_refusal(lambda: build_tdp_pct_changes(144, fe_2c, allow_150pct=False), "2-conn 144% without --allow-150pct")
    _expect_refusal(lambda: build_preset_changes("extreme-150pct", fe_2c, allow_150pct=False), "2-conn extreme without --allow-150pct")
    ch_150, _, m_150 = build_preset_changes("extreme-150pct", fe_2c, allow_150pct=True)
    assert float(ch_150["power_max_w"]) == 525.0
    assert float(ch_150["connector_1_power_max_w"]) <= 225.0
    assert float(ch_150["connector_1_current_threshold_max_ma"]) <= 22000.0
    assert float(ch_150["connector_sum_power_max_w"]) <= 450.0
    assert m_150["extreme_warning"] is True
    print("  [PASS] 4. 2-connector gate (143%=500 W safe; 144..150% requires --allow-150pct, <=225 W/22 A/450 W sum)")

    # 5. Global [100, 150] clamp refusal
    _expect_refusal(lambda: build_tdp_pct_changes(99, fe_2c, allow_150pct=True), "--tdp-pct 99")
    _expect_refusal(lambda: build_tdp_pct_changes(151, fe_2c, allow_150pct=True), "--tdp-pct 151")
    print("  [PASS] 5. Global --tdp-pct hard clamp [100, 150] (<100 and >150 refused)")

    # 6. Synthetic 3x8-pin desktop VBIOS: full 150% cleanly bounded <= 600 W & <= 220 W / 21.5 A per conn
    three_conn = _make_synthetic_fields("NVIDIA GeForce RTX 3090 Ti", 450.0, 480.0, conn_count=3)
    ch_3c, _, meta_3c = build_tdp_pct_changes(150, three_conn, allow_150pct=False)
    assert meta_3c["connector_count"] == 3
    assert float(ch_3c["power_max_w"]) <= HARD_MAX_TOTAL_TGP_W
    for n in (1, 2, 3):
        assert float(ch_3c[f"connector_{n}_power_max_w"]) <= HARD_MAX_CONN_MAX_W
        assert float(ch_3c[f"connector_{n}_current_threshold_max_ma"]) <= HARD_MAX_CONN_MAX_MA
    print("  [PASS] 6. 3x8-pin desktop 150% bounded <= 600 W total and <= 220 W / 21.5 A per connector")

    # 7. Programmatic PCIe-slot / MSVDD / voltage / over-limit lock assertions
    fmap = index_fields(three_conn)
    for bad_key, bad_val in (
        ("slot_power_max_w", "90"),
        ("slot_power_rated_w", "75"),
        ("slot_current_threshold_max_ma", "15000"),
        ("msvdd_output_ocp_max_ma", "150000"),
        ("nvvdd_rel_fixed_mv", "1125"),
        ("connector_1_power_max_w", "250"),
        ("connector_1_current_threshold_max_ma", "25000"),
    ):
        tampered = dict(ch_3c)
        tampered[bad_key] = bad_val
        _expect_refusal(
            lambda t=tampered: assert_patch_safety(t, fmap, 3, False, 450.0, 480.0, allow_150pct=False),
            f"tampered {bad_key}={bad_val}",
        )
    print("  [PASS] 7. PCIe slot, MSVDD OCP, voltage rail, and >220 W / >21.5 A hard locks verified")
    print("ALL 7 SELF-TESTS PASSED.")
    return 0


# =============================================================================
# CLI ENTRYPOINT
# =============================================================================
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="vix_tdp_wizard.py",
        description=(
            "Guided, safety-checked zero-flash Ampere TDP (100-150%) + Stage-2 OCP wizard "
            "(wraps user-downloaded Panchovix nvbios.exe & vbios-loader.exe)."
        ),
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--gpu", type=int, default=0, help="Target NVIDIA GPU index (default: 0)")
    p.add_argument(
        "--vix-dir",
        type=Path,
        default=None,
        help="Directory containing user-downloaded nvbios.exe & vbios-loader.exe",
    )
    p.add_argument(
        "--verify-sha256",
        action="store_true",
        help="Verify nvbios.exe & vbios-loader.exe against editor-SHA256SUMS.txt / loader-SHA256SUMS.txt",
    )
    p.add_argument(
        "--inspect",
        action="store_true",
        help="100%% read-only live NVAPI PowerPolicyGetInfo + optional --rom fields inspection",
    )
    p.add_argument(
        "--dump-rom",
        metavar="OUT.ROM",
        default=None,
        help="100%% read-only double-read SHA-256 verified VBIOS dump via NVAPI 0xFC13EE11",
    )
    p.add_argument(
        "--rom",
        metavar="IN.ROM",
        default=None,
        help="Stock VBIOS ROM path for --inspect, --preset, or --tdp-pct",
    )
    p.add_argument(
        "--preset",
        choices=tuple(PRESET_SPECS.keys()),
        default=None,
        help="Safe lockstep TDP + Stage-2 OCP preset (default mode is --dry-run)",
    )
    p.add_argument(
        "--tdp-pct",
        type=int,
        default=None,
        metavar="100..150",
        help="Custom TDP scalar percentage of default TGP, hard-clamped [100, 150]",
    )
    p.add_argument(
        "--allow-150pct",
        action="store_true",
        help="Explicit opt-in required for 144..150%% (or extreme-150pct) on 2-connector cards",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="Validate & print diff table without touching disk/registry (DEFAULT)",
    )
    p.add_argument(
        "--apply",
        action="store_true",
        help="Build, verify, back up registry, write UNLOAD-VIX-OVERRIDE.bat, and load override (requires --yes)",
    )
    p.add_argument(
        "--yes",
        action="store_true",
        help="Explicit confirmation required together with --apply",
    )
    p.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --apply artifacts (default: directory of --rom)",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="Allow --dump-rom to overwrite an existing file",
    )
    p.add_argument("--json", action="store_true", help="Emit supplementary JSON summary in --inspect")
    p.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in offline safety self-tests (connector/laptop/150%% gates, PCIe/MSVDD locks)",
    )
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_tests()

    if not any((args.inspect, args.dump_rom, args.preset, args.tdp_pct is not None)):
        parser.print_help()
        return 0

    vix_dir = args.vix_dir.resolve() if args.vix_dir else None
    nvbios_exe = locate_tool("nvbios.exe", vix_dir)
    loader_exe = locate_tool("vbios-loader.exe", vix_dir)

    if args.verify_sha256:
        search_dirs = [d for d in (vix_dir, Path(__file__).resolve().parent, Path.cwd()) if d is not None]
        verified = verify_vix_binaries_sha256(nvbios_exe, loader_exe, search_dirs)
        for name, info in verified.items():
            print(f"[SHA256 OK] {name}: {info['sha256']}")

    if args.dump_rom:
        return cmd_dump_rom(args)
    if args.inspect:
        return cmd_inspect(args, nvbios_exe, loader_exe)
    if args.preset or args.tdp_pct is not None:
        return cmd_edit(args, nvbios_exe, loader_exe)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SafetyRefusalError as exc:
        print(f"\nSAFETY REFUSAL: {exc}", file=sys.stderr)
        sys.exit(3)
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        sys.exit(1)
