# -*- coding: utf-8 -*-
"""A imagem da folha de impressão (o cabeçalho do desenho) não é imagem do mapa.

O ODA File Converter escreve o código 67 (espaço de papel) com espaços na frente, e a
comparação com "1" não o reconhecia: a imagem do cabeçalho entrava como se estivesse no mapa
e, quando o arquivo dela não existia, o programa avisava "Imagem NÃO encontrada"."""
import re

import ezdxf

from conversor import dxf_extras


def dxf_com_duas_imagens(pasta):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_line((0, 0), (10, 10))
    no_mapa = doc.add_image_def(filename="F:\\mapa.jpg", size_in_pixel=(10, 10))
    msp.add_image(no_mapa, insert=(0, 0), size_in_units=(5, 5))
    no_papel = doc.add_image_def(filename="F:\\cabecalho.bmp", size_in_pixel=(10, 10))
    doc.layout("Layout1").add_image(no_papel, insert=(0, 0), size_in_units=(5, 5))
    caminho = str(pasta / "d.dxf")
    doc.saveas(caminho)
    with open(caminho, encoding="utf-8", newline="") as f:
        texto = f.read()
    # o jeito do ODA: o 67 com espaços na frente
    texto, n = re.subn(r"(\n\s*67\r?\n)\s*1(\r?\n)", r"\1     1\2", texto)
    assert n == 1
    with open(caminho, "w", encoding="utf-8", newline="") as f:
        f.write(texto)
    return caminho


def test_so_a_imagem_do_mapa_conta_a_do_papel_fica_de_fora(tmp_path):
    extras = dxf_extras.ler(dxf_com_duas_imagens(tmp_path))
    arquivos = [extras["arquivos"].get(i["definicao"]) for i in extras["imagens"]]
    assert arquivos == ["F:\\mapa.jpg"]
