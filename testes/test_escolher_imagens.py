# -*- coding: utf-8 -*-
"""
Escolher quais imagens do desenho vao para a conversao.

Na lista de "Escolher as camadas", as imagens (a figura colada, como a tabela de areas, e as
ligadas a um arquivo, como um logotipo) formam uma linha propria, "Imagens", com uma caixa
por imagem dentro dela, e saem das camadas do AutoCAD onde estavam: marcar a camada `0` nao
leva mais a tabela, marcar "Imagens" leva. A opcao "Trazer as imagens do desenho" continua
valendo como interruptor geral: desmarcada, nenhuma imagem vai.

O que ha aqui, em quatro partes: a previa (o que a lista mostra), o painel (as caixas), a
conversao (o parametro `imagens_escolhidas`) e a aba (o que a pessoa marca chega a conversao).
"""
import os
import sqlite3
from contextlib import closing

import ezdxf
import numpy as np
import pytest

import gerar_carimbo
from gerar_ole import arquivo_composto, bmp32, com_ole
from conversor import convert, dxf_extras, previa, previa_ezdxf

CAIXA = (100.0, 200.0, 400.0, 240.0)             # a figura colada: 300 x 40
FIGURA = np.zeros((40, 300, 3), dtype=np.uint8)
ROTULO_DA_FIGURA = "Figura colada (camada 0)"
ROTULO_DO_LOGO = "logo.png (camada Logo)"


def _desenho(pasta, colada=True, logo=True, camada_do_logo="Logo", extras=(),
             desligadas=()):
    doc = ezdxf.new("R2010")
    for nome in ("Terreno", camada_do_logo, *extras):
        if nome not in doc.layers:
            doc.layers.add(nome)
    for nome in desligadas:
        doc.layers.get(nome).off()
    msp = doc.modelspace()
    for nome in extras:                                  # camadas de verdade, com uma linha
        msp.add_line((0, 100), (500, 100), dxfattribs={"layer": nome})
    msp.add_line((0, 0), (500, 300), dxfattribs={"layer": "Terreno"})
    msp.add_line((0, 50), (500, 50), dxfattribs={"layer": "Terreno"})
    if colada:
        com_ole(msp, b"\0" * 128 + arquivo_composto("CONTENTS", bmp32(FIGURA)),
                (CAIXA[0], CAIXA[3]), (CAIXA[2], CAIXA[1]))
    if logo:
        gerar_carimbo._png(os.path.join(str(pasta), "logo.png"), 60, 20)
        definicao = doc.add_image_def("logo.png", size_in_pixel=(60, 20))
        msp.add_image(definicao, insert=(450.0, 250.0), size_in_units=(30.0, 10.0),
                      rotation=0, dxfattribs={"layer": camada_do_logo})
    caminho = os.path.join(str(pasta), "d.dxf")
    doc.saveas(caminho)
    return caminho


def _ids(dxf):
    """Os ids que a previa e a conversao dao as duas imagens (o handle do desenho)."""
    figura = previa_ezdxf.figuras_coladas(ezdxf.readfile(dxf))[0]["topo"]
    logo = dxf_extras.ler(dxf)["imagens"][0]["handle"]
    return "fig:" + figura, "img:" + logo


