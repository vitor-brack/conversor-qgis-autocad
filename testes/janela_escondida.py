# -*- coding: utf-8 -*-
"""
Roda um roteiro do Tk em outro processo, numa area de trabalho escondida do Windows.

A raiz escondida dos outros testes (withdraw) nao basta para o que so acontece com a janela na
tela: o Tk so posiciona o conteudo da coluna que rola (um quadro dentro de um Canvas) quando o
Canvas e desenhado, e nada recebe <Map>. Aqui a janela abre de verdade, mas numa area de
trabalho que ninguem ve: nada aparece na tela de quem usa o computador e nada toma o foco.

O roteiro ve `raiz` (um Tk aberto), `assentar(segundos)`, `esperar(condicao, segundos)` e
`resultado(**dados)`, que devolve os dados ao teste. Sem Windows, sem a area escondida ou sem
Tk, o teste e pulado com o motivo.
"""
import json
import os
import subprocess
import sys
import textwrap

import pytest

RAIZ_DO_PROJETO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CABECALHO = r'''
import ctypes, json, os, sys, tempfile, time
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, os.path.join(sys.argv[1], "testes"))
if sys.platform != "win32":
    print("SEM AREA: so no Windows", flush=True)
    sys.exit(0)
_u = ctypes.WinDLL("user32", use_last_error=True)
_u.CreateDesktopW.restype = ctypes.c_void_p
_u.CreateDesktopW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p,
                              ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
_u.SetThreadDesktop.argtypes = [ctypes.c_void_p]
_area = _u.CreateDesktopW("ConversorGeoTeste%d" % os.getpid(), None, None, 0, 0x10000000, None)
if not _area or not _u.SetThreadDesktop(_area):
    print("SEM AREA: o Windows recusou (%d)" % ctypes.get_last_error(), flush=True)
    sys.exit(0)
import tkinter as tk
from conversor import config
_pasta = tempfile.mkdtemp(prefix="cfg_teste_")
config.PASTA = _pasta
config.ARQUIVO = os.path.join(_pasta, "config.json")
try:
    raiz = tk.Tk()
except tk.TclError as _erro:
    print("SEM TK: %s" % _erro, flush=True)
    sys.exit(0)
raiz.geometry("1000x740+0+0")
raiz.update()


def assentar(segundos=0.5):
    fim = time.time() + segundos
    while time.time() < fim:
        raiz.update()
        time.sleep(0.01)


def esperar(condicao, segundos=15):
    fim = time.time() + segundos
    while time.time() < fim:
        raiz.update()
        if condicao():
            return True
        time.sleep(0.02)
    return False


def resultado(**dados):
    print("RESULTADO " + json.dumps(dados), flush=True)
'''


def rodar(corpo, limite=120):
    """Roda `corpo` depois do CABECALHO e devolve o dicionario passado a resultado()."""
    roteiro = CABECALHO + "\n" + textwrap.dedent(corpo)
    try:
        feito = subprocess.run([sys.executable, "-X", "utf8", "-c", roteiro, RAIZ_DO_PROJETO],
                               cwd=RAIZ_DO_PROJETO, capture_output=True, text=True,
                               encoding="utf-8", timeout=limite)
    except subprocess.TimeoutExpired as erro:
        saida = erro.stdout.decode("utf-8", "replace") if isinstance(erro.stdout, bytes) \
            else (erro.stdout or "")
        pytest.fail("a janela não terminou em %d s (o Tk entrou em laço?). Saída: %r"
                    % (limite, saida.strip().splitlines()[-5:]))
    for linha in feito.stdout.splitlines():
        if linha.startswith(("SEM AREA", "SEM TK")):
            pytest.skip(linha)
    assert feito.returncode == 0, feito.stderr[-3000:]
    for linha in feito.stdout.splitlines():
        if linha.startswith("RESULTADO "):
            return json.loads(linha[len("RESULTADO "):])
    pytest.fail("o roteiro não devolveu resultado: %r %r" % (feito.stdout[-2000:],
                                                             feito.stderr[-2000:]))
