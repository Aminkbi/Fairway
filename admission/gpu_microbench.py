"""Synthetic CUDA driver timing probe. Requires a GPU driver and the Python stdlib."""

from __future__ import annotations

import argparse
import ctypes as C
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path
import platform
import random
import statistics
import struct


PTX = r"""
.version 6.4
.target sm_52
.address_size 64

.visible .entry gather(
    .param .u64 keys, .param .u64 vals, .param .u64 output,
    .param .u32 context, .param .u32 tile_shift
) {
    .reg .u32 %r<18>;
    .reg .u64 %rd<12>;
    .reg .f32 %f<4>;
    .reg .pred %p;
    ld.param.u64 %rd0, [keys];
    ld.param.u64 %rd1, [vals];
    ld.param.u64 %rd2, [output];
    ld.param.u32 %r0, [context];
    ld.param.u32 %r1, [tile_shift];
    mov.u32 %r2, %ctaid.x;
    mov.u32 %r3, %tid.x;
    shr.u32 %r4, %r2, %r1;
    shl.b32 %r5, %r4, %r1;
    sub.u32 %r6, %r2, %r5;
    shl.b32 %r7, %r6, 5;
    sub.u32 %r8, %r0, 1;
    mul.lo.u32 %r9, %r4, 773;
    and.b32 %r9, %r9, %r8;
    mul.lo.u32 %r10, %r4, %r0;
    mov.u32 %r11, 0;
    mov.f32 %f0, 0f00000000;
    gather_loop:
        add.u32 %r12, %r7, %r11;
        xor.b32 %r12, %r12, %r9;
        add.u32 %r13, %r10, %r12;
        mad.lo.u32 %r14, %r13, 128, %r3;
        mul.wide.u32 %rd3, %r14, 4;
        add.u64 %rd4, %rd0, %rd3;
        add.u64 %rd5, %rd1, %rd3;
        ld.global.cg.f32 %f1, [%rd4];
        ld.global.cg.f32 %f2, [%rd5];
        fma.rn.f32 %f0, %f1, %f2, %f0;
        add.u32 %r11, %r11, 1;
        setp.lt.u32 %p, %r11, 32;
        @%p bra gather_loop;
    mad.lo.u32 %r15, %r2, 128, %r3;
    mul.wide.u32 %rd6, %r15, 4;
    add.u64 %rd7, %rd2, %rd6;
    st.global.f32 [%rd7], %f0;
    ret;
}

.visible .entry arithmetic(.param .u64 output) {
    .reg .u32 %r<5>;
    .reg .u64 %rd<3>;
    .reg .f32 %f<8>;
    .reg .pred %p;
    ld.param.u64 %rd0, [output];
    mov.u32 %r0, %ctaid.x;
    mov.u32 %r1, %tid.x;
    mad.lo.u32 %r2, %r0, 128, %r1;
    cvt.rn.f32.u32 %f0, %r2;
    mul.f32 %f0, %f0, 0f37800000;
    add.f32 %f1, %f0, 0f3D000000;
    add.f32 %f2, %f0, 0f3D800000;
    add.f32 %f3, %f0, 0f3E000000;
    mov.f32 %f4, 0f3F801000;
    mov.u32 %r3, 0;
    arithmetic_loop:
        fma.rn.f32 %f0, %f0, %f4, 0f3A000000;
        fma.rn.f32 %f1, %f1, %f4, 0f3A800000;
        fma.rn.f32 %f2, %f2, %f4, 0f3B000000;
        fma.rn.f32 %f3, %f3, %f4, 0f3B800000;
        add.u32 %r3, %r3, 1;
        setp.lt.u32 %p, %r3, 128;
        @%p bra arithmetic_loop;
    add.f32 %f5, %f0, %f1;
    add.f32 %f6, %f2, %f3;
    add.f32 %f7, %f5, %f6;
    mul.wide.u32 %rd1, %r2, 4;
    add.u64 %rd2, %rd0, %rd1;
    st.global.f32 [%rd2], %f7;
    ret;
}
"""


@dataclass(frozen=True)
class Case:
    name: str
    requests: int = 0
    context: int = 0
    work: int = 0


