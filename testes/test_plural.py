# -*- coding: utf-8 -*-
"""
Contagem no singular: "1 feição", não "1 feições". O verbo concorda: "1 feição foi
ignorada", "2 feições foram ignoradas".

As contagens aparecem no log ("O que aconteceu"), na linha de comando e nas telas. Aqui
ficam as que saem da conversão e da linha de comando; as das telas estão em
test_registro_ao_lado.py e test_gui_camadas.py (precisam da janela).
"""
import os

import ezdxf
import fiona
import numpy as np
import pytest
from fiona.crs import from_epsg

from conversor import convert, fora_da_area, textos


def test_quantos_concorda_com_o_numero():
    assert textos.quantos(1, "feição", "feições") == "1 feição"
    assert textos.quantos(0, "feição", "feições") == "0 feições"
    assert textos.quantos(2, "feição", "feições") == "2 feições"
    # a lista de camadas escreve "?" quando o arquivo nao diz quantas tem
    assert textos.quantos("?", "feição", "feições") == "? feições"


def _desenho(tmp_path, linhas):
    """Um DXF com uma LINE por cor da lista, todas na camada A."""
    doc = ezdxf.new("R2010")
    doc.layers.add("A")
    msp = doc.modelspace()
    for i, cor in enumerate(linhas):
        msp.add_line((0, i * 10), (10, i * 10), dxfattribs={"layer": "A", "color": cor})
    caminho = str(tmp_path / "d.dxf")
    doc.saveas(caminho)
    return caminho


def _converter(dxf, tmp_path, **opcoes):
    log = []
    convert.cad_para_qgis(dxf, str(tmp_path / "s.gpkg"), 31982, gerar_projeto=False,
                          registrar=log.append, **opcoes)
    return log


def test_o_log_da_conversao_conta_uma_feicao_no_singular(tmp_path):
    log = _converter(_desenho(tmp_path, [1]), tmp_path)
    assert "1 feição em 1 camada, 1 cor distinta." in log, log
    assert "  camada 'A_LineString': 1 feição" in log, log
    assert not [m for m in log if "1 feições" in m or "1 camadas" in m], log


def test_o_log_da_conversao_continua_no_plural_com_mais_de_uma(tmp_path):
    log = _converter(_desenho(tmp_path, [1, 5]), tmp_path)
    assert "2 feições em 1 camada, 2 cores distintas." in log, log
    assert "  camada 'A_LineString': 2 feições" in log, log


def test_a_gravacao_em_shapefile_e_em_geojson_conta_no_singular(tmp_path):
    dxf = _desenho(tmp_path, [1])
    for formato, esperado in (("ESRI Shapefile", "  A_LineString.shp: 1 feição"),
                              ("GeoJSON", "  A_LineString.geojson: 1 feição")):
        log = []
        convert.cad_para_qgis(dxf, str(tmp_path / formato.split()[0]), 31982, formato=formato,
                              gerar_projeto=False, registrar=log.append)
        assert esperado in log, (formato, log)


def test_uma_feicao_longe_do_desenho_ficou_de_fora(tmp_path):
    doc = ezdxf.new("R2010")
    doc.layers.add("CURVAS")
    msp = doc.modelspace()
    bom = [(448000 + 20 * i, 6743000 + 30 * (i % 7)) for i in range(120)]
    msp.add_lwpolyline(bom, dxfattribs={"layer": "CURVAS"})
    msp.add_lwpolyline([(0, 0), (0, 0)], dxfattribs={"layer": "CURVAS"})
    dxf = str(tmp_path / "lixo.dxf")
    doc.saveas(dxf)
    caixa = fora_da_area.caixa_principal(np.vstack([np.array(bom, dtype=float),
                                                    [[0.0, 0.0], [0.0, 0.0]]]))
    log = _converter(dxf, tmp_path, descartar_fora_da_caixa=caixa)
    assert "1 feição longe do desenho (fora da área principal) ficou de fora." in log, log


def test_uma_feicao_sem_geometria_foi_ignorada(tmp_path):
    gpkg = str(tmp_path / "p.gpkg")
    with fiona.open(gpkg, "w", driver="GPKG", layer="p", crs=from_epsg(31982),
                    schema={"geometry": "Point", "properties": {"n": "int"}}) as c:
        c.write({"type": "Feature", "properties": {"n": 1},
                 "geometry": {"type": "Point", "coordinates": (412000.0, 6712000.0)}})
        c.write({"type": "Feature", "properties": {"n": 2}, "geometry": None})
    log = []
    convert.qgis_para_cad([{"caminho": gpkg, "camada": "p"}], str(tmp_path / "s.dxf"), 31982,
                          salvar_csv=False, registrar=log.append)
    assert "1 feição sem geometria foi ignorada." in log, log
    assert "Gravando 1 feição em 1 camada..." in log, log


def test_a_linha_de_comando_conta_uma_feicao_no_singular(tmp_path, monkeypatch, capsys):
    from conversor import __main__ as cli
    dxf = _desenho(tmp_path, [1])
    saida = str(tmp_path / "cli.gpkg")
    monkeypatch.setattr("sys.argv", ["conversor", "paraqgis", dxf, saida, "--sem-projeto"])
    assert cli.main() == 0
    assert "Concluído: 1 feição\n" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# as outras contagens do log: "1 camada estava desligada", "1 ponto ... ficou de fora"
def test_forma_escolhe_a_palavra_pelo_numero():
    assert textos.forma(1, "ficou", "ficaram") == "ficou"
    assert textos.forma(0, "ficou", "ficaram") == "ficaram"
    assert textos.forma(2, "ficou", "ficaram") == "ficaram"