@pytest.fixture(scope="module")
def desenho(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("escolher_imagens")
    return _desenho(pasta), pasta


@pytest.fixture(scope="module")
def so_o_logo(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("so_o_logo")
    return _desenho(pasta, colada=False), pasta


def tabelas_de_imagem(gpkg):
    with closing(sqlite3.connect(gpkg)) as con:
        return {t for (t,) in con.execute("SELECT table_name FROM gpkg_contents "
                                          "WHERE data_type = 'tiles'")}


# ---------------------------------------------------------------------------
# 1. a previa: o que a lista mostra
def test_as_imagens_viram_uma_camada_so_no_topo_da_lista(desenho):
    p = previa.ler(desenho[0])
    nomes = [c.nome for c in p.camadas]
    assert nomes[0] == "Imagens" and p.nome_das_imagens == "Imagens", nomes
    assert p.camadas[0].contagem == {"imagem": 2}
    assert p.camadas[0].resumo(" · ") == "2 imagens"
    assert "Terreno" in nomes
    assert "0" not in nomes and "Logo" not in nomes, \
        "as camadas que so tinham a imagem saem da lista -> %s" % nomes


def test_cada_imagem_e_uma_cor_dentro_da_camada_com_o_nome_dela(desenho):
    p = previa.ler(desenho[0])
    unidades = [u for u in p.unidades if u.camada == "Imagens"]
    assert sorted(u.rotulo for u in unidades) == [ROTULO_DO_LOGO, ROTULO_DA_FIGURA][::-1] \
        or sorted(u.rotulo for u in unidades) == sorted([ROTULO_DA_FIGURA, ROTULO_DO_LOGO])
    assert {p.imagens_por_chave[u.chave].id for u in unidades} == set(_ids(desenho[0]))
    assert all(u.contagem == {"imagem": 1} and u.resumo() == "1 imagem" for u in unidades)


def test_a_figura_colada_deixa_de_contar_na_camada_dela(desenho):
    p = previa.ler(desenho[0])
    assert not any(c.contagem.get("imagem") for c in p.camadas if c.nome != "Imagens")


def test_a_figura_colada_continua_na_previa_e_no_ver_tudo(desenho):
    p = previa.ler(desenho[0])
    assert [i.camada for i in p.imagens] == ["Imagens"], "desenhada com a linha Imagens"
    caixa = p.caixa_de_itens([u for u in p.unidades if u.camada == "Imagens"])
    assert caixa == CAIXA, "so a figura aparece (a ligada nao e desenhada) -> %s" % (caixa,)


def test_sem_imagens_nao_ha_linha_de_imagens(tmp_path):
    p = previa.ler(_desenho(tmp_path, colada=False, logo=False))
    assert p.nome_das_imagens is None and [c.nome for c in p.camadas] == ["Terreno"]


def test_camada_do_desenho_chamada_imagens_nao_se_mistura(tmp_path):
    p = previa.ler(_desenho(tmp_path, extras=("Imagens",)))
    nomes = [c.nome for c in p.camadas]
    assert p.nome_das_imagens == "Imagens (do desenho)", nomes
    assert nomes[0] == "Imagens (do desenho)" and "Imagens" in nomes, nomes


def test_imagem_em_camada_desligada_vem_desligada(tmp_path):
    doc = ezdxf.new("R2010")
    doc.layers.add("Terreno")
    doc.layers.add("Logo").off()
    msp = doc.modelspace()
    msp.add_line((0, 0), (500, 300), dxfattribs={"layer": "Terreno"})
    gerar_carimbo._png(os.path.join(str(tmp_path), "logo.png"), 60, 20)
    definicao = doc.add_image_def("logo.png", size_in_pixel=(60, 20))
    msp.add_image(definicao, insert=(450.0, 250.0), size_in_units=(30.0, 10.0),
                  dxfattribs={"layer": "Logo"})
    caminho = os.path.join(str(tmp_path), "d.dxf")
    doc.saveas(caminho)
    p = previa.ler(caminho)
    unidade = next(u for u in p.unidades if u.camada == "Imagens")
    assert unidade.oculta and p.camadas[0].oculta


def _dxf_de_texto(tmp_path, corpo, nome="t.dxf"):
    caminho = tmp_path / nome
    caminho.write_bytes(corpo)
    return str(caminho)


def _linhas(*registros):
    """Os bytes de um DXF em texto: cada (codigo, valor) em duas linhas."""
    return "".join("%3s\n%s\n" % r for r in registros).encode("ascii")


def test_a_pre_checagem_ignora_a_palavra_imagem_que_nao_e_entidade(tmp_path):
    # o DXF que vem do DWG cita IMAGEDEF numa tabela de classes mesmo sem imagem nenhuma
    corpo = _linhas((0, "SECTION"), (2, "CLASSES"), (0, "CLASS"), (1, "IMAGEDEF"),
                    (2, "AcDbRasterImage"), (0, "ENDSEC"), (0, "EOF"))
    assert previa._tem_imagem_ligada(_dxf_de_texto(tmp_path, corpo)) is False


def test_a_pre_checagem_acha_a_entidade_image_mesmo_na_divisa_dos_blocos(tmp_path, monkeypatch):
    corpo = _linhas((0, "SECTION"), (2, "ENTITIES"), (0, "LINE"), (8, "0"), (0, "IMAGE"),
                    (5, "AB"), (0, "ENDSEC"), (0, "EOF"))
    caminho = _dxf_de_texto(tmp_path, corpo)
    assert previa._tem_imagem_ligada(caminho) is True
    for tamanho in range(8, 40):                # a divisa cai em todo lugar, inclusive no meio
        monkeypatch.setattr(previa, "BLOCO_DA_BUSCA", tamanho)
        assert previa._tem_imagem_ligada(caminho) is True, tamanho


# ---------------------------------------------------------------------------
# 2. o painel: as caixas
@pytest.fixture
def painel(raiz, desenho):
    from conversor.gui_camadas import PainelCamadas
    p = PainelCamadas(raiz)
    p.definir_previa(previa.ler(desenho[0]), dxf_pronto=desenho[0])
    raiz.update_idletasks()
    yield p
    p.destroy()


def _chave(painel, rotulo):
    return next(k for k in painel.cores_na_lista("Imagens") if painel._camadas[k].rotulo == rotulo)


def test_a_lista_abre_com_as_imagens_na_frente_e_nada_marcado(painel):
    assert painel.nomes_na_lista()[0] == "Imagens"
    assert len(painel.cores_na_lista("Imagens")) == 2, "uma linha por imagem"
    escolha = painel.selecao()
    assert escolha["imagens"] == set() and escolha["total_de_imagens"] == 2
    assert painel._o_que_tem("Imagens") == "2 imagens"
    assert painel._o_que_tem(_chave(painel, ROTULO_DO_LOGO)) == "1 imagem"


def test_marcar_a_linha_das_imagens_leva_todas_e_a_camada_nao_vai_para_a_conversao(painel,
                                                                                  desenho):
    painel.alternar("Imagens")
    escolha = painel.selecao()
    assert escolha["imagens"] == set(_ids(desenho[0])), escolha["imagens"]
    assert "Imagens" not in escolha["camadas"] and not escolha["cores"], escolha
    assert painel.estado_da_caixa("Imagens") == "marcada"
    assert painel._o_que_vai("Imagens") == "tudo"


def test_marcar_so_o_logo_leva_so_o_logo(painel, desenho):
    painel.alternar(_chave(painel, ROTULO_DO_LOGO))
    escolha = painel.selecao()
    assert escolha["imagens"] == {_ids(desenho[0])[1]}, escolha["imagens"]
    assert painel.estado_da_caixa("Imagens") == "parcial"
    assert painel._o_que_vai("Imagens") == "só " + ROTULO_DO_LOGO
    assert not escolha["cores"], "a linha das imagens nao e camada pela metade"


def test_a_camada_zero_marcada_nao_leva_mais_a_tabela(painel):
    painel.alternar("Terreno")
    escolha = painel.selecao()
    assert escolha["camadas"] == {"Terreno"} and escolha["imagens"] == set()


def test_marcar_todas_e_desmarcar_todas_incluem_as_imagens(painel):
    painel.marcar_todas()
    assert len(painel.selecao()["imagens"]) == 2
    painel.desmarcar_todas()
    assert painel.selecao()["imagens"] == set()


def test_a_frase_do_resumo_conta_as_imagens_a_parte(painel):
    painel.alternar("Imagens")
    assert painel.resumo.get() == "Vai para a conversão: 2 imagens.", painel.resumo.get()
    painel.alternar("Terreno")
    assert painel.resumo.get() == "Vai para a conversão: 1 camada inteira e 2 imagens.", \
        painel.resumo.get()
    painel.alternar(_chave(painel, ROTULO_DO_LOGO))              # tira o logo
    assert painel.resumo.get() == "Vai para a conversão: 1 camada inteira e 1 imagem.", \
        painel.resumo.get()


def test_o_detalhe_da_linha_das_imagens_fala_de_todas_ou_de_cada_uma(painel):
    painel.selecionar("Imagens")
    assert painel.detalhe.get() == (
        "Imagens: 2 imagens. O clique no desenho não escolhe imagens: marque a caixa para "
        "levar todas, ou abra a linha pela setinha e marque só as que quer."), painel.detalhe.get()
    chave = _chave(painel, ROTULO_DO_LOGO)
    painel.selecionar(chave)
    assert painel.detalhe.get() == (
        "Imagens, %s: 1 imagem. O clique no desenho não escolhe imagens: marque a caixa para "
        "levá-la." % ROTULO_DO_LOGO), painel.detalhe.get()


def test_o_detalhe_com_uma_imagem_so_fala_no_singular(raiz, so_o_logo):
    from conversor.gui_camadas import PainelCamadas
    p = PainelCamadas(raiz)
    try:
        p.definir_previa(previa.ler(so_o_logo[0]), dxf_pronto=so_o_logo[0])
        p.selecionar("Imagens")
        assert p.detalhe.get() == ("Imagens: 1 imagem. O clique no desenho não escolhe "
                                   "imagens: marque a caixa para levá-la."), p.detalhe.get()
    finally:
        p.destroy()


def test_desligar_a_caixinha_das_desligadas_avisa_da_imagem_sem_chamar_de_camada(raiz,
                                                                                tmp_path):
    from conversor.gui_camadas import PainelCamadas
    dxf = _desenho(tmp_path, desligadas=("Logo",))
    p = PainelCamadas(raiz)
    try:
        p.definir_previa(previa.ler(dxf), dxf_pronto=dxf)
        p.mostrar_ocultas.set(True)
        p.alternar("Imagens")
        assert len(p.selecao()["imagens"]) == 2, "a da camada desligada tambem, com a caixinha"
        p.mostrar_ocultas.set(False)
        assert len(p.selecao()["imagens"]) == 1, "a da camada desligada saiu"
        assert p.detalhe.get() ==             "1 imagem em camada desligada no AutoCAD foi desmarcada.", p.detalhe.get()
    finally:
        p.destroy()


# ---------------------------------------------------------------------------
# 3. a conversao
def _converter(desenho, nome, **opcoes):
    saida = os.path.join(str(desenho[1]), nome)
    log = []
    convert.cad_para_qgis(desenho[0], saida, 31982, gerar_projeto=False,
                          registrar=log.append, **opcoes)
    return saida, log


def test_sem_escolha_as_duas_imagens_vao_como_sempre(desenho):
    saida, _ = _converter(desenho, "todas.gpkg")
    assert tabelas_de_imagem(saida) == {"0_Figura", "Imagem_logo"}


def test_so_as_imagens_escolhidas_vao(desenho):
    figura, logo = _ids(desenho[0])
    saida, _ = _converter(desenho, "so_logo.gpkg", imagens_escolhidas={logo})
    assert tabelas_de_imagem(saida) == {"Imagem_logo"}
    saida, _ = _converter(desenho, "so_figura.gpkg", imagens_escolhidas={figura})
    assert tabelas_de_imagem(saida) == {"0_Figura"}


def test_nenhuma_imagem_escolhida_nenhuma_vai(desenho):
    saida, _ = _converter(desenho, "nenhuma.gpkg", imagens_escolhidas=set())
    assert tabelas_de_imagem(saida) == set()


def test_as_imagens_nao_dependem_mais_da_camada_escolhida(desenho):
    saida, _ = _converter(desenho, "camada.gpkg", camadas={"Terreno"})
    assert tabelas_de_imagem(saida) == {"0_Figura", "Imagem_logo"}


def test_desligar_a_opcao_de_imagens_vale_mais_que_a_escolha(desenho):
    _figura, logo = _ids(desenho[0])
    saida, _ = _converter(desenho, "opcao_off.gpkg", incluir_imagens=False,
                          imagens_escolhidas={logo})
    assert tabelas_de_imagem(saida) == set()


# ---------------------------------------------------------------------------
# 4. a aba: do clique na caixa ao arquivo
class AppFalso:
    def __init__(self):
        from conversor import config
        self.cfg = dict(config.PADROES)
        self.tarefa = None

    def registrar(self, _texto):
        pass

    def executar(self, _botao, tarefa):
        self.tarefa = tarefa


@pytest.fixture
def aba(raiz, monkeypatch):
    from conversor import gui
    avisos = []
    monkeypatch.setattr(gui.messagebox, "showwarning", lambda t, m, **_: avisos.append((t, m)))
    app = AppFalso()
    a = gui.AbaCadParaQgis(raiz, app)
    a.app_falso, a.avisos = app, avisos
    yield a
    a.destroy()


def _ligar(aba, raiz, dxf, saida):
    import time
    import tkinter as tk
    aba.entrada.delete(0, tk.END)
    aba.entrada.insert(0, dxf)
    aba.saida.definir_saida(saida)
    aba.escolher_camadas.set(True)
    aba._alternar_camadas()
    fim = time.time() + 15
    while time.time() < fim and aba.painel.estado != "pronto":
        raiz.update()
        time.sleep(0.02)
    assert aba.painel.estado == "pronto", aba.painel.estado
    aba.painel.desmarcar_todas()


def _rodar(aba):
    aba.converter()
    assert aba.app_falso.tarefa is not None, "nao converteu -> avisos: %s" % aba.avisos
    log = []
    aba.app_falso.tarefa(log.append)
    return log


def test_a_aba_leva_as_imagens_marcadas(aba, raiz, desenho):
    saida = os.path.join(str(desenho[1]), "aba_com.gpkg")
    _ligar(aba, raiz, desenho[0], saida)
    aba.painel.alternar("Terreno")
    aba.painel.alternar("Imagens")
    log = _rodar(aba)
    assert tabelas_de_imagem(saida) == {"0_Figura", "Imagem_logo"}
    assert "2 imagens escolhidas na lista." in log, log


def test_a_aba_nao_leva_imagem_se_so_a_camada_foi_marcada_e_avisa(aba, raiz, desenho):
    saida = os.path.join(str(desenho[1]), "aba_sem.gpkg")
    _ligar(aba, raiz, desenho[0], saida)
    aba.painel.alternar("Terreno")
    log = _rodar(aba)
    assert tabelas_de_imagem(saida) == set()
    assert ('Aviso: 2 imagens do desenho ficaram de fora: marque "Imagens" na lista para '
            "levá-las.") in log, log


def test_o_aviso_de_imagem_de_fora_concorda_no_singular(aba, raiz, so_o_logo):
    saida = os.path.join(str(so_o_logo[1]), "aba_uma.gpkg")
    _ligar(aba, raiz, so_o_logo[0], saida)
    aba.painel.alternar("Terreno")
    log = _rodar(aba)
    assert ('Aviso: 1 imagem do desenho ficou de fora: marque "Imagens" na lista para '
            "levá-la.") in log, log


def test_a_aba_respeita_a_opcao_de_trazer_as_imagens(aba, raiz, desenho):
    saida = os.path.join(str(desenho[1]), "aba_opcao.gpkg")
    _ligar(aba, raiz, desenho[0], saida)
    aba.painel.alternar("Terreno")
    aba.painel.alternar("Imagens")
    aba.imagens.set(False)
    log = _rodar(aba)
    assert tabelas_de_imagem(saida) == set()
    assert ('Aviso: 2 imagens escolhidas ficam de fora, porque a opção "Trazer as imagens do '
            'desenho" está desmarcada.') in log, log


def test_sem_a_lista_ligada_as_imagens_vao_pela_opcao_como_sempre(aba, raiz, desenho):
    import tkinter as tk
    saida = os.path.join(str(desenho[1]), "aba_sem_lista.gpkg")
    aba.entrada.delete(0, tk.END)
    aba.entrada.insert(0, desenho[0])
    aba.saida.definir_saida(saida)
    log = _rodar(aba)
    assert tabelas_de_imagem(saida) == {"0_Figura", "Imagem_logo"}, log
