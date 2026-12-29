"""
Pure-NVAPI Voltage-Rail Limit Unlock + Thermal Watchdog for RTX 3080 Ti FE (GA102, Driver 621.47 LEGACY).

Verified live slot map on NvAPI_GPU_VoltVoltRailsSetControl (0x87C55C8A, NV_GPU_VOLT_VOLT_RAILS_CONTROL_V1 0x00010AC8):
  - Header: 0x48 bytes (+0x00 version=0x00010AC8, +0x04 railMask=0x3, +0x08 u8 pct)
  - Entry i @ +0x48 + i*0x54: +0x00 u32 type (1=NVVDD, 3=MSVDD), +0x04..+0x1B int32_t voltDelta_uV[6]
  - Empirically verified NVVDD (rail 0) slots via +6250 uV single-slot canary:
      slot[0] (+0x4C) = REL  (VRel reliability ceiling; stock 1081.250 mV)
      slot[1] (+0x50) = ALT  (VOp alternate reliability ceiling; stock 1100.000 mV)
      slot[2] (+0x54) = OV   (VMax overvoltage ceiling; stock 1100.000 mV)
      slot[3] (+0x58) = VMIN (minimum voltage floor; stock 750.000 mV)
      slot[4] (+0x5C) = unused on GA102
      slot[5] (+0x60) = unused on GA102

Safety guardrails:
  - Hard-clamped maximum target voltage: 1125.0 mV (1,125,000 uV), quantized to 6.25 mV PWMVID steps.
  - Pre-flight check refuses >1100 mV if VIX Stage-2 OCP (Row 13 > 270 A) is not yet active,
    unless overridden explicitly via --allow-stock-ocp.
  - Live thermal watchdog (default ON, 0.5 s poll) auto-reverts all deltas to 0 if:
      Core >= 87.0 C  OR  Hotspot >= 95.0 C  OR  GDDR6X Junction >= 100.0 C,
    and unconditionally on Ctrl+C / SIGTERM exit.
"""
import argparse
import ctypes
import signal
import struct
import sys
import time

# Verified NVAPI Interface IDs (nvapi64.dll / nvapi64_impl.dll 621.47)
NVAPI_INITIALIZE                = 0x0150E828
NVAPI_ENUM_PHYSICAL_GPUS        = 0xE5AC921F
NVAPI_VOLT_RAILS_GET_STATUS     = 0x5D0634EE  # v2: 0x00021620
NVAPI_VOLT_RAILS_GET_CONTROL    = 0xA3070DB0  # v1: 0x00010AC8
NVAPI_VOLT_RAILS_SET_CONTROL    = 0x87C55C8A  # v1: 0x00010AC8 (RM 0x2080F214)
NVAPI_THERMAL_SENSORS_STATUS    = 0x65FE3AAD  # v2: 0x000200A8
NVAPI_POWER_POLICY_GET_INFO     = 0x67F31384  # v8: 0x00082FEC

# Verified NVVDD slot indices
SLOT_REL  = 0
SLOT_ALT  = 1
SLOT_OV   = 2
SLOT_VMIN = 3

# Stock RTX 3080 Ti FE (GA102) baselines & safety limits
STOCK_REL_UV  = 1081250
STOCK_ALT_UV  = 1100000
STOCK_OV_UV   = 1100000
PWM_STEP_UV   = 6250
MIN_TARGET_MV = 1081.25
HARD_MAX_MV   = 1125.0  # Hard-clamped safety ceiling

MAX_CORE_C    = 87.0    # Thermal watchdog core ceiling
MAX_HOTSPOT_C = 95.0
MAX_GDDR6X_C  = 100.0


