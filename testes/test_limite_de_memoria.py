# -*- coding: utf-8 -*-
"""O teto de memoria de um processo (e dos filhos dele): o que impede um desenho ruim de
travar o computador, como aconteceu quando um unico desenho chegou a 46 GB de memoria."""
import subprocess
import sys

import pytest

from conversor import limite_de_memoria

MB = 1024 ** 2
GB = 1024 ** 3


def pede(megas):
    return [sys.executable, "-c", "x = bytearray(%d * 1024 * 1024); print('alocou')" % megas]


def rodar_preso(teto, comando):
    processo = subprocess.Popen(comando, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert teto.prender(processo)
    saida, erro = processo.communicate(timeout=90)
    return processo.returncode, saida.decode(), erro.decode()


def test_o_teto_padrao_e_40_por_cento_da_ram_entre_1_5_e_6_gb():
    assert limite_de_memoria.teto_padrao(32 * GB) == 6 * GB            # PC grande: nao passa de 6
    assert limite_de_memoria.teto_padrao(8 * GB) == int(8 * GB * 0.4)  # PC fraco: 40%
    assert limite_de_memoria.teto_padrao(2 * GB) == int(1.5 * GB)      # nunca menos que 1,5 GB


def test_a_memoria_total_do_computador_e_lida():
    assert limite_de_memoria.memoria_total() > 256 * MB
    assert limite_de_memoria.teto_da_maquina() >= int(1.5 * GB)


def test_processo_que_passa_do_teto_recebe_falta_de_memoria_e_o_computador_nem_sente():
    teto = limite_de_memoria.criar(300 * MB)
    assert teto is not None
    try:
        codigo, saida, erro = rodar_preso(teto, pede(1500))
        assert codigo != 0 and "MemoryError" in erro and "alocou" not in saida
        assert teto.passou()
    finally:
        teto.fechar()


def test_processo_dentro_do_teto_roda_normalmente_e_nao_passou():
    teto = limite_de_memoria.criar(1500 * MB)
    try:
        codigo, saida, erro = rodar_preso(teto, pede(40))
        assert (codigo, saida.strip()) == (0, "alocou")
        assert not teto.passou()
    finally:
        teto.fechar()


def test_o_teto_vale_tambem_para_os_filhos_do_processo():
    """O ODA File Converter e filho do filho: o teto tem de pegar ele tambem."""
    neto = "import subprocess, sys; sys.exit(subprocess.run([sys.executable, '-c', " \
           "'x = bytearray(1500 * 1024 * 1024)']).returncode)"
    teto = limite_de_memoria.criar(300 * MB)
    try:
        codigo, _saida, _erro = rodar_preso(teto, [sys.executable, "-c", neto])
        assert codigo != 0 and teto.passou()
    finally:
        teto.fechar()


def test_fechar_o_teto_mata_o_que_sobrou_dentro_dele():
    teto = limite_de_memoria.criar(1 * GB)
    processo = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    assert teto.prender(processo)
    teto.fechar()
    assert processo.wait(timeout=20) is not None           # morreu, nao ficou la dormindo
    assert not teto.prender(processo)                      # e um teto fechado nao prende mais


@pytest.mark.parametrize("valor", [0, None])
def test_sem_teto_pedido_nao_se_cria_nada(valor):
    assert limite_de_memoria.criar(valor) is None
