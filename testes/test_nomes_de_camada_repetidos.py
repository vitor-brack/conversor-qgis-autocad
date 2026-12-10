# -*- coding: utf-8 -*-
"""
Duas camadas diferentes do AutoCAD podiam virar o mesmo nome de saida: o nome perde acento,
espaco e simbolo, e o GeoPackage (e o Windows, nos arquivos) nao diferencia maiuscula de
minuscula. Nos desenhos reais: 'nome ruas' e 'NOME_RUAS', 'projeção' e 'PROJECAO'. A conversao
parava com "Layer ... already exists, CreateLayer failed" (7 dos 2707 desenhos distintos de um
lote real). Em Shapefile e GeoJSON o segundo arquivo escrevia por cima do primeiro, sem erro.
"""
import os

import sqlite3
from contextlib import closing

import ezdxf
import fiona
import pytest

import gerar_carimbo
from conversor import convert, imagens_cad


@pytest.fixture(scope="module")
def dxf(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("nomes_repetidos")
    doc = ezdxf.new("R2010")
    for nome in ("projeção", "PROJECAO", "Outra"):
        doc.layers.add(nome, color=3)
    msp = doc.modelspace()
    msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "projeção"})
    msp.add_line((0, 5), (10, 5), dxfattribs={"layer": "PROJECAO"})
    msp.add_line((0, 7), (10, 7), dxfattribs={"layer": "PROJECAO"})
    msp.add_line((0, 9), (10, 9), dxfattribs={"layer": "Outra"})
    caminho = str(pasta / "d.dxf")
    doc.saveas(caminho)
    return caminho, pasta


def converter(dxf, nome, **opcoes):
    caminho, pasta = dxf
    saida = os.path.join(str(pasta), nome)
    linhas = []
    resumo = convert.cad_para_qgis(caminho, saida, 31982, gerar_projeto=False,
                                   registrar=lambda texto="", *a: linhas.append(str(texto)),
                                   **opcoes)
    return saida, resumo, linhas


def feicoes_por_camada_do_cad(arquivos):
    """{camada do AutoCAD: quantas feicoes de linha chegaram}, somando todos os arquivos."""
    total = {}
    for caminho, camada in arquivos:
        with fiona.open(caminho, layer=camada) if camada else fiona.open(caminho) as f:
            for feicao in f:
                nome = feicao["properties"]["Layer"]
                total[nome] = total.get(nome, 0) + 1
    return total


# ---------------------------------------------------------------------------
def test_gpkg_com_duas_camadas_de_nome_igual_converte_e_nao_perde_nenhuma_feicao(dxf):
    saida, resumo, _ = converter(dxf, "g.gpkg")
    camadas = sorted(convert.listar_camadas(saida))
    assert len(camadas) == 3 and len({c.lower() for c in camadas}) == 3
    assert feicoes_por_camada_do_cad((saida, c) for c in camadas) == {
        "projeção": 1, "PROJECAO": 2, "Outra": 1}
    assert resumo["feicoes"] == 4
    assert sorted(resumo["grupos"]) == camadas        # o resumo diz os mesmos nomes da saida


def test_o_nome_que_nao_repete_continua_como_sempre(dxf):
    saida, _, _ = converter(dxf, "g2.gpkg")
    assert "Outra_LineString" in convert.listar_camadas(saida)


def test_a_conversao_conta_no_log_que_dois_nomes_viraram_o_mesmo(dxf):
    _, _, linhas = converter(dxf, "g3.gpkg")
    aviso = [l for l in linhas if "mesmo nome" in l]
    assert len(aviso) == 1 and "projeção" in aviso[0] and "PROJECAO" in aviso[0]
    assert not aviso[0].lower().startswith("aviso")      # nada se perdeu: nao e problema


def test_shapefile_guarda_os_dois_em_arquivos_diferentes_em_vez_de_um_por_cima_do_outro(dxf):
    caminho, pasta = dxf
    saida = os.path.join(str(pasta), "s.shp")
    convert.cad_para_qgis(caminho, saida, 31982, formato="ESRI Shapefile", gerar_projeto=False,
                          registrar=lambda *_: None)
    arquivos = sorted(f for f in os.listdir(os.path.join(str(pasta), "s")) if f.endswith(".shp"))
    assert len(arquivos) == 3 and len({a.lower() for a in arquivos}) == 3
    assert feicoes_por_camada_do_cad(
        (os.path.join(str(pasta), "s", a), None) for a in arquivos) == {
        "projeção": 1, "PROJECAO": 2, "Outra": 1}


