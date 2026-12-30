"""Reads the NVIDIA graphics card through its driver library, inside this process.

Starting nvidia-smi for every reading opened a console window each time and cost far more.
"""
from __future__ import annotations

import ctypes
import os
from typing import Any


class _Rates(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _Memory(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]


class Nvml:
    def __init__(self) -> None:
        self._lib = None
        self._device = ctypes.c_void_p()
        self.name = ""
        try:
            if os.name == "nt":
                lib = ctypes.WinDLL(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll"))
            else:
                lib = ctypes.CDLL("libnvidia-ml.so.1")
            if lib.nvmlInit_v2() or lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self._device)):
                return
            label = ctypes.create_string_buffer(96)
            if lib.nvmlDeviceGetName(self._device, label, 96) == 0:
                self.name = label.value.decode("utf-8", "replace")
            self._lib = lib
        except (OSError, AttributeError):
            self._lib = None

    def read(self) -> dict[str, Any]:
        out: dict[str, Any] = {"available": self._lib is not None, "name": self.name, "util": None, "temp": None,
                               "mem_used_mb": None, "mem_total_mb": None}
        if self._lib is None:
            return out
        rates, memory, temp = _Rates(), _Memory(), ctypes.c_uint()
        if self._lib.nvmlDeviceGetUtilizationRates(self._device, ctypes.byref(rates)) == 0:
            out["util"] = float(rates.gpu)
        if self._lib.nvmlDeviceGetTemperature(self._device, 0, ctypes.byref(temp)) == 0:
            out["temp"] = float(temp.value)
        if self._lib.nvmlDeviceGetMemoryInfo(self._device, ctypes.byref(memory)) == 0:
            out["mem_used_mb"] = round(memory.used / 1048576, 1)
            out["mem_total_mb"] = round(memory.total / 1048576, 1)
        return out
