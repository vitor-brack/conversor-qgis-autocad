# -*- coding: utf-8 -*-
"""
A imagem ligada a um arquivo (logotipo, foto) vai para DENTRO do .gpkg.

Antes ela era copiada para uma pasta "<nome>_imagens" ao lado do .gpkg, e quem levava so o
.gpkg perdia a imagem. A figura colada no desenho (a tabela de areas) ja ia para dentro. Agora
as duas vao: o JPEG ou o PNG original vira UM pedaco (tile) do GeoPackage, sem decodificar
nada (o programa nao tem biblioteca de imagem), no tamanho do quadro que ele ocupa no desenho.

O que o GeoPackage nao guarda continua como antes, numa pasta ao lado, e o log diz por que:
imagem girada ou espelhada no desenho, formato que nao e JPEG nem PNG de 8 bits, e imagem
grande demais. Shapefile e GeoJSON nao mudam.

Que o QGIS abre o que se grava aqui foi conferido a parte, nas versoes 3.44 e 4.2 (a pasta
dados/ guarda o JPEG usado, feito com o GDAL do QGIS).
"""
import os
import shutil
import sqlite3
import struct
import xml.etree.ElementTree as ET
import zlib
from contextlib import closing

import ezdxf
import pytest

import gerar_carimbo
from conversor import convert, imagens_cad

AQUI = os.path.dirname(os.path.abspath(__file__))
JPEG = os.path.join(AQUI, "dados", "logo_pequeno.jpg")          # 150 x 100


def _bmp(caminho, largura, altura):
    """Um BMP de 24 bits (o GeoPackage nao guarda BMP)."""
    linha = (largura * 3 + 3) // 4 * 4
    corpo = bytes(linha * altura)
    cabeca = (b"BM" + struct.pack("<IHHI", 54 + len(corpo), 0, 0, 54)
              + struct.pack("<IiiHHIIiiII", 40, largura, altura, 1, 24, 0, len(corpo), 0, 0,
                            0, 0))
    with open(caminho, "wb") as fp:
        fp.write(cabeca + corpo)


def _png16(caminho, largura, altura):
    """Um PNG RGB de 16 bits por canal (as cores saem erradas dentro do GeoPackage)."""
    def bloco(tipo, dados):
        return (struct.pack(">I", len(dados)) + tipo + dados
                + struct.pack(">I", zlib.crc32(tipo + dados) & 0xffffffff))
    linhas = (b"\x00" + bytes(largura * 6)) * altura
    with open(caminho, "wb") as fp:
        fp.write(b"\x89PNG\r\n\x1a\n"
                 + bloco(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 16, 2, 0, 0, 0))
                 + bloco(b"IDAT", zlib.compress(linhas)) + bloco(b"IEND", b""))


def desenho(pasta, imagens):
    """Um DXF com uma linha e as `imagens` [(arquivo, canto, tamanho_no_desenho, giro)]."""
    doc = ezdxf.new("R2010")
    doc.layers.add("Logo")
    msp = doc.modelspace()
    msp.add_line((412000.0, 6711000.0), (412100.0, 6711100.0))
    for arquivo, canto, tamanho, giro in imagens:
        definicao = doc.add_image_def(os.path.basename(arquivo),
                                      size_in_pixel=imagens_cad.dimensoes(arquivo))
        msp.add_image(definicao, insert=canto, size_in_units=tamanho, rotation=giro,
                      dxfattribs={"layer": "Logo"})
    caminho = os.path.join(str(pasta), "d.dxf")
    doc.saveas(caminho)
    return caminho


def converter(pasta, imagens, formato="GPKG", **opcoes):
    dxf = desenho(pasta, imagens)
    nome = "c.gpkg" if formato == "GPKG" else "c"
    saida = os.path.join(str(pasta), "saida", nome)
    log = []
    res = convert.cad_para_qgis(dxf, saida, 31982, formato=formato, registrar=log.append,
                                **opcoes)
    return saida, log, res


