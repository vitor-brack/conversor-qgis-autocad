# -*- coding: utf-8 -*-
"""
O painel de camadas: uma lista com caixas de marcar e o desenho. Com largura, a lista fica a
esquerda e o desenho a direita; estreito, o desenho vai para baixo da lista; sem altura para
os dois (zoom grande do Windows numa tela pequena), so a lista aparece, e "Ampliar desenho",
na linha do titulo, mostra o desenho (ver _arrumar).

O desenho aparece como o AutoCAD do pai mostra (fundo branco, as cores do desenho,
as hachuras pintadas, o tracejado das linhas, so as camadas ligadas -- as desligadas
so entram se a caixinha pedir). Marcar uma
camada e escolher o que vai para a conversao: as marcadas ficam em negrito, na
mesma cor (a cor do CAD significa algo e nao pode mudar). Clicar numa linha do
desenho escolhe so aquela linha (as pecas que se encostam pelas pontas, ver
previa.Grupo), sem levar a camada nem a cor inteira; segurando Ctrl, soma outras.
Escolher a camada inteira e na caixa da lista. As duas coisas somam na conversao.

A lista tem uma linha por camada, com as amostras das cores dela; a camada de mais de
uma cor abre uma linha por cor (no desenho real, quase tudo estava na camada 0 e o
desenhista diferenciou pela cor). A caixa de cada linha diz o que vai dela: tudo, uma
parte (algumas cores, ou linhas e textos clicados no desenho) ou nada; a coluna "Na
conversao" diz qual parte. A opcao "Na saida, uma camada do QGIS para cada cor" so muda
como a conversao grava, e nao mexe na lista.

A logica de ler e desenhar esta em previa.py e previa_raster.py; aqui so tem
interface.

Estados do painel (`estado`):
  vazio         nenhum desenho escolhido ainda: diz o que fazer
  carregando    lendo o arquivo, em segundo plano (o DWG passa pelo ODA)
  erro          nao abriu: explica e oferece tentar de novo
  sem_geometria abriu, mas so tem texto ou hachura
  pronto        lista e desenho

A leitura roda numa thread que nunca mexe no Tk: ela deixa o resultado numa
fila e o painel o recolhe com `after`.
"""
import base64
import collections
import os
import queue
import shutil
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import convert, cortina, dwg, dxf_estilo, previa, previa_raster as pr, tema
from .componentes import Fileira, quebrar
# so as funcoes, nao o modulo: varias funcoes daqui tem uma variavel local chamada `textos`
from .textos import forma, quantos

LARGURA, ALTURA = 560, 300                      # o que o desenho pede; a grade da o tamanho
# As medidas em pixels sao de uma tela comum (96 pontos por polegada): com o zoom do Windows,
# crescem junto (tema.px)
MARGEM_DO_VER_TUDO = 16                          # folga em volta do "Ver tudo"
MAX_AMOSTRAS = 3                                # amostras de cor ao lado da caixa da camada
FATOR_DO_ZOOM = 1.25
LIMITE_DO_CLIQUE = 4                            # abaixo disto o arrasto e um clique
RAIO_DO_CLIQUE = 6                              # a linha mais perto que isto e a clicada
FOLGA_DO_TEXTO = 2                              # em volta da caixa do texto, ainda o escolhe
CONTROL = 0x0004                                # bit do Ctrl em event.state
# A lista e o desenho ficam lado a lado (cada um com a altura toda) quando o painel tem esta
# largura; mais estreito, o desenho vai para baixo da lista. Numa tela de 1366 x 768 o painel
# fica com uns 800: lado a lado, a lista mostra o dobro de linhas e o desenho nao some.
LARGURA_LADO_A_LADO = 720
LARGURA_DA_LISTA = 440                          # lado a lado: a lista tem pelo menos isto...
PARTE_DA_LISTA = 0.4                            # ...ou esta fracao do painel, ate...
LARGURA_MAXIMA_DA_LISTA = 600                   # ...isto; o resto e do desenho
# Um embaixo do outro: a lista mostra de 3 a 8 linhas, o que couber deixando ao desenho pelo
# menos DESENHO_MINIMO de altura (a lista rola; o desenho, nao). Se nem 3 linhas cabem, so a
# lista aparece: o botao "Ampliar desenho", na linha do titulo, mostra o desenho
LINHAS_DA_LISTA = (3, 8)
DESENHO_MINIMO = 210
# o desenho espera o tamanho da tela parar de mudar por isto (ms) antes de ser refeito: cada
# desenho para a janela por uns 70 ms, e a janela se arrumando muda o tamanho varias vezes
ESPERA_DO_TAMANHO = 150
DICA_DO_MOUSE = ("Roda do mouse: zoom  ·  Arrastar: move o desenho  ·  Clique: escolhe a "
                 "linha ou o texto  ·  Ctrl+clique: escolhe mais de uma")


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def contar_escolhidas(linhas, textos):
    """"1 linha escolhida", "2 textos escolhidos", "1 linha e 1 texto escolhidos"..."""
    partes = []
    if linhas:
        partes.append("%d %s" % (linhas, "linha" if linhas == 1 else "linhas"))
    if textos:
        partes.append("%d %s" % (textos, "texto" if textos == 1 else "textos"))
    genero = "escolhida" if not textos else "escolhido"
    return "%s %s%s" % (" e ".join(partes), genero, "s" if linhas + textos > 1 else "")