CASES = (
    Case("empty_envelope"),
    *(Case(f"kv_b{batch}_c{context}", batch, context)
      for batch in (1, 8, 32) for context in (128, 2048, 8192)),
    *(Case(f"arithmetic_w{work}", work=work) for work in (1, 8, 32, 128, 512)),
    Case("mixed_b8_c2048_w32", 8, 2048, 32),
    Case("mixed_b32_c8192_w128", 32, 8192, 128),
)


class Driver:
    def __init__(self):
        self.lib = C.CDLL("libcuda.so.1")
        handle = C.c_void_p
        uint = C.c_uint
        integer = C.c_int
        size = C.c_size_t
        ptr = C.c_uint64
        call_signatures = {
            "cuInit": (uint,), "cuDriverGetVersion": (C.POINTER(integer),),
            "cuDeviceGet": (C.POINTER(integer), integer),
            "cuDeviceGetName": (C.c_void_p, integer, integer),
            "cuDeviceGetAttribute": (C.POINTER(integer), integer, integer),
            "cuDeviceTotalMem_v2": (C.POINTER(size), integer),
            "cuDevicePrimaryCtxRetain": (C.POINTER(handle), integer),
            "cuCtxSetCurrent": (handle,),
            "cuModuleLoadData": (C.POINTER(handle), C.c_char_p),
            "cuModuleGetFunction": (C.POINTER(handle), handle, C.c_char_p),
            "cuMemAlloc_v2": (C.POINTER(ptr), size),
            "cuMemsetD32_v2": (ptr, uint, size),
            "cuMemcpyDtoH_v2": (C.c_void_p, ptr, size),
            "cuStreamCreate": (C.POINTER(handle), uint),
            "cuEventCreate": (C.POINTER(handle), uint),
            "cuEventRecord": (handle, handle),
            "cuEventSynchronize": (handle,),
            "cuEventElapsedTime": (C.POINTER(C.c_float), handle, handle),
            "cuLaunchKernel": (handle, uint, uint, uint, uint, uint, uint, uint,
                               handle, C.POINTER(handle), C.POINTER(handle)),
            "cuGetErrorString": (integer, C.POINTER(C.c_char_p)),
        }
        for name, signature in call_signatures.items():
            function = getattr(self.lib, name)
            function.argtypes = signature
            function.restype = integer
        self.call("cuInit", 0)
        self.device = integer()
        self.call("cuDeviceGet", C.byref(self.device), 0)
        self.context = self.create("cuDevicePrimaryCtxRetain", self.device)
        self.call("cuCtxSetCurrent", self.context)
        self.module = self.create("cuModuleLoadData", PTX.encode())
        self.stream = self.create("cuStreamCreate", 0)
        self.start = self.create("cuEventCreate", 0)
        self.stop = self.create("cuEventCreate", 0)

    def call(self, name, *args):
        status = getattr(self.lib, name)(*args)
        if status:
            desc = C.c_char_p()
            self.lib.cuGetErrorString(status, C.byref(desc))
            message = desc.value.decode() if desc.value else "unknown"
            raise RuntimeError(f"{name} failed ({status}): {message}")

    def create(self, name, *args):
        handle = C.c_void_p()
        self.call(name, C.byref(handle), *args)
        return handle

    def memory(self, count, pattern=0):
        ptr = C.c_uint64()
        self.call("cuMemAlloc_v2", C.byref(ptr), 4 * count)
        self.call("cuMemsetD32_v2", ptr, pattern, count)
        return ptr

    def info(self):
        name = C.create_string_buffer(256)
        self.call("cuDeviceGetName", name, C.sizeof(name), self.device)
        version, major, minor = C.c_int(), C.c_int(), C.c_int()
        total = C.c_size_t()
        self.call("cuDriverGetVersion", C.byref(version))
        self.call("cuDeviceTotalMem_v2", C.byref(total), self.device)
        self.call("cuDeviceGetAttribute", C.byref(major), 75, self.device)
        self.call("cuDeviceGetAttribute", C.byref(minor), 76, self.device)
        return dict(gpu=name.value.decode(), cuda_driver=version.value,
                    compute_capability=[major.value, minor.value], device_memory_bytes=total.value)

    def prepare(self, function, blocks, *args):
        parameters = (C.c_void_p * len(args))(*(C.addressof(arg) for arg in args))
        return function, blocks, parameters, args

    def time(self, launches):
        event, sync = self.lib.cuEventRecord, self.lib.cuEventSynchronize
        launch = self.lib.cuLaunchKernel
        if event(self.start, self.stream):
            raise RuntimeError("Failed to record start event")
        for function, blocks, parameters, keepalive in launches:
            status = launch(function, blocks, 1, 1, 128, 1, 1, 0, self.stream, parameters, None)
            if status:
                raise RuntimeError(f"Kernel launch failed ({status})")
        if event(self.stop, self.stream) or sync(self.stop):
            raise RuntimeError("Failed to record or synchronize stop event")
        elapsed = C.c_float()
        self.call("cuEventElapsedTime", C.byref(elapsed), self.start, self.stop)
        return elapsed.value * 1_000

    def read_head(self, ptr):
        data = C.create_string_buffer(32)
        self.call("cuMemcpyDtoH_v2", data, ptr, C.sizeof(data))
        return data.raw


