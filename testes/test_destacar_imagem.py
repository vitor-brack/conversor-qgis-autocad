# -*- coding: utf-8 -*-
"""
Destacar a imagem escolhida no desenho, como as linhas.

As figuras coladas (a tabela de areas, por exemplo) aparecem no desenho mas nao tem nome que
as diferencie na lista: duas figuras na mesma camada se chamam igual. Uma linha marcada fica em
negrito e a linha escolhida na lista ganha o contorno azul; a imagem tem de fazer o mesmo, senao
nao da para saber qual delas a lista esta escolhendo.

Marcada (a caixa da linha dela): uma moldura de 4 pixels cinza-azulada em volta da figura, a cor
da amostra da linha das imagens na lista. Escolhida na lista: a mesma moldura mais o contorno azul
de fora (9 pixels, com a moldura por cima).
A moldura fica FORA da figura: nunca cobre o que ela mostra.
"""
import os

import ezdxf
import numpy as np
import pytest

from gerar_ole import arquivo_composto, bmp32, com_ole
from conversor import previa
from conversor import previa_raster as pr

CAIXA_A = (100.0, 200.0, 400.0, 240.0)            # as duas figuras: 300 x 40, uma sobre a outra
CAIXA_B = (100.0, 40.0, 400.0, 80.0)
CINZA = pr.cor_na_tela(previa.COR_DAS_IMAGENS)


def _desenho(pasta):
    doc = ezdxf.new("R2010")
    doc.layers.add("Terreno")
    msp = doc.modelspace()
    msp.add_line((0, 0), (500, 300), dxfattribs={"layer": "Terreno"})
    figura = np.zeros((40, 300, 3), dtype=np.uint8)
    for x0, y0, x1, y1 in (CAIXA_A, CAIXA_B):
        com_ole(msp, b"\0" * 128 + arquivo_composto("CONTENTS", bmp32(figura)),
                (x0, y1), (x1, y0))
    caminho = os.path.join(str(pasta), "duas_figuras.dxf")
    doc.saveas(caminho)
    return caminho


@pytest.fixture(scope="module")
def desenho(tmp_path_factory):
    caminho = _desenho(tmp_path_factory.mktemp("destacar_imagem"))
    return caminho, previa.ler(caminho)


def _chave_da_figura(p, caixa):
    """A chave da linha da lista (camada "Imagens", cor) da figura que fica em `caixa`."""
    return next(i.chave for i in p.itens_de_imagem if i.caixa == caixa)


def _desenhar(p, marcadas=(), destaque=None, largura=800, altura=500):
    nomes = {u.chave for u in p.unidades if u.tem_desenho}
    indice = {u.chave: n for n, u in enumerate(p.unidades)}
    desenhos = pr.montar_desenhos(p, nomes, indice, marcadas=set(marcadas), por_cor=True)
    vista = pr.ajustar((0, 0, 500, 300), largura, altura)
    img, _ids = pr.desenhar(desenhos, vista, largura, altura, destaque=destaque)
    return img, vista, indice


def _na_tela(vista, caixa):
    """(i0, i1, j0, j1): as colunas e as linhas de pixels da figura, como _colar as acha."""
    xmin, ymin, xmax, ymax = caixa
    sx0, sy0 = vista.para_tela(xmin, ymax)
    sx1, sy1 = vista.para_tela(xmax, ymin)
    return (int(np.ceil(sx0)), int(np.ceil(sx1)), int(np.ceil(sy0)), int(np.ceil(sy1)))


