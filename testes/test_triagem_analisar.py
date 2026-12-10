# -*- coding: utf-8 -*-
"""Triagem em lote: analisar um desenho de ponta a ponta."""
import hashlib
import json
import os

import ezdxf

from conversor import triagem


def desenho_bom(pasta, nome="obra.dxf", mexer=None):
    """Um mapinha em coordenadas de verdade (UTM do Rio Grande do Sul)."""
    doc = ezdxf.new("R2010")
    doc.layers.add("LOTE", color=3)
    msp = doc.modelspace()
    x, y = 400000.0, 6700000.0
    msp.add_lwpolyline([(x, y), (x + 80, y), (x + 80, y + 50), (x, y + 50), (x, y)],
                       dxfattribs={"layer": "LOTE"})
    msp.add_line((x, y), (x + 80, y + 50), dxfattribs={"layer": "LOTE"})
    msp.add_circle((x + 40, y + 25), 10, dxfattribs={"layer": "LOTE"})
    msp.add_text("LOTE 1", dxfattribs={"layer": "LOTE", "height": 3, "insert": (x + 5, y + 5)})
    if mexer:
        mexer(doc, msp)
    caminho = os.path.join(str(pasta), nome)
    doc.saveas(caminho)
    return caminho


def md5(caminho):
    with open(caminho, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def test_desenho_bom_volta_sem_problemas_e_com_o_que_a_triagem_mede(tmp_path):
    origem, saida = tmp_path / "origem", tmp_path / "saida"
    origem.mkdir()
    res = triagem.analisar_arquivo(desenho_bom(origem), str(saida))
    assert res["status"] == "ok" and res["feicoes"] >= 4 and res["camadas"] >= 1
    assert res["nome"] == "obra.dxf" and res["segundos"] >= 0
    assert (res["pontos"], res["motivos"], res["gravidade"]) == (0, [], "sem_alertas")
    assert res["inventario"]["modelo"]["LINE"] == 1


def test_grava_o_json_e_a_miniatura_e_nao_deixa_mais_nada(tmp_path):
    origem, saida = tmp_path / "origem", tmp_path / "saida"
    origem.mkdir()
    res = triagem.analisar_arquivo(desenho_bom(origem), str(saida))
    with open(saida / "resultados" / (res["id"] + ".json"), encoding="utf-8") as f:
        assert json.load(f) == res
    with open(saida / res["miniatura"], "rb") as f:
        assert f.read(8) == b"\x89PNG\r\n\x1a\n"
    assert sorted(os.listdir(saida)) == ["miniaturas", "resultados"]      # o .gpkg de teste sumiu


def test_o_original_nao_e_alterado_nem_ganha_arquivos_ao_lado(tmp_path):
    origem, saida = tmp_path / "origem", tmp_path / "saida"
    origem.mkdir()
    caminho = desenho_bom(origem)
    antes = (md5(caminho), os.listdir(origem))
    triagem.analisar_arquivo(caminho, str(saida))
    assert (md5(caminho), os.listdir(origem)) == antes


def test_desenho_com_problemas_traz_os_motivos(tmp_path):
    def estragar(doc, msp):
        msp.add_xline((400000, 6700000), (1, 1))
        definicao = doc.add_image_def(filename="F:\\OUTORGAS\\logo.jpg", size_in_pixel=(10, 10))
        msp.add_image(definicao, insert=(400000, 6700000), size_in_units=(10, 10))
    origem = tmp_path / "origem"
    origem.mkdir()
    res = triagem.analisar_arquivo(desenho_bom(origem, mexer=estragar), str(tmp_path / "saida"))
    assert [m["codigo"] for m in res["motivos"]] == ["imagem_faltando", "tipos_fora"]
    assert res["pontos"] == 90 and res["gravidade"] == "alerta"       # converteu, mas perdeu coisas


def test_arquivo_estragado_vira_resultado_de_erro_sem_derrubar_nada(tmp_path):
    origem = tmp_path / "origem"
    origem.mkdir()
    lixo = origem / "lixo.dxf"
    lixo.write_bytes(os.urandom(2000))
    res = triagem.analisar_arquivo(str(lixo), str(tmp_path / "saida"))
    assert res["status"] == "erro" and res["mensagem"]
    assert res["gravidade"] == "falhou" and res["motivos"][0]["codigo"] == "falhou"
    assert os.path.isfile(tmp_path / "saida" / "resultados" / (res["id"] + ".json"))


def test_falta_de_memoria_na_conversao_vira_mensagem_clara_e_nao_a_palavra_MemoryError(
        tmp_path, monkeypatch):
    origem = tmp_path / "origem"
    origem.mkdir()

    def sem_memoria(*_a, **_k):
        raise MemoryError

    monkeypatch.setattr(triagem, "_converter", sem_memoria)
    res = triagem.analisar_arquivo(desenho_bom(origem), str(tmp_path / "saida"))
    assert res["status"] == "erro" and res["mensagem"] == "faltou memória"
    assert "MemoryError" not in res["motivos"][0]["texto"]


def test_desenho_vazio_diz_que_nao_achou_geometria(tmp_path):
    origem = tmp_path / "origem"
    origem.mkdir()
    doc = ezdxf.new("R2010")
    caminho = str(origem / "vazio.dxf")
    doc.saveas(caminho)
    res = triagem.analisar_arquivo(caminho, str(tmp_path / "saida"))
    assert res["status"] == "erro" and "geometria" in res["mensagem"]


def test_dwg_que_nao_e_dwg_vira_erro(tmp_path):
    origem = tmp_path / "origem"
    origem.mkdir()
    falso = origem / "falso.dwg"
    falso.write_bytes(b"isto nao e um desenho" * 50)
    res = triagem.analisar_arquivo(str(falso), str(tmp_path / "saida"))
    assert res["status"] == "erro" and res["mensagem"]


def test_arquivo_que_sumiu_vira_erro(tmp_path):
    res = triagem.analisar_arquivo(str(tmp_path / "sumiu.dxf"), str(tmp_path / "saida"))
    assert res["status"] == "erro" and "sumiu.dxf" in res["mensagem"]
