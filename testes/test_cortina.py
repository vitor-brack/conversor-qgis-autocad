# -*- coding: utf-8 -*-
"""
A cortina (conversor/cortina.py): a foto da janela posta por cima dela enquanto o Tk a
rearruma, para ninguem ver os quadros pela metade.

Os roteiros rodam numa area de trabalho escondida (ver janela_escondida): a cortina so sobe
com a janela na tela.
"""
import pytest

from janela_escondida import rodar
from conversor import cortina

CORTINA = r'''
from conversor import cortina
_u = ctypes.windll.user32
_u.IsWindowVisible.argtypes = [ctypes.c_void_p]
_u.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
_u.GetWindow.restype = ctypes.c_void_p
erros = []
raiz.report_callback_exception = lambda tipo, valor, _tb: erros.append(repr(valor))


def visivel(hwnd):
    return bool(_u.IsWindowVisible(ctypes.c_void_p(hwnd)))


def saiu(c, segundos=3):
    return esperar(lambda: not c.de_pe, segundos)


d = {}
# a foto de uma janela de uma cor so e recusada (a cortina entende que a foto falhou): o fundo
# leva quadradinhos de cores diferentes
fundo = tk.Canvas(raiz, highlightthickness=0)
fundo.place(x=0, y=0, relwidth=1, relheight=1)
for i in range(20):
    for j in range(20):
        fundo.create_rectangle(i * 50, j * 37, i * 50 + 50, j * 37 + 37, width=0,
                               fill="#%02x%02x%02x" % (i * 12, j * 12, 128))
quadro = tk.Frame(raiz, width=300, height=120, bg="red")
assentar(0.3)

# a troca acontece por baixo da cortina, e ela sai sozinha quando a janela assenta
cortina.de_uma_vez(raiz, lambda: quadro.pack())
c = raiz._cortina
d["durante"] = dict(de_pe=c.de_pe, janelinha=visivel(c._janela.hwnd),
                    pintura=visivel(raiz.winfo_id()))
dono = _u.GetWindow(ctypes.c_void_p(c._janela.hwnd), 4)          # GW_OWNER
d["dona"] = dono == int(raiz.wm_frame(), 16)
d["saiu"] = saiu(c)
d["depois"] = dict(de_pe=c.de_pe, janelinha=visivel(c._janela.hwnd),
                   pintura=visivel(raiz.winfo_id()), foto=c._foto is None,
                   agendada=c._depois is not None, pendentes=len(c.pendentes),
                   quadro=quadro.winfo_ismapped())

# o que ia acontecer logo depois (antes_de_sair) acontece ainda coberto
vistos = []
cortina.de_uma_vez(raiz, lambda: cortina.antes_de_sair(raiz, lambda: vistos.append(c.de_pe)))
saiu(c)
d["pendente"] = vistos

# um segundo clique antes de assentar: roda na hora, debaixo da mesma cortina
rodou = []
cortina.de_uma_vez(raiz, lambda: rodou.append(1))
foto = c._foto
cortina.de_uma_vez(raiz, lambda: rodou.append(2))
d["reentrada"] = dict(rodou=rodou, mesma_foto=c._foto is foto, de_pe=c.de_pe)
saiu(c)

# a cortina so cresce: a janela que encolhe fica inteira na foto ate a troca
cortina.de_uma_vez(raiz, lambda: None)
antes = c._janela.rect
cortina.vai_mudar_a_janela(raiz, 200, 150, raiz.winfo_x(), raiz.winfo_y())
d["so_cresce"] = c._janela.rect == antes
saiu(c)

# a troca que falha nao deixa a cortina de pe
try:
    cortina.de_uma_vez(raiz, lambda: 1 / 0)
    d["erro_passou"] = False
except ZeroDivisionError:
    d["erro_passou"] = True
d["saiu_depois_do_erro"] = saiu(c) and visivel(raiz.winfo_id())

# um erro no meio da olhada tambem nao: a janela volta a se pintar
_tratar = cortina._tratar_os_eventos_da_janela


def quebrar(topo):
    cortina._tratar_os_eventos_da_janela = _tratar
    raise RuntimeError("erro de teste na olhada")


cortina.de_uma_vez(raiz, lambda: None)
cortina._tratar_os_eventos_da_janela = quebrar
d["saiu_depois_do_erro_na_olhada"] = saiu(c)
cortina._tratar_os_eventos_da_janela = _tratar
d["olhada"] = dict(pintura=visivel(raiz.winfo_id()), janelinha=visivel(c._janela.hwnd))

# a janela que nao para de mudar: a cortina sai no limite
largura = [100]


def mexer():
    largura[0] = 100 + (largura[0] + 7) % 200
    quadro.configure(width=largura[0])
    raiz.after(5, mexer)


inicio = time.perf_counter()
cortina.de_uma_vez(raiz, mexer)
saiu(c, 5)
d["limite"] = dict(ms=(time.perf_counter() - inicio) * 1000, de_pe=c.de_pe)
for ident in raiz.tk.splitlist(raiz.tk.call("after", "info")):
    raiz.after_cancel(ident)
assentar(0.2)

# antes de maximizar, a cortina ja cobre a area de trabalho do monitor: com a pintura
# desligada, a parte nova da janela maximizada nao tem nada pintado
cortina.de_uma_vez(raiz, lambda: None)
cortina.vai_maximizar(raiz)
d["maximizar"] = dict(rect=list(c._janela.rect), tela=[raiz.winfo_screenwidth(),
                                                     raiz.winfo_screenheight()])
saiu(c)

# com uma janela de escolher arquivo aberta (o Windows desliga a janela do programa), a
# cortina nao sobe: ela ficaria por cima da janela de escolha, comendo os cliques
_u.EnableWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
moldura = ctypes.c_void_p(int(raiz.wm_frame(), 16))
_u.EnableWindow(moldura, 0)
feito = []
cortina.de_uma_vez(raiz, lambda: feito.append(1))
d["desligada"] = dict(rodou=feito, de_pe=c.de_pe)
_u.EnableWindow(moldura, 1)
saiu(c)

# janela escondida: sem cortina, a troca so acontece
escondida = tk.Toplevel(raiz)
escondida.withdraw()
feito = []
cortina.de_uma_vez(escondida, lambda: feito.append(1))
d["escondida"] = dict(rodou=feito, de_pe=escondida._cortina.de_pe)
escondida.destroy()

# a janela fechada com a cortina de pe: nada fica agendado nem aberto
outra = tk.Toplevel(raiz)
outra.geometry("300x200+40+40")
listras = tk.Canvas(outra, highlightthickness=0)
listras.place(x=0, y=0, relwidth=1, relheight=1)
for i in range(30):
    listras.create_rectangle(i * 10, 0, i * 10 + 10, 200, width=0,
                             fill="#%02x%02x%02x" % (i * 8, 64, 200 - i * 6))
assentar(0.3)
cortina.de_uma_vez(outra, lambda: tk.Label(outra, text="x").pack())
co = outra._cortina
d["outra_subiu"] = co.de_pe
outra.destroy()
assentar(0.3)
d["fechada"] = dict(de_pe=co.de_pe, agendada=co._depois is not None, janelinha=co._janela)
d["erros"] = [e for e in erros if "erro de teste" not in e]
resultado(**d)
'''


