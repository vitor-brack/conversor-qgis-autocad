# -*- coding: utf-8 -*-
"""
Pecas da janela que se repetem nas duas abas: o cartao de cada passo, a coluna que rola
quando nao cabe na tela, a parte que abre e fecha ("Alterar") e a fileira de botoes que
quebra em duas quando falta largura.
"""
import tkinter as tk
from tkinter import ttk

from . import cortina, tema


def quebrar(rotulo):
    """O texto do `rotulo` quebra na largura que o rotulo tem na janela (wraplength fixo
    cortava o texto na janela estreita e quebrava a toa na larga).

    A largura vem de fora: o rotulo deixa de pedir a largura do proprio texto (width=1) e
    precisa estar na grade com sticky "we". Um rotulo que pede a largura do texto e quebra na
    largura que recebe fecha um circulo (o texto quebra, o quadro estreita, o texto quebra de
    novo...) que, antes de a janela aparecer, deixava o Tk recalculando sem fim: o programa
    abria e a janela nunca vinha (ver testes/test_janela_monta.py)."""
    rotulo.configure(width=1)

    def ajustar(evento):
        if evento.width <= 1:                   # ainda sem tamanho
            return
        largura = max(40, evento.width)
        try:
            atual = int(float(str(rotulo.cget("wraplength")) or 0))
        except (tk.TclError, ValueError):
            return
        if abs(atual - largura) > 2:
            rotulo.configure(wraplength=largura)
    rotulo.bind("<Configure>", ajustar, add="+")


class Cartao(ttk.Frame):
    """Um passo da conversao num cartao branco: o numero num circulo azul, o titulo e, embaixo,
    `corpo`, onde vai o conteudo. No `cabecalho` cabe um botao a direita (ver Recolhivel)."""

    def __init__(self, pai, titulo, numero=None):
        t = tema.aplicar(pai)
        super().__init__(pai, style="Cartao.TFrame",
                         padding=(t.px(20), t.px(12), t.px(20), t.px(13)))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.cabecalho = ttk.Frame(self)
        self.cabecalho.grid(row=0, column=0, sticky="we")
        coluna = 0
        if numero is not None:
            self.numero = ttk.Label(self.cabecalho, text=str(numero), image=t.imagem("passo"),
                                    compound="center", style="Passo.TLabel")
            self.numero.grid(row=0, column=0, padx=(0, t.px(12)))
            coluna = 1
        self.titulo = ttk.Label(self.cabecalho, text=titulo, style="Secao.TLabel")
        self.titulo.grid(row=0, column=coluna, sticky="w")
        self.cabecalho.columnconfigure(coluna, weight=1)
        self.corpo = ttk.Frame(self)
        self.corpo.grid(row=1, column=0, sticky="nsew", pady=(t.px(10), 0))
        self.corpo.columnconfigure(0, weight=1)