def tiles_do(gpkg):
    """{tabela: (extensao, (colunas, linhas, largura, altura do pedaco), bytes do pedaco)}"""
    achadas = {}
    with closing(sqlite3.connect(gpkg)) as con:
        for tabela, *caixa in con.execute(
                "SELECT table_name, min_x, min_y, max_x, max_y FROM gpkg_contents "
                "WHERE data_type = 'tiles'").fetchall():
            matriz = con.execute("SELECT matrix_width, matrix_height, tile_width, tile_height "
                                 "FROM gpkg_tile_matrix WHERE table_name = ?",
                                 (tabela,)).fetchone()
            dados = [d for (d,) in con.execute('SELECT tile_data FROM "%s"' % tabela)]
            achadas[tabela] = (tuple(caixa), matriz, dados)
    return achadas


def fontes_raster(qgs):
    raiz = ET.parse(qgs).getroot()
    return [m.findtext("datasource") for m in raiz.iter("maplayer")
            if m.get("type") == "raster"]


@pytest.fixture
def png(tmp_path):
    caminho = tmp_path / "logo.png"
    gerar_carimbo._png(str(caminho), 60, 20)
    return str(caminho)


# ---------------------------------------------------------------------------
def test_o_png_ligado_vai_para_dentro_do_gpkg_sem_pasta_ao_lado(tmp_path, png):
    saida, log, res = converter(tmp_path, [(png, (412310.0, 6711110.0), (30.0, 10.0), 0)])
    assert not os.path.exists(os.path.join(str(tmp_path), "saida", "c_imagens")), \
        "nada solto ao lado do .gpkg"
    tiles = tiles_do(saida)
    assert set(tiles) == {"Imagem_logo"}, tiles
    caixa, matriz, dados = tiles["Imagem_logo"]
    assert caixa == (412310.0, 6711110.0, 412340.0, 6711120.0), caixa
    assert matriz == (1, 1, 60, 20), "um pedaco so, do tamanho da imagem -> %s" % (matriz,)
    with open(png, "rb") as fp:
        assert dados == [fp.read()], "os bytes do arquivo, sem decodificar nem recodificar"
    assert res["imagens"] == 1
    assert "Imagem incluída dentro do .gpkg: logo.png" in log, log


def test_o_jpeg_ligado_tambem_vai_para_dentro(tmp_path):
    jpeg = str(tmp_path / "foto.jpg")
    shutil.copy(JPEG, jpeg)
    saida, log, _res = converter(tmp_path, [(jpeg, (412000.0, 6711000.0), (75.0, 50.0), 0)])
    caixa, matriz, dados = tiles_do(saida)["Imagem_foto"]
    assert caixa == (412000.0, 6711000.0, 412075.0, 6711050.0), caixa
    assert matriz == (1, 1, 150, 100), matriz
    with open(jpeg, "rb") as fp:
        assert dados == [fp.read()]


def test_o_projeto_abre_a_imagem_de_dentro_do_gpkg(tmp_path, png):
    _saida, _log, res = converter(tmp_path, [(png, (412310.0, 6711110.0), (30.0, 10.0), 0)])
    assert fontes_raster(res["projeto"]) == ["GPKG:./c.gpkg:Imagem_logo"], \
        fontes_raster(res["projeto"])
    raiz = ET.parse(res["projeto"]).getroot()
    arvore = {e.get("name"): (e.get("source"), e.get("providerKey"))
              for e in raiz.iter("layer-tree-layer")}
    assert arvore["Imagem_logo"] == ("GPKG:./c.gpkg:Imagem_logo", "gdal"), arvore


def test_sem_a_opcao_de_imagens_nada_entra(tmp_path, png):
    saida, _log, res = converter(tmp_path, [(png, (412310.0, 6711110.0), (30.0, 10.0), 0)],
                                 incluir_imagens=False)
    assert tiles_do(saida) == {} and res["imagens"] == 0


