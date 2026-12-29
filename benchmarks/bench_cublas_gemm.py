import ctypes, os, sys, time, subprocess, json, threading, struct, random

def _find_cuda_dir():
    candidates = []
    if os.environ.get('CUDA_DLL_DIR'):
        candidates.append(os.environ['CUDA_DLL_DIR'])
    if os.environ.get('CUDA_PATH'):
        candidates.append(os.path.join(os.environ['CUDA_PATH'], 'bin'))
    if os.environ.get('LOCALAPPDATA'):
        candidates.append(os.path.join(os.environ['LOCALAPPDATA'], 'Programs', 'Ollama', 'lib', 'ollama', 'cuda_v12'))
    for d in candidates:
        if os.path.isfile(os.path.join(d, 'cublas64_12.dll')) and os.path.isfile(os.path.join(d, 'cudart64_12.dll')):
            return d
    raise RuntimeError(
        "Could not locate cudart64_12.dll and cublas64_12.dll. "
        "Set CUDA_DLL_DIR or CUDA_PATH, or install CUDA 12 / Ollama."
    )

CUDA_DIR = _find_cuda_dir()
os.add_dll_directory(CUDA_DIR)
cudart = ctypes.CDLL(os.path.join(CUDA_DIR, 'cudart64_12.dll'))
cublas = ctypes.CDLL(os.path.join(CUDA_DIR, 'cublas64_12.dll'))

CUDA_R_16F  = 2
CUDA_R_32F  = 0
CUDA_R_16BF = 14

CUBLAS_OP_N = 0
CUBLAS_COMPUTE_16F           = 64
CUBLAS_COMPUTE_32F           = 68
CUBLAS_COMPUTE_32F_FAST_TF32 = 77
CUBLAS_GEMM_DEFAULT_TENSOR_OP = 99
cudaMemcpyHostToDevice = 1

def chk_cuda(rc, msg):
    if rc != 0: raise RuntimeError(f'CUDA error {rc} in {msg}')
def chk_blas(rc, msg):
    if rc != 0: raise RuntimeError(f'cuBLAS error {rc} in {msg}')

cudart.cudaMalloc.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_size_t]
cudart.cudaFree.argtypes = [ctypes.c_void_p]
cudart.cudaMemset.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t]
cudart.cudaMemcpy.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
cudart.cudaDeviceSynchronize.argtypes = []
cudart.cudaEventCreate.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
cudart.cudaEventDestroy.argtypes = [ctypes.c_void_p]
cudart.cudaEventRecord.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
cudart.cudaEventSynchronize.argtypes = [ctypes.c_void_p]
cudart.cudaEventElapsedTime.argtypes = [ctypes.POINTER(ctypes.c_float), ctypes.c_void_p, ctypes.c_void_p]

cublas.cublasCreate_v2.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
cublas.cublasDestroy_v2.argtypes = [ctypes.c_void_p]
cublas.cublasGemmEx.argtypes = [
    ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
    ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int,
]

def query_smi():
    out = subprocess.check_output([
        'nvidia-smi',
        '--query-gpu=power.draw,power.limit,clocks.gr,clocks.mem,temperature.gpu',
        '--format=csv,noheader,nounits'
    ]).decode().strip()
    parts = [p.strip() for p in out.split(',')]
    return {
        'power_w': float(parts[0]),
        'limit_w': float(parts[1]),
        'gr_mhz': int(float(parts[2])),
        'mem_mhz': int(float(parts[3])),
        'temp_c': int(float(parts[4])),
    }

def query_counters():
    out = subprocess.check_output(['nvidia-smi', '-q', '-d', 'PERFORMANCE']).decode()
    res = {}
    for line in out.splitlines():
        for k in ['SW Power Capping', 'SW Thermal Slowdown', 'HW Thermal Slowdown', 'HW Power Braking']:
            if k in line and 'us' in line:
                res[k] = int(line.split(':')[1].strip().split()[0])
    return res

def make_random_buf(nbytes, kind):
    # Generate 256 KiB random tile and tile it to nbytes for fast realistic switching activity
    rng = random.Random(42 if kind != 'B' else 1337)
    tile_elems = 65536
    if kind == 'f32':
        tile = struct.pack(f'<{tile_elems}f', *[rng.uniform(-0.5, 0.5) for _ in range(tile_elems)])
    elif kind == 'f16':
        # pack IEEE 754 binary16 values in [-0.5, 0.5] using Python 3.6+ struct 'e'
        tile = struct.pack(f'<{tile_elems}e', *[rng.uniform(-0.5, 0.5) for _ in range(tile_elems)])
    else: # bf16 = top 16 bits of fp32
        f32 = struct.pack(f'<{tile_elems}f', *[rng.uniform(-0.5, 0.5) for _ in range(tile_elems)])
        tile = b''.join(f32[i+2:i+4] for i in range(0, len(f32), 4))
    reps = (nbytes + len(tile) - 1) // len(tile)
    return (tile * reps)[:nbytes]