def test_geojson_guarda_os_dois_em_arquivos_diferentes(dxf):
    caminho, pasta = dxf
    saida = os.path.join(str(pasta), "j.geojson")
    convert.cad_para_qgis(caminho, saida, 31982, formato="GeoJSON", gerar_projeto=False,
                          registrar=lambda *_: None)
    arquivos = sorted(f for f in os.listdir(os.path.join(str(pasta), "j"))
                      if f.endswith(".geojson"))
    assert len(arquivos) == 3 and len({a.lower() for a in arquivos}) == 3
    assert feicoes_por_camada_do_cad(
        (os.path.join(str(pasta), "j", a), None) for a in arquivos) == {
        "projeção": 1, "PROJECAO": 2, "Outra": 1}


def test_o_projeto_do_qgis_tambem_sai_com_as_duas_camadas(dxf):
    caminho, pasta = dxf
    saida = os.path.join(str(pasta), "p.gpkg")
    resumo = convert.cad_para_qgis(caminho, saida, 31982, gerar_projeto=True,
                                   registrar=lambda *_: None)
    with open(resumo["projeto"], encoding="utf-8") as f:
        projeto = f.read()
    assert projeto.count("<maplayer ") == 3
    assert len(set(convert.listar_camadas(saida))) == 3


# ---------------------------------------------------------------------------
def chave(camada, subtipo="LineString", tipo="LineString"):
    return (camada, tipo, subtipo)


def test_nomes_unicos_nao_mudam_o_que_ja_era_unico():
    chaves = [chave("A"), chave("B"), chave("A", "Texto", "Point")]
    assert convert._nomes_dos_grupos(chaves) == {c: convert._nome_grupo(c) for c in chaves}


def test_nomes_unicos_quando_so_a_caixa_ou_o_acento_ou_o_espaco_diferem():
    chaves = [chave("nome ruas"), chave("NOME_RUAS"), chave("Nome-Ruas")]
    nomes = convert._nomes_dos_grupos(chaves)
    assert len({n.lower() for n in nomes.values()}) == 3
    assert all(n.lower().startswith("nome_ruas_linestring") for n in nomes.values())


def test_nomes_unicos_nao_dependem_da_ordem_em_que_os_grupos_chegam():
    chaves = [chave("nome ruas"), chave("NOME_RUAS"), chave("Nome-Ruas"), chave("Z")]
    um = convert._nomes_dos_grupos(chaves)
    outro = convert._nomes_dos_grupos(list(reversed(chaves)))
    assert um == outro


def test_nomes_unicos_cabem_nos_50_caracteres_mesmo_quando_o_corte_junta_dois_nomes():
    longo = "a" * 60
    chaves = [chave(longo + "1"), chave(longo + "2"), chave(longo + "3")]
    nomes = convert._nomes_dos_grupos(chaves)
    assert len({n.lower() for n in nomes.values()}) == 3
    assert all(len(n) <= 50 for n in nomes.values())


def test_o_sufixo_nao_esbarra_num_nome_que_ja_existe():
    # "a" e "A" colidem; o 2o ganharia "a_LineString_2", nome que a 3a camada ja tem
    chaves = [chave("a"), chave("A"), chave("a_LineString", "2")]
    assert {convert._nome_grupo(c).lower() for c in chaves} == {"a_linestring", "a_linestring_2"}
    nomes = convert._nomes_dos_grupos(chaves)
    assert len({n.lower() for n in nomes.values()}) == 3


# ---------------------------------------------------------------------------
def test_duas_imagens_com_nomes_que_so_diferem_na_caixa_vao_as_duas_para_dentro_do_gpkg(tmp_path):
    """'Mapa.png' e 'mapa.png' (de pastas diferentes) davam a mesma tabela no .gpkg: a segunda
    ficava solta numa pasta ao lado, com um erro no log."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    arquivos = [str(tmp_path / "a" / "Mapa.png"), str(tmp_path / "b" / "mapa.png")]
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    msp.add_line((412000.0, 6711000.0), (412100.0, 6711100.0))
    for arquivo, x in zip(arquivos, (412310.0, 412400.0)):
        gerar_carimbo._png(arquivo, 60, 20)
        definicao = doc.add_image_def(arquivo, size_in_pixel=imagens_cad.dimensoes(arquivo))
        msp.add_image(definicao, insert=(x, 6711110.0), size_in_units=(30.0, 10.0), rotation=0)
    dxf = str(tmp_path / "d.dxf")
    doc.saveas(dxf)
    saida = str(tmp_path / "saida" / "c.gpkg")
    convert.cad_para_qgis(dxf, saida, 31982, registrar=lambda *_: None)
    with closing(sqlite3.connect(saida)) as con:
        tabelas = [t for (t,) in con.execute(
            "SELECT table_name FROM gpkg_contents WHERE data_type = 'tiles'")]
    assert len(tabelas) == 2 and len({t.lower() for t in tabelas}) == 2
    assert not os.path.exists(str(tmp_path / "saida" / "c_imagens")), "nada ficou solto"