def run(repeats, warmups, seed):
    driver = Driver()
    meta = driver.info()
    gather = driver.create("cuModuleGetFunction", driver.module, b"gather")
    arithmetic = driver.create("cuModuleGetFunction", driver.module, b"arithmetic")
    k = driver.memory(32 * 8192 * 128, 0x3F000000)
    v = driver.memory(32 * 8192 * 128, 0x3E000000)
    gather_out = driver.memory(32 * 8192 // 32 * 128)
    arith_out = driver.memory(512 * 4 * 128)
    launch_sets = {}
    for case in CASES:
        calls = []
        if case.context:
            tiles = case.context // 32
            calls.append(driver.prepare(gather, case.requests * tiles, k, v, gather_out,
                                        C.c_uint(case.context), C.c_uint(tiles.bit_length() - 1)))
        if case.work:
            calls.append(driver.prepare(arithmetic, case.work * 4, arith_out))
        launch_sets[case.name] = calls

    rng = random.Random(seed)
    order = list(CASES)
    results = {case.name: [] for case in CASES}
    timed_orders = []
    for repetition in range(warmups + repeats):
        rng.shuffle(order)
        for case in order:
            elapsed = driver.time(launch_sets[case.name])
            if repetition >= warmups:
                results[case.name].append(elapsed)
        if repetition >= warmups:
            timed_orders.append([case.name for case in order])

    # Validate the PTX outputs after timing, outside the measurement loop.
    gathered = driver.read_head(gather_out)
    computed = driver.read_head(arith_out)
    if struct.unpack("<8f", gathered) != (2.0,) * 8:
        raise RuntimeError("Unexpected KV-read output")
    values = struct.unpack("<8f", computed)
    if any(not math.isfinite(value) or value <= 0 for value in values) or len(set(values)) != 8:
        raise RuntimeError("Unexpected arithmetic output")

    return dict(
        **meta, python=platform.python_version(), host=platform.platform(),
        repeats=repeats, warmups=warmups, seed=seed,
        timer="CUDA event elapsed time in microseconds with host enqueue between events",
        provenance="Synthetic scalar kernels with uniform KV fills. No model forward pass or serving engine.",
        ptx_sha256=hashlib.sha256(PTX.encode()).hexdigest(),
        sample_output_sha256=hashlib.sha256(gathered + computed).hexdigest(),
        timed_orders=timed_orders,
        cases=[
            dict(**asdict(case), median_us=statistics.median(samples),
                 p95_us=sorted(samples)[math.ceil(.95 * len(samples)) - 1], samples_us=samples,
                 kv_bytes_requested=case.requests * case.context * 128 * 2 * 4,
                 arithmetic_fmas=case.work * 4 * 128 * 128 * 4)
            for case in CASES if (samples := results[case.name])
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=40)
    parser.add_argument("--warmups", type=int, default=5)
    parser.add_argument("--seed", type=int, default=6124)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repeats < 2 or args.warmups < 1:
        parser.error("requires at least two repeats and one warmup")
    result = run(args.repeats, args.warmups, args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(f"{result['gpu']} | {len(result['cases'])} cases | {args.output}")


if __name__ == "__main__":
    main()