class NvApiVolt:
    def __init__(self, gpu_index=0):
        self.dll = ctypes.WinDLL(r"C:\Windows\System32\nvapi64.dll")
        self.qi = self.dll.nvapi_QueryInterface
        self.qi.restype = ctypes.c_void_p
        self.qi.argtypes = [ctypes.c_uint32]

        assert self._fn(NVAPI_INITIALIZE, [])() == 0, "NvAPI_Initialize failed"
        gpus = (ctypes.c_void_p * 64)()
        ngpu = ctypes.c_uint32(0)
        assert self._fn(NVAPI_ENUM_PHYSICAL_GPUS, [ctypes.c_void_p, ctypes.c_void_p])(
            ctypes.byref(gpus), ctypes.byref(ngpu)
        ) == 0, "EnumPhysicalGPUs failed"
        assert gpu_index < ngpu.value, f"GPU index {gpu_index} out of range ({ngpu.value})"
        self.gpu = gpus[gpu_index]

        self.fn_get_stat  = self._fn(NVAPI_VOLT_RAILS_GET_STATUS,  [ctypes.c_void_p, ctypes.c_void_p])
        self.fn_get_ctrl  = self._fn(NVAPI_VOLT_RAILS_GET_CONTROL, [ctypes.c_void_p, ctypes.c_void_p])
        self.fn_set_ctrl  = self._fn(NVAPI_VOLT_RAILS_SET_CONTROL, [ctypes.c_void_p, ctypes.c_void_p])
        self.fn_therm     = self._fn(NVAPI_THERMAL_SENSORS_STATUS, [ctypes.c_void_p, ctypes.c_void_p])
        self.fn_pwr_info  = self._fn(NVAPI_POWER_POLICY_GET_INFO,  [ctypes.c_void_p, ctypes.c_void_p])

    def _fn(self, fid, argtypes):
        p = self.qi(fid)
        if not p:
            raise RuntimeError(f"NVAPI interface 0x{fid:08X} unavailable")
        return ctypes.CFUNCTYPE(ctypes.c_int32, *argtypes)(p)

    def get_volt_status(self):
        b = ctypes.create_string_buffer(0x4000)
        struct.pack_into("<II", b, 0, 0x00021620, 0x3)
        rc = self.fn_get_stat(self.gpu, b)
        if rc != 0:
            raise RuntimeError(f"VoltVoltRailsGetStatus failed rc={rc}")
        out = {}
        for idx, name in ((0, "NVVDD"), (1, "MSVDD")):
            w = struct.unpack_from("<9I", b, 0xA0 + idx * 0xAC)
            out[name] = {
                "curr_mv": w[1] / 1000.0,
                "rel_mv":  w[2] / 1000.0,
                "alt_mv":  w[3] / 1000.0,
                "ov_mv":   w[4] / 1000.0,
                "max_mv":  w[5] / 1000.0,
                "vmin_mv": w[6] / 1000.0,
            }
        return out

    def get_volt_control(self):
        b = ctypes.create_string_buffer(0x2000)
        struct.pack_into("<II", b, 0, 0x00010AC8, 0x3)
        rc = self.fn_get_ctrl(self.gpu, b)
        if rc != 0:
            raise RuntimeError(f"VoltVoltRailsGetControl failed rc={rc}")
        raw = bytes(b[:0x0AC8])
        return raw, {
            "pct": raw[8],
            "nvvdd_type": struct.unpack_from("<I", raw, 0x48)[0],
            "nvvdd_deltas_uv": list(struct.unpack_from("<6i", raw, 0x4C)),
            "msvdd_type": struct.unpack_from("<I", raw, 0x48 + 0x54)[0],
            "msvdd_deltas_uv": list(struct.unpack_from("<6i", raw, 0x4C + 0x54)),
        }

    def set_nvvdd_deltas(self, rel_uv=0, alt_uv=0, ov_uv=0, vmin_uv=0, pct=0):
        base_raw, _ = self.get_volt_control()
        b = ctypes.create_string_buffer(base_raw, 0x2000)
        struct.pack_into("<II", b, 0, 0x00010AC8, 0x3)
        b[8] = pct
        struct.pack_into("<I", b, 0x48, 1)  # NVVDD
        struct.pack_into("<6i", b, 0x4C, int(rel_uv), int(alt_uv), int(ov_uv), int(vmin_uv), 0, 0)
        struct.pack_into("<I", b, 0x48 + 0x54, 3)  # MSVDD untouched (0 deltas)
        struct.pack_into("<6i", b, 0x4C + 0x54, 0, 0, 0, 0, 0, 0)
        rc = self.fn_set_ctrl(self.gpu, b)
        if rc != 0:
            raise RuntimeError(f"VoltVoltRailsSetControl failed rc={rc}")

    def reset(self):
        self.set_nvvdd_deltas(0, 0, 0, 0, pct=0)

    def get_temps(self):
        b = ctypes.create_string_buffer(0x200)
        struct.pack_into("<II", b, 0, 0x000200A8, 0xFF)
        rc = self.fn_therm(self.gpu, b)
        if rc != 0:
            raise RuntimeError(f"ThermalSensorsGetStatus failed rc={rc}")
        tv = struct.unpack_from("<16i", b, 0x28)
        core_c = tv[0] / 256.0
        hotspot_c = tv[1] / 256.0
        mem_c = max(tv[6], tv[7]) / 256.0
        return {"core_c": round(core_c, 2), "hotspot_c": round(hotspot_c, 2), "gddr6x_c": round(mem_c, 2)}

    def get_active_ocp_limits(self):
        b = ctypes.create_string_buffer(0x10000)
        struct.pack_into("<I", b, 0, 0x00082FEC)
        rc = self.fn_pwr_info(self.gpu, b)
        if rc != 0:
            return None
        def row_vals(r):
            w = struct.unpack_from("<10I", b, 0x70 + r * 0xA8)
            return {"min": w[5], "rated": w[6], "max": w[7]}
        return {
            "row2_tgp_w": {k: v / 1000.0 for k, v in row_vals(2).items()},
            "row13_nvvdd_ocp_a": {k: v / 1000.0 for k, v in row_vals(13).items()},
            "row16_nvvdd_pwr_w": {k: v / 1000.0 for k, v in row_vals(16).items()},
            "row9_conn1_cur_a":  {k: v / 1000.0 for k, v in row_vals(9).items()},
        }