# ---------------------------------------------------------------------------
# o que o GeoPackage nao guarda fica numa pasta ao lado, como antes, e o log diz por que
def _solto(tmp_path, nome):
    return os.path.join(str(tmp_path), "saida", "c_imagens", nome)


def test_imagem_girada_fica_solta_porque_o_gpkg_nao_gira(tmp_path, png):
    saida, log, res = converter(tmp_path, [(png, (412310.0, 6711110.0), (30.0, 10.0), 30.0)])
    assert tiles_do(saida) == {}
    assert os.path.isfile(_solto(tmp_path, "logo.png")), "o arquivo continua copiado"
    assert os.path.isfile(_solto(tmp_path, "logo.pgw")), "e o arquivo de mundo, que gira"
    assert any("logo.png" in m and "girada" in m and "c_imagens" in m for m in log), log
    assert res["imagens"] == 1
    assert fontes_raster(res["projeto"]) == ["./c_imagens/logo.png"]


def test_bmp_fica_solto_porque_o_gpkg_so_guarda_jpeg_e_png(tmp_path):
    bmp = str(tmp_path / "planta.bmp")
    _bmp(bmp, 40, 30)
    saida, log, _res = converter(tmp_path, [(bmp, (412000.0, 6711000.0), (20.0, 15.0), 0)])
    assert tiles_do(saida) == {}
    assert os.path.isfile(_solto(tmp_path, "planta.bmp"))
    assert any("planta.bmp" in m and "JPEG e PNG" in m for m in log), log


def test_png_de_16_bits_fica_solto(tmp_path):
    arq = str(tmp_path / "fundo.png")
    _png16(arq, 20, 10)
    saida, log, _res = converter(tmp_path, [(arq, (412000.0, 6711000.0), (20.0, 10.0), 0)])
    assert tiles_do(saida) == {}
    assert any("fundo.png" in m and "JPEG e PNG de 8 bits" in m for m in log), log


def test_imagem_grande_demais_fica_solta(tmp_path, png, monkeypatch):
    monkeypatch.setattr(imagens_cad, "LIMITE_DE_PIXELS", 1000)       # a do teste tem 1200
    saida, log, _res = converter(tmp_path, [(png, (412310.0, 6711110.0), (30.0, 10.0), 0)])
    assert tiles_do(saida) == {}
    assert any("logo.png" in m and "grande demais" in m for m in log), log


def test_uma_dentro_e_uma_solta_no_mesmo_desenho(tmp_path, png):
    bmp = str(tmp_path / "planta.bmp")
    _bmp(bmp, 40, 30)
    saida, _log, res = converter(tmp_path, [
        (png, (412310.0, 6711110.0), (30.0, 10.0), 0),
        (bmp, (412400.0, 6711200.0), (20.0, 15.0), 0)])
    assert set(tiles_do(saida)) == {"Imagem_logo"}
    assert os.path.isfile(_solto(tmp_path, "planta.bmp"))
    assert res["imagens"] == 2
    assert sorted(fontes_raster(res["projeto"])) == ["./c_imagens/planta.bmp",
                                                     "GPKG:./c.gpkg:Imagem_logo"]


@pytest.mark.parametrize("formato,pasta_dos_dados", [("ESRI Shapefile", "c"), ("GeoJSON", "c")])
def test_shapefile_e_geojson_continuam_com_a_imagem_solta(tmp_path, png, formato,
                                                          pasta_dos_dados):
    _saida, log, res = converter(tmp_path, [(png, (412310.0, 6711110.0), (30.0, 10.0), 0)],
                                 formato=formato)
    solto = os.path.join(str(tmp_path), "saida", pasta_dos_dados, "c_imagens", "logo.png")
    assert os.path.isfile(solto), solto
    assert not any("dentro do .gpkg" in m for m in log), log
    assert res["imagens"] == 1