class Recolhivel:
    """O que quase nunca muda fica fechado: uma linha com o resumo e, no canto do cartao, o
    botao "Alterar", que abre as escolhas (e vira "Fechar"). `detalhes` recebe as escolhas."""

    def __init__(self, cartao, linha=0):
        t = self._t = tema.aplicar(cartao)
        self.cartao = cartao
        self.resumo = tk.StringVar(master=cartao)
        self.observacao = tk.StringVar(master=cartao)
        corpo = cartao.corpo
        self.quadro_do_resumo = ttk.Frame(corpo)
        self.quadro_do_resumo.grid(row=linha, column=0, sticky="we")
        self.quadro_do_resumo.columnconfigure(1, weight=1)
        # o triangulo de "atencao" ao lado do resumo, quando alguma escolha la dentro pede
        # cuidado (ver avisar)
        self.icone_aviso = ttk.Label(self.quadro_do_resumo,
                                     image=t.icone("aviso", cor=tema.AVISO) or "")
        self.icone_aviso.grid(row=0, column=0, sticky="nw", padx=(0, t.px(8)),
                              pady=(t.px(2), 0))
        self.icone_aviso.grid_remove()
        self.rotulo_resumo = ttk.Label(self.quadro_do_resumo, textvariable=self.resumo,
                                       style="Resumo.TLabel", justify="left")
        self.rotulo_resumo.grid(row=0, column=1, sticky="we")
        self.rotulo_observacao = ttk.Label(self.quadro_do_resumo, textvariable=self.observacao,
                                           style="Ajuda.TLabel", justify="left")
        self.rotulo_observacao.grid(row=1, column=1, sticky="we", pady=(t.px(2), 0))
        quebrar(self.rotulo_resumo)
        quebrar(self.rotulo_observacao)
        self.detalhes = ttk.Frame(corpo)
        self.detalhes.columnconfigure(0, weight=1)
        self._linha = linha
        self.botao = ttk.Button(cartao.cabecalho, command=self.alternar, compound="right")
        self.botao.grid(row=0, column=9, sticky="e", padx=(t.px(10), 0))
        self.aberto = None
        self.abrir(False)

    def alternar(self):
        # por tras da cortina: as escolhas abrindo empurram os cartoes de baixo, e a coluna
        # se rearruma em varias rodadas
        cortina.de_uma_vez(self.cartao, lambda: self.abrir(not self.aberto))

    def avisar(self, ligado):
        """Mostra o triangulo de "atencao" ao lado do resumo (fechado, o aviso de dentro nao
        aparece)."""
        if ligado and str(self.icone_aviso.cget("image")):
            self.icone_aviso.grid()
        else:
            self.icone_aviso.grid_remove()

    def abrir(self, aberto=True):
        aberto = bool(aberto)
        if aberto == self.aberto:
            return
        self.aberto = aberto
        t = self._t
        if aberto:
            self.quadro_do_resumo.grid_remove()
            self.detalhes.grid(row=self._linha + 1, column=0, sticky="we")
            self.botao.configure(text="Fechar", image=t.icone("cima", tamanho=12) or "")
        else:
            self.detalhes.grid_remove()
            self.quadro_do_resumo.grid()
            self.botao.configure(text="Alterar", image=t.icone("baixo", tamanho=12) or "")


class Fileira(ttk.Frame):
    """Botoes e caixas de marcar lado a lado, que descem para a linha de baixo quando nao cabem
    (o painel ao lado deixa a coluna estreita, e o zoom do Windows aumenta tudo)."""

    def __init__(self, pai, vao=10, entre_linhas=6, **opcoes):
        t = tema.aplicar(pai)
        super().__init__(pai, **opcoes)
        self._vao, self._entre = t.px(vao), t.px(entre_linhas)
        self._itens = []
        self._largura = 0
        self.bind("<Configure>", self._ao_mudar, add="+")

    def adicionar(self, widget, separar=False):
        """Poe o `widget` (filho desta fileira) no fim. `separar`: um vao maior antes dele."""
        self._itens.append((widget, separar))
        self._arrumar(self._largura or 10 ** 6)
        return widget

    def limpar(self):
        """Tira e destroi tudo o que a fileira tem."""
        itens, self._itens = self._itens, []
        for widget, _ in itens:
            widget.destroy()
        self.configure(height=1)

    def _ao_mudar(self, evento):
        if evento.width != self._largura:
            self._largura = evento.width
            self._arrumar(evento.width)

    def _arrumar(self, largura):
        x = y = altura_da_linha = 0
        posicoes = []
        for widget, separar in self._itens:
            if not widget.winfo_manager() and widget.winfo_ismapped():
                continue
            lw, la = widget.winfo_reqwidth(), widget.winfo_reqheight()
            vao = self._vao * (3 if separar else 1) if x else 0
            if x and x + vao + lw > largura:
                x, y = 0, y + altura_da_linha + self._entre
                altura_da_linha, vao = 0, 0
            posicoes.append((widget, x + vao, y))
            x += vao + lw
            altura_da_linha = max(altura_da_linha, la)
        for widget, wx, wy in posicoes:
            widget.place(x=wx, y=wy)
        altura = y + altura_da_linha
        # pede so a largura da maior peca: a fileira estreita ate ai descendo as outras, e nao
        # alarga a coluna em que esta (quem da a largura e a grade, com sticky "we")
        largura_pedida = max((w.winfo_reqwidth() for w, _, _ in posicoes), default=1)
        if int(self.cget("height") or 0) != altura:
            self.configure(height=max(1, altura))
        if int(self.cget("width") or 0) != largura_pedida:
            self.configure(width=largura_pedida)

    def rearrumar(self):
        """Arruma de novo: uma peca mudou de tamanho (o texto de um botao, por exemplo)."""
        self._arrumar(self._largura or 10 ** 6)


