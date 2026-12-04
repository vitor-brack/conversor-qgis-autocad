# -*- coding: utf-8 -*-
"""
O quadro embaixo do botao de converter: numa frase grande, como esta a conversao (rodando, deu
certo, deu errado) e o que fazer em seguida ("Abrir a pasta", "Abrir no QGIS"). O registro de
tudo o que aconteceu fica guardado atras de "Ver detalhes". Antes da primeira conversao ele nao
aparece (nao ha o que dizer, e a tela pequena precisa do espaco para os passos).

Antes o fim da conversao abria uma caixa "Concluido" que esperava resposta, e o registro
ocupava a janela toda embaixo das abas, em letra de maquina miuda.
"""
import tkinter as tk
from tkinter import ttk

from . import tema
from .componentes import Fileira, quebrar

# estado -> (estilo do quadro, prefixo dos estilos de dentro, icone, cor do icone)
APARENCIA = {
    "inicio": ("Cartao.TFrame", "", "info", tema.TEXTO_SUAVE),
    "trabalhando": ("Cartao.TFrame", "", None, None),
    "sucesso": ("FaixaSucesso.TFrame", "FaixaSucesso", "ok", tema.SUCESSO),
    "erro": ("FaixaErro.TFrame", "FaixaErro", "erro", tema.ERRO),
}

MAIOR_LINHA = 220                     # caracteres da linha do registro que aparecem na frase