@pytest.fixture(scope="module")
def r():
    return rodar(CORTINA)


def test_a_cortina_cobre_a_troca_e_sai_sozinha(r):
    assert r["durante"] == dict(de_pe=True, janelinha=True, pintura=False)
    assert r["saiu"]
    assert r["depois"] == dict(de_pe=False, janelinha=False, pintura=True, foto=True,
                               agendada=False, pendentes=0, quadro=True)


def test_a_janelinha_e_da_janela_do_programa(r):
    # dona: fica sempre por cima dela, some junto e nao aparece na barra de tarefas
    assert r["dona"]


def test_o_que_ia_acontecer_logo_depois_acontece_ainda_coberto(r):
    assert r["pendente"] == [True]


def test_um_segundo_clique_roda_debaixo_da_mesma_cortina(r):
    assert r["reentrada"] == dict(rodou=[1, 2], mesma_foto=True, de_pe=True)


def test_a_cortina_nao_encolhe_antes_da_troca(r):
    assert r["so_cresce"]


def test_a_troca_que_falha_nao_deixa_a_cortina_de_pe(r):
    assert r["erro_passou"]
    assert r["saiu_depois_do_erro"]


def test_um_erro_no_meio_da_olhada_nao_deixa_a_janela_sem_pintar(r):
    assert r["saiu_depois_do_erro_na_olhada"]
    assert r["olhada"] == dict(pintura=True, janelinha=False)


def test_a_janela_que_nao_para_de_mudar_sai_no_limite(r):
    assert not r["limite"]["de_pe"]
    assert r["limite"]["ms"] < cortina.LIMITE + 400


def test_antes_de_maximizar_a_cortina_cobre_a_tela(r):
    x, y, largura, altura = r["maximizar"]["rect"]
    tela_l, tela_a = r["maximizar"]["tela"]
    assert x <= 0 and y <= 0
    assert largura >= tela_l and altura >= tela_a * 0.9      # a barra de tarefas fica de fora


def test_com_uma_janela_de_escolha_aberta_a_cortina_nao_sobe(r):
    assert r["desligada"] == dict(rodou=[1], de_pe=False)


def test_sem_a_janela_na_tela_a_troca_so_acontece(r):
    assert r["escondida"] == dict(rodou=[1], de_pe=False)


def test_fechar_a_janela_com_a_cortina_de_pe_nao_deixa_nada(r):
    assert r["outra_subiu"]
    assert r["fechada"] == dict(de_pe=False, agendada=False, janelinha=None)
    assert r["erros"] == []


def test_fora_do_windows_a_troca_so_acontece(monkeypatch):
    monkeypatch.setattr(cortina.sys, "platform", "linux")
    feito = []
    cortina.de_uma_vez(object(), lambda: feito.append(1))       # nem olha o widget
    cortina.antes_de_sair(object(), lambda: feito.append(2))
    cortina.vai_mudar_a_janela(object(), 1, 1, 0, 0)
    cortina.janela_mudou(object())
    assert feito == [1]