def run_gemm_suite(N=8192, mode_iters=None):
    handle = ctypes.c_void_p()
    chk_blas(cublas.cublasCreate_v2(ctypes.byref(handle)), 'cublasCreate')
    dA, dB, dC = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    sz = N * N * 4
    chk_cuda(cudart.cudaMalloc(ctypes.byref(dA), sz), 'malloc A')
    chk_cuda(cudart.cudaMalloc(ctypes.byref(dB), sz), 'malloc B')
    chk_cuda(cudart.cudaMalloc(ctypes.byref(dC), sz), 'malloc C')

    # Prebuild random tiles for each format
    bufs = {
        'f32':  (make_random_buf(N*N*4, 'f32'),  make_random_buf(N*N*4, 'f32')),
        'f16':  (make_random_buf(N*N*2, 'f16'),  make_random_buf(N*N*2, 'f16')),
        'bf16': (make_random_buf(N*N*2, 'bf16'), make_random_buf(N*N*2, 'bf16')),
    }

    ev0, ev1 = ctypes.c_void_p(), ctypes.c_void_p()
    chk_cuda(cudart.cudaEventCreate(ctypes.byref(ev0)), 'ev0')
    chk_cuda(cudart.cudaEventCreate(ctypes.byref(ev1)), 'ev1')

    a_f32, b_f32 = ctypes.c_float(1.0), ctypes.c_float(0.0)
    a_f16, b_f16 = ctypes.c_uint16(0x3c00), ctypes.c_uint16(0x0000)

    specs = [
        ('FP32',          'f32',  CUDA_R_32F,  CUDA_R_32F,  CUBLAS_COMPUTE_32F,           False, 50,  90),
        ('TF32',          'f32',  CUDA_R_32F,  CUDA_R_32F,  CUBLAS_COMPUTE_32F_FAST_TF32, False, 60, 180),
        ('BF16_FP32acc',  'bf16', CUDA_R_16BF, CUDA_R_16BF, CUBLAS_COMPUTE_32F,           False, 80, 320),
        ('FP16_FP32acc',  'f16',  CUDA_R_16F,  CUDA_R_16F,  CUBLAS_COMPUTE_32F,           False, 80, 320),
        ('FP16_FP16acc',  'f16',  CUDA_R_16F,  CUDA_R_16F,  CUBLAS_COMPUTE_16F,           True,  80, 320),
    ]
    if mode_iters:
        specs = [(*s[:6], s[6], mode_iters[s[0]]) for s in specs if s[0] in mode_iters]

    results = {}
    flops = 2.0 * (N ** 3)
    loaded_fmt = None
    for name, fmt, ab_t, c_t, comp_t, half_scale, warm, iters in specs:
        if loaded_fmt != fmt:
            bA, bB = bufs[fmt]
            chk_cuda(cudart.cudaMemcpy(dA, bA, len(bA), cudaMemcpyHostToDevice), 'H2D A')
            chk_cuda(cudart.cudaMemcpy(dB, bB, len(bB), cudaMemcpyHostToDevice), 'H2D B')
            chk_cuda(cudart.cudaMemset(dC, 0, sz), 'zero C')
            loaded_fmt = fmt

        alpha = ctypes.byref(a_f16 if half_scale else a_f32)
        beta  = ctypes.byref(b_f16 if half_scale else b_f32)

        for _ in range(warm):
            chk_blas(cublas.cublasGemmEx(
                handle, CUBLAS_OP_N, CUBLAS_OP_N, N, N, N,
                alpha, dA, ab_t, N, dB, ab_t, N, beta, dC, c_t, N,
                comp_t, CUBLAS_GEMM_DEFAULT_TENSOR_OP
            ), f'warmup {name}')
        chk_cuda(cudart.cudaDeviceSynchronize(), 'sync warmup')

        samples = []
        stop_flag = threading.Event()
        def sampler():
            while not stop_flag.is_set():
                try: samples.append(query_smi())
                except Exception: pass
                time.sleep(0.20)
        t = threading.Thread(target=sampler, daemon=True)
        t.start()

        c0 = query_counters()
        chk_cuda(cudart.cudaEventRecord(ev0, None), 'rec0')
        for _ in range(iters):
            chk_blas(cublas.cublasGemmEx(
                handle, CUBLAS_OP_N, CUBLAS_OP_N, N, N, N,
                alpha, dA, ab_t, N, dB, ab_t, N, beta, dC, c_t, N,
                comp_t, CUBLAS_GEMM_DEFAULT_TENSOR_OP
            ), f'run {name}')
        chk_cuda(cudart.cudaEventRecord(ev1, None), 'rec1')
        chk_cuda(cudart.cudaEventSynchronize(ev1), 'sync1')
        c1 = query_counters()

        stop_flag.set()
        t.join(timeout=2)

        ms = ctypes.c_float(0.0)
        chk_cuda(cudart.cudaEventElapsedTime(ctypes.byref(ms), ev0, ev1), 'elapsed')
        sec_per_iter = (ms.value / 1000.0) / iters
        tflops = (flops / sec_per_iter) / 1e12
        deltas = {k: c1.get(k,0) - c0.get(k,0) for k in c1}
        entry = {
            'tflops': round(tflops, 2),
            'ms_per_iter': round(ms.value / iters, 3),
            'total_s': round(ms.value / 1000.0, 3),
            'counter_deltas_us': deltas,
        }
        if samples:
            entry['power_avg_w'] = round(sum(s['power_w'] for s in samples)/len(samples), 1)
            entry['power_max_w'] = round(max(s['power_w'] for s in samples), 1)
            entry['gr_avg_mhz']  = round(sum(s['gr_mhz'] for s in samples)/len(samples), 1)
            entry['gr_max_mhz']  = max(s['gr_mhz'] for s in samples)
            entry['temp_max_c']  = max(s['temp_c'] for s in samples)
            entry['samples']     = len(samples)
        results[name] = entry

    cudart.cudaEventDestroy(ev0); cudart.cudaEventDestroy(ev1)
    cudart.cudaFree(dA); cudart.cudaFree(dB); cudart.cudaFree(dC)
    cublas.cublasDestroy_v2(handle)
    return results

if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'tensor'
    if mode == 'tensor':
        r = run_gemm_suite(N=8192)
    elif mode == 'power':
        r = run_gemm_suite(N=8192, mode_iters={'FP16_FP32acc': 450, 'FP32': 120})
    print(json.dumps(r, indent=2))