class QuadroDaSituacao(ttk.Frame):

    def __init__(self, pai):
        t = self._t = tema.aplicar(pai)
        super().__init__(pai, style="Cartao.TFrame",
                         padding=(t.px(18), t.px(12), t.px(18), t.px(12)))
        self.columnconfigure(1, weight=1)
        self.rowconfigure(3, weight=1)
        self.estado = None
        self.detalhes_abertos = False
        # quem posiciona o quadro (a janela): chamado quando ele aparece, some ou cresce
        self.ao_mudar = None

        self.icone = ttk.Label(self)
        self.icone.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, t.px(12)),
                        pady=(t.px(1), 0))
        self.titulo = ttk.Label(self, justify="left")
        self.titulo.grid(row=0, column=1, sticky="we")
        self.texto = ttk.Label(self, justify="left")
        self.texto.grid(row=1, column=1, sticky="we", pady=(t.px(2), 0))
        quebrar(self.titulo)
        quebrar(self.texto)
        self.botao_detalhes = ttk.Button(self, command=self.alternar_detalhes,
                                         compound="right")
        self.botao_detalhes.grid(row=0, column=2, rowspan=2, sticky="ne",
                                 padx=(t.px(12), 0))

        # o que fazer em seguida (abrir a pasta...) ou a barra de "trabalhando"
        self.acoes = Fileira(self, vao=10)
        self.progresso = ttk.Progressbar(self, mode="indeterminate")

        # o registro: tudo o que a conversao contou, para quem quer saber
        self.quadro_log = ttk.Frame(self)
        self.quadro_log.columnconfigure(0, weight=1)
        self.quadro_log.rowconfigure(0, weight=1)
        self.log = tk.Text(self.quadro_log, height=8, wrap="word", state="disabled",
                           font="TkFixedFont", background="#f8fafc", foreground=tema.TEXTO,
                           relief="flat", borderwidth=0, highlightthickness=1,
                           highlightbackground=tema.BORDA_CARTAO,
                           highlightcolor=tema.BORDA_CARTAO, padx=t.px(8), pady=t.px(6))
        self.log.grid(row=0, column=0, sticky="nsew")
        barra = ttk.Scrollbar(self.quadro_log, orient="vertical", command=self.log.yview)
        barra.grid(row=0, column=1, sticky="ns", padx=(t.px(4), 0))
        self.log.config(yscrollcommand=barra.set)

        self._botoes_das_acoes = []
        self._mostrar_detalhes()
        self.inicio()

    # ------------------------------------------------------------ estados
    @property
    def visivel(self):
        """Antes da primeira conversao o quadro fica fora da janela."""
        return self.estado not in (None, "inicio")

    def inicio(self, titulo="Pronto para converter", texto=""):
        self._mudar("inicio", titulo, texto)

    def comecar(self, titulo="Convertendo…", texto="Isso pode levar alguns minutos."):
        self._mudar("trabalhando", titulo, texto)
        self.progresso.grid(row=2, column=1, columnspan=2, sticky="we",
                            pady=(self._t.px(10), 0))
        self.progresso.start(12)

    def acompanhar(self, linha):
        """Mostra na frase a linha que a conversao acabou de contar."""
        if self.estado != "trabalhando":
            return
        linha = str(linha).strip().splitlines()[0] if str(linha).strip() else ""
        if not linha or set(linha) <= {"-"}:
            return
        if len(linha) > MAIOR_LINHA:
            linha = linha[:MAIOR_LINHA - 1] + "…"
        self.texto.configure(text=linha)

    def sucesso(self, titulo, texto="", acoes=()):
        """`acoes`: (rotulo, icone, comando) dos botoes do que fazer em seguida."""
        self._mudar("sucesso", titulo, texto, acoes)

    def erro(self, titulo, texto=""):
        self._mudar("erro", titulo, texto)

    def _mudar(self, estado, titulo, texto, acoes=()):
        t = self._t
        self.estado = estado
        self.progresso.stop()
        self.progresso.grid_remove()
        quadro, prefixo, icone, cor = APARENCIA[estado]
        self.configure(style=quadro)
        self.titulo.configure(text=titulo, style=(prefixo + "Forte.TLabel") if prefixo
                              else "Forte.TLabel")
        self.texto.configure(text=texto, style=(prefixo + ".TLabel") if prefixo
                             else "Ajuda.TLabel")
        if texto:
            self.texto.grid()
        else:
            self.texto.grid_remove()
        imagem = t.icone(icone, cor=cor, tamanho=20) if icone else None
        self.icone.configure(image=imagem or "", style=(prefixo + ".TLabel") if prefixo
                             else "TLabel")
        if imagem:
            self.icone.grid()
        else:
            self.icone.grid_remove()
        miolo = {"sucesso": "Sucesso.TFrame", "erro": "Erro.TFrame"}.get(estado, "TFrame")
        botao = (prefixo + ".TButton") if prefixo else "TButton"
        self.acoes.configure(style=miolo)
        self.quadro_log.configure(style=miolo)
        self.botao_detalhes.configure(style=botao)
        self.acoes.limpar()
        self._botoes_das_acoes = []
        for rotulo, nome_do_icone, comando in acoes:
            b = ttk.Button(self.acoes, text=rotulo, command=comando, style=botao,
                           image=t.icone(nome_do_icone) or "" if nome_do_icone else "")
            self.acoes.adicionar(b)
            self._botoes_das_acoes.append(b)
        if acoes:
            self.acoes.grid(row=2, column=1, columnspan=2, sticky="we", pady=(t.px(10), 0))
        else:
            self.acoes.grid_remove()
        self._avisar()

    def _avisar(self):
        if self.ao_mudar:
            self.ao_mudar()

    # ------------------------------------------------------------ registro
    def registrar(self, texto):
        self.log.config(state="normal")
        self.log.insert(tk.END, str(texto) + "\n")
        self.log.see(tk.END)
        self.log.config(state="disabled")
        self.acompanhar(texto)

    def alternar_detalhes(self):
        self.abrir_detalhes(not self.detalhes_abertos)

    def abrir_detalhes(self, abrir=True):
        self.detalhes_abertos = bool(abrir)
        self._mostrar_detalhes()
        self._avisar()

    def _mostrar_detalhes(self):
        t = self._t
        if self.detalhes_abertos:
            self.quadro_log.grid(row=3, column=0, columnspan=3, sticky="nsew",
                                 pady=(t.px(12), 0))
            self.botao_detalhes.configure(text="Esconder detalhes",
                                          image=t.icone("cima", tamanho=12) or "")
            self.log.see(tk.END)
        else:
            self.quadro_log.grid_remove()
            self.botao_detalhes.configure(text="Ver detalhes",
                                          image=t.icone("baixo", tamanho=12) or "")