# a barra da coluna que rola mora na margem a direita da coluna (ver Rolagem): o vao, a barra
# e o vao de novo, em pixels de uma tela comum. Quem usa a coluna deixa MARGEM_DA_BARRA livre
# a direita dela.
VAO_DA_BARRA = 6
LARGURA_DA_BARRA = 12
MARGEM_DA_BARRA = 2 * VAO_DA_BARRA + LARGURA_DA_BARRA
# quanto tempo (ms) o conteudo fica sem caber antes de a barra aparecer (ver Rolagem._conferir)
ESPERA_DA_BARRA = 120


class Rolagem(ttk.Frame):
    """Uma coluna que rola quando nao cabe (tela pequena, zoom grande do Windows): o conteudo
    vai em `dentro`. A roda do mouse rola a coluna quando o ponteiro esta em cima dela (uma
    lista dentro dela continua rolando sozinha).

    A barra so aparece quando o conteudo nao cabe, e fica FORA da coluna, na margem a direita
    dela: mostrar ou esconder a barra nao muda a largura de nada. Quando ela ficava dentro da
    coluna, tirava uns 18 pixels do conteudo e a coluna pedia 18 a mais a grade em que esta;
    o texto quebrava de novo, a altura mudava e a decisao da barra se desfazia. Ao abrir o
    painel de camadas, a barra aparecia e sumia quatro vezes e os passos iam e voltavam por um
    segundo e meio (ver testes/test_janela_sem_tremer.py)."""

    def __init__(self, pai, estilo="Fundo.TFrame", fundo=tema.FUNDO):
        t = self._t = tema.aplicar(pai)
        super().__init__(pai, style=estilo)
        self.tela = tk.Canvas(self, highlightthickness=0, borderwidth=0, background=fundo,
                              yscrollincrement=t.px(20), takefocus=False)
        # filha da janela, e nao da coluna: so assim ela pode ficar do lado de fora da coluna
        # (place com in_ = a coluna); some sozinha quando a coluna sai da tela
        self.barra = ttk.Scrollbar(self.winfo_toplevel(), orient="vertical",
                                   command=self.tela.yview)
        self.tela.configure(yscrollcommand=self.barra.set)
        self.dentro = ttk.Frame(self.tela, style=estilo)
        self._janela = self.tela.create_window(0, 0, window=self.dentro, anchor="nw")
        self.tela.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self._com_barra = False
        self._depois_barra = None
        self._resto = 0.0
        self.dentro.bind("<Configure>", self._ao_mudar_o_conteudo, add="+")
        self.tela.bind("<Configure>", self._ao_mudar_a_tela, add="+")
        _rolagens(self).append(self)

    def destroy(self):
        lista = getattr(self._root(), "_conversor_rolagens", [])
        if self in lista:
            lista.remove(self)
        self._cancelar_a_espera()
        try:
            self.barra.destroy()
        except tk.TclError:
            pass
        super().destroy()

    def _pedir_o_tamanho_do_conteudo(self):
        # a coluna pede o tamanho do conteudo: com espaco na janela, nao rola nada
        largura, altura = self.dentro.winfo_reqwidth(), self.dentro.winfo_reqheight()
        if (int(self.tela.cget("width")), int(self.tela.cget("height"))) != (largura, altura):
            self.tela.configure(width=largura, height=altura)

    def _ao_mudar_o_conteudo(self, _evento=None):
        self._pedir_o_tamanho_do_conteudo()
        self._conferir()

    def _ao_mudar_a_tela(self, evento):
        self.tela.itemconfigure(self._janela, width=evento.width)
        self._conferir()

    def _nao_cabe(self):
        visivel = self.tela.winfo_height()
        return visivel > 1 and self.dentro.winfo_reqheight() > visivel

    def _conferir(self):
        self.tela.configure(scrollregion=(0, 0, self.tela.winfo_width(),
                                          self.dentro.winfo_reqheight()))
        if self.tela.winfo_height() <= 1:
            return
        if not self._nao_cabe():
            self._cancelar_a_espera()
            if self._com_barra:
                self.barra.place_forget()
                self._com_barra = False
                self.tela.yview_moveto(0)
        elif not self._com_barra and self._depois_barra is None:
            # o conteudo muda de altura antes de a coluna receber a altura nova (a janela
            # alargando, o texto quebrando de outro jeito): logo depois, quase sempre cabe.
            # A barra espera a janela se arrumar e confere de novo (ver _mostrar_a_barra)
            self._depois_barra = self.after(ESPERA_DA_BARRA, self._mostrar_a_barra)
            cortina.antes_de_sair(self, self._mostrar_a_barra_ja)

    def _cancelar_a_espera(self):
        if self._depois_barra is not None:
            try:
                self.after_cancel(self._depois_barra)
            except tk.TclError:
                pass
            self._depois_barra = None

    def _mostrar_a_barra_ja(self):
        self._cancelar_a_espera()
        self._mostrar_a_barra()

    def _mostrar_a_barra(self):
        self._depois_barra = None
        if self._com_barra:
            return
        # o tamanho de agora: a coluna pede o do conteudo e a janela termina de se arrumar
        self._pedir_o_tamanho_do_conteudo()
        self.update_idletasks()
        if self._com_barra or not self._nao_cabe():
            return
        t = self._t
        self.barra.place(in_=self, relx=1.0, x=t.px(VAO_DA_BARRA), y=0, relheight=1.0,
                         width=t.px(LARGURA_DA_BARRA))
        self.barra.lift()
        self._com_barra = True

    @property
    def rola(self):
        return self._com_barra

    def rolar(self, delta):
        if not self._com_barra:
            return
        self._resto += -delta / 40.0                # 120 por "dente" da roda = 3 passos
        passos = int(self._resto)
        if passos:
            self._resto -= passos
            self.tela.yview_scroll(passos, "units")

    def mostrar(self, widget):
        """Rola ate o `widget` (dentro da coluna) aparecer inteiro."""
        self.update_idletasks()
        altura = max(1, self.dentro.winfo_height())
        topo = widget.winfo_rooty() - self.dentro.winfo_rooty()
        fundo = topo + widget.winfo_height()
        visivel_de = self.tela.canvasy(0)
        visivel_ate = visivel_de + self.tela.winfo_height()
        if fundo > visivel_ate:
            self.tela.yview_moveto(max(0.0, (fundo - self.tela.winfo_height()) / altura))
        elif topo < visivel_de:
            self.tela.yview_moveto(topo / altura)


_ROLAM_SOZINHOS = ("Text", "Listbox", "Treeview")


def _rolagens(widget):
    """As colunas que rolam deste interpretador e um so tratador da roda para todas."""
    raiz = widget._root()
    lista = getattr(raiz, "_conversor_rolagens", None)
    if lista is None:
        lista = raiz._conversor_rolagens = []

        def roda(evento):
            alvo = evento.widget
            if not isinstance(alvo, tk.Misc):
                return
            nome = str(alvo)
            for rolagem in list(lista):
                caminho = str(rolagem)
                if nome in (caminho, str(rolagem.barra)) or nome.startswith(caminho + "."):
                    if alvo.winfo_class() in _ROLAM_SOZINHOS:
                        return
                    rolagem.rolar(evento.delta)
                    return
        raiz.bind_all("<MouseWheel>", roda, add="+")
    return lista
