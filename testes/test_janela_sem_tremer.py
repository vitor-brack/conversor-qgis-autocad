# -*- coding: utf-8 -*-
"""
A coluna dos passos nao treme quando a janela muda.

Ao marcar "Escolher as camadas", o desenho entra ao lado e a coluna dos passos estreita. Ela
ia e voltava por um segundo e meio: primeiro espremida na janela ainda estreita, depois
crescendo, e a barra de rolagem dela aparecia e sumia quatro vezes, cada vez mudando a
largura da coluna em uns 18 pixels (o texto quebrava de novo, a altura mudava, a barra
voltava). Agora a coluna vai direto para a largura final, e a barra so aparece quando o
conteudo nao cabe de verdade, sem mexer na largura de nada.

So da para ver isso com a janela aberta (o Tk so posiciona o conteudo da coluna que rola
quando a desenha): os roteiros rodam numa area de trabalho escondida (ver janela_escondida).
"""
import pytest

from janela_escondida import rodar

COLUNA = r'''
from tkinter import ttk
from conversor.componentes import Rolagem, quebrar

r = Rolagem(raiz)
for i in range(6):
    rotulo = ttk.Label(r.dentro, text="Uma frase comprida que quebra em varias linhas. " * 6)
    rotulo.grid(row=i, column=0, sticky="we", pady=(0, 8))
    quebrar(rotulo)
r.dentro.columnconfigure(0, weight=1)


def medir():
    return dict(rola=r.rola, largura=r.dentro.winfo_width(), pede=r.winfo_reqwidth(),
                barra_visivel=bool(r.barra.winfo_ismapped()),
                barra_x=r.barra.winfo_rootx(), direita=r.winfo_rootx() + r.winfo_width())


r.place(x=0, y=0, width=420, height=2000)
assentar()
cabe = medir()
r.place_configure(height=120)
assentar()
nao_cabe = medir()
r.rolar(-120)
raiz.update()
rolou = r.tela.canvasy(0)
r.place_configure(height=2000)
assentar()
resultado(cabe=cabe, nao_cabe=nao_cabe, rolou=rolou, cabe_de_novo=medir())
'''

ABA = r'''
import gerar_camadas
from conversor import gui

dxf, _ = gerar_camadas.gerar(os.path.join(tempfile.mkdtemp(prefix="sem_tremer_"), "d"))


class AppFalso:
    def __init__(self):
        self.cfg = dict(config.PADROES)

    def registrar(self, _texto):
        pass

    def executar(self, _botao, _tarefa):
        pass


def nova_aba(desenho):
    a = gui.AbaCadParaQgis(raiz, AppFalso())
    a.place(x=0, y=0, width=840, height=700)
    if desenho:
        a.entrada.insert(0, desenho)
    assentar()
    return a


def gravar(a):
    """Cada largura nova do conteudo da coluna dos passos e cada vez que a barra aparece."""
    larguras, barra = [], []

    def ao_mudar(evento):
        if not larguras or larguras[-1] != evento.width:
            larguras.append(evento.width)
    a.rolagem.dentro.bind("<Configure>", ao_mudar, add="+")
    a.rolagem.barra.bind("<Map>", lambda _e: barra.append(1), add="+")
    return larguras, barra


def pronto(a):
    return esperar(lambda: a.painel.estado == "pronto")


# abrir o painel: a janela alarga logo depois (o Windows), como no programa
a = nova_aba(dxf)
antes = a.rolagem.dentro.winfo_width()
larguras, barra = gravar(a)
a.escolher_camadas.set(True)
a._alternar_camadas()
raiz.update_idletasks()
a.place_configure(width=1400)
ok = pronto(a)
assentar(0.8)
abrir = dict(antes=antes, larguras=list(larguras), barra=len(barra), pronto=ok)

# fechar: a janela volta ao tamanho de antes
larguras, barra = gravar(a)
a.escolher_camadas.set(False)
a._alternar_camadas()
raiz.update_idletasks()
a.place_configure(width=840)
assentar(0.8)
fechar = dict(larguras=list(larguras), barra=len(barra))
a.destroy()

# o painel abre sem desenho; o desenho chega depois
b = nova_aba(None)
b.escolher_camadas.set(True)
b._alternar_camadas()
b.place_configure(width=1400)
assentar(0.8)
estado = b.painel.estado
larguras, barra = gravar(b)
desenhos = []
_renderizar = b.painel._renderizar


def contar():
    desenhos.append(list(b.painel.tamanho()))
    _renderizar()


b.painel._renderizar = contar
b.entrada.insert(0, dxf)
b._atualizar_painel()
ok = pronto(b)
assentar(0.8)
depois = dict(estado_antes=estado, larguras=list(larguras), barra=len(barra), pronto=ok,
              desenhos=desenhos, tamanho_final=list(b.painel.tamanho()))
resultado(abrir=abrir, fechar=fechar, depois=depois)
'''