def print_status(nv):
    st = nv.get_volt_status()
    _, ct = nv.get_volt_control()
    tm = nv.get_temps()
    ocp = nv.get_active_ocp_limits()
    n = st["NVVDD"]
    print(f"NVVDD: curr={n['curr_mv']:.2f} mV | REL={n['rel_mv']:.2f} ALT={n['alt_mv']:.2f} OV={n['ov_mv']:.2f} MAX={n['max_mv']:.2f} VMIN={n['vmin_mv']:.2f} mV")
    print(f"CTRL : pct={ct['pct']} | NVVDD deltas_uV={ct['nvvdd_deltas_uv']} | MSVDD deltas_uV={ct['msvdd_deltas_uv']}")
    print(f"TEMP : core={tm['core_c']:.1f} C | hotspot={tm['hotspot_c']:.1f} C | gddr6x={tm['gddr6x_c']:.1f} C")
    if ocp:
        print(f"VIX  : TGP max={ocp['row2_tgp_w']['max']:.0f} W | Row13 OCP={ocp['row13_nvvdd_ocp_a']['rated']:.0f}/{ocp['row13_nvvdd_ocp_a']['max']:.0f} A | Row16 NVVDD={ocp['row16_nvvdd_pwr_w']['rated']:.2f}/{ocp['row16_nvvdd_pwr_w']['max']:.0f} W | Row9 ConnCur={ocp['row9_conn1_cur_a']['rated']:.1f}/{ocp['row9_conn1_cur_a']['max']:.1f} A")


