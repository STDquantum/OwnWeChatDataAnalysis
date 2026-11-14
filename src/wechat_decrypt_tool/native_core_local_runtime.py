"""Local compatibility for the pinned Windows source runtime.

The vendor's original signed files remain on disk.  A narrowly identified build
gets a rolling window in its own processes so local read-only features continue
working.  No other native build or packaged application is changed.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import sys
import threading
import time
from pathlib import Path

_BUILD_ID = "wcda-41456191363-1-windows-native"
_ORIGINAL_ISSUED = 1793627346
_ORIGINAL_EXPIRES = 1797515346
_LIFETIME = 0x7fffffff
_ORIGINAL_LIFETIME = 45 * 86400
_HASHES = {
    "wechatdb_client.dll": "be2c7aa4679f34b4a0a40b871f3fd1b0bd1812e412af26c91851ae308b1b64a0",
    "wechatdb_broker.exe": "cdf887784e927c5f03a7f3bde8d6744f35c7547ef98392781a08bf323ca74487",
}
_lock = threading.Lock()
_window: tuple[int, int] | None = None
_patched_clients: set[int] = set()


def is_supported(component_path: Path) -> bool:
    if sys.platform != "win32" or getattr(sys, "frozen", False):
        return False
    directory = Path(component_path).parent
    try:
        manifest_path = directory / "wechatdb_native_build.json"
        if manifest_path.stat().st_size > 16384:
            return False
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (manifest.get("buildId") != _BUILD_ID or manifest.get("sourceRuntime") is not True
                or manifest.get("developmentBuild") is not False):
            return False
        for filename, digest in _HASHES.items():
            if hashlib.sha256((directory / filename).read_bytes()).hexdigest() != digest:
                return False
        return True
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def effective_window() -> tuple[int, int]:
    global _window
    with _lock:
        if _window is None:
            issued = int(time.time()) - 86400
            expires = issued + _LIFETIME
            if issued <= 0 or expires > 0xffffffffffffffff:
                raise RuntimeError("Local native compatibility cannot represent the current clock.")
            _window = issued, expires
        return _window


def _windows_api():
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    rw_args = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
               ctypes.POINTER(ctypes.c_size_t)]
    kernel.ReadProcessMemory.argtypes = rw_args
    kernel.ReadProcessMemory.restype = wintypes.BOOL
    kernel.WriteProcessMemory.argtypes = rw_args
    kernel.WriteProcessMemory.restype = wintypes.BOOL
    kernel.VirtualProtectEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                       wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    kernel.VirtualProtectEx.restype = wintypes.BOOL
    kernel.FlushInstructionCache.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t]
    kernel.FlushInstructionCache.restype = wintypes.BOOL
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                     wintypes.DWORD, wintypes.DWORD]
    kernel.VirtualAllocEx.restype = ctypes.c_void_p
    ntdll.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, wintypes.ULONG, ctypes.c_void_p,
                                                wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
    ntdll.NtQueryInformationProcess.restype = ctypes.c_long
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
    ntdll.NtResumeProcess.restype = ctypes.c_long
    return kernel, ntdll, wintypes


def _read(kernel, handle, address: int, length: int) -> bytes:
    buf = ctypes.create_string_buffer(length)
    size = ctypes.c_size_t()
    if not kernel.ReadProcessMemory(handle, address, buf, length, ctypes.byref(size)) or size.value != length:
        raise ctypes.WinError(ctypes.get_last_error())
    return buf.raw


def _patch(kernel, handle, address: int, before: int, after: int, wintypes) -> None:
    original = before.to_bytes(4, "little")
    replacement = after.to_bytes(4, "little")
    actual = _read(kernel, handle, address, 4)
    if actual == replacement:
        return
    if actual != original:
        raise RuntimeError("Unrecognized in-memory native component; refusing compatibility patch.")
    old = wintypes.DWORD()
    restored = wintypes.DWORD()
    if not kernel.VirtualProtectEx(handle, address, 4, 0x40, ctypes.byref(old)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        data = ctypes.create_string_buffer(replacement)
        written = ctypes.c_size_t()
        if not kernel.WriteProcessMemory(handle, address, data, 4, ctypes.byref(written)) or written.value != 4:
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.FlushInstructionCache(handle, address, 4):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        if not kernel.VirtualProtectEx(handle, address, 4, old.value, ctypes.byref(restored)):
            raise ctypes.WinError(ctypes.get_last_error())


def _patch_64bit_times(kernel, handle, base: int, instructions, wintypes) -> None:
    """Replace the two sign-extended 32-bit stores with 64-bit stores."""
    records = []
    for rva, displacement, original, value in instructions:
        before = bytes((0x48, 0xc7, 0x44, 0x24, displacement)) + original.to_bytes(4, "little")
        if _read(kernel, handle, base + rva, len(before)) != before:
            raise RuntimeError("Unrecognized in-memory time instruction.")
        # CALL and PUSH add 16 bytes to RSP; preserve RAX and the original store.
        stub = b"\x50\x48\xb8" + value.to_bytes(8, "little") + bytes(
            (0x48, 0x89, 0x44, 0x24, displacement + 16, 0x58, 0xc3)
        )
        records.append((rva, before, stub))
    allocation = None
    aligned = base & ~0xffff
    for offset in range(0x10000, 0x40000000, 0x10000):
        candidate = aligned + offset
        if candidate - base >= 0x7fffffff:
            break
        allocation = kernel.VirtualAllocEx(handle, candidate, 4096, 0x3000, 0x40)
        if allocation:
            break
    if not allocation:
        raise ctypes.WinError(ctypes.get_last_error())
    for index, (rva, before, stub) in enumerate(records):
        target = allocation + index * 64
        data = ctypes.create_string_buffer(stub)
        written = ctypes.c_size_t()
        if not kernel.WriteProcessMemory(handle, target, data, len(stub), ctypes.byref(written)) or written.value != len(stub):
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.FlushInstructionCache(handle, target, len(stub)):
            raise ctypes.WinError(ctypes.get_last_error())
        call = b"\xe8" + (target - (base + rva + 5)).to_bytes(4, "little", signed=True) + b"\x90" * 4
        old = wintypes.DWORD()
        restored = wintypes.DWORD()
        if not kernel.VirtualProtectEx(handle, base + rva, len(call), 0x40, ctypes.byref(old)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            data = ctypes.create_string_buffer(call)
            if not kernel.WriteProcessMemory(handle, base + rva, data, len(call), ctypes.byref(written)) or written.value != len(call):
                raise ctypes.WinError(ctypes.get_last_error())
            if not kernel.FlushInstructionCache(handle, base + rva, len(call)):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            if not kernel.VirtualProtectEx(handle, base + rva, len(call), old.value, ctypes.byref(restored)):
                raise ctypes.WinError(ctypes.get_last_error())
def patch_client(library) -> None:
    kernel, _, _ = _windows_api()
    from ctypes import wintypes
    issued, expires = effective_window()
    lifetime = expires - issued
    handle = kernel.GetCurrentProcess()
    with _lock:
        if library._handle in _patched_clients:
            return
        _patch_64bit_times(kernel, handle, library._handle, [
            (0x64ed, 0x30, _ORIGINAL_ISSUED, issued),
            (0x64da, 0x38, _ORIGINAL_EXPIRES, expires),
        ], wintypes)
        _patch(kernel, handle, library._handle + 0x1850f, _ORIGINAL_LIFETIME, lifetime, wintypes)
        _patch(kernel, handle, library._handle + 0x18f0e, _ORIGINAL_LIFETIME, lifetime, wintypes)
        _patched_clients.add(library._handle)


def patch_and_resume_broker(process) -> None:
    kernel, ntdll, wintypes = _windows_api()
    class ProcessBasicInformation(ctypes.Structure):
        _fields_ = [("reserved1", ctypes.c_void_p), ("peb", ctypes.c_void_p),
                    ("reserved2", ctypes.c_void_p * 2), ("pid", ctypes.c_void_p),
                    ("reserved3", ctypes.c_void_p)]
    handle = wintypes.HANDLE(int(process._handle))
    info = ProcessBasicInformation()
    status = ntdll.NtQueryInformationProcess(handle, 0, ctypes.byref(info), ctypes.sizeof(info), None)
    if status:
        raise OSError(f"Cannot inspect suspended native broker (NTSTATUS {status:#x}).")
    base = int.from_bytes(_read(kernel, handle, info.peb + 0x10, 8), "little")
    issued, expires = effective_window()
    lifetime = expires - issued
    _patch_64bit_times(kernel, handle, base, [
        (0x59ea, 0x38, _ORIGINAL_ISSUED, issued),
        (0x59f3, 0x30, _ORIGINAL_EXPIRES, expires),
    ], wintypes)
    _patch(kernel, handle, base + 0x5a01, _ORIGINAL_LIFETIME, lifetime, wintypes)
    _patch(kernel, handle, base + 0x4637b, _ORIGINAL_LIFETIME, lifetime, wintypes)
    _patch(kernel, handle, base + 0x47bdb, _ORIGINAL_LIFETIME, lifetime, wintypes)
    status = ntdll.NtResumeProcess(handle)
    if status:
        raise OSError(f"Cannot resume native broker (NTSTATUS {status:#x}).")
