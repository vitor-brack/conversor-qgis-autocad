# -*- coding: utf-8 -*-
"""
O painel de camadas se arruma no espaco que tem.

Largo (a tela de 1366 x 768 ja da isso), a lista fica a esquerda e o desenho a direita, os
dois com a altura toda: antes, um embaixo do outro, o desenho ficava sem altura e sumia
embaixo da janela. Estreito, o desenho vai para baixo da lista, e a lista encolhe para o
desenho ter pelo menos DESENHO_MINIMO de altura. Se nem assim cabe (o zoom de 125% numa tela
pequena), so a lista aparece; os botoes "Ver tudo" e "Ampliar desenho" ficam na linha do
titulo, sempre a vista, e o ampliado mostra o desenho.

O painel fica num espaco de tamanho fixo (place), como em test_gui_camadas.painel_na_janela:
a janela escondida dos testes nunca aparece, e o Windows nao aplica a ela o tamanho pedido.
"""
import os

import pytest

import gerar_camadas
from conversor import previa


@pytest.fixture(scope="module")
def desenho(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("responsivo")
    dxf, _ = gerar_camadas.gerar(str(pasta / "d"))
    return dxf, previa.ler(dxf)


@pytest.fixture
def painel_em(raiz, desenho):
    """Cria um painel com o desenho num espaco de `largura` x `altura` pixels."""
    from conversor.gui_camadas import PainelCamadas
    criados = []

    def criar(largura, altura):
        p = PainelCamadas(raiz)
        p.place(x=0, y=0, width=largura, height=altura)
        p.definir_previa(desenho[1], dxf_pronto=desenho[0])
        raiz.update()
        criados.append(p)
        return p
    yield criar
    for p in criados:
        p.destroy()


def na_janela(widget):
    return bool(widget.winfo_manager())


def px(painel, n):
    return painel._t.px(n)


def y_no_painel(widget, painel):
    """A altura em que o widget comeca, contada do alto do painel."""
    y = 0
    while widget is not painel:
        y += widget.winfo_y()
        widget = widget.master
    return y


def ttk_altura_de_uma_linha(rotulo):
    """A altura de uma linha de texto no estilo do rotulo."""
    from tkinter import font, ttk
    nome = ttk.Style(rotulo).lookup(str(rotulo.cget("style")) or rotulo.winfo_class(), "font")
    return font.nametofont(nome or "TkDefaultFont", root=rotulo).metrics("linespace")


def test_largo_a_lista_e_o_desenho_ficam_lado_a_lado(painel_em):
    p = painel_em(1100, 700)
    lista, desenho = p._lado_da_lista, p._lado_do_desenho
    assert p.lado_a_lado
    assert desenho.winfo_x() >= lista.winfo_x() + lista.winfo_width(), "o desenho a direita"
    # os dois com a altura toda do painel (menos o titulo e as margens)
    assert p.tela.winfo_height() > 500, p.tela.winfo_height()
    assert p.arvore.winfo_height() > 300, p.arvore.winfo_height()


def test_lado_a_lado_a_lista_tem_largura_para_as_tres_colunas(painel_em):
    from conversor.gui_camadas import LARGURA_DA_LISTA
    p = painel_em(900, 700)
    assert p.lado_a_lado
    assert p.arvore.winfo_width() >= px(p, LARGURA_DA_LISTA) - px(p, 30)


def test_estreito_o_desenho_vai_para_baixo_da_lista(painel_em):
    from conversor.gui_camadas import DESENHO_MINIMO
    p = painel_em(620, 900)
    lista, desenho = p._lado_da_lista, p._lado_do_desenho
    assert not p.lado_a_lado and na_janela(desenho)
    assert desenho.winfo_y() >= lista.winfo_y() + lista.winfo_height(), "o desenho embaixo"
    assert p.tela.winfo_height() >= px(p, DESENHO_MINIMO)


def test_um_embaixo_do_outro_a_lista_encolhe_para_o_desenho_caber(painel_em):
    from conversor.gui_camadas import DESENHO_MINIMO, LINHAS_DA_LISTA
    alto = painel_em(620, 900)
    baixo = painel_em(620, 780)
    assert na_janela(baixo._lado_do_desenho)
    linhas_alto, linhas_baixo = (int(p.arvore.cget("height")) for p in (alto, baixo))
    assert LINHAS_DA_LISTA[0] <= linhas_baixo < linhas_alto, (linhas_baixo, linhas_alto)
    assert baixo.tela.winfo_height() >= px(baixo, DESENHO_MINIMO), "o desenho nao some"


def test_sem_altura_para_o_desenho_fica_a_lista_e_o_botao_amplia(painel_em, raiz):
    p = painel_em(620, 520)
    assert not na_janela(p._lado_do_desenho), "a lista e o desenho nao cabem juntos"
    assert na_janela(p.arvore) and p.arvore.winfo_height() > 3 * p._altura_da_linha
    assert na_janela(p.botao_ampliar) and na_janela(p.botao_ampliar.master), \
        "o botao do desenho fica na linha do titulo, a vista"
    p.botao_ampliar.invoke()
    raiz.update()
    assert na_janela(p._lado_do_desenho) and p.tela.winfo_height() > 200
    p.botao_ampliar.invoke()
    raiz.update()
    assert not na_janela(p._lado_do_desenho), "voltando ao normal, so a lista de novo"


def test_as_ferramentas_do_desenho_so_aparecem_com_o_desenho(raiz, desenho):
    from conversor.gui_camadas import PainelCamadas
    p = PainelCamadas(raiz)
    try:
        assert not na_janela(p.botao_ampliar.master), "sem desenho, nada para ver ou ampliar"
        p.definir_previa(desenho[1], dxf_pronto=desenho[0])
        assert na_janela(p.botao_ampliar.master)
        p.limpar()
        assert not na_janela(p.botao_ampliar.master)
    finally:
        p.destroy()


def test_so_a_lista_ainda_mostra_tres_camadas(painel_em):
    """O zoom de 125% numa tela de 1366 x 768 deixa ao painel uns 620 x 445 pontos (de 100%;
    medido no print da janela inteira, com o nome do programa fora de cima): so a lista cabe,
    e ela tem de mostrar pelo menos 3 camadas. Antes ficava so o titulo das colunas: o espaco
    ia para o nome do programa e para a reserva das frases de baixo (feita para o desenho
    embaixo nao pular, e ali nao ha desenho)."""
    from conversor.gui_camadas import LINHAS_DA_LISTA
    p = painel_em(620, 445)
    assert not na_janela(p._lado_do_desenho)
    assert na_janela(p.botao_ampliar)
    # sem o desenho na tela, nao ha vista para ver: cinza, mas no lugar (sair mudaria a
    # altura do titulo com o modo, e o modo e escolhido pela altura: ia e voltava)
    assert na_janela(p.botao_ver_tudo) and p.botao_ver_tudo.instate(["disabled"])
    # o titulo das colunas mais 3 linhas (o titulo e mais baixo que uma linha)
    assert p.arvore.winfo_height() >= (1 + LINHAS_DA_LISTA[0]) * p._altura_da_linha, \
        (p.arvore.winfo_height(), p._altura_da_linha)


def test_com_o_desenho_o_ver_tudo_volta(painel_em):
    for largura, altura in ((1100, 700), (620, 900)):
        p = painel_em(largura, altura)
        assert na_janela(p._lado_do_desenho) and na_janela(p.botao_ver_tudo), (largura, altura)
        assert not p.botao_ver_tudo.instate(["disabled"]), (largura, altura)


def test_ampliado_a_frase_fica_logo_acima_do_desenho(painel_em, raiz):
    """Ampliado, a lista sai e a frase do que vai para a conversao fica em cima do desenho.
    Entre os dois cabe uma linha do detalhe (aparece ao clicar no desenho), nao a reserva de
    duas linhas de cada (sobrava uma faixa vazia)."""
    p = painel_em(1100, 700)
    p.marcar_todas()                 # a frase fica de uma linha so ("... camadas inteiras.")
    p.ampliar(True)
    raiz.update()
    try:
        assert p.ampliado and na_janela(p.botao_ver_tudo)
        resumo = p._rotulos_de_texto[0]
        uma_linha = ttk_altura_de_uma_linha(resumo)
        assert resumo.winfo_height() < 1.5 * uma_linha, "a frase de teste tem uma linha so"
        # winfo_rooty do desenho da 0 com a janela escondida: soma as posicoes ate o painel
        vao = y_no_painel(p.tela, p) - (y_no_painel(resumo, p) + resumo.winfo_height())
        assert 0 < vao <= 2 * uma_linha + px(p, 16), vao
    finally:
        p.ampliar(False)
        raiz.update()


# ---------------------------------------------------------------------------
# a escolha do modo nao pode ir e voltar: cada troca muda o tamanho das partes, e um painel
# que troca de "lista" para "pilha" e de volta sem parar trava a janela (o Tk nunca fica
# parado). Roda num processo separado, com limite de tempo, varrendo as alturas subindo e
# descendo (a janela crescendo e encolhendo).
VARREDURA = r'''
import os, sys, tempfile
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, os.path.join(sys.argv[1], "testes"))
import tkinter as tk
import gerar_camadas
from conversor import previa
from conversor.gui_camadas import PainelCamadas
try:
    r = tk.Tk()
except tk.TclError as erro:
    print("SEM TK", erro, flush=True)
    sys.exit(0)
r.withdraw()
dxf, _ = gerar_camadas.gerar(os.path.join(tempfile.mkdtemp(prefix="varredura_"), "d"))
pv = previa.ler(dxf)
p = PainelCamadas(r)
p.place(x=0, y=0, width=620, height=600)
p.definir_previa(pv, dxf_pronto=dxf)
r.update()
for largura in (620, 700):
    for altura in list(range(400, 1101, 5)) + list(range(1100, 399, -5)):
        p.place_configure(width=largura, height=altura)
        r.update()
        modo = p._modo
        r.update()
        r.update()
        if p._modo != modo:
            print("TROCOU", largura, altura, modo, p._modo, flush=True)
    print("largura", largura, "ok", flush=True)
print("fim", flush=True)
'''


def test_o_modo_nao_vai_e_volta_em_nenhuma_altura():
    import subprocess
    import sys
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    try:
        feito = subprocess.run([sys.executable, "-X", "utf8", "-c", VARREDURA, raiz],
                               cwd=raiz, capture_output=True, text=True, encoding="utf-8",
                               timeout=120)
    except subprocess.TimeoutExpired as erro:
        saida = erro.stdout.decode("utf-8", "replace") if isinstance(erro.stdout, bytes) \
            else (erro.stdout or "")
        pytest.fail("o painel travou trocando de modo. Até onde foi: %r"
                    % saida.strip().splitlines()[-3:])
    if "SEM TK" in feito.stdout:
        pytest.skip(feito.stdout.strip())
    assert feito.returncode == 0, feito.stderr[-3000:]
    assert "TROCOU" not in feito.stdout, feito.stdout
    assert "fim" in feito.stdout, (feito.stdout, feito.stderr[-3000:])