ESCONDER = r'''
from tkinter import ttk
import gerar_camadas
from conversor import gui

dxf, _ = gerar_camadas.gerar(os.path.join(tempfile.mkdtemp(prefix="esconder_"), "d"))


class AppFalso:
    def __init__(self):
        self.cfg = dict(config.PADROES)

    def registrar(self, _texto):
        pass

    def executar(self, _botao, _tarefa):
        pass


# baixa: os passos nao cabem e a barra aparece (como a 125% numa tela de 1366 x 768)
abas = ttk.Notebook(raiz)
abas.place(x=0, y=0, width=1300, height=420)
cad, qgis = gui.AbaCadParaQgis(abas, AppFalso()), gui.AbaQgisParaCad(abas, AppFalso())
abas.add(cad, text="cad")
abas.add(qgis, text="qgis")
assentar()


def barra():
    return bool(cad.rolagem.barra.winfo_ismapped())


d = dict(inicio=barra())
abas.select(qgis)
assentar()
d["na_outra_aba"] = barra()
abas.select(cad)
assentar()
d["de_volta"] = barra()
cad.entrada.insert(0, dxf)
cad.escolher_camadas.set(True)
cad._alternar_camadas()
esperar(lambda: cad.painel.estado == "pronto")
assentar()
d["com_o_painel"] = barra()
cad.painel.ampliar(True)
assentar()
d["ampliado"] = barra()
cad.painel.ampliar(False)
assentar()
d["fim_do_ampliado"] = barra()
resultado(**d)
'''


@pytest.fixture(scope="module")
def coluna():
    return rodar(COLUNA)


@pytest.fixture(scope="module")
def esconder():
    return rodar(ESCONDER)


@pytest.fixture(scope="module")
def aba():
    return rodar(ABA)


# ---------------------------------------------------------------- a coluna que rola
def test_a_barra_aparece_so_quando_o_conteudo_nao_cabe(coluna):
    assert not coluna["cabe"]["rola"] and not coluna["cabe"]["barra_visivel"]
    assert coluna["nao_cabe"]["rola"] and coluna["nao_cabe"]["barra_visivel"]
    assert not coluna["cabe_de_novo"]["rola"]
    assert not coluna["cabe_de_novo"]["barra_visivel"]


def test_a_barra_nao_muda_a_largura_da_coluna(coluna):
    # nem do conteudo (o texto quebraria de novo), nem do que a coluna pede a grade em
    # que esta (a grade daria outra largura a coluna)
    assert coluna["nao_cabe"]["largura"] == coluna["cabe"]["largura"]
    assert coluna["nao_cabe"]["pede"] == coluna["cabe"]["pede"]


def test_a_barra_fica_a_direita_sem_cobrir_o_conteudo(coluna):
    assert coluna["nao_cabe"]["barra_x"] >= coluna["nao_cabe"]["direita"]


def test_a_coluna_rola_com_a_roda_do_mouse_quando_nao_cabe(coluna):
    assert coluna["rolou"] > 0


def test_a_barra_some_com_a_coluna_na_outra_aba_e_no_ampliado(esconder):
    # a barra e filha da janela (fica fora da coluna): tem de sair junto com a coluna
    assert esconder["inicio"], "a coluna nao cabe: a barra aparece"
    assert not esconder["na_outra_aba"], "a barra ficou na outra aba"
    assert esconder["de_volta"]
    assert esconder["com_o_painel"]
    assert not esconder["ampliado"], "a barra ficou por cima do desenho ampliado"
    assert esconder["fim_do_ampliado"]


