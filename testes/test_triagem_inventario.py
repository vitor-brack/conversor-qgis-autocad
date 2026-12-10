# -*- coding: utf-8 -*-
"""Triagem em lote: o inventário do que há num DXF e do que o programa não leva."""
import os
import re

import ezdxf
import numpy as np

import gerar_ole
from conversor import triagem


def desenho():
    doc = ezdxf.new("R2010")
    doc.layers.add("T", color=1)
    return doc, doc.modelspace()


def salvar(doc, pasta, nome="d.dxf"):
    caminho = os.path.join(str(pasta), nome)
    doc.saveas(caminho)
    return caminho


def com_o_67_do_oda(caminho):
    """O ODA File Converter escreve o código 67 (folha de impressão) com espaços na frente."""
    with open(caminho, encoding="utf-8", newline="") as f:
        texto = f.read()
    novo, n = re.subn(r"(\n\s*67\r?\n)\s*1(\r?\n)", r"\1     1\2", texto)
    assert n, "o teste precisa de ao menos uma entidade na folha de impressão"
    with open(caminho, "w", encoding="utf-8", newline="") as f:
        f.write(novo)
    return caminho


def test_conta_as_entidades_do_modelo_e_as_da_folha_de_impressao(tmp_path):
    doc, msp = desenho()
    msp.add_line((0, 0), (10, 10))
    msp.add_line((0, 0), (5, 5))
    msp.add_circle((0, 0), 3)
    doc.layout("Layout1").add_text("carimbo")
    inv = triagem.inventariar(salvar(doc, tmp_path))
    assert inv["modelo"] == {"LINE": 2, "CIRCLE": 1}
    assert inv["papel"] == {"TEXT": 1}


def test_folha_de_impressao_vale_mesmo_com_o_67_escrito_como_o_oda_escreve(tmp_path):
    doc, msp = desenho()
    msp.add_line((0, 0), (10, 10))
    folha = doc.layout("Layout1")
    folha.add_text("carimbo")
    folha.add_image(doc.add_image_def(filename="F:\\cabecalho.bmp", size_in_pixel=(10, 10)),
                    insert=(0, 0), size_in_units=(5, 5))
    inv = triagem.inventariar(com_o_67_do_oda(salvar(doc, tmp_path)))
    assert inv["modelo"] == {"LINE": 1}
    assert inv["papel"] == {"TEXT": 1, "IMAGE": 1}
    assert inv["imagens"] == 0 and inv["imagens_faltando"] == []


def test_avisa_dos_tipos_que_o_programa_nao_leva_e_so_eles(tmp_path):
    doc, msp = desenho()
    msp.add_line((0, 0), (10, 10))
    msp.add_xline((0, 0), (1, 1))
    msp.add_ray((0, 0), (1, 1))
    msp.add_ray((0, 0), (1, 2))
    inv = triagem.inventariar(salvar(doc, tmp_path))
    assert inv["tipos_fora"] == {"XLINE": 1, "RAY": 2}


def test_tipo_da_folha_de_impressao_nao_conta_como_fora(tmp_path):
    doc, msp = desenho()
    msp.add_line((0, 0), (10, 10))
    doc.layout("Layout1").add_xline((0, 0), (1, 1))
    assert triagem.inventariar(salvar(doc, tmp_path))["tipos_fora"] == {}


def test_planilha_colada_e_figura_colada_sao_contadas_cada_uma_no_seu(tmp_path):
    doc, msp = desenho()
    figura = gerar_ole.arquivo_composto("CONTENTS", gerar_ole.bmp24(np.zeros((40, 40, 3), np.uint8)))
    gerar_ole.com_ole(msp, figura, (0, 10), (10, 0))
    planilha = gerar_ole.arquivo_composto("Workbook", b"\0" * 40 + b"Excel.Sheet.8\0" + b"\0" * 40)
    gerar_ole.com_ole(msp, planilha, (20, 10), (30, 0))
    inv = triagem.inventariar(salvar(doc, tmp_path))
    assert inv["ole_lidas"] == 1
    assert inv["ole_nao_lidas"] == ["Excel.Sheet.8"]


def test_ole_que_nao_diz_o_que_e_aparece_como_desconhecido(tmp_path):
    doc, msp = desenho()
    gerar_ole.com_ole(msp, gerar_ole.arquivo_composto("Dados", b"\x01" * 50), (0, 10), (10, 0))
    assert triagem.inventariar(salvar(doc, tmp_path))["ole_nao_lidas"] == ["desconhecido"]


def com_imagem(doc, msp, arquivo):
    definicao = doc.add_image_def(filename=arquivo, size_in_pixel=(100, 100))
    msp.add_image(definicao, insert=(0, 0), size_in_units=(10, 10))


def test_imagem_ligada_que_nao_existe_e_listada(tmp_path):
    doc, msp = desenho()
    com_imagem(doc, msp, "F:\\OUTORGAS\\logo.jpg")
    inv = triagem.inventariar(salvar(doc, tmp_path))
    assert inv["imagens"] == 1
    assert inv["imagens_faltando"] == ["F:\\OUTORGAS\\logo.jpg"]


def test_imagem_ligada_achada_ao_lado_do_desenho_nao_falta(tmp_path):
    doc, msp = desenho()
    com_imagem(doc, msp, "F:\\OUTORGAS\\logo.jpg")
    desenhos = tmp_path / "desenhos"
    desenhos.mkdir()
    (desenhos / "logo.jpg").write_bytes(b"jpg")
    inv = triagem.inventariar(salvar(doc, tmp_path), pasta_do_desenho=str(desenhos))
    assert inv["imagens"] == 1 and inv["imagens_faltando"] == []


def test_referencia_externa_que_nao_existe_e_listada(tmp_path):
    doc, msp = desenho()
    doc.add_xref_def(filename="base\\terreno.dwg", name="TERRENO")
    msp.add_blockref("TERRENO", (0, 0))
    inv = triagem.inventariar(salvar(doc, tmp_path))
    assert inv["xrefs"] == 1
    assert inv["xrefs_faltando"] == ["base\\terreno.dwg"]


def test_desenho_sem_nada_de_especial_volta_tudo_zerado(tmp_path):
    doc, msp = desenho()
    msp.add_line((0, 0), (1, 1))
    inv = triagem.inventariar(salvar(doc, tmp_path))
    assert (inv["tipos_fora"], inv["ole_lidas"], inv["ole_nao_lidas"], inv["imagens"],
            inv["imagens_faltando"], inv["xrefs"], inv["xrefs_faltando"]) == ({}, 0, [], 0, [], 0, [])