def _camada(doc, nome):
    if nome not in doc.layers:          # o ezdxf ja traz a Defpoints
        doc.layers.add(nome)
    return nome


def _linha(doc, camada, y=0):
    doc.modelspace().add_line((0, y), (10, y), dxfattribs={"layer": camada})


def _desligadas(quantas):
    def montar(doc):
        _linha(doc, _camada(doc, "VISIVEL"))
        for i in range(quantas):
            nome = _camada(doc, "OFF%d" % i)
            doc.layers.get(nome).off()
            _linha(doc, nome, 10 * (i + 1))
    return montar


def _defpoints(quantos):
    def montar(doc):
        _linha(doc, _camada(doc, "A"))
        _camada(doc, "Defpoints")
        for i in range(quantos):
            doc.modelspace().add_point((i, 5), dxfattribs={"layer": "Defpoints"})
    return montar


def _textos_em_camadas(quantas):
    def montar(doc):
        _linha(doc, _camada(doc, "A"))
        for i in range(quantas):
            nome = _camada(doc, "T%d" % i)
            doc.modelspace().add_text("oi", dxfattribs={"layer": nome, "insert": (i, 3),
                                                        "height": 2})
    return montar


def _na_folha(quantas):
    def montar(doc):
        _linha(doc, _camada(doc, "A"))
        folha = doc.layout("Layout1")
        for i in range(quantas):
            folha.add_line((0, i), (5, i), dxfattribs={"layer": "A"})
    return montar


def _hachuras(quantas):
    def montar(doc):
        _camada(doc, "H")
        for i in range(quantas):
            h = doc.modelspace().add_hatch(dxfattribs={"layer": "H"})
            h.set_pattern_fill("ANSI31", scale=1.0)
            h.paths.add_polyline_path([(30 * i, 0), (30 * i + 20, 0), (30 * i + 20, 20),
                                       (30 * i, 20)], is_closed=True)
    return montar


def _log_de(tmp_path, montar, **opcoes):
    doc = ezdxf.new("R2010")
    montar(doc)
    dxf = str(tmp_path / "d.dxf")
    doc.saveas(dxf)
    return _converter(dxf, tmp_path, **opcoes)


CASOS_DO_LOG = [
    ("camadas desligadas", _desligadas, {},
     "1 camada estava desligada ou congelada no AutoCAD: no QGIS vem desmarcada "
     "(marque a caixinha para ver).",
     "2 camadas estavam desligadas ou congeladas no AutoCAD: no QGIS vêm desmarcadas "
     "(marque a caixinha para ver)."),
    ("pontos de definição", _defpoints, {},
     "1 ponto de definição de cota (camada Defpoints) ficou de fora: o AutoCAD também "
     "não o imprime.",
     "2 pontos de definição de cota (camada Defpoints) ficaram de fora: o AutoCAD também "
     "não os imprime."),
    ("camadas com texto", _textos_em_camadas, {},
     "Textos em 1 camada, na posição, tamanho e rotação do desenho.",
     "Textos em 2 camadas, na posição, tamanho e rotação do desenho."),
    ("textos e hachuras deixados de fora", _textos_em_camadas,
     {"sem_textos_e_hachuras": True},
     "1 texto ou hachura ficou de fora, como pedido.",
     "2 textos e hachuras ficaram de fora, como pedido."),
    ("folha de impressão", _na_folha, {},
     "1 entidade da folha de impressão (espaço de papel, a aba Layout do AutoCAD) ficou "
     "de fora: na aba Model, que é o desenho, ela não aparece.",
     "2 entidades da folha de impressão (espaço de papel, a aba Layout do AutoCAD) ficaram "
     "de fora: na aba Model, que é o desenho, elas não aparecem."),
    ("hachuras com padrão", _hachuras, {},
     "1 hachura com padrão desenhada linha a linha.",
     "2 hachuras com padrão desenhadas linha a linha."),
]


@pytest.mark.parametrize("nome,montar,opcoes,singular,plural", CASOS_DO_LOG,
                         ids=[c[0] for c in CASOS_DO_LOG])
def test_o_log_concorda_com_o_numero(tmp_path, nome, montar, opcoes, singular, plural):
    assert singular in _log_de(tmp_path, montar(1), **opcoes), nome
    assert plural in _log_de(tmp_path, montar(2), **opcoes), nome


def _pontos_com_codigo(caminho, quantos):
    with fiona.open(caminho, "w", driver="GPKG", layer="p", crs=from_epsg(31982),
                    schema={"geometry": "Point", "properties": {"cod": "str"}}) as c:
        for i in range(quantos):
            c.write({"type": "Feature", "properties": {"cod": "P%d" % i},
                     "geometry": {"type": "Point", "coordinates": (412000.0 + i, 6712000.0)}})


def test_os_rotulos_inseridos_concordam_com_o_numero(tmp_path):
    for quantos, esperado in ((1, "1 rótulo de texto inserido (campo 'cod')."),
                              (2, "2 rótulos de texto inseridos (campo 'cod').")):
        caminho = str(tmp_path / ("p%d.gpkg" % quantos))
        _pontos_com_codigo(caminho, quantos)
        log = []
        convert.qgis_para_cad([{"caminho": caminho, "camada": "p"}],
                              str(tmp_path / ("s%d.dxf" % quantos)), 31982,
                              campo_rotulo="cod", salvar_csv=False, registrar=log.append)
        assert esperado in log, log