# ---------------------------------------------------------------- a aba com o painel
def test_abrir_o_painel_estreita_os_passos_de_uma_vez(aba):
    abrir = aba["abrir"]
    assert abrir["pronto"]
    assert len(abrir["larguras"]) == 1, "a coluna passou por %s até parar" % abrir["larguras"]
    assert abrir["larguras"][0] < abrir["antes"]
    assert abrir["barra"] == 0, "a barra piscou %d vez(es); tudo cabe" % abrir["barra"]


def test_fechar_o_painel_alarga_os_passos_de_uma_vez(aba):
    fechar = aba["fechar"]
    assert len(fechar["larguras"]) == 1, "a coluna passou por %s até parar" % fechar["larguras"]
    assert fechar["barra"] == 0, "a barra piscou %d vez(es); tudo cabe" % fechar["barra"]


def test_o_desenho_que_chega_depois_nao_mexe_nos_passos(aba):
    depois = aba["depois"]
    assert depois["estado_antes"] == "vazio" and depois["pronto"]
    assert depois["larguras"] == [], "a lista e o desenho empurraram os passos: %s" \
        % depois["larguras"]
    assert depois["barra"] == 0


def test_o_desenho_que_chega_aparece_uma_vez_no_tamanho_final(aba):
    # cada desenho leva uns 70 ms (a janela para) e, em outro tamanho, o mapa pulava de
    # lugar: eram tres, em 600 ms, enquanto a lista se arrumava
    depois = aba["depois"]
    assert depois["desenhos"] == [depois["tamanho_final"]], depois["desenhos"]


# ---------------------------------------------------------------- o zoom da roda
class _Evento:
    def __init__(self, **campos):
        self.__dict__.update(campos)


def test_o_zoom_da_roda_nao_se_perde_quando_a_tela_so_muda_de_lugar(raiz, tmp_path):
    import time

    import gerar_camadas
    from conversor import previa
    from conversor.gui_camadas import PainelCamadas
    dxf, _ = gerar_camadas.gerar(str(tmp_path / "d"))
    p = PainelCamadas(raiz)
    try:
        p.place(x=0, y=0, width=1100, height=700)
        p.definir_previa(previa.ler(dxf), dxf_pronto=dxf)
        raiz.update()
        desenhos = []
        _renderizar = p._renderizar
        p._renderizar = lambda: (desenhos.append(1), _renderizar())
        largura, altura = p.tamanho()
        p._roda(_Evento(delta=120, x=largura // 2, y=altura // 2))
        # a tela anda sem mudar de tamanho (a lista ao lado se arrumando, por exemplo)
        p._ao_redimensionar(_Evento(width=largura, height=altura))
        fim = time.time() + 1.0
        while time.time() < fim:
            raiz.update()
            time.sleep(0.01)
        assert desenhos == [1], "o zoom não foi desenhado"
    finally:
        p.destroy()


def test_fechar_o_painel_e_sair_logo_nao_deixa_nada_agendado(raiz):
    """Fechando o painel, os passos esperam a janela estreitar para crescer (com um limite
    de tempo). Se a aba sai antes, essa espera nao pode ficar agendada ("invalid command
    name ..._passos_voltam")."""
    from conversor import gui
    a = gui.AbaCadParaQgis(raiz, AppFalso())
    try:
        a.place(x=0, y=0, width=840, height=700)
        raiz.update()
        a.escolher_camadas.set(True)
        a._alternar_camadas()
        raiz.update()
        a.escolher_camadas.set(False)
        a._alternar_camadas()
    finally:
        a.destroy()
    agendados = [str(raiz.tk.call("after", "info", id_)[0])
                 for id_ in raiz.tk.call("after", "info")]
    assert not [s for s in agendados if "_passos_voltam" in s], agendados


class AppFalso:
    def __init__(self):
        from conversor import config
        self.cfg = dict(config.PADROES)

    def registrar(self, _texto):
        pass

    def executar(self, _botao, _tarefa):
        pass
