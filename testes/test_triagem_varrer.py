# -*- coding: utf-8 -*-
"""Triagem em lote: achar os desenhos de uma pasta."""
import os

from conversor import triagem


def criar(raiz, *caminhos):
    for rel in caminhos:
        destino = os.path.join(raiz, *rel.split("/"))
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        with open(destino, "wb") as f:
            f.write(b"x")


def nomes(raiz, achados):
    return [os.path.relpath(a, raiz).replace("\\", "/") for a in achados]


def test_acha_dwg_e_dxf_nas_subpastas_em_ordem_alfabetica(tmp_path):
    raiz = str(tmp_path)
    criar(raiz, "b.dwg", "A.dxf", "sub/c.DWG", "sub/fundo/d.dxf", "sub/leia-me.txt", "foto.jpg")
    assert nomes(raiz, triagem.varrer(raiz)) == ["A.dxf", "b.dwg", "sub/c.DWG", "sub/fundo/d.dxf"]


def test_deixa_de_fora_o_que_o_autocad_e_o_windows_criam_ao_lado(tmp_path):
    raiz = str(tmp_path)
    criar(raiz, "obra.dwg", "obra.bak", "obra.dwl", "obra.dwl2", "obra.sv$", "~obra.dwg", "$obra.dwg")
    assert nomes(raiz, triagem.varrer(raiz)) == ["obra.dwg"]


def test_nao_entra_na_pasta_de_saida_da_propria_triagem(tmp_path):
    raiz = str(tmp_path)
    criar(raiz, "obra.dwg", "triagem/copia.dwg", "triagem/miniaturas/x.dwg")
    achados = triagem.varrer(raiz, ignorar=[os.path.join(raiz, "triagem")])
    assert nomes(raiz, achados) == ["obra.dwg"]


def test_pasta_que_nao_existe_e_erro_claro(tmp_path):
    import pytest
    with pytest.raises(triagem.ErroTriagem, match="não existe"):
        triagem.varrer(str(tmp_path / "nada"))
