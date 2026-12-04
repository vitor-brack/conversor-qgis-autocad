# -*- coding: utf-8 -*-
"""
A janela termina de se montar. Um texto que quebra na largura do quadro em que esta, e que ao
mesmo tempo faz esse quadro pedir a largura do proprio texto, deixa o Tk recalculando o
tamanho das pecas sem fim: a janela nunca aparecia (no computador, o programa abria e ficava
parado, sem janela). Aconteceu com o aviso do "Onde salvar" e com os resumos dos passos, dentro
da coluna que rola.

Roda num processo separado, com limite de tempo: se o laco voltar, este teste falha em vez de
travar a sessao inteira. A janela nasce escondida.
"""
import os
import subprocess
import sys
import textwrap

import pytest

RAIZ_DO_PROJETO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIMITE = 90                     # segundos; a montagem leva menos de 2

ROTEIRO = textwrap.dedent(r'''
    import os, sys, tempfile
    sys.path.insert(0, sys.argv[1])
    import tkinter as tk
    from conversor import config
    pasta = tempfile.mkdtemp(prefix="cfg_monta_")
    config.PASTA = pasta
    config.ARQUIVO = os.path.join(pasta, "config.json")
    original = tk.Tk.__init__
    def nasce_escondida(self, *a, **k):
        original(self, *a, **k)
        self.withdraw()
    tk.Tk.__init__ = nasce_escondida
    from conversor import gui
    try:
        app = gui.App()
    except tk.TclError as erro:
        print("SEM TK", erro, flush=True)
        sys.exit(0)
    app.update_idletasks()
    print("montou", flush=True)

    aba = app.aba2
    aba.escolher_camadas.set(True)
    aba._alternar_camadas()
    app.update_idletasks()
    print("com o desenho ao lado", flush=True)

    aba._formato_e_opcoes.abrir(True)
    app.aba1._opcoes.abrir(True)
    app.update_idletasks()
    print("com os passos abertos", flush=True)

    app._caixa_do_registro.sucesso(
        "Pronto! 1.234 feições convertidas.",
        "Arquivo: um_nome_de_arquivo_bem_comprido_para_quebrar_a_linha.gpkg. " * 4,
        [("Abrir a pasta", "abrir", lambda: None), ("Abrir no QGIS", "mapa", lambda: None)])
    app._caixa_do_registro.abrir_detalhes(True)
    app.update_idletasks()
    print("com o fim da conversao", flush=True)
    app.destroy()
''')


def test_a_janela_termina_de_se_montar():
    try:
        feito = subprocess.run([sys.executable, "-X", "utf8", "-c", ROTEIRO, RAIZ_DO_PROJETO],
                               cwd=RAIZ_DO_PROJETO, capture_output=True, text=True,
                               encoding="utf-8", timeout=LIMITE)
    except subprocess.TimeoutExpired as erro:
        saida = erro.stdout.decode("utf-8", "replace") if isinstance(erro.stdout, bytes) \
            else (erro.stdout or "")
        pytest.fail("a janela não terminou de se montar em %d s (o Tk entrou em laço). "
                    "Até onde foi: %r" % (LIMITE, saida.strip().splitlines()))
    if "SEM TK" in feito.stdout:
        pytest.skip(feito.stdout.strip())
    assert feito.returncode == 0, feito.stderr[-3000:]
    assert "com o fim da conversao" in feito.stdout, (feito.stdout, feito.stderr[-3000:])
