# -*- coding: utf-8 -*-
"""
Letra nitida com o zoom do Windows (125%, 150%).

Sem avisar o Windows, o programa desenha a janela como se a tela fosse de 100% e o Windows
estica a imagem: tudo fica do tamanho certo, mas borrado. Avisado ("o programa sabe o tamanho
dos pontos da tela"), o Tk recebe o tamanho de verdade e o tema aumenta letras, botoes e
imagens na mesma proporcao (tema.px), sem borrar. O aviso e o de "a tela toda", e nao o "por
monitor": o Tk 8.6 nao se redesenha quando a janela passa para um monitor de outro zoom, entao
la o Windows ainda estica (como antes), e na tela principal fica nitido.
"""
import os
import subprocess
import sys

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_o_programa_avisa_o_windows_antes_de_abrir_a_janela(monkeypatch):
    from conversor import gui
    ordem = []

    class JanelaFalsa:
        def __init__(self):
            ordem.append("janela")

        def mainloop(self):
            ordem.append("rodando")

    monkeypatch.setattr(gui, "nitido_com_o_zoom_do_windows", lambda: ordem.append("aviso"))
    monkeypatch.setattr(gui, "App", JanelaFalsa)
    gui.main()
    assert ordem == ["aviso", "janela", "rodando"], "o aviso so vale para janelas criadas depois"


@pytest.mark.skipif(sys.platform != "win32", reason="so o Windows estica janelas")
def test_depois_do_aviso_o_windows_nao_estica_a_janela():
    # num processo a parte: o aviso vale para o processo inteiro e nao se desfaz
    roteiro = (
        "import ctypes, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from conversor import gui\n"
        "gui.nitido_com_o_zoom_do_windows()\n"
        "v = ctypes.c_int(-1)\n"
        "ctypes.windll.shcore.GetProcessDpiAwareness(None, ctypes.byref(v))\n"
        "print(v.value)\n")
    feito = subprocess.run([sys.executable, "-c", roteiro, RAIZ], capture_output=True,
                           text=True, timeout=120)
    assert feito.returncode == 0, feito.stderr
    assert feito.stdout.strip() == "1", "1 = o processo sabe o zoom da tela (%r)" % feito.stdout
