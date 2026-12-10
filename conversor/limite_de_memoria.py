# -*- coding: utf-8 -*-
"""Teto de memoria para um processo e os filhos dele (no Windows, um Job Object).

Quando o processo pede mais do que o teto, o Windows nega a memoria a ELE (o programa recebe
MemoryError) e o resto do computador nem sente. Sem isto, um unico desenho de 3 MB levou o
programa a 46 GB de memoria e travou a maquina inteira, a ponto de precisar desligar no botao.
"""
import ctypes
import os

GB = 1024 ** 3
FRACAO_DA_RAM = 0.4            # cada desenho pode usar ate 40% da RAM do computador...
TETO_MAXIMO = 6 * GB           # ...mas nunca mais que 6 GB (os desenhos reais usam menos de 1)
PISO = int(1.5 * GB)           # e nunca menos que 1,5 GB, que um desenho grande de verdade precisa

_LIMITE_DE_MEMORIA_DO_GRUPO = 0x200
_MATAR_AO_FECHAR = 0x2000      # fechar o Job mata o que sobrou dentro dele (o ODA pendurado)
_EXTENDIDO = 9                 # JobObjectExtendedLimitInformation


def teto_padrao(memoria_total):
    return int(max(PISO, min(TETO_MAXIMO, memoria_total * FRACAO_DA_RAM)))


if os.name == "nt":
    import ctypes.wintypes as w

    class _Io(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class _Basico(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", w.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD),
                    ("SchedulingClass", w.DWORD)]

    class _Estendido(ctypes.Structure):
        _fields_ = [("Basico", _Basico), ("Io", _Io), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class _Memoria(ctypes.Structure):
        _fields_ = [("dwLength", w.DWORD), ("dwMemoryLoad", w.DWORD),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateJobObjectW.restype = w.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    _k32.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD,
                                               ctypes.c_void_p]
    _k32.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    _k32.CloseHandle.argtypes = [w.HANDLE]
    _k32.GlobalMemoryStatusEx.argtypes = [ctypes.c_void_p]


def memoria_total():
    """Bytes de RAM do computador, ou None se o Windows nao disser."""
    if os.name != "nt":
        return None
    estado = _Memoria()
    estado.dwLength = ctypes.sizeof(estado)
    if not _k32.GlobalMemoryStatusEx(ctypes.byref(estado)):
        return None
    return int(estado.ullTotalPhys) or None


def teto_da_maquina():
    """O teto de memoria por desenho para este computador (sem saber a RAM, o de um de 8 GB)."""
    return teto_padrao(memoria_total() or 8 * GB)


class Teto:
    """Um Job Object com teto de memoria. Prenda um processo nele com `prender`; os filhos que o
    processo abrir depois ficam presos tambem."""

    def __init__(self, job, limite):
        self._job, self.limite = job, limite

    def prender(self, processo):
        """True se o processo ficou preso ao teto."""
        if self._job is None:
            return False
        return bool(_k32.AssignProcessToJobObject(self._job, int(processo._handle)))

    def passou(self):
        """True se alguem pediu mais memoria que o teto (o pedido foi negado)."""
        if self._job is None:
            return False
        lido = _Estendido()
        if not _k32.QueryInformationJobObject(self._job, _EXTENDIDO, ctypes.byref(lido),
                                              ctypes.sizeof(lido), None):
            return False
        return lido.PeakJobMemoryUsed > self.limite

    def fechar(self):
        """Solta o teto; o que ainda estiver rodando dentro dele e encerrado."""
        if self._job is not None:
            _k32.CloseHandle(self._job)
            self._job = None


def criar(limite):
    """Um `Teto` de `limite` bytes, ou None se nao se pediu teto (0 ou None) ou se este Windows
    nao deixou criar."""
    if not limite or os.name != "nt":
        return None
    job = _k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = _Estendido()
    info.Basico.LimitFlags = _LIMITE_DE_MEMORIA_DO_GRUPO | _MATAR_AO_FECHAR
    info.JobMemoryLimit = int(limite)
    if not _k32.SetInformationJobObject(job, _EXTENDIDO, ctypes.byref(info), ctypes.sizeof(info)):
        _k32.CloseHandle(job)
        return None
    return Teto(job, int(limite))