def _misturar(cor, outra, quanto):
    """A cor `cor` levada `quanto` (0 a 1) na direcao de `outra`."""
    a = [int(cor[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(outra[i:i + 2], 16) for i in (1, 3, 5)]
    return _hex(int(round(x + (y - x) * quanto)) for x, y in zip(a, b))


class _Fotos:
    """As imagens da coluna da camada: a caixa de marcar, com os tres estados, e as amostras
    das cores ao lado, numa imagem so (a lista do Tk tem uma imagem por linha). A caixa e a
    das outras caixas de marcar da janela (tema.py), um pouco menor; a amostra tem a borda um
    pouco mais escura que a cor, para o branco e o amarelo aparecerem no fundo branco."""

    def __init__(self, mestre):
        self.mestre = mestre
        t = tema.aplicar(mestre)
        self.escala = t.escala
        self.lado = t.px(18)
        self.amostra = t.px(12)
        self.vao = max(2, t.px(3))
        self.entre = t.px(8)
        self._guardadas = {}

    def desenhar(self, estado, cores, ativa=True, lugares=MAX_AMOSTRAS):
        """A imagem da caixa no `estado` ("marcada", "parcial", "vazia"; `ativa` falso: nao
        ha o que levar) com as `cores` ao lado, em `lugares` lugares (a largura e sempre a
        mesma, para os nomes ficarem alinhados)."""
        chave = (estado, tuple(cores), bool(ativa), lugares)
        foto = self._guardadas.get(chave)
        if foto is None:
            foto = self._guardadas[chave] = self._nova(estado, cores, ativa, lugares)
        return foto

    def _nova(self, estado, cores, ativa, lugares):
        s, lado, amostra = self.escala, self.lado, self.amostra
        largura = lado + self.entre + lugares * (amostra + self.vao) - self.vao
        xs, ys = tema._grade(largura, lado)
        camadas = self._caixa(xs, ys, estado, ativa)
        x, y = lado + self.entre, (lado - amostra) // 2
        raio = 2.5 * s
        for cor in list(cores)[:lugares]:
            fora = tema._retangulo(xs, ys, x, y, x + amostra, y + amostra, raio)
            dentro = tema._retangulo(xs, ys, x + 1, y + 1, x + amostra - 1, y + amostra - 1,
                                     max(0.0, raio - 1))
            camadas.append((fora, _misturar(cor, "#000000", 0.35), 1.0))
            camadas.append((dentro, cor, 1.0))
            x += amostra + self.vao
        dados = base64.b64encode(tema.png(tema._compor(largura, lado, camadas)))
        return tk.PhotoImage(master=self.mestre, format="png", data=dados.decode("ascii"))

    def _caixa(self, xs, ys, estado, ativa):
        s, c = self.escala, self.lado
        raio, g = 3.5 * s, 1.5 * s
        fora = tema._retangulo(xs, ys, 0.5, 0.5, c - 0.5, c - 0.5, raio)
        dentro = tema._retangulo(xs, ys, 0.5 + g, 0.5 + g, c - 0.5 - g, c - 0.5 - g,
                                 max(0.0, raio - g))
        if not ativa:
            return [(fora, tema.BORDA_DESLIGADA, 1.0), (dentro, tema.CAMPO_DESLIGADO, 1.0)]
        if estado == "vazia":
            return [(fora, tema.BORDA_CAMPO_HOVER, 1.0), (dentro, tema.CARTAO, 1.0)]
        if estado == "marcada":
            risco = tema._traco(xs, ys, [(0.25 * c, 0.53 * c), (0.43 * c, 0.71 * c),
                                         (0.76 * c, 0.31 * c)], 2.0 * s)
        else:                                                    # parcial: um traco
            risco = tema._traco(xs, ys, [(0.28 * c, 0.5 * c), (0.72 * c, 0.5 * c)], 2.1 * s)
        return [(fora, tema.PRIMARIA, 1.0), (risco, "#ffffff", 1.0)]


def _distancia(p, a, b):
    """A distancia do ponto p ao segmento a-b."""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / float(dx * dx + dy * dy)
    t = min(1.0, max(0.0, t))
    return ((p[0] - ax - t * dx) ** 2 + (p[1] - ay - t * dy) ** 2) ** 0.5


def _vao(widget):
    """O espaco de cima mais o de baixo do widget no grid (pady)."""
    pady = widget.grid_info().get("pady", 0)
    partes = pady.split() if isinstance(pady, str) else (
        list(pady) if isinstance(pady, (tuple, list)) else [pady])
    valores = [int(float(str(v))) for v in partes]
    return 2 * valores[0] if len(valores) == 1 else sum(valores)


def _altura_com_vao(widget):
    return widget.winfo_reqheight() + _vao(widget)


class PainelCamadas(ttk.Frame):

    def __init__(self, pai, ao_registrar=None, ao_ampliar=None):
        t = self._t = tema.aplicar(pai)
        super().__init__(pai, style="Cartao.TFrame",
                         padding=(t.px(20), t.px(12), t.px(20), t.px(14)))
        self.ao_registrar = ao_registrar or (lambda _texto: None)
        # quem esta em volta abre espaco para o desenho grande (ver ampliar)
        self.ao_ampliar = ao_ampliar or (lambda _ligado: None)
        self.ampliado = False
        self._esc = None
        # o que a pessoa pediu para ver: (caixa do desenho, margem em pixels). Vem do "Ver
        # tudo" ou de onde o zoom e o arrasto pararam; quando a tela muda de tamanho, e isso
        # que se enquadra de novo (a vista de antes nao: ir e voltar a encolheria)
        self._regiao = None
        self.estado = "vazio"
        self.previa = None
        self.dxf_pronto = None
        self.cores_marcadas = set()          # (camada, cor) marcadas na lista
        self.escolhidas = set()              # ids de grupo (previa.Grupo): linhas clicadas
        self.destaque = None                 # a linha escolhida na lista: camada ou (camada, cor)
        self.vista = None
        self.ids = None
        self.imagem = None                   # a ultima imagem desenhada
        self.indice = {}
        self.unidade_em_metros = True
        self.em_uso = 0                      # conversoes usando o DXF temporario
        self._caminho = None
        self._token = 0
        self._fila = queue.Queue()
        self._pendentes = []                 # pastas temporarias do ODA a apagar
        self._iid = {}                       # chave (camada ou (camada, cor)) -> linha da lista
        self._nome_de = {}
        self._camadas = {}                   # chave -> previa.Camada ou previa.Unidade
        self._unidades_de = {}               # camada -> [previa.Unidade]
        self._nome_cor = {}
        self._abertas = set()                # camadas com as cores abertas na lista
        self._fotos = _Fotos(self)
        self._silencio = False
        self._sem_aviso_de_ocultas = False
        self._depois_render = None
        self._tamanho_desenhado = None
        self._depois_fila = None
        self._arrasto = None
        self._foto = None
        self._modo = None                    # lista e desenho lado a lado ou nao (_arrumar)
        self._depois_arrumar = None

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.mensagem_de_estado = tk.StringVar()
        self.resumo = tk.StringVar()
        self.detalhe = tk.StringVar()
        self.aviso_busca = tk.StringVar()
        self.aviso_fora = tk.StringVar()
        self.ignorar_fora = tk.BooleanVar(value=True)
        self.mostrar_ocultas = tk.BooleanVar(value=False)
        self.separar_por_cor = tk.BooleanVar(value=False)
        self.busca = tk.StringVar()

        self._montar_cabecalho()
        self._montar_estado()
        self._montar_corpo()
        self.mostrar_ocultas.trace_add("write", self._ao_alternar_ocultas)
        self.limpar()

    # ------------------------------------------------------------------
    # montagem
    def _montar_cabecalho(self):
        t = self._t
        cabecalho = self._cabecalho = ttk.Frame(self)
        cabecalho.grid(row=0, column=0, sticky="we", pady=(0, t.px(10)))
        cabecalho.columnconfigure(1, weight=1)
        icone = t.icone("camadas", tema.PRIMARIA, 20)
        if icone:
            ttk.Label(cabecalho, image=icone).grid(row=0, column=0, padx=(0, t.px(10)))
        self.titulo = ttk.Label(cabecalho, text="Camadas que vão para a conversão",
                                style="Secao.TLabel", wraplength=t.px(320))
        self.titulo.grid(row=0, column=1, sticky="we")
        quebrar(self.titulo)                     # estreito, o titulo quebra e os botoes ficam
        # os botoes do desenho ficam na linha do titulo: a vista mesmo quando o desenho nao
        # cabe embaixo da lista (zoom grande do Windows) e sem gastar uma linha do desenho
        f = self._ferramentas = ttk.Frame(cabecalho)
        f.grid(row=0, column=2, sticky="e", padx=(t.px(12), 0))
        self.botao_ver_tudo = ttk.Button(f, text="Ver tudo", image=t.icone("ver_tudo") or "",
                                         command=self.ver_tudo)
        self.botao_ver_tudo.grid(row=0, column=0)
        self.botao_ampliar = ttk.Button(f, text="Ampliar desenho", image=t.icone("ampliar") or "",
                                        command=self.alternar_ampliado)
        self.botao_ampliar.grid(row=0, column=1, padx=(t.px(8), 0))
        f.grid_remove()                          # so com o desenho na tela (ver _estado)

    # o icone grande do quadro de estado: (nome, cor)
    ICONE_DO_ESTADO = {"vazio": ("camadas", tema.POLEGAR_HOVER),
                       "carregando": ("camadas", tema.PRIMARIA),
                       "erro": ("erro", tema.ERRO),
                       "sem_geometria": ("aviso", tema.AVISO)}

    def _montar_estado(self):
        """Sem desenho na tela (nenhum escolhido, lendo, erro...): uma frase no meio do cartao,
        com um icone grande em cima."""
        t = self._t
        q = self.quadro_estado = ttk.Frame(self)
        q.columnconfigure(0, weight=1)
        q.rowconfigure(0, weight=1)
        q.rowconfigure(5, weight=2)
        self.icone_estado = ttk.Label(q)
        self.icone_estado.grid(row=1, column=0, pady=(0, t.px(12)))
        self.rotulo_estado = ttk.Label(q, textvariable=self.mensagem_de_estado,
                                       wraplength=t.px(440), justify="center", anchor="center")
        self.rotulo_estado.grid(row=2, column=0, padx=t.px(24))
        # as linhas nao passam de 440 (frase de largura toda nao se le), nem da largura do
        # cartao
        q.bind("<Configure>", lambda e: self.rotulo_estado.configure(
            wraplength=max(t.px(120), min(t.px(440), e.width - t.px(48)))), add="+")
        self.progresso = ttk.Progressbar(q, mode="indeterminate", length=t.px(240))
        self.botao_repetir = ttk.Button(q, text="Tentar de novo",
                                        image=t.icone("repetir") or "",
                                        command=self._tentar_de_novo)

    def _montar_corpo(self):
        t = self._t
        c = self.corpo = ttk.Frame(self)
        c.bind("<Configure>", self._agendar_arrumacao, add="+")

        # ---- a lista e o que diz respeito a ela
        e = self._lado_da_lista = ttk.Frame(c)
        e.columnconfigure(0, weight=1)
        e.rowconfigure(1, weight=1)                  # lado a lado, a lista fica com a altura
        e.bind("<Configure>", self._agendar_arrumacao, add="+")

        barra = ttk.Frame(e)
        barra.grid(row=0, column=0, sticky="we")
        barra.columnconfigure(1, weight=1)
        ttk.Label(barra, text="Buscar camada", image=t.icone("buscar", tema.TEXTO_SUAVE) or "",
                  compound="left").grid(row=0, column=0, padx=(0, t.px(8)))
        self.campo_busca = ttk.Entry(barra, textvariable=self.busca, width=10)
        self.campo_busca.grid(row=0, column=1, sticky="we")
        self.busca.trace_add("write", lambda *_: self.filtrar(self.busca.get(), _do_campo=True))
        ttk.Button(barra, text="Limpar busca", image=t.icone("limpar") or "",
                   command=lambda: self.filtrar("")).grid(row=0, column=2, padx=(t.px(8), 0))

        quadro = ttk.Frame(e)
        quadro.grid(row=1, column=0, sticky="nsew", pady=(t.px(8), 0))
        quadro.columnconfigure(0, weight=1)
        quadro.rowconfigure(0, weight=1)
        fonte = tkfont.nametofont("TkDefaultFont")
        estilo = ttk.Style(self)
        # linhas mais altas que o padrao do Windows: a caixa e as amostras respiram
        self._altura_da_linha = max(fonte.metrics("linespace"), self._fotos.lado) + t.px(10)
        estilo.configure("Camadas.Treeview", rowheight=self._altura_da_linha)
        self.arvore = ttk.Treeview(quadro, columns=("conteudo", "vai"), style="Camadas.Treeview",
                                   show="tree headings", height=LINHAS_DA_LISTA[1],
                                   selectmode="browse")
        self.arvore.heading("#0", text="Camada", anchor="center")
        self.arvore.heading("conteudo", text="O que tem", anchor="center")
        self.arvore.heading("vai", text="Na conversão", anchor="center")
        # pedem juntas a largura minima da lista lado a lado; crescem com ela
        self.arvore.column("#0", width=t.px(210), minwidth=t.px(150), stretch=True)
        self.arvore.column("conteudo", width=t.px(115), minwidth=t.px(90), stretch=True)
        self.arvore.column("vai", width=t.px(115), minwidth=t.px(90), stretch=False)
        self.arvore.tag_configure("apagada", foreground=tema.DESLIGADO_TEXTO)
        self.arvore.tag_configure("marcada", font="ConversorForte")
        self.arvore.grid(row=0, column=0, sticky="nsew")
        rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.arvore.yview)
        rolagem.grid(row=0, column=1, sticky="ns", padx=(t.px(4), 0))
        rolagem.grid_remove()

        def rolar(primeiro, ultimo):
            # a barra so aparece quando a lista nao cabe
            rolagem.set(primeiro, ultimo)
            if float(primeiro) <= 0.0 and float(ultimo) >= 1.0:
                rolagem.grid_remove()
            else:
                rolagem.grid()
        self.arvore.config(yscrollcommand=rolar)
        self.arvore.bind("<Button-1>", self._clique_na_lista)
        self.arvore.bind("<<TreeviewSelect>>", self._ao_selecionar)
        self.arvore.bind("<space>", self._espaco)
        # o ttk nao desenha a divisao das colunas: uma linha fina por cima, onde cada coluna
        # comeca, refeita quando a lista muda de tamanho ou uma coluna e arrastada
        self._divisorias = [tk.Frame(self.arvore, width=1, background=tema.BORDA_CARTAO,
                                     borderwidth=0, highlightthickness=0) for _ in range(2)]
        self._depois_divisorias = None
        for evento in ("<Configure>", "<B1-Motion>", "<ButtonRelease-1>"):
            self.arvore.bind(evento, self._agendar_divisorias, add="+")

        # a busca que nao acha nada: o aviso aparece no meio da lista vazia, por cima dela
        # (numa linha propria, ele empurraria o desenho para baixo)
        self.rotulo_busca = ttk.Label(quadro, textvariable=self.aviso_busca, style="Ajuda.TLabel",
                                      wraplength=t.px(320), justify="center")

        acoes = Fileira(e)
        acoes.grid(row=2, column=0, sticky="we", pady=(t.px(8), 0))
        acoes.adicionar(ttk.Button(acoes, text="Marcar todas",
                                   image=t.icone("marcar_todas") or "",
                                   command=self.marcar_todas))
        acoes.adicionar(ttk.Button(acoes, text="Desmarcar todas",
                                   image=t.icone("desmarcar") or "",
                                   command=self.desmarcar_todas))

        opcoes = Fileira(e, vao=20)
        opcoes.grid(row=3, column=0, sticky="we", pady=(t.px(10), 0))
        opcoes.adicionar(ttk.Checkbutton(opcoes, text="Mostrar camadas desligadas no AutoCAD",
                                         variable=self.mostrar_ocultas))
        opcoes.adicionar(ttk.Checkbutton(opcoes, text="Na saída, uma camada do QGIS para cada cor",
                                         variable=self.separar_por_cor))
        # o que sai da frente quando o desenho e ampliado
        self._partes_da_lista = (barra, quadro, acoes, opcoes)

        # o resumo e o detalhe moram num espaco de altura fixa, de duas linhas de cada: a frase
        # muda sem mexer no desenho (ele pulava 15 pixels ao marcar a primeira camada: "nada
        # escolhido" ocupava duas linhas, e "vai para a conversao", uma; o desenho se
        # reenquadrava no tamanho novo)
        textos = ttk.Frame(e)
        textos.grid(row=4, column=0, sticky="nwe", pady=(t.px(12), 0))
        textos.columnconfigure(0, weight=1)
        self._rotulos_de_texto = (
            ttk.Label(textos, textvariable=self.resumo, style="Forte.TLabel", justify="left",
                      wraplength=t.px(420)),
            ttk.Label(textos, textvariable=self.detalhe, style="Ajuda.TLabel", justify="left",
                      wraplength=t.px(420)))
        self._rotulos_de_texto[0].grid(row=0, column=0, sticky="we")
        self._rotulos_de_texto[1].grid(row=1, column=0, sticky="we", pady=(t.px(2), 0))
        for rotulo in self._rotulos_de_texto:
            quebrar(rotulo)
        def altura(texto, estilo_):
            sonda = ttk.Label(textos, text=texto, style=estilo_)
            medida = sonda.winfo_reqheight()
            sonda.destroy()
            return medida
        folga = t.px(2) + t.px(12)
        # o espaco guardado para a frase e o detalhe, por modo (ver _dispor): um embaixo do
        # outro, duas linhas de cada (o desenho embaixo nao pula quando a frase muda); lado a
        # lado e ampliado, uma de cada (na largura toda, cabe); so a lista, nada (nao ha
        # desenho para pular, e a altura e da lista: no zoom de 125% numa tela de 1366 x 768
        # a reserva comia as linhas da lista)
        self._reserva_dos_textos = {
            "pilha": altura("1\n2", "Forte.TLabel") + altura("1\n2", "Ajuda.TLabel") + folga,
            "lado": altura("1", "Forte.TLabel") + altura("1", "Ajuda.TLabel") + folga,
            "lista": 0}
        e.rowconfigure(4, minsize=self._reserva_dos_textos["pilha"])

        # ---- o desenho
        d = self._lado_do_desenho = ttk.Frame(c)
        d.columnconfigure(0, weight=1)
        d.rowconfigure(0, weight=1)
        self.tela = tk.Canvas(d, width=LARGURA, height=ALTURA, background=_hex(pr.FUNDO),
                              highlightthickness=1, highlightbackground=tema.BORDA_CARTAO,
                              highlightcolor=tema.PRIMARIA, borderwidth=0, takefocus=True)
        self.tela.grid(row=0, column=0, sticky="nsew")
        self.dica = ttk.Label(d, text=DICA_DO_MOUSE, style="Pequena.TLabel", justify="left",
                              wraplength=t.px(600))
        self.dica.grid(row=1, column=0, sticky="we", pady=(t.px(6), 0))
        quebrar(self.dica)
        self._item = self.tela.create_image(0, 0, anchor="nw")
        self._texto = self.tela.create_text(LARGURA / 2, ALTURA / 2, fill=tema.TEXTO_SUAVE,
                                            text="", width=LARGURA - 60, justify="center",
                                            font="TkDefaultFont")
        self.tela.bind("<Configure>", self._ao_redimensionar)
        self.tela.bind("<MouseWheel>", self._roda)
        self.tela.bind("<ButtonPress-1>", self._apertou)
        self.tela.bind("<B1-Motion>", self._arrastou)
        self.tela.bind("<ButtonRelease-1>", self._soltou)
        for tecla in ("<plus>", "<equal>", "<KP_Add>"):
            self.tela.bind(tecla, lambda e: self._zoom_no_centro(FATOR_DO_ZOOM))
        for tecla in ("<minus>", "<KP_Subtract>"):
            self.tela.bind(tecla, lambda e: self._zoom_no_centro(1 / FATOR_DO_ZOOM))
        self.tela.bind("<Key-0>", lambda e: self.ver_tudo())

        # feicoes muito longe do resto: o aviso e a caixa de deixa-las de fora
        self._quadro_fora = ttk.Frame(d)
        self._quadro_fora.columnconfigure(0, weight=1)
        self.rotulo_fora = ttk.Label(self._quadro_fora, textvariable=self.aviso_fora,
                                     style="Aviso.TLabel", justify="left",
                                     wraplength=t.px(420))
        self.rotulo_fora.grid(row=0, column=0, sticky="we")
        quebrar(self.rotulo_fora)
        self.caixa_fora = ttk.Checkbutton(
            self._quadro_fora, text="Deixar de fora essas feições (recomendado)",
            variable=self.ignorar_fora)
        self.caixa_fora.grid(row=1, column=0, sticky="w", pady=(t.px(4), 0))
        self._dispor("pilha")

    # ------------------------------------------------------------------
    # a lista ao lado do desenho, ou em cima dele
    def _dispor(self, modo):
        """"lado": a lista a esquerda e o desenho a direita, os dois com a altura toda.
        "pilha": o desenho embaixo da lista, com a altura que sobra. "lista": so a lista (o
        desenho nao cabe embaixo dela; "Ampliar desenho" mostra)."""
        # a reserva da frase muda tambem com o ampliado (que fica em "pilha"): conferida a cada
        # chamada. Sem o desenho na tela, "Ver tudo" fica cinza; ele nao sai, para o titulo do
        # quadro nao mudar de altura com o modo (ver _arrumar)
        self._lado_da_lista.rowconfigure(
            4, minsize=self._reserva_dos_textos["lado" if self.ampliado else modo])
        self.botao_ver_tudo.state(["disabled"] if modo == "lista" else ["!disabled"])
        if modo == self._modo:
            return
        t = self._t
        self._modo = modo
        c, e, d = self.corpo, self._lado_da_lista, self._lado_do_desenho
        if modo == "lado":
            e.grid(row=0, column=0, sticky="nsew", padx=(0, t.px(20)), pady=0)
            d.grid(row=0, column=1, sticky="nsew", pady=0)
            c.columnconfigure(0, weight=0)
            c.columnconfigure(1, weight=1, minsize=0)
            c.rowconfigure(0, weight=1)
            c.rowconfigure(1, weight=0)
            self.arvore.configure(height=LINHAS_DA_LISTA[0])     # cresce com a coluna
            return
        e.grid(row=0, column=0, sticky="nsew", padx=0, pady=0)
        c.columnconfigure(0, weight=1, minsize=0)
        c.columnconfigure(1, weight=0, minsize=0)
        if modo == "pilha":
            d.grid(row=1, column=0, sticky="nsew", pady=(t.px(12), 0))
            c.rowconfigure(0, weight=0)
            c.rowconfigure(1, weight=1)
        else:
            d.grid_remove()
            c.rowconfigure(0, weight=1)
            c.rowconfigure(1, weight=0)
            self.arvore.configure(height=LINHAS_DA_LISTA[0])     # cresce com a coluna

    @property
    def lado_a_lado(self):
        return self._modo == "lado"

    def _agendar_arrumacao(self, _evento=None):
        if self._depois_arrumar is None:
            self._depois_arrumar = self.after_idle(self._arrumar)

    def _arrumar(self):
        """Escolhe lado a lado ou um embaixo do outro pela largura do painel (ampliado, a lista
        sai e o desenho fica com a largura toda) e, um embaixo do outro, quantas linhas a lista
        mostra: as que cabem deixando ao desenho pelo menos DESENHO_MINIMO."""
        self._depois_arrumar = None
        t = self._t
        largura, altura = self.corpo.winfo_width(), self.corpo.winfo_height()
        if largura <= 1 or altura <= 1:                          # ainda fora da tela
            return
        if self.ampliado:
            self._dispor("pilha")
            return
        if largura >= t.px(LARGURA_LADO_A_LADO):
            self._dispor("lado")
            lista = min(t.px(LARGURA_MAXIMA_DA_LISTA),
                        max(t.px(LARGURA_DA_LISTA), int(largura * PARTE_DA_LISTA)))
            self.corpo.columnconfigure(0, minsize=lista + t.px(20))
            return
        linha = self._altura_da_linha
        # medido pelas pecas, como fica com o desenho embaixo ("pilha"), qualquer que seja o
        # modo de agora: a reserva da frase muda com o modo, e medir o modo atual fazia a
        # "lista" achar que a pilha cabia e a "pilha" achar que nao, sem parar (a janela
        # travava). As pecas em si nao mudam de altura com o modo.
        barra, quadro, acoes, opcoes = self._partes_da_lista
        textos = self._rotulos_de_texto[0].master
        lista_sem_linhas = (
            sum(_altura_com_vao(w) for w in (barra, acoes, opcoes))
            + _vao(quadro) + self.arvore.winfo_reqheight()
            - int(self.arvore.cget("height")) * linha
            + max(self._reserva_dos_textos["pilha"], _altura_com_vao(textos)))
        desenho_sem_tela = sum(_altura_com_vao(w) for w in self._lado_do_desenho.grid_slaves()
                               if w is not self.tela)
        sobra = (altura - lista_sem_linhas - t.px(12) - desenho_sem_tela
                 - t.px(DESENHO_MINIMO))
        if sobra < LINHAS_DA_LISTA[0] * linha:
            self._dispor("lista")
            return
        self._dispor("pilha")
        linhas = min(LINHAS_DA_LISTA[1], sobra // linha)
        if linhas != int(self.arvore.cget("height")):
            self.arvore.configure(height=linhas)

    def _mostrar(self, qual):
        """Mostra o quadro de estado (vazio, carregando, erro...) ou a lista com o desenho."""
        if qual == "corpo":
            self.quadro_estado.grid_remove()
            self.corpo.grid(row=1, column=0, sticky="nsew")
        else:
            self.corpo.grid_remove()
            self.quadro_estado.grid(row=1, column=0, sticky="nsew")

    # ------------------------------------------------------------------
    # estados
    def _estado(self, estado, mensagem=""):
        if estado != "pronto":
            self.ampliar(False)              # sem desenho, nada pode ficar escondido
        self.estado = estado
        self.mensagem_de_estado.set(mensagem)
        self._mostrar("corpo" if estado == "pronto" else "estado")
        if estado == "pronto":
            self._ferramentas.grid()
        else:
            self._ferramentas.grid_remove()
        nome, cor = self.ICONE_DO_ESTADO.get(estado, ("camadas", tema.POLEGAR_HOVER))
        self.icone_estado.configure(image=self._t.icone(nome, cor, 40) or "")
        if estado == "carregando":
            self.progresso.grid(row=3, column=0, pady=(self._t.px(16), 0))
            self.progresso.start(14)
        else:
            self.progresso.stop()
            self.progresso.grid_remove()
        if estado == "erro":
            self.botao_repetir.grid(row=4, column=0, pady=(self._t.px(16), 0))
        else:
            self.botao_repetir.grid_remove()

    def botao_tentar_de_novo_visivel(self):
        return bool(self.botao_repetir.winfo_manager())

    def limpar(self):
        """Volta ao comeco: nenhum desenho. Descarta qualquer leitura em andamento."""
        self._token += 1
        self._caminho = None
        self.previa = None
        self.vista = self._regiao = None
        self.ids = None
        self.liberar()
        self._estado("vazio", "Escolha o desenho do AutoCAD no passo 1 e as camadas "
                              "dele aparecem aqui, com uma prévia.")

    def carregar(self, caminho):
        """Le o desenho em segundo plano. O DWG passa antes pelo ODA."""
        self._token += 1
        token = self._token
        self._caminho = caminho
        self.previa = None
        self.liberar()
        self._estado("carregando", "Lendo o desenho...")

        def trabalhar():
            dxf = caminho
            try:
                if caminho.lower().endswith(".dwg"):
                    if not dwg.disponivel():
                        raise convert.ErroConversao(dwg.MENSAGEM_AUSENTE)
                    self._fila.put((token, "msg", "Convertendo o DWG com o ODA File "
                                    "Converter (alguns segundos)..."))
                    dxf = dwg.dwg_para_dxf(caminho)
                if token == self._token:
                    self._fila.put((token, "msg", "Lendo as camadas do desenho..."))
                    lida = previa.ler(dxf)
                    if token == self._token:
                        self._fila.put((token, "ok", (lida, dxf, dxf != caminho)))
                        return
                if dxf != caminho:
                    # leitura descartada no meio (desmarcou a caixa ou trocou de arquivo): a
                    # janela nao vai mais ler a fila, entao a copia do cliente some aqui
                    dwg.apagar_temporario(dxf)
            except Exception as erro:
                if dxf != caminho:
                    # a leitura falhou depois do ODA: a copia do desenho do cliente nao serve
                    dwg.apagar_temporario(dxf)
                self._fila.put((token, "erro", erro))

        threading.Thread(target=trabalhar, daemon=True).start()
        self._recolher()

    def _recolher(self):
        """Traz para a janela o que a thread deixou na fila."""
        self._depois_fila = None
        try:
            while True:
                token, tipo, carga = self._fila.get_nowait()
                if token != self._token:
                    if tipo == "ok" and carga[2]:            # DXF temporario de uma leitura antiga
                        self._pendentes.append(os.path.dirname(os.path.dirname(carga[1])))
                    continue
                if tipo == "msg":
                    self.mensagem_de_estado.set(carga)
                elif tipo == "ok":
                    lida, dxf, temporario = carga
                    if temporario:
                        self._pendentes.append(os.path.dirname(os.path.dirname(dxf)))
                    # por tras da cortina: a lista, o desenho e o resto do painel chegam
                    # juntos, e nao aos pedacos
                    cortina.de_uma_vez(
                        self, lambda lida=lida, dxf=dxf: self.definir_previa(lida,
                                                                            dxf_pronto=dxf))
                elif tipo == "erro":
                    self._falhou(carga)
        except queue.Empty:
            pass
        if self.estado == "carregando":
            self._depois_fila = self.after(80, self._recolher)

    def _falhou(self, erro):
        self.ao_registrar("Não consegui ler o desenho: %s" % erro)
        if isinstance(erro, (convert.ErroConversao, dwg.ErroDWG)):
            texto = str(erro)
        else:
            texto = ("Não consegui ler este desenho. Ele pode estar corrompido ou ser de "
                     "uma versão que o programa não abre. Os detalhes estão no quadro "
                     "\"O que aconteceu\".")
        self._estado("erro", texto)

    def _tentar_de_novo(self):
        if self._caminho:
            self.carregar(self._caminho)

    def definir_previa(self, lida, dxf_pronto=None):
        """Mostra a lista e o desenho de uma Previa ja lida."""
        self.previa = lida
        self.dxf_pronto = dxf_pronto
        # as linhas do desenho anterior saem antes (nem as cores abertas nelas valem mais)
        self.arvore.delete(*self.arvore.get_children())
        self._iid, self._nome_de, self._abertas = {}, {}, set()
        self._recalcular_itens()
        if not lida.camadas:
            # o GDAL abre ate arquivo quebrado como um DXF vazio
            self._estado("erro", "Não encontrei nada para desenhar neste arquivo. Ele pode "
                                 "estar vazio, corrompido ou ser de um formato que o "
                                 "programa não lê.")
            return
        if not any(c.tem_geometria for c in lida.camadas):
            self._estado("sem_geometria",
                         "Este desenho não tem pontos, linhas nem áreas para converter "
                         "(só textos ou hachuras).")
            return
        self._sem_aviso_de_ocultas = True            # desenho novo: volta a mostrar so o ligado
        self.mostrar_ocultas.set(False)
        self._sem_aviso_de_ocultas = False
        # abre sem nada marcado: o negrito so diz algo se for o que a pessoa escolheu
        self.cores_marcadas = set()
        self.escolhidas = set()
        self.destaque = None
        self.vista = self._regiao = None
        self.busca.set("")
        self.aviso_busca.set("")
        self.rotulo_busca.place_forget()
        self.detalhe.set("")
        self._avisar_feicoes_longe()
        self._estado("pronto")
        self._popular()
        # a lista e o desenho ja no lugar certo (lado a lado, um embaixo do outro...) antes do
        # primeiro desenho: antes ele saia no tamanho de antes de a tela se arrumar e era
        # refeito duas vezes, com o mapa pulando de lugar
        self.update_idletasks()
        self._arrumar()
        self.update_idletasks()
        self.ver_tudo()

    def _avisar_feicoes_longe(self):
        p = self.previa
        if not p.fora_total:
            self.aviso_fora.set("")
            self._quadro_fora.grid_remove()
            return
        d = p.distancia_fora
        distancia = ("%.0f km" % (d / 1000.0)) if self.unidade_em_metros else "%.4g unidades" % d
        nomes = ", ".join(c.nome for c in p.camadas if c.fora)[:90]
        if p.fora_total == 1:
            self.aviso_fora.set(
                "1 feição (%s) está a até %s do desenho. Parece lixo do desenho: "
                "na entrega cairia longe do terreno, e a prévia ignora ela."
                % (nomes, distancia))
        else:
            self.aviso_fora.set(
                "%d feições (%s) estão a até %s do desenho. Parecem lixo do desenho: "
                "na entrega cairiam longe do terreno, e a prévia ignora elas."
                % (p.fora_total, nomes, distancia))
        self._quadro_fora.grid(row=2, column=0, sticky="we", pady=(self._t.px(8), 0))
        self.ignorar_fora.set(True)

    # ------------------------------------------------------------------
    # a lista
    #
    # Uma linha por camada; a camada de mais de uma cor abre (a setinha) uma linha por cor.
    # Por dentro, o que se marca e sempre a cor de uma camada (`cores_marcadas`, chaves
    # (camada, cor) das previa.Unidade): marcar a camada marca todas as cores dela que a lista
    # mostra. A caixa de cada linha tem tres estados (ver estado_da_caixa).
    def _recalcular_itens(self):
        p = self.previa
        self.indice = {u.chave: n for n, u in enumerate(p.unidades)}     # chave -> id no desenho
        self._unidades_de = collections.defaultdict(list)
        for u in p.unidades:
            self._unidades_de[u.camada].append(u)
        self._camadas = {c.nome: c for c in p.camadas}                   # chave -> item
        self._camadas.update({u.chave: u for u in p.unidades})
        self._nome_cor = {}
        for camada, unidades in self._unidades_de.items():
            if camada == p.nome_das_imagens:        # cada imagem tem o nome dela, nao o de uma cor
                self._nome_cor.update({u.chave: u.rotulo for u in unidades})
                continue
            nomes = [dxf_estilo.nome_para_ler(u.cor) for u in unidades]
            for u, nome in zip(unidades, nomes):
                # duas cores parecidas na mesma camada: o codigo desempata
                self._nome_cor[u.chave] = (nome if nomes.count(nome) == 1
                                           else "%s (%s)" % (nome, u.cor))

    def _das_imagens(self, chave):
        """A chave e a da camada das imagens ou a de uma imagem dentro dela."""
        nome = self.previa.nome_das_imagens
        return nome is not None and (chave == nome
                                     or (isinstance(chave, tuple) and chave[0] == nome))

    def nome_da_cor(self, chave):
        """Como a cor (camada, cor) se chama na lista: "azul", "marrom"..."""
        return self._nome_cor.get(chave) or dxf_estilo.nome_para_ler(chave[1])

    def _mostra(self, item):
        """A lista mostra as desligadas no AutoCAD so com a caixinha."""
        return self.mostrar_ocultas.get() or not item.oculta

    def _cores_que_mostra(self, camada):
        return [u for u in self._unidades_de.get(camada, ()) if self._mostra(u)]

    def _exibidas(self):
        """As chaves (camada, cor) que entram no desenho: as que a lista mostra e tem pontos,
        linhas, areas, textos, hachuras ou figuras."""
        return {u.chave for u in self.previa.unidades if self._mostra(u) and u.tem_desenho}

    def _alvo(self, chave):
        """As cores que a caixa da linha marca: a propria cor ou, na camada, as cores dela
        que a lista mostra. Vazio se nao ha o que levar."""
        if isinstance(chave, tuple):
            return [chave] if self._camadas[chave].tem_desenho else []
        return [u.chave for u in self._cores_que_mostra(chave) if u.tem_desenho]

    def _dentro(self, gid, chave):
        g = self.previa.grupos[gid]
        return (g.camada, g.cor) == chave if isinstance(chave, tuple) else g.camada == chave

    def _escolhidas_em(self, chave, fora_das_marcadas=False):
        """[linhas, textos] escolhidos no desenho dentro da camada ou da cor (so os que nao
        estao numa cor marcada, se pedido: esses ja vao com ela)."""
        n = [0, 0]
        for gid in self.escolhidas:
            g = self.previa.grupos[gid]
            if fora_das_marcadas and (g.camada, g.cor) in self.cores_marcadas:
                continue
            if self._dentro(gid, chave):
                n[g.texto is not None] += 1
        return n

    def estado_da_caixa(self, chave):
        """"marcada": vai inteira; "parcial": vai uma parte (algumas cores, ou linhas e textos
        escolhidos no desenho); "vazia": nada dela vai."""
        alvo = self._alvo(chave)
        marcadas = sum(1 for k in alvo if k in self.cores_marcadas)
        if alvo and marcadas == len(alvo):
            return "marcada"
        if marcadas or any(self._escolhidas_em(chave)):
            return "parcial"
        return "vazia"

    @property
    def marcadas(self):
        """As camadas inteiras marcadas (todas as cores que a lista mostra)."""
        if self.previa is None:
            return set()
        return {camada for camada in {k[0] for k in self.cores_marcadas}
                if self._alvo(camada) and all(k in self.cores_marcadas
                                              for k in self._alvo(camada))}

    def _o_que_vai(self, chave):
        """A coluna "Na conversao": "tudo", "so azul", "1 linha escolhida", ou nada."""
        if self.estado_da_caixa(chave) == "marcada":
            return "tudo"
        partes = []
        if not isinstance(chave, tuple):
            alvo = self._alvo(chave)
            cores = [k for k in alvo if k in self.cores_marcadas]
            if len(cores) > 2:
                partes.append("%d de %d %s" % (len(cores), len(alvo),
                                               "imagens" if self._das_imagens(chave)
                                               else "cores"))
            elif cores:
                partes.append("só " + " e ".join(self.nome_da_cor(k) for k in cores))
        linhas, textos = self._escolhidas_em(chave, fora_das_marcadas=True)
        if linhas or textos:
            partes.append(contar_escolhidas(linhas, textos))
        return " + ".join(partes)

    def _o_que_tem(self, chave):
        item = self._camadas[chave]
        texto = item.resumo(" · ") or "vazia"
        if item.oculta:
            texto += " · desligada"
        return texto

    def cores_da_amostra(self, chave):
        """As cores da amostra ao lado da caixa: as da camada (ate MAX_AMOSTRAS, a mais usada
        primeiro), ou a da cor."""
        if self._das_imagens(chave):
            return [previa.COR_DAS_IMAGENS]                 # a "cor" delas so as identifica
        if isinstance(chave, tuple):
            return [chave[1]]
        return [u.cor for u in self._cores_que_mostra(chave)][:MAX_AMOSTRAS]

    def _imagem_da_linha(self, chave):
        item = self._camadas[chave]
        return self._fotos.desenhar(self.estado_da_caixa(chave), self.cores_da_amostra(chave),
                                    ativa=item.tem_desenho,
                                    lugares=1 if isinstance(chave, tuple) else MAX_AMOSTRAS)

    def _etiquetas(self, chave):
        item = self._camadas[chave]
        etiquetas = []
        if item.oculta or not item.tem_desenho:
            etiquetas.append("apagada")
        if self.estado_da_caixa(chave) != "vazia":
            etiquetas.append("marcada")             # vai para a conversao: negrito
        return tuple(etiquetas)

    def _contagem_escolhidas(self):
        """(linhas, textos) escolhidos no desenho."""
        textos = sum(1 for g in self.escolhidas if self.previa.grupos[g].texto is not None)
        return len(self.escolhidas) - textos, textos

    def _popular(self):
        """Recria as linhas da lista segundo a busca e a caixinha das desligadas."""
        self._silencio = True
        for iid in self.arvore.get_children():
            if self.arvore.item(iid, "open"):
                self._abertas.add(self._nome_de[iid])
            else:
                self._abertas.discard(self._nome_de[iid])
        self.arvore.delete(*self.arvore.get_children())
        self._iid, self._nome_de = {}, {}
        texto = self.busca.get().strip().casefold()
        for n, camada in enumerate(self.previa.camadas):
            if not self._mostra(camada) or (texto and texto not in camada.nome.casefold()):
                continue
            iid = self._inserir("", "c%d" % n, camada.nome, camada.nome)
            cores = self._cores_que_mostra(camada.nome)
            if len(cores) > 1:
                for u in cores:
                    self._inserir(iid, "u%d" % self.indice[u.chave], u.chave,
                                  self.nome_da_cor(u.chave))
                self.arvore.item(iid, open=camada.nome in self._abertas)
        if self.destaque in self._iid:
            self.arvore.selection_set(self._iid[self.destaque])
        self._silencio = False
        self._atualizar_resumo()
        self._agendar_divisorias()

    def _agendar_divisorias(self, _evento=None):
        if self._depois_divisorias is None:
            self._depois_divisorias = self.after_idle(self._ajustar_divisorias)

    def _ajustar_divisorias(self):
        """Poe as linhas entre as colunas onde "O que tem" e "Na conversao" comecam, da
        altura dos titulos ate o fim da lista. O Tk so sabe onde as celulas estao com a lista
        na tela e alguma linha a vista: sem isso, as linhas saem."""
        self._depois_divisorias = None
        caixas = None
        for pai in self.arvore.get_children():
            for iid in (pai,) + tuple(self.arvore.get_children(pai)):
                celulas = [self.arvore.bbox(iid, column=c) for c in ("#0", "conteudo", "vai")]
                if all(celulas):
                    caixas = celulas
                    break
            if caixas:
                break
        if not caixas:
            for linha in self._divisorias:
                linha.place_forget()
            return
        borda, topo = caixas[0][0], caixas[1][1]
        altura = max(1, self.arvore.winfo_height() - topo - borda)
        for linha, celula in zip(self._divisorias, caixas[1:]):
            linha.place(x=celula[0] - 1, y=topo, width=1, height=altura)

    def _inserir(self, pai, iid, chave, texto):
        self._iid[chave] = iid
        self._nome_de[iid] = chave
        self.arvore.insert(pai, "end", iid=iid, text=texto,
                           image=self._imagem_da_linha(chave),
                           values=(self._o_que_tem(chave), self._o_que_vai(chave)),
                           tags=self._etiquetas(chave))
        return iid

    def nomes_na_lista(self):
        """As camadas que a lista mostra, na ordem."""
        return [self._nome_de[i] for i in self.arvore.get_children()]

    def cores_na_lista(self, camada):
        """As cores (camada, cor) dentro da camada na lista; vazio se ela tem uma cor so."""
        iid = self._iid.get(camada)
        return [self._nome_de[i] for i in self.arvore.get_children(iid)] if iid else []

    def selecionada(self):
        sel = self.arvore.selection()
        return self._nome_de.get(sel[0]) if sel else None

    def _atualizar_camada(self, camada):
        """Refaz a linha da camada e as das cores dela (a caixa, as colunas, o negrito)."""
        for chave in [camada] + [u.chave for u in self._unidades_de.get(camada, ())]:
            iid = self._iid.get(chave)
            if iid:
                self.arvore.item(iid, image=self._imagem_da_linha(chave),
                                 values=(self._o_que_tem(chave), self._o_que_vai(chave)),
                                 tags=self._etiquetas(chave))

    def _atualizar_linhas(self):
        for camada in self.nomes_na_lista():
            self._atualizar_camada(camada)

    def _atualizar_resumo(self):
        """O que vai para a conversao, numa frase."""
        # as imagens contam a parte: "2 imagens", e nao "1 camada inteira"
        imagens = sum(1 for k in self.cores_marcadas if self._das_imagens(k))
        inteiras = {c for c in self.marcadas if not self._das_imagens(c)}
        partes_de = {k[0] for k in self.cores_marcadas
                     if not self._das_imagens(k)} - inteiras
        linhas = textos = 0
        for gid in self.escolhidas:
            g = self.previa.grupos[gid]
            if (g.camada, g.cor) not in self.cores_marcadas:
                if g.texto is None:
                    linhas += 1
                else:
                    textos += 1
        if not (inteiras or partes_de or linhas or textos or imagens):
            self.resumo.set("Nada escolhido ainda: marque as camadas na lista ou clique no "
                            "desenho.")
            return
        partes = []
        if inteiras:
            partes.append("%d %s" % (len(inteiras), "camada inteira" if len(inteiras) == 1
                                     else "camadas inteiras"))
        if partes_de:
            partes.append("parte das cores de %d %s" % (
                len(partes_de), "camada" if len(partes_de) == 1 else "camadas"))
        if linhas or textos:
            partes.append("%s no desenho" % contar_escolhidas(linhas, textos))
        if imagens:
            partes.append(quantos(imagens, "imagem", "imagens"))
        frase = partes[0] if len(partes) == 1 else "%s e %s" % (", ".join(partes[:-1]),
                                                                  partes[-1])
        self.resumo.set("Vai para a conversão: %s." % frase)

    def _ao_alternar_ocultas(self, *_):
        """A caixinha das desligadas mudou: refaz a lista e o desenho."""
        if self.previa is None or self.estado != "pronto" or self._sem_aviso_de_ocultas:
            return
        if not self.mostrar_ocultas.get():
            # o que a lista nao mostra mais nao pode ir para a conversao
            tirar = {k for k in self.cores_marcadas if self._camadas[k].oculta}
            self.cores_marcadas -= tirar
            avisos = []
            tirar_imagens = {k for k in tirar if self._das_imagens(k)}
            tirar_camadas = tirar - tirar_imagens
            if tirar_camadas:
                n = len({k[0] for k in tirar_camadas})
                avisos.append("%s no AutoCAD %s."
                              % (quantos(n, "camada desligada", "camadas desligadas"),
                                 forma(n, "foi desmarcada", "foram desmarcadas")))
            if tirar_imagens:                   # as imagens nao sao camada: tem frase propria
                n = len(tirar_imagens)
                avisos.append("%s em camada desligada no AutoCAD %s."
                              % (quantos(n, "imagem", "imagens"),
                                 forma(n, "foi desmarcada", "foram desmarcadas")))
            sumidas = {g for g in self.escolhidas if self.previa.grupos[g].oculta}
            self.escolhidas -= sumidas
            if sumidas:
                n = len(sumidas)
                avisos.append("%s em camada desligada no AutoCAD %s."
                              % (quantos(n, "linha escolhida", "linhas escolhidas"),
                                 forma(n, "foi tirada", "foram tiradas")))
            if avisos:
                self.detalhe.set(" ".join(avisos))
            if self.destaque is not None and not self._mostra(self._camadas[self.destaque]):
                self.destaque = None
        self._popular()
        self.ver_tudo()

    def alternar(self, chave):
        """A caixa da linha (camada ou cor): vazia ou pela metade, passa a levar tudo; tudo,
        passa a nada -- e "nada" tira tambem as linhas e textos escolhidos nela."""
        alvo = self._alvo(chave)
        if not alvo:
            return
        if self.estado_da_caixa(chave) == "marcada":
            self.cores_marcadas.difference_update(alvo)
            self.escolhidas = {g for g in self.escolhidas if not self._dentro(g, chave)}
        else:
            self.cores_marcadas.update(alvo)
        self._atualizar_camada(chave[0] if isinstance(chave, tuple) else chave)
        self._atualizar_resumo()
        self._renderizar()

    def marcar_todas(self):
        """Marca tudo o que tem desenho entre o que a lista mostra: pontos, linhas, areas,
        textos, hachuras ou figuras. Camada so de textos entra tambem, porque os textos
        (e as hachuras) vao para a conversao pela camada marcada."""
        for nome in self.nomes_na_lista():
            self.cores_marcadas.update(self._alvo(nome))
        self._atualizar_linhas()
        self._atualizar_resumo()
        self._renderizar()

    def desmarcar_todas(self):
        """Tira as marcas das camadas que a lista mostra e todas as linhas escolhidas."""
        na_lista = set(self.nomes_na_lista())
        self.cores_marcadas = {k for k in self.cores_marcadas if k[0] not in na_lista}
        self.escolhidas = set()
        self._atualizar_linhas()
        self._atualizar_resumo()
        self._renderizar()

    def filtrar(self, texto, _do_campo=False):
        if not _do_campo:
            self.busca.set(texto)            # dispara o filtro de novo pelo campo
            return
        if self.previa is None:
            return
        self._popular()
        texto = texto.strip()
        if texto and not self._iid:
            self.aviso_busca.set("Nenhuma camada tem \"%s\" no nome. Use \"Limpar busca\" "
                                 "para ver todas." % texto)
            self.rotulo_busca.place(in_=self.arvore, relx=0.5, rely=0.55, anchor="center")
        else:
            self.aviso_busca.set("")
            self.rotulo_busca.place_forget()

    def selecionar(self, chave):
        if chave not in self._iid:
            self.busca.set("")
        if chave in self._iid:
            self._silencio = True
            iid = self._iid[chave]
            pai = self.arvore.parent(iid)
            if pai:
                self.arvore.item(pai, open=True)
            self.arvore.selection_set(iid)
            self.arvore.see(iid)
            self._silencio = False
        self._definir_destaque(chave)

    def _ao_selecionar(self, _evento=None):
        if self._silencio:
            return
        self._definir_destaque(self.selecionada())

    def _definir_destaque(self, chave):
        self.destaque = chave
        if chave is None:
            self.detalhe.set("")
        else:
            item = self._camadas[chave]
            if isinstance(chave, tuple):
                nome = "%s, %s" % (chave[0], self.nome_da_cor(chave))
            else:
                nome = item.nome
            texto = "%s: %s." % (nome, item.resumo() or "vazia")
            if item.oculta:
                texto += " Desligada no AutoCAD: só vai se marcar a caixa."
            if self._das_imagens(chave):
                varias = (chave == self.previa.nome_das_imagens
                          and len(self._unidades_de[chave]) > 1)
                texto += (" O clique no desenho não escolhe imagens: marque a caixa para levar "
                          "todas, ou abra a linha pela setinha e marque só as que quer."
                          if varias else
                          " O clique no desenho não escolhe imagens: marque a caixa para levá-la.")
            elif (item.tem_desenho and not item.tem_geometria
                    and not item.contagem.get("texto")):
                texto += " O clique no desenho não escolhe hachuras: vão com a caixa."
            self.detalhe.set(texto)
        self._renderizar()

    def _clique_na_lista(self, evento):
        """Clicar na caixa (ou na amostra de cor ao lado) marca e desmarca; na setinha, abre
        as cores; no resto da linha, so seleciona."""
        iid = self.arvore.identify_row(evento.y)
        if not iid or self.arvore.identify_element(evento.x, evento.y) != "image":
            return None
        self.alternar(self._nome_de[iid])
        return "break"

    def _espaco(self, _evento):
        chave = self.selecionada()
        if chave is not None:
            self.alternar(chave)
        return "break"

    # ------------------------------------------------------------------
    # o desenho
    def tamanho(self):
        w, h = self.tela.winfo_width(), self.tela.winfo_height()
        if w < 50 or h < 50:                 # ainda nao apareceu na tela
            w, h = int(self.tela["width"]), int(self.tela["height"])
        return w, h

    def ver_tudo(self):
        """Enquadra tudo o que aparece no desenho (nao so o que esta marcado)."""
        if self.previa is None or self.estado != "pronto":
            return
        caixa = self.previa.caixa_de_itens([self._camadas[c] for c in self._exibidas()],
                                           com_ocultas=self.mostrar_ocultas.get())
        self._regiao = (caixa, self._t.px(MARGEM_DO_VER_TUDO)) if caixa else None
        self._enquadrar()
        self._renderizar()

    def _enquadrar(self):
        """A vista que mostra a regiao pedida, inteira e no centro, no tamanho atual da tela."""
        if self._regiao is None:
            self.vista = None
            return
        caixa, margem = self._regiao
        largura, altura = self.tamanho()
        self.vista = pr.ajustar(caixa, largura, altura, margem=margem)

    def _lembrar_regiao(self):
        """Depois do zoom ou do arrasto, o que aparece passa a ser o que a pessoa quer ver."""
        if self.vista is not None:
            self._regiao = (pr.regiao_visivel(self.vista, *self.tamanho()), 0)

    def alternar_ampliado(self):
        # por tras da cortina: os passos saem (ou voltam) e a janela inteira se rearruma
        cortina.de_uma_vez(self, lambda: self.ampliar(not self.ampliado))

    def ampliar(self, ligar=True):
        """O desenho grande: sem a lista de camadas, e quem esta em volta (a aba) esconde
        os passos da conversao, para o desenho ocupar a janela. Esc ou o mesmo botao
        voltam ao normal. So amplia quando ha desenho na tela."""
        ligar = bool(ligar) and self.estado == "pronto"
        if ligar == self.ampliado:
            return
        self.ampliado = ligar
        for parte in self._partes_da_lista:
            if ligar:
                parte.grid_remove()
            else:
                parte.grid()                 # volta com as mesmas opcoes de antes
        self.botao_ampliar.configure(text="Voltar ao normal (Esc)" if ligar else "Ampliar desenho",
                                     image=self._t.icone("reduzir" if ligar else "ampliar") or "")
        if ligar:
            self._dispor("pilha")
        self._arrumar()
        topo = self.winfo_toplevel()
        if ligar:
            self._esc = topo.bind(
                "<Escape>", lambda _e: cortina.de_uma_vez(self, lambda: self.ampliar(False)),
                add="+")
            self.tela.focus_set()
        else:
            self._soltar_esc()
        self.ao_ampliar(ligar)

    def _soltar_esc(self):
        if self._esc:
            try:
                self.winfo_toplevel().unbind("<Escape>", self._esc)
            except tk.TclError:
                pass
            self._esc = None

    def mensagem_do_desenho(self):
        return self.tela.itemcget(self._texto, "text")

    def _renderizar(self):
        if self.previa is None or self.estado != "pronto":
            return
        largura, altura = self.tamanho()
        # cada cor de cada camada tem o seu id no desenho (ver _recalcular_itens)
        desenhos = pr.montar_desenhos(self.previa, self._exibidas(), self.indice,
                                      marcadas=self.cores_marcadas,
                                      com_ocultas=self.mostrar_ocultas.get(),
                                      por_cor=True, linhas_marcadas=self.escolhidas)
        if not desenhos or self.vista is None:
            self.ids = self.imagem = None
            self.tela.itemconfigure(self._item, image="")
            if not self.mostrar_ocultas.get() and any(
                    c.oculta and c.tem_desenho for c in self.previa.camadas):
                texto = ("No AutoCAD, todas as camadas deste desenho estão desligadas. "
                         "Marque \"Mostrar camadas desligadas no AutoCAD\" para ver o desenho.")
            else:
                texto = "Nenhuma camada tem pontos, linhas ou áreas para desenhar."
            self.tela.itemconfigure(self._texto, text=texto, width=max(120, largura - 48))
            self.tela.coords(self._texto, largura / 2, altura / 2)
            return
        self.tela.itemconfigure(self._texto, text="")
        self._tamanho_desenhado = (largura, altura)
        img, self.ids = pr.desenhar(desenhos, self.vista, largura, altura,
                                    destaque=self._ids_do_destaque())
        self.imagem = img
        self._foto = tk.PhotoImage(master=self.tela, data=pr.para_ppm(img))
        self.tela.itemconfigure(self._item, image=self._foto)
        self.tela.coords(self._item, 0, 0)

    def _ids_do_destaque(self):
        """Os ids, no desenho, da linha escolhida na lista: todas as cores da camada, ou a
        cor."""
        if self.destaque is None:
            return None
        if isinstance(self.destaque, tuple):
            return {self.indice[self.destaque]}
        return {self.indice[u.chave] for u in self._unidades_de.get(self.destaque, ())}

    def _agendar_render(self, espera=30, funcao=None):
        if self._depois_render:
            self.after_cancel(self._depois_render)
        self._depois_render = self.after(espera, funcao or self._render_agendado)

    def _render_agendado(self):
        self._depois_render = None
        self._renderizar()

    def _ao_redimensionar(self, evento):
        if self.previa is None or self.estado != "pronto":
            return
        if evento.width < 50 or evento.height < 50:
            return                          # a tela ainda esta se arrumando
        if self.vista is not None and self.tamanho() == self._tamanho_desenhado:
            # so mudou de lugar, ou voltou ao tamanho do desenho: nada a refazer (e o zoom da
            # roda, se estiver para ser desenhado, nao e cancelado)
            return
        # refeito quando o tamanho parar de mudar; ate la, o desenho e a vista continuam os
        # de antes (o clique no desenho continua certo)
        self._agendar_render(ESPERA_DO_TAMANHO, self._render_do_tamanho)
        cortina.antes_de_sair(self, self._render_do_tamanho_ja)

    def _render_do_tamanho_ja(self):
        if self._depois_render:
            self.after_cancel(self._depois_render)
            self._depois_render = None
        self._render_do_tamanho()

    def _render_do_tamanho(self):
        self._depois_render = None
        if self.previa is None or self.estado != "pronto":
            return
        if self.vista is None or self._regiao is None:
            self.ver_tudo()
            return
        if self.tamanho() == self._tamanho_desenhado:
            return                          # ja esta desenhado neste tamanho
        # o que a pessoa pediu para ver continua inteiro e no centro: tela maior, desenho maior
        self._enquadrar()
        self._renderizar()

    def _roda(self, evento):
        if self.vista is None:
            return
        self.vista.zoom(FATOR_DO_ZOOM if evento.delta > 0 else 1 / FATOR_DO_ZOOM,
                        evento.x, evento.y)
        self._lembrar_regiao()
        self._agendar_render()

    def _zoom_no_centro(self, fator):
        if self.vista is None:
            return
        largura, altura = self.tamanho()
        self.vista.zoom(fator, largura / 2, altura / 2)
        self._lembrar_regiao()
        self._agendar_render()

    def _apertou(self, evento):
        self.tela.focus_set()
        self._arrasto = [evento.x, evento.y, 0, 0]

    def _arrastou(self, evento):
        if not self._arrasto or self.vista is None:
            return
        a = self._arrasto
        dx, dy = evento.x - a[0], evento.y - a[1]
        self.tela.move(self._item, dx - a[2], dy - a[3])      # so move a imagem; redesenha ao soltar
        a[2], a[3] = dx, dy

    def _soltou(self, evento):
        a, self._arrasto = self._arrasto, None
        if not a:
            return
        if abs(a[2]) + abs(a[3]) < self._t.px(LIMITE_DO_CLIQUE):
            self.clicar(evento.x, evento.y, ctrl=bool(getattr(evento, "state", 0) & CONTROL))
        elif self.vista is not None:
            self.vista.deslocar(a[2], a[3])
            self._lembrar_regiao()
            self._renderizar()

    def _linha_em(self, x, y):
        """O id do grupo (a linha ou o texto) que esta no pixel (x, y) ou perto dele, ou None.

        Dentro da caixa de um texto (a altura da letra ao longo da linha, mais uns pixels),
        e o texto. Fora, o mapa de pixels diz qual camada (ou cor) esta ali e a conta no
        desenho diz qual linha dela."""
        if self.ids is None or self.vista is None:
            return None
        dx, dy = self.vista.para_desenho(x, y)
        camadas = {k[0] for k in self._exibidas()}
        texto = self.previa.achar_texto(dx, dy, self._t.px(FOLGA_DO_TEXTO) / self.vista.escala,
                                        camadas)
        if texto is not None:
            return texto
        indice = pr.camada_em(self.ids, x, y)
        if indice is None:
            return None
        u = self.previa.unidades[indice]
        return self.previa.achar_grupo(dx, dy, self._t.px(RAIO_DO_CLIQUE) / self.vista.escala,
                                       u.camada,
                                       u.cor, com_ocultas=self.mostrar_ocultas.get())

    def _texto_da_linha(self, gid):
        g = self.previa.grupos[gid]
        cor = self.nome_da_cor((g.camada, g.cor))
        if g.texto is not None:
            escrito = " ".join(g.texto.split())
            if len(escrito) > 70:
                escrito = escrito[:67] + "..."
            return "Texto escolhido na camada %s (%s): \"%s\"" % (g.camada, cor, escrito)
        if g.pecas == 1:
            return "Linha escolhida na camada %s (%s)." % (g.camada, cor)
        return "Linha escolhida na camada %s (%s), feita de %d peças ligadas pelas pontas." % (
            g.camada, cor, g.pecas)

    def clicar(self, x, y, ctrl=False):
        """Clique no desenho: escolhe a linha que esta ali (as pecas que se encostam pelas
        pontas) ou o texto, e nao a camada nem a cor inteira. Com Ctrl, soma (ou tira) a
        escolha das ja feitas e nao mexe nas camadas marcadas; sem Ctrl, ela passa a ser a
        unica coisa escolhida. Clicar no vazio nao mexe em nada: so tira o destaque da lista."""
        gid = self._linha_em(x, y)
        if gid is None:
            self._silencio = True
            self.arvore.selection_remove(*self.arvore.selection())
            self._silencio = False
            self._definir_destaque(None)
            return
        if ctrl:
            self.escolhidas ^= {gid}
        else:
            self.cores_marcadas = set()
            self.escolhidas = {gid}
        self._silencio = True
        self.arvore.selection_remove(*self.arvore.selection())
        self._silencio = False
        self.destaque = None                   # o contorno branco seria da camada inteira
        self._atualizar_linhas()
        self._atualizar_resumo()
        self.detalhe.set(self._texto_da_linha(gid) if gid in self.escolhidas else
                         "Texto tirado da escolha." if self.previa.grupos[gid].texto is not None
                         else "Linha tirada da escolha.")
        self._renderizar()

    # ------------------------------------------------------------------
    def selecao(self):
        """O que a conversao precisa saber: camadas inteiras, linhas e textos escolhidos um a
        um (`feicoes`, ids do GDAL; `linhas` e `textos` dizem quantos de cada), DXF pronto e a
        caixa a descartar.

        `cores` ({camada: {cores}}) so tem as camadas pela metade (algumas cores marcadas): a
        camada inteira vai sem filtro, ou None se nenhuma esta pela metade. `separar_por_cor`
        sao as camadas de mais de uma cor que a opcao "uma camada do QGIS para cada cor"
        divide na saida. `imagens` sao os ids das imagens marcadas na linha das imagens
        (imagens_cad.id_da_figura e id_da_imagem) e `total_de_imagens` quantas o desenho tem."""
        caixa = None
        if self.previa is None:
            return {"camadas": set(), "cores": None, "separar_por_cor": set(), "feicoes": set(),
                    "linhas": 0, "textos": 0, "dxf": self.dxf_pronto, "caixa": None,
                    "imagens": set(), "total_de_imagens": 0}
        if self.previa.fora_total and self.ignorar_fora.get():
            caixa = self.previa.caixa_area
        feicoes = {f for g in self.escolhidas for f in self.previa.grupos[g].fids}
        linhas, textos = self._contagem_escolhidas()
        # as imagens nao sao camada do AutoCAD: vao a parte, pelo id de cada uma
        imagens = {self.previa.imagens_por_chave[k].id for k in self.cores_marcadas
                   if self._das_imagens(k)}
        camadas = {k[0] for k in self.cores_marcadas if not self._das_imagens(k)}
        inteiras = self.marcadas
        cores = {}
        for camada, cor in self.cores_marcadas:
            if camada not in inteiras and not self._das_imagens(camada):
                cores.setdefault(camada, set()).add(cor)
        dividir = set()
        if self.separar_por_cor.get():
            # so sai dividida a camada que tem mais de uma cor no desenho; as linhas escolhidas
            # saem com o nome da cor, como o resto
            tocadas = camadas | {self.previa.grupos[g].camada for g in self.escolhidas}
            dividir = {c for c in tocadas if len(self._unidades_de.get(c, ())) > 1}
        return {"camadas": camadas, "cores": cores or None, "separar_por_cor": dividir,
                "feicoes": feicoes, "linhas": linhas, "textos": textos,
                "dxf": self.dxf_pronto, "caixa": caixa, "imagens": imagens,
                "total_de_imagens": len(self.previa.itens_de_imagem)}

    @property
    def pronto(self):
        return self.estado == "pronto"

    @property
    def caminho(self):
        """O desenho que o painel esta lendo ou mostrando (None se nenhum)."""
        return self._caminho

    def liberar(self, forcar=False):
        """Apaga os DXF temporarios que o ODA deixou (copias do desenho do cliente).

        `forcar` e o programa fechando: alem do que o painel ja conhece, encerra o ODA que
        ainda roda e apaga o que uma thread de leitura em andamento criou e ainda nao
        entregou (`dwg.encerrar`)."""
        if self.em_uso and not forcar:
            return
        if forcar:
            dwg.encerrar()
        restantes = []
        for pasta in self._pendentes:
            nome = os.path.basename(pasta)
            if nome.startswith("conv_dwg_") and os.path.isdir(pasta):
                shutil.rmtree(pasta, ignore_errors=True)
                if os.path.isdir(pasta):
                    restantes.append(pasta)
        self._pendentes = restantes

    def destroy(self):
        for id_ in (self._depois_render, self._depois_fila, self._depois_divisorias,
                    self._depois_arrumar):
            if id_:
                try:
                    self.after_cancel(id_)
                except tk.TclError:
                    pass
        self._token += 1
        self.liberar(forcar=True)
        self._soltar_esc()
        super().destroy()