def _acima(img, vista, caixa, distancia):
    """A cor do pixel `distancia` linhas acima da borda de cima da figura, no meio dela."""
    i0, i1, j0, _j1 = _na_tela(vista, caixa)
    return tuple(int(v) for v in img[j0 - distancia, (i0 + i1) // 2])


def _dentro(img, vista, caixa):
    i0, i1, j0, j1 = _na_tela(vista, caixa)
    return img[j0:j1, i0:i1].copy()


# ---------------------------------------------------------------------------
# o desenho (previa_raster)
def test_a_cor_da_moldura_e_a_da_amostra_da_lista():
    assert pr.COR_DA_IMAGEM == CINZA


def test_sem_escolha_nenhuma_figura_ganha_moldura(desenho):
    img, vista, _ = _desenhar(desenho[1])
    for caixa in (CAIXA_A, CAIXA_B):
        assert _acima(img, vista, caixa, 1) == tuple(pr.FUNDO), caixa


def test_a_figura_marcada_ganha_a_moldura_cinza_azulada_e_so_ela(desenho):
    p = desenho[1]
    img, vista, _ = _desenhar(p, marcadas={_chave_da_figura(p, CAIXA_A)})
    assert _acima(img, vista, CAIXA_A, 1) == CINZA
    assert _acima(img, vista, CAIXA_A, 4) == CINZA, "a moldura tem 4 pixels"
    assert _acima(img, vista, CAIXA_A, 5) == tuple(pr.FUNDO), "e para ai"
    assert _acima(img, vista, CAIXA_B, 1) == tuple(pr.FUNDO), "a outra figura nao muda"


def test_a_figura_escolhida_na_lista_ganha_o_contorno_azul_por_fora(desenho):
    p = desenho[1]
    img, vista, indice = _desenhar(p, destaque={indice_de(p, CAIXA_A)})
    assert _acima(img, vista, CAIXA_A, 1) == CINZA, "a moldura, junto da figura"
    assert _acima(img, vista, CAIXA_A, 6) == tuple(pr.CONTORNO), "e o azul de selecao por fora"
    assert _acima(img, vista, CAIXA_A, 9) == tuple(pr.CONTORNO)
    assert _acima(img, vista, CAIXA_A, 10) == tuple(pr.FUNDO)
    assert _acima(img, vista, CAIXA_B, 1) == tuple(pr.FUNDO), "a outra figura nao muda"


def indice_de(p, caixa):
    """O id, no desenho, da figura que fica em `caixa` (o da linha dela na lista)."""
    return [u.chave for u in p.unidades].index(_chave_da_figura(p, caixa))


def test_a_moldura_nao_cobre_a_figura(desenho):
    p = desenho[1]
    sem, vista, _ = _desenhar(p)
    marcada, _v, _ = _desenhar(p, marcadas={_chave_da_figura(p, CAIXA_A)})
    escolhida, _v, _ = _desenhar(p, destaque={indice_de(p, CAIXA_A)})
    assert np.array_equal(_dentro(marcada, vista, CAIXA_A), _dentro(sem, vista, CAIXA_A))
    assert np.array_equal(_dentro(escolhida, vista, CAIXA_A), _dentro(sem, vista, CAIXA_A))


def test_a_linha_das_imagens_escolhida_destaca_todas_as_figuras(desenho):
    p = desenho[1]
    todas = {indice_de(p, CAIXA_A), indice_de(p, CAIXA_B)}
    img, vista, _ = _desenhar(p, destaque=todas)
    for caixa in (CAIXA_A, CAIXA_B):
        assert _acima(img, vista, caixa, 6) == tuple(pr.CONTORNO), caixa


def test_a_figura_marcada_e_escolhida_fica_com_o_contorno_azul(desenho):
    p = desenho[1]
    chave = _chave_da_figura(p, CAIXA_A)
    img, vista, _ = _desenhar(p, marcadas={chave}, destaque={indice_de(p, CAIXA_A)})
    assert _acima(img, vista, CAIXA_A, 1) == CINZA
    assert _acima(img, vista, CAIXA_A, 6) == tuple(pr.CONTORNO)


def test_a_moldura_some_do_lado_de_fora_sem_quebrar(desenho):
    # figura quase toda fora da tela: nada de excecao e nada pintado fora da imagem
    p = desenho[1]
    nomes = {u.chave for u in p.unidades if u.tem_desenho}
    indice = {u.chave: n for n, u in enumerate(p.unidades)}
    desenhos = pr.montar_desenhos(p, nomes, indice, marcadas={_chave_da_figura(p, CAIXA_A)},
                                  por_cor=True)
    vista = pr.Vista(1.0, 350.0, 230.0)              # so a ponta direita da figura aparece
    img, _ = pr.desenhar(desenhos, vista, 120, 90)
    assert img.shape == (90, 120, 3)


# ---------------------------------------------------------------------------
# o painel: a lista escolhe, o desenho mostra
@pytest.fixture
def painel(raiz, desenho):
    from conversor.gui_camadas import PainelCamadas
    p = PainelCamadas(raiz)
    p.definir_previa(desenho[1], dxf_pronto=desenho[0])
    raiz.update_idletasks()
    p.ver_tudo()
    yield p
    p.destroy()


def _moldura_no_painel(painel, caixa, distancia):
    i0, i1, j0, _j1 = _na_tela(painel.vista, caixa)
    return tuple(int(v) for v in painel.imagem[j0 - distancia, (i0 + i1) // 2])


def test_selecionar_a_linha_de_uma_imagem_destaca_so_ela_no_desenho(painel):
    p = painel.previa
    painel.selecionar(_chave_da_figura(p, CAIXA_B))
    assert _moldura_no_painel(painel, CAIXA_B, 6) == tuple(pr.CONTORNO)
    assert _moldura_no_painel(painel, CAIXA_A, 1) == tuple(pr.FUNDO)
    painel.selecionar(_chave_da_figura(p, CAIXA_A))
    assert _moldura_no_painel(painel, CAIXA_A, 6) == tuple(pr.CONTORNO)
    assert _moldura_no_painel(painel, CAIXA_B, 1) == tuple(pr.FUNDO), "o destaque troca de figura"


def test_selecionar_a_linha_das_imagens_destaca_todas(painel):
    painel.selecionar("Imagens")
    for caixa in (CAIXA_A, CAIXA_B):
        assert _moldura_no_painel(painel, caixa, 6) == tuple(pr.CONTORNO), caixa


def test_marcar_a_caixa_de_uma_imagem_poe_a_moldura_e_desmarcar_tira(painel):
    chave = _chave_da_figura(painel.previa, CAIXA_A)
    painel.alternar(chave)
    assert _moldura_no_painel(painel, CAIXA_A, 1) == CINZA
    assert _moldura_no_painel(painel, CAIXA_B, 1) == tuple(pr.FUNDO)
    painel.alternar(chave)
    assert _moldura_no_painel(painel, CAIXA_A, 1) == tuple(pr.FUNDO)


def test_marcar_a_linha_das_imagens_poe_a_moldura_nas_duas(painel):
    painel.alternar("Imagens")
    for caixa in (CAIXA_A, CAIXA_B):
        assert _moldura_no_painel(painel, caixa, 1) == CINZA, caixa
