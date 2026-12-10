# -*- coding: utf-8 -*-
"""A ordem das camadas de linha: o mesmo resultado de sempre, sem estourar a memoria.

Um desenho real de 3 MB (um mapa regional com UM ponto perdido a 6 milhoes de metros do resto)
levou esta funcao a 46 GB de memoria e travou o computador: o ponto perdido esticava a grade,
quase tudo caia numa celula so e o conjunto de pares ja comparados crescia com o quadrado."""
import random
import time
import tracemalloc

import pytest

from conversor import convert
from ordem_de_referencia import ordem_de_referencia

VERMELHO, AZUL, VERDE = "255,0,0", "0,0,255", "0,255,0"


def montar(*camadas):
    """camadas: (nome, cor, [(x1, y1, x2, y2, posicao_no_desenho), ...]) -> (grupos, posicoes)."""
    grupos, posicoes = {}, {}
    for nome, cor, segmentos in camadas:
        feicoes = []
        for x1, y1, x2, y2, pos in segmentos:
            f = {"geometry": {"type": "LineString", "coordinates": [(x1, y1), (x2, y2)]},
                 "properties": {convert.CAMPO_COR: cor}}
            posicoes[id(f)] = pos
            feicoes.append(f)
        grupos[(nome, "LineString", "LineString")] = feicoes
    return grupos, posicoes


def chave(nome):
    return (nome, "LineString", "LineString")


# ---------------------------------------------------------------------------
# O resultado nao muda
# ---------------------------------------------------------------------------
def test_a_camada_desenhada_depois_fica_por_cima():
    grupos, posicoes = montar(("a", VERMELHO, [(0, 0, 10, 0, 1)]),
                              ("b", AZUL, [(0, 0, 10, 0, 2)]))
    assert convert._ordem_das_linhas(grupos, posicoes) == {chave("b"): 0, chave("a"): 1}


def instancia_aleatoria(semente, com_ponto_perdido=False):
    """Linhas numa grade de inteiros: sobrepoem-se de verdade (colineares, de cores e camadas
    diferentes), inclusive trechos longos que atravessam muitas celulas."""
    azar = random.Random(semente)
    camadas, pos = [], 0
    for numero in range(azar.randint(3, 6)):
        segmentos = []
        for _ in range(azar.randint(8, 30)):
            x, y = azar.randint(0, 60), azar.randint(0, 60)
            dx, dy = azar.choice([(azar.randint(1, 60), 0), (0, azar.randint(1, 60)),
                                  (azar.randint(1, 20), azar.randint(1, 20))])
            pos += 1
            segmentos.append((x, y, x + dx, y + dy, pos))
        if com_ponto_perdido and numero == 0:
            pos += 1
            segmentos.append((5_000_000, 9_000_000, 5_000_040, 9_000_000, pos))
        camadas.append(("c%d" % numero, azar.choice([VERMELHO, AZUL, VERDE]), segmentos))
    azar.shuffle(camadas)
    return montar(*camadas)


@pytest.mark.parametrize("semente", range(150))
def test_da_a_mesma_ordem_que_a_funcao_antiga_em_desenhos_normais(semente):
    grupos, posicoes = instancia_aleatoria(semente)
    assert convert._ordem_das_linhas(grupos, posicoes) == ordem_de_referencia(grupos, posicoes)


@pytest.mark.parametrize("semente", range(60))
def test_da_a_mesma_ordem_tambem_com_um_ponto_perdido_longe(semente):
    grupos, posicoes = instancia_aleatoria(semente, com_ponto_perdido=True)
    assert convert._ordem_das_linhas(grupos, posicoes) == ordem_de_referencia(grupos, posicoes)


# ---------------------------------------------------------------------------
# A memoria e o tempo ficam sob controle
# ---------------------------------------------------------------------------
def celula_lotada(por_camada=400):
    """Muitas linhas pequenas, de duas camadas, no mesmo cantinho: todas na mesma celula."""
    azar = random.Random(7)

    def cantinho(pos0):
        return [(azar.random(), azar.random(), azar.random(), azar.random(), pos0 + k)
                for k in range(por_camada)]

    return montar(("a", VERMELHO, [(0, 0, 1000, 0, 0)] + cantinho(1)),     # a comprida abre a grade
                  ("b", AZUL, cantinho(10_000)))


def pico_de_memoria(funcao):
    tracemalloc.start()
    try:
        funcao()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def test_celula_lotada_nao_guarda_os_pares_comparados_na_memoria():
    grupos, posicoes = celula_lotada()
    pico = pico_de_memoria(lambda: convert._ordem_das_linhas(grupos, posicoes))
    assert pico < 8 * 1024 * 1024, "pico de %.1f MB" % (pico / 1048576)


def test_um_ponto_perdido_longe_nao_estica_a_grade_a_ponto_de_juntar_tudo_numa_celula():
    azar = random.Random(11)

    def espalhado(pos0, n=900):
        return [(x, y, x + azar.random() * 2, y + azar.random() * 2, pos0 + k)
                for k, (x, y) in enumerate((azar.random() * 100, azar.random() * 100)
                                           for _ in range(n))]

    grupos, posicoes = montar(("a", VERMELHO, espalhado(1) + [(1e7, 1e7, 1e7 + 1, 1e7, 5000)]),
                              ("b", AZUL, espalhado(10_000)))
    inicio = time.monotonic()
    pico = pico_de_memoria(lambda: convert._ordem_das_linhas(grupos, posicoes))
    assert pico < 10 * 1024 * 1024, "pico de %.1f MB" % (pico / 1048576)
    assert time.monotonic() - inicio < 20


def test_linhas_diagonais_compridas_nao_enchem_a_grade_de_busca():
    """A grade guarda cada trecho em todas as celulas da caixa dele, e uma diagonal comprida
    enche a caixa inteira. Muitas delas, e a propria grade estouraria a memoria antes de
    qualquer comparacao: o limite tem de valer enquanto ela e montada."""
    diagonais = [(0, k, 1000, 1000 + k, k) for k in range(8)]
    grupos, posicoes = montar(("a", VERMELHO, diagonais),
                              ("b", AZUL, [(x, y, x2, y2, p + 100) for x, y, x2, y2, p in diagonais]))
    avisos = []
    resultado = []
    pico = pico_de_memoria(lambda: resultado.append(convert._ordem_das_linhas(
        grupos, posicoes, entradas_max=100_000, avisar=avisos.append)))
    assert resultado[0] == {chave("a"): 0, chave("b"): 1}
    assert len(avisos) == 1 and "denso" in avisos[0]
    assert pico < 2 * 1024 * 1024, "pico de %.1f MB" % (pico / 1048576)


def test_trabalho_demais_devolve_a_ordem_alfabetica_em_vez_de_travar():
    """O orcamento e o limite de seguranca: passou dele, as camadas ficam como estavam antes de
    existir esta ordem (alfabetica), e a conversao segue."""
    grupos, posicoes = montar(("a", VERMELHO, [(0, 0, 10, 0, 1)]),
                              ("b", AZUL, [(0, 0, 10, 0, 2)]))
    avisos = []
    assert convert._ordem_das_linhas(grupos, posicoes, orcamento=0, avisar=avisos.append) == {
        chave("a"): 0, chave("b"): 1}
    assert len(avisos) == 1 and "ordem" in avisos[0]
    # e com o orcamento normal o resultado e o de sempre, sem aviso nenhum
    avisos.clear()
    assert convert._ordem_das_linhas(grupos, posicoes, avisar=avisos.append) == {
        chave("b"): 0, chave("a"): 1}
    assert avisos == []