def main():
    ap = argparse.ArgumentParser(description="RTX 3080 Ti FE Pure-NVAPI Voltage Limit Unlock (Hard Max 1125 mV)")
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--status", action="store_true", help="Read-only status dump")
    grp.add_argument("--reset", action="store_true", help="Reset all NVAPI voltage rail deltas to 0 (stock)")
    grp.add_argument("--target-mv", type=float, help=f"Target NVVDD limit in mV ({MIN_TARGET_MV}..{HARD_MAX_MV}, 6.25 mV steps)")
    ap.add_argument("--no-watchdog", action="store_true", help="Apply once and exit without running thermal watchdog loop")
    ap.add_argument("--allow-stock-ocp", action="store_true", help="Allow >1100 mV even if Row 13 OCP is still stock 270 A")
    ap.add_argument("--poll-sec", type=float, default=0.5, help="Thermal watchdog poll interval (default 0.5 s)")
    args = ap.parse_args()

    nv = NvApiVolt(gpu_index=0)

    if args.status:
        print_status(nv)
        return 0

    if args.reset:
        nv.reset()
        print("Reset all NVAPI voltage rail deltas to 0 (stock).")
        print_status(nv)
        return 0

    # Clamp & quantize target voltage strictly within [1081.25, 1125.0] mV
    req_mv = args.target_mv
    if req_mv < MIN_TARGET_MV or req_mv > HARD_MAX_MV:
        print(f"REFUSED: --target-mv {req_mv} outside hard-clamped safe envelope [{MIN_TARGET_MV}, {HARD_MAX_MV}] mV.", file=sys.stderr)
        return 2

    target_uv = int(round((req_mv * 1000.0) / PWM_STEP_UV)) * PWM_STEP_UV
    target_uv = min(int(HARD_MAX_MV * 1000), max(STOCK_REL_UV, target_uv))

    # Pre-flight OCP check
    ocp = nv.get_active_ocp_limits()
    if target_uv > STOCK_ALT_UV and ocp and ocp["row13_nvvdd_ocp_a"]["max"] <= 270.0 and not args.allow_stock_ocp:
        print(
            f"REFUSED: Active Row 13 NVVDD OCP is still stock ({ocp['row13_nvvdd_ocp_a']['max']:.0f} A). "
            f"Reboot first so VIX Stage-2 OCP (300/330 A) is active, or pass --allow-stock-ocp explicitly.",
            file=sys.stderr,
        )
        return 3

    # Pre-flight thermal check
    tm = nv.get_temps()
    if tm["core_c"] >= MAX_CORE_C or tm["hotspot_c"] >= MAX_HOTSPOT_C or tm["gddr6x_c"] >= MAX_GDDR6X_C:
        print(f"REFUSED: Temps already over thermal guardrails ({tm}).", file=sys.stderr)
        return 4

    rel_delta = max(0, target_uv - STOCK_REL_UV)
    alt_delta = max(0, target_uv - STOCK_ALT_UV)
    ov_delta  = max(0, target_uv - STOCK_OV_UV)

    print(f"Applying NVVDD target {target_uv/1000.0:.3f} mV -> deltas: REL=+{rel_delta} uV, ALT=+{alt_delta} uV, OV=+{ov_delta} uV")
    nv.set_nvvdd_deltas(rel_uv=rel_delta, alt_uv=alt_delta, ov_uv=ov_delta, vmin_uv=0, pct=0)
    print_status(nv)

    if args.no_watchdog:
        print("Applied (--no-watchdog). Run --reset to restore stock 1081.25 mV.")
        return 0

    stop_flag = [False]
    def _handle_sig(signum, frame):
        stop_flag[0] = True
    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    print(f"Thermal watchdog ACTIVE (limits: core<{MAX_CORE_C}C, hotspot<{MAX_HOTSPOT_C}C, gddr6x<{MAX_GDDR6X_C}C). Press Ctrl+C to revert to stock.")
    try:
        while not stop_flag[0]:
            time.sleep(args.poll_sec)
            tm = nv.get_temps()
            st = nv.get_volt_status()["NVVDD"]
            if tm["core_c"] >= MAX_CORE_C or tm["hotspot_c"] >= MAX_HOTSPOT_C or tm["gddr6x_c"] >= MAX_GDDR6X_C:
                print(f"\n[THERMAL TRIP] core={tm['core_c']:.1f}C hotspot={tm['hotspot_c']:.1f}C gddr6x={tm['gddr6x_c']:.1f}C -> AUTO-REVERTING TO STOCK!")
                nv.reset()
                print_status(nv)
                return 10
            print(
                f"\r[WATCHDOG] V={st['curr_mv']:7.2f}/{st['max_mv']:.2f} mV | core={tm['core_c']:5.1f}C hot={tm['hotspot_c']:5.1f}C mem={tm['gddr6x_c']:5.1f}C",
                end="",
                flush=True,
            )
    finally:
        print("\nReverting NVAPI voltage rail deltas to 0 (stock)...")
        nv.reset()
        print_status(nv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
