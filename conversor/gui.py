# -*- coding: utf-8 -*-
"""Interface grafica. Toda a logica de conversao esta em convert.py.

O visual (cores, letras, botoes) esta em tema.py; as pecas que se repetem (o cartao de cada
passo, a coluna que rola, o "Alterar") em componentes.py; o quadro que mostra como a
conversao terminou, em gui_situacao.py.

Cada aba tem os passos numerados em cartoes, numa coluna que rola quando a tela e pequena, e
embaixo, sempre a vista, o botao de converter. O que quase nunca muda (o sistema de
coordenadas, o formato, as opcoes) fica fechado numa linha de resumo com "Alterar".
"""

import os
import queue
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
from tkinter import filedialog, messagebox, ttk

from . import config, convert, cortina, crs_presets, dwg, dxfio, tema, textos
from .componentes import MARGEM_DA_BARRA, Cartao, Recolhivel, Rolagem, quebrar
from .gui_camadas import PainelCamadas, contar_escolhidas
from .gui_saida import CampoSaida
from .gui_situacao import QuadroDaSituacao

SEM_ROTULO = "(nenhum)"
POR_CAMADA = "(usar o nome da camada de origem)"

FILTRO_VETOR = [("Todos os formatos do QGIS",
                 "*.shp *.gpkg *.geojson *.json *.gml *.tab *.kml"),
                ("Shapefile", "*.shp"), ("GeoPackage", "*.gpkg"),
                ("GeoJSON", "*.geojson *.json"), ("Todos os arquivos", "*.*")]
FILTRO_CAD = [("Desenhos do AutoCAD", "*.dxf *.dwg"),
              ("DXF", "*.dxf"), ("DWG", "*.dwg"), ("Todos os arquivos", "*.*")]

LARGURA_DO_TEXTO = 520          # pixels: onde as frases quebram antes de a janela abrir
# A barra de tarefas do Windows e a barra de titulo da janela, em pixels de uma tela comum
BARRA_DE_TAREFAS, BARRA_DE_TITULO = 48, 32
# Janela mais baixa do que isto (pixels de uma tela comum; o zoom de 125% numa tela de
# 1366 x 768 deixa uns 530): o nome do programa sai de cima, para os passos e a lista de
# camadas ficarem com a altura, e o "Como usar" vai para a direita das abas, se a janela
# tiver a largura minima para ele nao encostar nelas (as abas ficam no meio)
ALTURA_PARA_O_NOME, LARGURA_PARA_A_AJUDA_NAS_ABAS = 600, 800


def caminho_do_guia():
    """O COMO USAR.txt: ao lado do executavel (ver conversor.spec) ou na pasta do projeto.
    None se nao estiver la (o botao "Como usar" nem aparece)."""
    if getattr(sys, "frozen", False):
        pasta = os.path.dirname(sys.executable)
    else:
        pasta = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    caminho = os.path.join(pasta, "COMO USAR.txt")
    return caminho if os.path.isfile(caminho) else None


def abrir_no_windows(caminho):
    """Abre a pasta ou o arquivo com o programa que o Windows usa para ele."""
    try:
        os.startfile(caminho)
        return True
    except Exception:
        return False


def mostrar_se_tiver_texto(rotulo, texto, **opcoes):
    """Troca o texto do rotulo e o esconde quando fica vazio: vazio, ele ainda ocupava uma
    linha em branco entre o campo e o que vem embaixo."""
    rotulo.configure(text=texto, **opcoes)
    if texto:
        rotulo.grid()
    else:
        rotulo.grid_remove()


def nome_curto_do_sistema(epsg):
    """"SIRGAS 2000 / UTM 22S (EPSG 31982)": o nome do menu, sem a regiao."""
    if not epsg:
        return "sistema não escolhido"
    nome = crs_presets.rotulo(epsg).split("  -  ")[0].strip()
    return nome if str(epsg) in nome else "%s (EPSG %s)" % (nome, epsg)


def nota(pai, texto, linha, coluna=0, colunas=1, recuo=0):
    """Uma frase de ajuda, cinza, que quebra na largura de quem a tem."""
    t = tema.aplicar(pai)
    rotulo = ttk.Label(pai, text=texto, style="Ajuda.TLabel", justify="left",
                       wraplength=t.px(LARGURA_DO_TEXTO))
    rotulo.grid(row=linha, column=coluna, columnspan=colunas, sticky="we",
                padx=(t.px(recuo), 0), pady=(t.px(2), 0))
    quebrar(rotulo)
    return rotulo


def titulo_da_parte(pai, texto, linha, primeiro=False):
    """O nome de um grupo de escolhas dentro de um cartao ("Formato do arquivo")."""
    t = tema.aplicar(pai)
    if not primeiro:
        ttk.Separator(pai, orient="horizontal").grid(row=linha, column=0, columnspan=9,
                                                     sticky="we", pady=(t.px(14), t.px(12)))
        linha += 1
    ttk.Label(pai, text=texto, style="Forte.TLabel").grid(row=linha, column=0, columnspan=9,
                                                          sticky="w", pady=(0, t.px(4)))
    return linha + 1


def botao_principal(pai, texto, comando):
    """O botao grande e azul de converter, com a seta (cinza quando desligado)."""
    t = tema.aplicar(pai)
    branca = t.icone("seta", cor="#ffffff", tamanho=18)
    cinza = t.icone("seta", cor=tema.DESLIGADO_TEXTO, tamanho=18)
    imagem = (branca, "disabled", cinza) if branca and cinza else ""
    return ttk.Button(pai, text=texto, command=comando, style="Primario.TButton",
                      image=imagem, compound="right")


class SeletorCRS(ttk.Frame):
    """Menu de sistemas de coordenadas + campo para digitar um EPSG qualquer. `ao_mudar` e
    chamado sempre que o sistema muda, pelo menu, pelo campo ou por definir() (o resumo do
    cartao, fechado, e a unica coisa que a pessoa ve)."""

    def __init__(self, pai, epsg_inicial=crs_presets.PADRAO, ao_mudar=None):
        t = tema.aplicar(pai)
        super().__init__(pai)
        self.ao_mudar = None
        self._rotulos = [texto for _, texto in crs_presets.PRESETS]
        self._codigos = [codigo for codigo, _ in crs_presets.PRESETS]

        self.combo = ttk.Combobox(self, values=self._rotulos, state="readonly", width=38,
                                  height=16)
        self.combo.grid(row=0, column=0, sticky="we")
        self.combo.bind("<<ComboboxSelected>>", self._do_combo)

        self.rotulo_epsg = ttk.Label(self, text="EPSG")
        self.rotulo_epsg.grid(row=0, column=1, padx=(t.px(12), t.px(6)))
        self.entrada = ttk.Entry(self, width=7)
        self.entrada.grid(row=0, column=2)
        self.entrada.bind("<KeyRelease>", self._do_entrada)

        self.aviso = ttk.Label(self, text="", style="Aviso.TLabel", justify="left",
                               wraplength=t.px(LARGURA_DO_TEXTO))
        self.aviso.grid(row=1, column=0, columnspan=3, sticky="we", pady=(t.px(6), 0))
        quebrar(self.aviso)
        self.columnconfigure(0, weight=1)

        self.definir(epsg_inicial)
        self.ao_mudar = ao_mudar

    def definir(self, epsg):
        if epsg is None:
            return
        epsg = int(epsg)
        self.entrada.delete(0, tk.END)
        self.entrada.insert(0, str(epsg))
        if epsg in self._codigos:
            self.combo.set(self._rotulos[self._codigos.index(epsg)])
        else:
            self.combo.set(crs_presets.rotulo(epsg))
        self._atualizar_aviso(epsg)
        self._avisar()

    def obter(self):
        try:
            return int(self.entrada.get().strip())
        except ValueError:
            return None

    def ativar(self, ativo):
        """Liga ou desliga o menu e o campo. Ligado, o menu volta a ser so de escolher (com o
        estado "normal" ele aceitava texto digitado)."""
        self.combo.configure(state="readonly" if ativo else "disabled")
        self.entrada.configure(state="normal" if ativo else "disabled")
        self.rotulo_epsg.configure(state="normal" if ativo else "disabled")

    def _avisar(self):
        if self.ao_mudar:
            self.ao_mudar()

    def _do_combo(self, _evento=None):
        indice = self.combo.current()
        codigo = self._codigos[indice] if 0 <= indice < len(self._codigos) else None
        if codigo is None:              # linha separadora do menu
            self.definir(self.obter() or crs_presets.PADRAO)
            return
        self.definir(codigo)

    def _do_entrada(self, _evento=None):
        epsg = self.obter()
        if epsg and crs_presets.valido(epsg):
            if epsg in self._codigos:
                self.combo.set(self._rotulos[self._codigos.index(epsg)])
            else:
                self.combo.set(crs_presets.rotulo(epsg))
            self._atualizar_aviso(epsg)
        else:
            mostrar_se_tiver_texto(self.aviso, "Código EPSG desconhecido." if epsg else "")
        self._avisar()

    def _atualizar_aviso(self, epsg):
        if not crs_presets.eh_projetado(epsg):
            mostrar_se_tiver_texto(
                self.aviso, "Atenção: este sistema usa graus. No AutoCAD o desenho fica "
                            "minúsculo e não dá para medir. Prefira um UTM.")
        else:
            mostrar_se_tiver_texto(self.aviso, "")


class _Aba(ttk.Frame):
    """O que as duas abas tem igual: a coluna de cartoes que rola, o botao de converter
    embaixo dela (sempre a vista) e a linha que sobra, onde mora o quadro "O que aconteceu"
    quando o desenho esta aberto ao lado (ver App.registro_ao_lado)."""

    def __init__(self, pai, app):
        t = self._t = tema.aplicar(pai)
        super().__init__(pai, style="Fundo.TFrame")
        self.app = app
        self.columnconfigure(0, weight=1)
        self.rolagem = Rolagem(self)
        self.rolagem.grid(row=0, column=0, sticky="nsew")
        self.coluna = self.rolagem.dentro
        self.coluna.columnconfigure(0, weight=1)
        self.linha_do_registro = 2
        self._linhas = 3
        # a coluna dos passos so cresce ate o tamanho dela; a altura que sobra vai para a
        # linha de baixo, e o botao fica logo embaixo do ultimo passo
        self.rowconfigure(0, weight=1)
        self.rowconfigure(self.linha_do_registro, weight=1000)
        self._cartoes = 0

    def cartao(self, titulo):
        self._cartoes += 1
        c = Cartao(self.coluna, titulo, self._cartoes)
        c.grid(row=self._cartoes, column=0, sticky="we",
               pady=(self._t.px(6) if self._cartoes > 1 else 0, 0))
        return c

    def por_o_botao(self, texto):
        self.botao = botao_principal(self, texto, self.converter)
        self.botao.grid(row=1, column=0, sticky="we", pady=(self._t.px(10), 0))

    def mostrar_cartao(self, cartao):
        self.rolagem.mostrar(cartao)


class AbaQgisParaCad(_Aba):
    """QGIS -> AutoCAD."""

    def __init__(self, pai, app):
        super().__init__(pai, app)
        t = self._t
        self.itens = []          # dicts {'caminho', 'camada', 'campos', 'epsg'}

        # ---- 1. camadas
        c = self.cartao("Camadas do QGIS que serão convertidas")
        corpo = c.corpo
        quadro = ttk.Frame(corpo)
        quadro.grid(row=0, column=0, sticky="nsew")
        quadro.columnconfigure(0, weight=1)
        self.lista = tk.Listbox(quadro, height=5, selectmode=tk.EXTENDED, activestyle="none",
                                font="TkDefaultFont", relief="flat", borderwidth=0,
                                highlightthickness=1, highlightbackground=tema.BORDA_CAMPO,
                                highlightcolor=tema.PRIMARIA, background=tema.CARTAO,
                                foreground=tema.TEXTO, selectbackground=tema.PRIMARIA_CLARA,
                                selectforeground=tema.TEXTO, exportselection=False)
        self.lista.grid(row=0, column=0, sticky="nsew")
        barra = ttk.Scrollbar(quadro, orient="vertical", command=self.lista.yview)
        barra.grid(row=0, column=1, sticky="ns", padx=(t.px(4), 0))
        barra.grid_remove()

        def rolar(primeiro, ultimo):
            barra.set(primeiro, ultimo)
            if float(primeiro) <= 0.0 and float(ultimo) >= 1.0:
                barra.grid_remove()
            else:
                barra.grid()
        self.lista.config(yscrollcommand=rolar)
        # a lista vazia diz o que fazer, no meio dela
        self.lista_vazia = ttk.Label(quadro, style="Ajuda.TLabel", justify="center",
                                     wraplength=t.px(300),
                                     text="Nenhuma camada ainda. Clique em \"Adicionar\" e "
                                          "escolha um arquivo do QGIS.")
        botoes = ttk.Frame(corpo)
        botoes.grid(row=0, column=1, sticky="n", padx=(t.px(12), 0))
        botoes.columnconfigure(0, weight=1)
        for i, (texto, icone, comando) in enumerate((("Adicionar…", "adicionar", self.adicionar),
                                                     ("Remover", "remover", self.remover),
                                                     ("Limpar", "limpar", self.limpar))):
            ttk.Button(botoes, text=texto, image=t.icone(icone) or "", command=comando
                       ).grid(row=i, column=0, sticky="we", pady=(t.px(8) if i else 0, 0))
        self._mostrar_a_lista_vazia()

        # ---- 2. coordenadas e opcoes: quase nunca mudam, ficam fechadas num resumo
        c = self.cartao("Coordenadas e opções")
        self._opcoes = r = Recolhivel(c)
        d = r.detalhes
        d.columnconfigure(1, weight=1)
        linha = titulo_da_parte(d, "De onde vêm as camadas", 0, primeiro=True)
        self.rotulo_origem = ttk.Label(d, text="(adicione uma camada)", style="Ajuda.TLabel",
                                       justify="left", wraplength=t.px(LARGURA_DO_TEXTO))
        self.rotulo_origem.grid(row=linha, column=0, columnspan=2, sticky="we")
        quebrar(self.rotulo_origem)
        self.forcar_origem = tk.BooleanVar(value=False)
        ttk.Checkbutton(d, text="O arquivo não informa — eu declaro:",
                        variable=self.forcar_origem, command=self._alternar_origem
                        ).grid(row=linha + 1, column=0, columnspan=2, sticky="w",
                               pady=(t.px(6), 0))
        self.crs_origem = SeletorCRS(d, crs_presets.PADRAO)
        self.crs_origem.grid(row=linha + 2, column=0, columnspan=2, sticky="we",
                             padx=(t.px(30), 0))
        linha = titulo_da_parte(d, "Gravar o desenho em", linha + 3)
        self.crs_destino = SeletorCRS(d, app.cfg["epsg_cad"])
        self.crs_destino.grid(row=linha, column=0, columnspan=2, sticky="we")

        linha = titulo_da_parte(d, "Como montar o desenho", linha + 1)
        ttk.Label(d, text="Nome da camada vem de").grid(row=linha, column=0, sticky="w")
        self.combo_camada = ttk.Combobox(d, state="readonly", values=[POR_CAMADA])
        self.combo_camada.set(POR_CAMADA)
        self.combo_camada.grid(row=linha, column=1, sticky="we", padx=(t.px(12), 0))

        ttk.Label(d, text="Escrever o texto do campo").grid(row=linha + 1, column=0,
                                                            sticky="w", pady=(t.px(8), 0))
        self.combo_rotulo = ttk.Combobox(d, state="readonly", values=[SEM_ROTULO])
        self.combo_rotulo.set(SEM_ROTULO)
        self.combo_rotulo.grid(row=linha + 1, column=1, sticky="we", padx=(t.px(12), 0),
                               pady=(t.px(8), 0))

        ttk.Label(d, text="Altura do texto (unidades)").grid(row=linha + 2, column=0,
                                                             sticky="w", pady=(t.px(8), 0))
        self.altura = ttk.Entry(d, width=8)
        self.altura.insert(0, "2.5")
        self.altura.grid(row=linha + 2, column=1, sticky="w", padx=(t.px(12), 0),
                         pady=(t.px(8), 0))

        self.somente_ascii = tk.BooleanVar(value=app.cfg["somente_ascii"])
        ttk.Checkbutton(d, text="Trocar acentos por letras simples",
                        variable=self.somente_ascii
                        ).grid(row=linha + 3, column=0, columnspan=2, sticky="w",
                               pady=(t.px(12), 0))
        nota(d, "Secao em vez de Seção. Recomendado para o AutoCAD 2007.", linha + 4,
             colunas=2, recuo=30)
        self.salvar_csv = tk.BooleanVar(value=app.cfg["salvar_atributos_csv"])
        ttk.Checkbutton(d, text="Salvar a tabela de atributos num .csv ao lado",
                        variable=self.salvar_csv
                        ).grid(row=linha + 5, column=0, columnspan=2, sticky="w",
                               pady=(t.px(6), 0))
        nota(d, "O DXF não guarda atributos.", linha + 6, colunas=2, recuo=30)

        self._alternar_origem()
        self.crs_origem.ao_mudar = self._resumir
        self.crs_destino.ao_mudar = self._resumir
        for combo in (self.combo_camada, self.combo_rotulo):
            combo.bind("<<ComboboxSelected>>", lambda _e: self._resumir(), add="+")
        self.altura.bind("<KeyRelease>", lambda _e: self._resumir(), add="+")
        for var in (self.somente_ascii, self.salvar_csv):
            var.trace_add("write", lambda *_: self._resumir())

        # ---- 3. saida
        c = self.cartao("Salvar o desenho como")
        corpo = c.corpo
        self.saida = ttk.Entry(corpo)
        self.saida.grid(row=0, column=0, sticky="we")
        ttk.Button(corpo, text="Escolher…", image=t.icone("pasta") or "",
                   command=self.escolher_saida).grid(row=0, column=1, padx=(t.px(10), 0))
        nota(corpo, "Use .dxf (abre direto no AutoCAD 2007) ou .dwg (precisa do ODA File "
                    "Converter).", 1, colunas=2)

        self.por_o_botao("Converter para o AutoCAD")
        self._resumir()

    # -------------------------------------------------- resumo do passo 2
    def _resumir(self):
        r = self._opcoes
        r.resumo.set("Gravar o desenho em " + nome_curto_do_sistema(self.crs_destino.obter()))
        if self.forcar_origem.get():
            origem = nome_curto_do_sistema(self.crs_origem.obter()) + ", declarado"
        elif not self.itens:
            origem = "o sistema que o arquivo informa"
        else:
            codigos = {item["epsg"] for item in self.itens} - {None}
            if len(codigos) == 1:
                origem = nome_curto_do_sistema(next(iter(codigos)))
            elif not codigos:
                origem = "não informado pelo arquivo"
            else:
                origem = "sistemas diferentes (cada camada é reprojetada)"
        camada = self.combo_camada.get()
        camada = "o da camada de origem" if camada == POR_CAMADA else "o campo " + camada
        rotulo = self.combo_rotulo.get()
        texto = ("nenhum" if rotulo == SEM_ROTULO
                 else "o campo %s, altura %s" % (rotulo, self.altura.get().strip() or "2.5"))
        frases = ["As camadas vêm de: %s." % origem,
                  "Nome das camadas: %s; texto: %s." % (camada, texto)]
        partes = []
        if self.somente_ascii.get():
            partes.append("acentos trocados por letras simples")
        if self.salvar_csv.get():
            partes.append("atributos num .csv ao lado")
        if partes:
            frases.append("Com " + " e ".join(partes) + ".")
        r.observacao.set(" ".join(frases))
        r.avisar(bool(self.crs_destino.aviso.cget("text")))

    # -------------------------------------------------- acoes
    def _alternar_origem(self):
        self.crs_origem.ativar(self.forcar_origem.get())
        if hasattr(self, "_opcoes"):
            self._resumir()

    def _mostrar_a_lista_vazia(self):
        if self.itens:
            self.lista_vazia.place_forget()
        else:
            self.lista_vazia.place(in_=self.lista, relx=0.5, rely=0.5, anchor="center")

    def adicionar(self):
        caminho = filedialog.askopenfilename(
            title="Escolha um arquivo do QGIS", filetypes=FILTRO_VETOR,
            initialdir=self.app.cfg.get("ultima_pasta") or None)
        if not caminho:
            return
        self.app.cfg["ultima_pasta"] = os.path.dirname(caminho)
        try:
            camadas = convert.listar_camadas(caminho)
        except convert.ErroConversao as erro:
            messagebox.showerror("Não consegui abrir", str(erro))
            return

        escolhidas = camadas
        if len(camadas) > 1:
            escolhidas = self._perguntar_camadas(caminho, camadas)
            if not escolhidas:
                return

        for camada in escolhidas:
            try:
                epsg, campos, total, _tipo = convert.inspecionar(caminho, camada)
            except Exception as erro:
                messagebox.showerror("Não consegui ler a camada",
                                     "Camada '%s':\n%s" % (camada, erro))
                continue
            self.itens.append({"caminho": caminho, "camada": camada,
                               "campos": campos, "epsg": epsg})
            self.lista.insert(tk.END, "%s  ::  %s   (%s)"
                              % (os.path.basename(caminho), camada,
                                 textos.feicoes(total if total is not None else "?")))
        self._atualizar_derivados()

    def _perguntar_camadas(self, caminho, camadas):
        t = self._t
        janela = tk.Toplevel(self)
        janela.title("Camadas de %s" % os.path.basename(caminho))
        janela.configure(background=tema.CARTAO)
        janela.transient(self.winfo_toplevel())
        janela.grab_set()
        quadro = ttk.Frame(janela, padding=t.px(20))
        quadro.pack(fill="both", expand=True)
        ttk.Label(quadro, text="Este arquivo tem várias camadas. Quais converter?",
                  style="Forte.TLabel").pack(anchor="w")
        ttk.Label(quadro, text="Clique com Ctrl para escolher mais de uma.",
                  style="Ajuda.TLabel").pack(anchor="w", pady=(t.px(2), t.px(10)))
        lista = tk.Listbox(quadro, selectmode=tk.EXTENDED, height=min(12, len(camadas)),
                           width=44, font="TkDefaultFont", activestyle="none",
                           relief="flat", borderwidth=0, highlightthickness=1,
                           highlightbackground=tema.BORDA_CAMPO,
                           highlightcolor=tema.PRIMARIA, selectbackground=tema.PRIMARIA_CLARA,
                           selectforeground=tema.TEXTO, exportselection=False)
        for camada in camadas:
            lista.insert(tk.END, camada)
        lista.select_set(0, tk.END)
        lista.pack(fill="both", expand=True)
        resultado = []

        def confirmar():
            resultado.extend(lista.get(i) for i in lista.curselection())
            janela.destroy()

        barra = ttk.Frame(quadro)
        barra.pack(fill="x", pady=(t.px(14), 0))
        ttk.Button(barra, text="Cancelar", command=janela.destroy).pack(side="right")
        ttk.Button(barra, text="Adicionar", command=confirmar, style="Primario.TButton"
                   ).pack(side="right", padx=(0, t.px(10)))
        janela.wait_window()
        return resultado

    def remover(self):
        for indice in sorted(self.lista.curselection(), reverse=True):
            self.lista.delete(indice)
            del self.itens[indice]
        self._atualizar_derivados()

    def limpar(self):
        self.lista.delete(0, tk.END)
        self.itens.clear()
        self._atualizar_derivados()

    def _atualizar_derivados(self):
        """Atualiza CRS detectado e os menus de campos a partir das camadas."""
        self._mostrar_a_lista_vazia()
        if not self.itens:
            self.rotulo_origem.config(text="(adicione uma camada)", style="Ajuda.TLabel")
            self.combo_camada.config(values=[POR_CAMADA])
            self.combo_camada.set(POR_CAMADA)
            self.combo_rotulo.config(values=[SEM_ROTULO])
            self.combo_rotulo.set(SEM_ROTULO)
            self._resumir()
            return

        codigos = {item["epsg"] for item in self.itens}
        if codigos == {None}:
            self.rotulo_origem.config(
                text="Não informado pelo arquivo: marque a opção abaixo e escolha o sistema.",
                style="Aviso.TLabel")
            self.forcar_origem.set(True)
            self._alternar_origem()
            self._opcoes.abrir(True)               # a pessoa precisa escolher: fica aberto
        elif len(codigos - {None}) == 1:
            epsg = (codigos - {None}).pop()
            self.rotulo_origem.config(text="EPSG:%s  -  %s" % (epsg, crs_presets.rotulo(epsg)),
                                      style="Sucesso.TLabel")
        else:
            self.rotulo_origem.config(
                text="Camadas em sistemas diferentes: cada uma será reprojetada.",
                style="Ajuda.TLabel")

        # so oferece campos presentes em TODAS as camadas, senao a conversao
        # falharia para as que nao tem o campo
        comuns = set(self.itens[0]["campos"])
        for item in self.itens[1:]:
            comuns &= set(item["campos"])
        comuns = sorted(comuns)

        anterior = self.combo_camada.get()
        self.combo_camada.config(values=[POR_CAMADA] + comuns)
        self.combo_camada.set(anterior if anterior in ([POR_CAMADA] + comuns) else POR_CAMADA)

        anterior = self.combo_rotulo.get()
        self.combo_rotulo.config(values=[SEM_ROTULO] + comuns)
        self.combo_rotulo.set(anterior if anterior in ([SEM_ROTULO] + comuns) else SEM_ROTULO)

        if not self.saida.get() and self.itens:
            base = os.path.splitext(self.itens[0]["caminho"])[0]
            self.saida.delete(0, tk.END)
            self.saida.insert(0, base + ".dxf")
        self._resumir()

    def escolher_saida(self):
        caminho = filedialog.asksaveasfilename(
            title="Salvar desenho como", defaultextension=".dxf",
            filetypes=[("AutoCAD DXF", "*.dxf"), ("AutoCAD DWG", "*.dwg")],
            initialdir=self.app.cfg.get("ultima_pasta") or None)
        if caminho:
            self.saida.delete(0, tk.END)
            self.saida.insert(0, caminho)

    def converter(self):
        if not self.itens:
            messagebox.showwarning("Faltou a entrada",
                                   "Adicione pelo menos uma camada do QGIS no passo 1.")
            return
        saida = self.saida.get().strip()
        if not saida:
            messagebox.showwarning("Faltou a saída",
                                   "Escolha onde salvar o desenho no passo 3.")
            return
        epsg_destino = self.crs_destino.obter()
        if not epsg_destino or not crs_presets.valido(epsg_destino):
            self._opcoes.abrir(True)
            messagebox.showwarning("Coordenadas",
                                   "Escolha um sistema de coordenadas válido para o desenho.")
            return
        try:
            altura = float(self.altura.get().replace(",", "."))
        except ValueError:
            altura = 2.5

        campo_camada = self.combo_camada.get()
        campo_camada = None if campo_camada == POR_CAMADA else campo_camada
        campo_rotulo = self.combo_rotulo.get()
        campo_rotulo = None if campo_rotulo == SEM_ROTULO else campo_rotulo

        self.app.cfg["epsg_cad"] = epsg_destino
        self.app.cfg["somente_ascii"] = self.somente_ascii.get()
        self.app.cfg["salvar_atributos_csv"] = self.salvar_csv.get()

        entradas = [{"caminho": i["caminho"], "camada": i["camada"]} for i in self.itens]
        self.app.executar(
            self.botao,
            lambda registrar: convert.qgis_para_cad(
                entradas=entradas, saida=saida, epsg_destino=epsg_destino,
                campo_camada=campo_camada, campo_rotulo=campo_rotulo,
                epsg_origem_forcado=(self.crs_origem.obter()
                                     if self.forcar_origem.get() else None),
                somente_ascii=self.somente_ascii.get(),
                salvar_csv=self.salvar_csv.get(), altura_texto=altura,
                registrar=registrar))


class AbaCadParaQgis(_Aba):
    """AutoCAD -> QGIS."""

    FORMATOS = [("GeoPackage (.gpkg) - um arquivo com todas as camadas", "GPKG"),
                ("Shapefile (.shp) - uma pasta com vários arquivos", "ESRI Shapefile"),
                ("GeoJSON (.geojson)", "GeoJSON")]
    NOMES_DOS_FORMATOS = {"GPKG": "GeoPackage (.gpkg)", "ESRI Shapefile": "Shapefile (.shp)",
                          "GeoJSON": "GeoJSON (.geojson)"}

    def __init__(self, pai, app):
        super().__init__(pai, app)
        t = self._t

        # ---- 1. desenho
        c = self.cartao("Desenho do AutoCAD")
        corpo = c.corpo
        self.entrada = ttk.Entry(corpo, width=12)
        self.entrada.grid(row=0, column=0, sticky="we")
        ttk.Button(corpo, text="Escolher desenho…", image=t.icone("abrir") or "",
                   command=self.escolher_entrada).grid(row=0, column=1, padx=(t.px(10), 0))
        self.aviso_dwg = ttk.Label(corpo, text="", style="Aviso.TLabel", justify="left",
                                   wraplength=t.px(LARGURA_DO_TEXTO))
        self.aviso_dwg.grid(row=1, column=0, columnspan=2, sticky="we", pady=(t.px(6), 0))
        quebrar(self.aviso_dwg)
        mostrar_se_tiver_texto(self.aviso_dwg, "")
        self.entrada.bind("<Return>", lambda _e: self._atualizar_painel())
        self.entrada.bind("<FocusOut>", lambda _e: self._atualizar_painel())
        self.escolher_camadas = tk.BooleanVar(value=False)
        ttk.Checkbutton(corpo, text="Escolher as camadas que vão para a conversão",
                        variable=self.escolher_camadas, command=self._alternar_camadas
                        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(t.px(10), 0))

        # ---- 2. coordenadas e formato: quase nunca mudam, ficam fechados num resumo
        c = self.cartao("Coordenadas e formato")
        self._formato_e_opcoes = r = Recolhivel(c)
        d = r.detalhes
        linha = titulo_da_parte(d, "Em que coordenadas o desenho está", 0, primeiro=True)
        nota(d, "O DXF não guarda essa informação, então ela precisa ser declarada. O arquivo "
                "sai nesse mesmo sistema.", linha)
        self.crs_origem = SeletorCRS(d, app.cfg["epsg_cad"])
        self.crs_origem.grid(row=linha + 1, column=0, sticky="we", pady=(t.px(8), 0))
        self.rotulo_detectado = ttk.Label(d, text="", style="Sucesso.TLabel", justify="left",
                                          wraplength=t.px(LARGURA_DO_TEXTO))
        self.rotulo_detectado.grid(row=linha + 2, column=0, sticky="we", pady=(t.px(4), 0))
        quebrar(self.rotulo_detectado)
        mostrar_se_tiver_texto(self.rotulo_detectado, "")

        linha = titulo_da_parte(d, "Formato do arquivo", linha + 3)
        self.formato = tk.StringVar(value=app.cfg["formato_saida"])
        for i, (texto, valor) in enumerate(self.FORMATOS):
            ttk.Radiobutton(d, text=texto, value=valor, variable=self.formato
                            ).grid(row=linha + i, column=0, sticky="w")

        linha = titulo_da_parte(d, "Opções", linha + len(self.FORMATOS))
        self.separar = tk.BooleanVar(value=app.cfg["separar_por_camada"])
        self.fechadas = tk.BooleanVar(value=app.cfg["polilinha_fechada_vira_area"])
        self.gerar_projeto = tk.BooleanVar(value=app.cfg["gerar_projeto_qgis"])
        self.imagens = tk.BooleanVar(value=app.cfg["incluir_imagens"])
        self.sem_textos = tk.BooleanVar(value=app.cfg["sem_textos_e_hachuras"])
        for var, texto, ajuda in (
                (self.separar, "Criar uma camada do QGIS para cada camada do AutoCAD", None),
                (self.fechadas, "Transformar polilinhas fechadas em áreas",
                 "Para calcular a área. Deixe desmarcado se forem curvas de nível."),
                (self.gerar_projeto, "Criar também um projeto .qgs que abre com dois cliques",
                 "Sem o projeto, arraste o arquivo para a janela do QGIS: vem tudo, inclusive "
                 "as imagens (Camada > Adicionar Camada Vetorial não traz as imagens)."),
                (self.imagens, "Trazer as imagens do desenho",
                 "Tabelas coladas, logotipos e fotos ligadas que estejam na pasta do desenho."),
                (self.sem_textos, "Não levar textos nem hachuras",
                 "Junta as camadas em um arquivo por tipo: saem só pontos, linhas e áreas.")):
            ttk.Checkbutton(d, text=texto, variable=var).grid(row=linha, column=0, sticky="w")
            linha += 1
            if ajuda:
                nota(d, ajuda, linha, recuo=30)
                linha += 1
            var.trace_add("write", lambda *_: self._resumir())
        self.formato.trace_add("write", lambda *_: self._resumir())
        self.crs_origem.ao_mudar = self._resumir

        # ---- 3. onde salvar
        c = self.cartao("Onde salvar")
        # a pasta e o nome em campos separados: trocar o nome nao obriga a achar onde ele
        # comeca no meio do caminho (ver gui_saida)
        self.saida = CampoSaida(c.corpo, self.formato)
        self.saida.grid(row=0, column=0, sticky="we")
        # a conversao grava o arquivo sem escrever em campo nenhum: o aviso "ja existe,
        # sera substituido" so sabe disso se a janela avisar que a tarefa terminou
        self.bind("<<TarefaTerminou>>", lambda _e: self.saida.atualizar())

        self.por_o_botao("Converter para o QGIS")

        # a lista de camadas com o desenho: so entra na janela quando a pessoa pede
        self.painel = PainelCamadas(self, ao_registrar=app.registrar,
                                    ao_ampliar=self._ao_ampliar)
        self._geometria_antes = None
        self._formulario = ()
        self._maximizei = False
        self._maximizei_para_o_painel = False
        # fechando o painel: a largura da aba quando ele saiu (ver _passos_esperam_a_janela)
        self._largura_ao_fechar = None
        self._depois_dos_passos = None
        self.bind("<Configure>", self._ao_mudar_a_largura, add="+")
        self._resumir()

    # -------------------------------------------------- resumo do passo 2
    def _resumir(self):
        r = self._formato_e_opcoes
        formato = self.NOMES_DOS_FORMATOS.get(self.formato.get(), self.formato.get())
        r.resumo.set("%s  ·  %s" % (nome_curto_do_sistema(self.crs_origem.obter()), formato))
        partes = ["uma camada do QGIS para cada camada do AutoCAD" if self.separar.get()
                  else "camadas juntas por tipo"]
        if self.fechadas.get():
            partes.append("polilinhas fechadas viram áreas")
        if self.gerar_projeto.get():
            partes.append("com projeto .qgs")
        partes.append("com as imagens" if self.imagens.get() else "sem as imagens")
        if self.sem_textos.get():
            partes.append("sem textos nem hachuras")
        r.observacao.set((partes[0][0].upper() + "; ".join(partes)[1:]) + ".")
        r.avisar(bool(self.crs_origem.aviso.cget("text")))

    # -------------------------------------------------- o painel ao lado
    def _alternar_camadas(self):
        # por tras da cortina: sem ela, o Windows mostra as rodadas da rearrumacao (o "Como
        # usar" no lugar antigo e no novo, os passos cortados) por uns 400 ms
        cortina.de_uma_vez(self, self._alternar_camadas_agora)

    def _alternar_camadas_agora(self):
        # com o desenho ao lado, o quadro "O que aconteceu" vai para baixo dos passos e o
        # desenho fica com a altura toda da janela
        t = self._t
        registro_ao_lado = getattr(self.app, "registro_ao_lado", lambda _aba: None)
        if self.escolher_camadas.get():
            self._passos_voltam(alargar=False)
            # os passos ficam na largura que pedem, desde ja, e toda a largura que sobra vai
            # para o desenho. Com peso, eles primeiro se espremiam na janela ainda estreita e
            # depois cresciam junto com ela, e cada mudanca do painel (lendo, a lista, o
            # desenho) os empurrava de novo
            self.columnconfigure(0, weight=0)
            self.painel.grid(row=0, column=1, rowspan=self._linhas, sticky="nsew",
                             padx=(t.px(MARGEM_DA_BARRA), 0))
            self.columnconfigure(1, weight=1, minsize=t.px(480))
            registro_ao_lado(self)
            self._ajustar_janela(True)
            self._atualizar_painel()
        else:
            self.painel.ampliar(False)          # os passos voltam antes do painel sair
            self.painel.grid_remove()
            self.columnconfigure(1, weight=0, minsize=0)
            registro_ao_lado(None)
            if self._ajustar_janela(False):
                self._passos_esperam_a_janela()
            else:
                self.columnconfigure(0, weight=1)

    def _passos_esperam_a_janela(self):
        """A janela vai voltar a largura de antes: os passos so crescem depois disso. Antes,
        eles primeiro ocupavam a janela larga inteira e depois encolhiam com ela."""
        self._largura_ao_fechar = self.winfo_width()
        # se a janela nao estreitar (o Windows recusou, por exemplo), crescem assim mesmo
        self._depois_dos_passos = self.after(600, self._passos_voltam)

    def _ao_mudar_a_largura(self, evento):
        if (self._largura_ao_fechar is not None and evento.widget is self
                and evento.width < self._largura_ao_fechar):
            self._passos_voltam()

    def destroy(self):
        self._passos_voltam(alargar=False)          # nada fica agendado
        super().destroy()

    def _passos_voltam(self, alargar=True):
        self._largura_ao_fechar = None
        if self._depois_dos_passos is not None:
            try:
                self.after_cancel(self._depois_dos_passos)
            except tk.TclError:
                pass
            self._depois_dos_passos = None
        if alargar:
            self.columnconfigure(0, weight=1)

    def _ao_ampliar(self, ligado):
        """O desenho ampliado ocupa a janela: os passos da conversao, o cabecalho e o quadro
        "O que aconteceu" saem da frente e a janela maximiza. Ao voltar, tudo volta como estava
        (a janela so sai do maximizado se fui eu que maximizei)."""
        topo = self.winfo_toplevel()
        mostrar_registro = getattr(self.app, "mostrar_registro", None)
        mostrar_cabecalho = getattr(self.app, "mostrar_cabecalho", None)
        if ligado:
            # so os passos e o botao (o quadro "O que aconteceu", que pode estar nesta coluna,
            # e da janela: mostrar_registro cuida dele)
            self._formulario = [w for w in self.grid_slaves(column=0) if w.master is self]
            for parte in self._formulario:
                parte.grid_remove()
            self.painel.grid_configure(padx=0)
            if mostrar_registro:
                mostrar_registro(False)
            if mostrar_cabecalho:
                mostrar_cabecalho(False)
            # janela escondida (os testes) nao pode aparecer por causa disto
            self._maximizei = False
            try:
                if topo.winfo_viewable() and topo.state() == "normal":
                    cortina.vai_maximizar(topo)
                    topo.state("zoomed")
                    self._maximizei = True
                    cortina.janela_mudou(topo)
            except tk.TclError:
                pass
        else:
            for parte in self._formulario:
                parte.grid()
            self._formulario = ()
            self.painel.grid_configure(padx=(self._t.px(MARGEM_DA_BARRA), 0))
            if mostrar_registro:
                mostrar_registro(True)
            if mostrar_cabecalho:
                mostrar_cabecalho(True)
            if self._maximizei:
                self._maximizei = False
                try:
                    topo.state("normal")
                    cortina.janela_mudou(topo)
                except tk.TclError:
                    pass

    def _ajustar_janela(self, com_painel):
        """Alarga a janela para caber o painel e volta ao tamanho de antes ao fechar. Janela
        maximizada ja tem espaco: nao mexe. Na tela pequena (1366 x 768, ou o zoom do Windows
        em 125%) os passos e o desenho so cabem lado a lado com a janela maximizada. Devolve
        True se a janela vai mudar de tamanho."""
        t = self._t
        topo = self.winfo_toplevel()
        try:
            estado = topo.state()
        except tk.TclError:
            return False
        tela_l, tela_a = topo.winfo_screenwidth(), topo.winfo_screenheight()
        if com_painel:
            if estado == "zoomed":
                return False
            x, y = topo.winfo_x(), topo.winfo_y()
            self._geometria_antes = (topo.winfo_width(), topo.winfo_height(), x, y)
            largura = min(max(topo.winfo_width(), t.px(1400)), tela_l - t.px(40))
            altura = min(max(topo.winfo_height(), t.px(900)), tela_a - t.px(90))
            topo.minsize(min(t.px(1100), tela_l - t.px(40)), min(t.px(600), tela_a - t.px(90)))
            # mais larga, a janela anda para a esquerda (e para cima) o que precisar para nao
            # passar da tela: no lugar de antes, numa tela de 1366, o lado direito sumia
            x = max(0, min(x, tela_l - largura))
            y = max(0, min(y, tela_a - t.px(BARRA_DE_TAREFAS + BARRA_DE_TITULO) - altura))
            maximizar = largura < t.px(1280)
            if maximizar:
                cortina.vai_maximizar(topo)     # a cortina ja cobre a tela de uma vez
            cortina.vai_mudar_a_janela(topo, largura, altura, x, y)
            topo.geometry("%dx%d+%d+%d" % (largura, altura, x, y))
            self._maximizei_para_o_painel = False
            if maximizar:
                try:
                    if topo.winfo_viewable():
                        topo.state("zoomed")
                        self._maximizei_para_o_painel = True
                        cortina.janela_mudou(topo)
                except tk.TclError:
                    pass
            return True
        muda = False
        if self._maximizei_para_o_painel:
            self._maximizei_para_o_painel = False
            try:
                topo.state("normal")
                muda = True
                cortina.janela_mudou(topo)
            except tk.TclError:
                pass
        elif estado == "zoomed":
            return False
        topo.minsize(min(t.px(620), tela_l), min(t.px(560), tela_a - t.px(90)))
        if self._geometria_antes and self._geometria_antes[0] > 1:
            cortina.vai_mudar_a_janela(topo, *self._geometria_antes)
            topo.geometry("%dx%d+%d+%d" % self._geometria_antes)
            muda = True
        return muda

    def _atualizar_painel(self):
        """Faz o painel mostrar o desenho que esta no campo do passo 1."""
        if not self.escolher_camadas.get():
            return
        caminho = self.entrada.get().strip()
        if not caminho or not os.path.isfile(caminho):
            if self.painel.estado != "vazio":
                self.painel.limpar()
            return
        if caminho == self.painel.caminho and self.painel.estado != "vazio":
            return                      # ja esta mostrando (ou lendo) este
        epsg = self.crs_origem.obter()
        self.painel.unidade_em_metros = (crs_presets.eh_projetado(epsg)
                                         if epsg and crs_presets.valido(epsg) else True)
        self.painel.carregar(caminho)

    def escolher_entrada(self):
        caminho = filedialog.askopenfilename(
            title="Escolha o desenho do AutoCAD", filetypes=FILTRO_CAD,
            initialdir=self.app.cfg.get("ultima_pasta") or None)
        if not caminho:
            return
        self.app.cfg["ultima_pasta"] = os.path.dirname(caminho)
        self.entrada.delete(0, tk.END)
        self.entrada.insert(0, caminho)

        if caminho.lower().endswith(".dwg") and not dwg.disponivel():
            mostrar_se_tiver_texto(
                self.aviso_dwg,
                "Este é um arquivo .dwg e o ODA File Converter não está instalado. Clique em "
                "Converter para ver como instalar, ou salve o desenho como .dxf no AutoCAD.")
        else:
            mostrar_se_tiver_texto(self.aviso_dwg, "")

        epsg = dxfio.ler_crs_acompanhante(caminho)
        if epsg:
            self.crs_origem.definir(epsg)
            mostrar_se_tiver_texto(
                self.rotulo_detectado,
                "Sistema encontrado num arquivo ao lado do desenho: EPSG:%s" % epsg)
        else:
            mostrar_se_tiver_texto(self.rotulo_detectado, "")
        self.saida.sugerir(caminho)
        self._atualizar_painel()

    def converter(self):
        entrada = self.entrada.get().strip()
        if not entrada or not os.path.exists(entrada):
            messagebox.showwarning("Faltou o desenho",
                                   "Escolha um arquivo .dxf ou .dwg do AutoCAD no passo 1.")
            return
        # o clique em CONVERTER nao tira o foco do campo do nome: arruma o que foi colado
        self.saida.normalizar()
        problema = self.saida.problema()
        if problema:
            messagebox.showwarning("Onde salvar", problema)
            self.saida.focar_nome()
            return
        saida = self.saida.caminho_saida()
        epsg_origem = self.crs_origem.obter()
        if not epsg_origem or not crs_presets.valido(epsg_origem):
            self._formato_e_opcoes.abrir(True)
            messagebox.showwarning("Coordenadas",
                                   "Escolha o sistema de coordenadas do desenho no passo 2.")
            return

        if entrada.lower().endswith(".dwg") and not dwg.disponivel():
            if messagebox.askyesno("Arquivo .dwg",
                                   dwg.MENSAGEM_AUSENTE +
                                   "\n\nAbrir a página de download agora?"):
                webbrowser.open(dwg.LINK_DOWNLOAD)
            return

        camadas = caixa = dxf_pronto = cores = separar_por_cor = feicoes = None
        imagens_escolhidas = nome_das_imagens = None     # None: sem a lista, vai tudo
        n_linhas = n_textos = total_de_imagens = 0
        if self.escolher_camadas.get():
            if not (self.painel.pronto and self.painel.caminho == entrada):
                messagebox.showwarning(
                    "Camadas",
                    "Aguarde: o programa ainda não terminou de ler as camadas do desenho.\n\n"
                    "Quando a lista aparecer ao lado, marque as camadas e converta de novo. "
                    "Para converter tudo, desmarque \"Escolher as camadas\".")
                return
            escolha = self.painel.selecao()
            if not escolha["camadas"] and not escolha["feicoes"]:
                messagebox.showwarning(
                    "Nenhuma camada marcada",
                    "Marque na lista, ao lado, ao menos uma camada para converter, ou clique "
                    "numa linha do desenho (ou num texto)."
                    + (" As imagens vão junto com elas: sozinhas, não bastam."
                       if escolha["imagens"] else ""))
                return
            camadas, caixa, dxf_pronto = escolha["camadas"], escolha["caixa"], escolha["dxf"]
            cores, separar_por_cor = escolha["cores"], escolha["separar_por_cor"]
            feicoes, n_linhas = escolha["feicoes"], escolha["linhas"]
            n_textos = escolha.get("textos", 0)
            imagens_escolhidas = escolha["imagens"]
            total_de_imagens = escolha["total_de_imagens"]
            nome_das_imagens = self.painel.previa.nome_das_imagens

        self.app.cfg["epsg_cad"] = epsg_origem
        self.app.cfg["formato_saida"] = self.formato.get()
        self.app.cfg["separar_por_camada"] = self.separar.get()
        self.app.cfg["polilinha_fechada_vira_area"] = self.fechadas.get()
        self.app.cfg["sem_textos_e_hachuras"] = self.sem_textos.get()
        self.app.cfg["gerar_projeto_qgis"] = self.gerar_projeto.get()
        self.app.cfg["incluir_imagens"] = self.imagens.get()

        painel = self.painel
        # Enquanto converte, o DXF temporario do painel nao pode ser apagado. A
        # protecao comeca ja aqui, no clique: se so comecasse na thread, trocar
        # de desenho antes de ela iniciar apagaria o arquivo que ela vai usar.
        painel.em_uso += 1

        def tarefa(registrar):
            try:
                if camadas:
                    registrar("%s na lista."
                              % textos.quantos(len(camadas), "camada escolhida",
                                               "camadas escolhidas"))
                if n_linhas or n_textos:
                    registrar("%s no desenho." % contar_escolhidas(n_linhas, n_textos))
                if n_textos and self.sem_textos.get():
                    registrar("Aviso: %s no desenho %s de fora, porque a opção \"Não levar "
                              "textos nem hachuras\" está marcada."
                              % ("o texto escolhido" if n_textos == 1
                                 else "os %d textos escolhidos" % n_textos,
                                 textos.forma(n_textos, "fica", "ficam")))
                if imagens_escolhidas is not None:
                    self._avisar_das_imagens(registrar, imagens_escolhidas, total_de_imagens,
                                             nome_das_imagens)
                return convert.cad_para_qgis(
                    entrada=entrada, saida=saida, epsg_origem=epsg_origem,
                    formato=self.formato.get(),
                    separar_por_camada=self.separar.get(),
                    poli_fechada_como_poligono=self.fechadas.get(),
                    gerar_projeto=self.gerar_projeto.get(),
                    incluir_imagens=self.imagens.get(),
                    camadas=camadas, descartar_fora_da_caixa=caixa,
                    dxf_pronto=dxf_pronto, cores=cores, separar_por_cor=separar_por_cor,
                    sem_textos_e_hachuras=self.sem_textos.get(),
                    feicoes_escolhidas=feicoes, imagens_escolhidas=imagens_escolhidas,
                    registrar=registrar)
            finally:
                painel.em_uso -= 1

        try:
            self.app.executar(self.botao, tarefa)
        except Exception:
            painel.em_uso -= 1            # a thread nem chegou a existir
            raise

    def _avisar_das_imagens(self, registrar, escolhidas, total, nome):
        """Com a lista ligada, as imagens so vao se marcadas na linha delas, e a opcao "Trazer
        as imagens do desenho" e o interruptor geral. O log diz o que aconteceu com elas."""
        n = len(escolhidas)
        if n and self.imagens.get():
            registrar("%s na lista." % textos.quantos(n, "imagem escolhida",
                                                      "imagens escolhidas"))
        elif n:
            registrar("Aviso: %s %s de fora, porque a opção \"Trazer as imagens do "
                      "desenho\" está desmarcada."
                      % (textos.quantos(n, "imagem escolhida", "imagens escolhidas"),
                         textos.forma(n, "fica", "ficam")))
        elif total and self.imagens.get():
            registrar("Aviso: %s do desenho %s de fora: marque \"%s\" na lista para %s."
                      % (textos.quantos(total, "imagem", "imagens"),
                         textos.forma(total, "ficou", "ficaram"), nome,
                         textos.forma(total, "levá-la", "levá-las")))


class App(tk.Tk):

    def __init__(self):
        super().__init__()
        self.title("Conversor Geo")
        t = self._t = tema.aplicar(self)
        self.configure(background=tema.FUNDO)
        self.cfg = config.carregar()
        self.fila = queue.Queue()
        self._textos_dos_botoes = {}
        self._tamanho_inicial()

        self._cabecalho = self._montar_cabecalho()
        self._cabecalho.pack(side="top", fill="x")
        self._nome_pedido = True             # o ampliado esconde o nome (mostrar_cabecalho)
        self._janela_baixa = False           # baixa demais para o nome (_ao_mudar_o_tamanho)
        abas = self._abas = ttk.Notebook(self)
        abas.pack(side="top", fill="both", expand=True, padx=t.px(24), pady=(0, t.px(16)))
        self.bind("<Configure>", self._ao_mudar_o_tamanho, add="+")
        self.aba1 = AbaQgisParaCad(abas, self)
        self.aba2 = AbaCadParaQgis(abas, self)
        # O sentido mais usado (AutoCAD -> QGIS, `aba2`) abre primeiro; os nomes aba1 e aba2
        # ficaram como eram para nao mexer em tudo que os usa.
        abas.add(self.aba2, text="AutoCAD  →  QGIS")
        abas.add(self.aba1, text="QGIS  →  AutoCAD")

        caixa = self._caixa_do_registro = QuadroDaSituacao(self)
        caixa.ao_mudar = self._posicionar_registro
        self.log = caixa.log
        self._registro_visivel = True
        self._registro_na_aba = None         # a aba com o desenho aberto (ver registro_ao_lado)
        self._posicionar_registro()
        abas.bind("<<NotebookTabChanged>>", lambda _e: self._posicionar_registro())
        abas.bind("<ButtonPress-1>", self._antes_de_trocar_de_aba, add="+")

        self.protocol("WM_DELETE_WINDOW", self.fechar)
        self._depois_drenar = self.after(100, self._drenar)
        self.registrar("Pronto. O DXF funciona sem instalar mais nada; "
                       ".dwg precisa do ODA File Converter (%s)."
                       % ("instalado" if dwg.disponivel() else "não instalado"))

    # -------------------------------------------------- montagem
    def _tamanho_inicial(self):
        """Do tamanho que cabe na tela, no meio dela (na tela pequena, a coluna dos passos
        rola)."""
        t = self._t
        tela_l, tela_a = self.winfo_screenwidth(), self.winfo_screenheight()
        largura = min(t.px(840), tela_l - t.px(40))
        altura = min(t.px(940), tela_a - t.px(90))
        # no meio do que sobra da tela tirando a barra de tarefas; o tamanho pedido e o de
        # dentro da janela, e a barra de titulo fica em cima dele
        x = max(0, (tela_l - largura) // 2)
        y = max(0, (tela_a - t.px(BARRA_DE_TAREFAS + BARRA_DE_TITULO) - altura) // 2)
        self.geometry("%dx%d+%d+%d" % (largura, altura, x, y))
        self.minsize(min(t.px(620), tela_l), min(t.px(560), tela_a - t.px(90)))

    def _montar_cabecalho(self):
        t = self._t
        topo = ttk.Frame(self, style="Fundo.TFrame",
                         padding=(t.px(24), t.px(12), t.px(24), t.px(10)))
        coluna = 0
        logo = t.imagens.get("logo")
        if logo:
            ttk.Label(topo, image=logo, style="Fundo.TLabel").grid(
                row=0, column=0, rowspan=2, padx=(0, t.px(14)))
            coluna = 1
        ttk.Label(topo, text="Conversor Geo", style="Titulo.TLabel").grid(
            row=0, column=coluna, sticky="sw")
        ttk.Label(topo, text="Converte desenhos do AutoCAD para o QGIS e camadas do QGIS "
                             "para o AutoCAD.", style="Subtitulo.TLabel").grid(
            row=1, column=coluna, sticky="nw")
        topo.columnconfigure(coluna, weight=1)
        guia = caminho_do_guia()
        self.botao_ajuda = self._ajuda_nas_abas = None
        if guia:
            self.botao_ajuda = ttk.Button(topo, text="Como usar", style="Fundo.TButton",
                                          image=t.icone("ajuda") or "",
                                          command=lambda: abrir_no_windows(guia))
            self.botao_ajuda.grid(row=0, column=coluna + 1, rowspan=2, sticky="e")
            # o mesmo botao para a janela baixa, a direita das abas (ver _arrumar_cabecalho)
            self._ajuda_nas_abas = ttk.Button(self, text="Como usar", style="Fundo.TButton",
                                              image=t.icone("ajuda") or "",
                                              command=lambda: abrir_no_windows(guia))
        return topo

    def mostrar_cabecalho(self, mostrar):
        """Esconde o nome do programa quando o desenho ampliado precisa do espaco."""
        self._nome_pedido = bool(mostrar)
        self._arrumar_cabecalho()

    def _ao_mudar_o_tamanho(self, evento):
        # o bind da janela recebe tambem o Configure de todas as pecas de dentro
        if evento.widget is not self or evento.height <= 1:
            return
        t = self._t
        baixa = (evento.height < t.px(ALTURA_PARA_O_NOME)
                 and evento.width >= t.px(LARGURA_PARA_A_AJUDA_NAS_ABAS))
        if baixa != self._janela_baixa:
            self._janela_baixa = baixa
            self._arrumar_cabecalho()

    def _arrumar_cabecalho(self):
        """O nome do programa em cima; na janela baixa, so o "Como usar", a direita das abas;
        ampliado, nenhum dos dois. Decide so pelo tamanho da janela, que nao muda com isto
        (o tamanho dela e fixado pela geometria): nada vai e volta."""
        t = self._t
        if self._nome_pedido and not self._janela_baixa:
            if not self._cabecalho.winfo_manager():
                self._cabecalho.pack(side="top", fill="x", before=self._abas)
            self._abas.pack_configure(pady=(0, t.px(16)))
        else:
            self._cabecalho.pack_forget()
            self._abas.pack_configure(pady=(t.px(10), t.px(16)))   # sem encostar no topo
        ajuda = self._ajuda_nas_abas
        if ajuda is not None:
            if self._nome_pedido and self._janela_baixa:
                ajuda.place(in_=self._abas, relx=1.0, x=0, y=0, anchor="ne")
                ajuda.lift()                 # criado antes das abas: ficaria por baixo delas
            else:
                ajuda.place_forget()

    # -------------------------------------------------- o quadro "O que aconteceu"
    def mostrar_registro(self, mostrar):
        """Mostra ou esconde o quadro "O que aconteceu" (o desenho ampliado usa o espaco)."""
        self._registro_visivel = bool(mostrar)
        self._posicionar_registro()

    def registro_ao_lado(self, aba):
        """Com o desenho aberto ao lado dos passos da `aba`, o quadro "O que aconteceu" sai de
        baixo das abas (onde ocupava a largura toda) e vai para baixo dos passos, na coluna
        deles, onde sobrava espaco: o desenho fica com a altura toda da janela. Na outra aba,
        ou com None (desenho fechado), ele volta para baixo das abas."""
        self._registro_na_aba = aba
        self._posicionar_registro()

    def _posicionar_registro(self):
        t = self._t
        caixa = self._caixa_do_registro
        caixa.pack_forget()
        caixa.grid_forget()
        if not (self._registro_visivel and caixa.visivel):
            return
        aba = self._registro_na_aba
        if aba is not None and str(self._abas.select()) == str(aba):
            # fechado, o quadro fica do tamanho dele, logo embaixo do botao; aberto, ocupa
            # a altura que sobra
            caixa.grid(in_=aba, row=aba.linha_do_registro, column=0,
                       sticky="nsew" if caixa.detalhes_abertos else "new",
                       pady=(t.px(12), 0))
            caixa.lift()
        else:
            caixa.pack(side="bottom", fill="x", padx=t.px(24), pady=(0, t.px(16)),
                       before=self._abas)

    def registrar(self, texto):
        self._caixa_do_registro.registrar(texto)

    def _antes_de_trocar_de_aba(self, evento):
        """O clique numa aba que nao e a atual: a cortina sobe antes de a aba trocar (quem
        troca e o proprio Notebook, logo depois deste bind), e a aba nova se arruma por baixo
        dela."""
        abas = self._abas
        try:
            aba = abas.tk.call(abas._w, "identify", "tab", evento.x, evento.y)
        except tk.TclError:
            return
        if aba != "" and int(aba) != abas.index("current"):
            cortina.de_uma_vez(abas, lambda: None)

    # -------------------------------------------------- a conversao
    def _drenar(self):
        """Traz para a interface as mensagens produzidas pela thread de conversao."""
        try:
            while True:
                tipo, carga = self.fila.get_nowait()
                if tipo == "log":
                    self.registrar(carga)
                elif tipo == "fim":
                    botao, resultado = carga
                    self._botao_volta(botao)
                    self._tarefa_terminou()
                    self._avisar_sucesso(resultado)
                elif tipo == "erro":
                    botao, mensagem = carga
                    self._botao_volta(botao)
                    self._tarefa_terminou()
                    self.registrar("ERRO: " + mensagem)
                    primeira = (mensagem.strip().splitlines() or [""])[0]
                    self._caixa_do_registro.erro(
                        "Não deu certo", primeira + " Veja os detalhes para saber mais.")
        except queue.Empty:
            pass
        self._depois_drenar = self.after(100, self._drenar)

    def _botao_volta(self, botao):
        texto = self._textos_dos_botoes.pop(str(botao), None)
        try:
            botao.config(state="normal", **({"text": texto} if texto else {}))
        except tk.TclError:
            pass
        self.config(cursor="")

    def _tarefa_terminou(self):
        """A conversao acabou, bem ou mal, e pode ter gravado arquivos: as abas conferem de
        novo o que mostram deles."""
        for aba in (self.aba1, self.aba2):
            aba.event_generate("<<TarefaTerminou>>")

    def _avisar_sucesso(self, resultado):
        """O fim da conversao, no quadro embaixo do botao: quantas feicoes, onde foram parar e
        o que fazer para ver no QGIS, com o botao de abrir a pasta (antes era uma caixa
        "Concluido" que esperava resposta)."""
        arquivos = resultado.get("arquivos", [])
        n = resultado.get("feicoes", 0)
        frase = "%s %s." % (textos.feicoes(n), "convertida" if n == 1 else "convertidas")
        self.registrar("Pronto! " + frase)
        for caminho in arquivos:
            self.registrar("  -> " + caminho)
        pasta = os.path.dirname(arquivos[0]) if arquivos else None
        nomes = [os.path.basename(a) for a in arquivos]
        if len(nomes) > 3:
            gravado = "%s e mais %d." % (", ".join(nomes[:3]), len(nomes) - 3)
        else:
            gravado = (", ".join(nomes) + ".") if nomes else ""
        partes = ["Arquivo: " + gravado] if len(nomes) == 1 else (
            ["Arquivos: " + gravado] if nomes else [])
        acoes = []

        projeto = resultado.get("projeto")
        if projeto:
            pasta = os.path.dirname(projeto)
            partes.append("Para ver no QGIS, clique em \"Abrir no QGIS\" (ou dê dois cliques "
                          "em %s)." % os.path.basename(projeto))
            acoes.append(("Abrir no QGIS", "mapa", lambda: abrir_no_windows(projeto)))
        elif arquivos and not arquivos[0].lower().endswith((".dxf", ".dwg")):
            partes.append("No QGIS, arraste o arquivo para a janela do QGIS: vem tudo, "
                          "inclusive as imagens. (Camada > Adicionar Camada Vetorial não traz "
                          "as imagens, e \"Abrir Projeto\" só aceita .qgs e .qgz.)")
        if pasta:
            acoes.insert(0, ("Abrir a pasta", "abrir", lambda: abrir_no_windows(pasta)))
        self._caixa_do_registro.sucesso("Pronto! " + frase, " ".join(partes), acoes)

    def executar(self, botao, tarefa):
        """Roda a conversao numa thread para a janela nao travar."""
        self._textos_dos_botoes.setdefault(str(botao), str(botao.cget("text")))
        botao.config(state="disabled", text="Convertendo…")
        self.config(cursor="watch")
        self.registrar("-" * 60)
        self._caixa_do_registro.comecar()

        def registrar(texto):
            self.fila.put(("log", texto))

        def trabalhar():
            try:
                resultado = tarefa(registrar)
                self.fila.put(("fim", (botao, resultado)))
            except convert.ErroConversao as erro:
                self.fila.put(("erro", (botao, str(erro))))
            except Exception as erro:
                self.fila.put(("erro", (botao, "%s\n\n%s" % (erro, traceback.format_exc()))))

        threading.Thread(target=trabalhar, daemon=True).start()

    def fechar(self):
        config.salvar(self.cfg)
        self.aba2.painel.liberar(forcar=True)      # copias do DWG que o ODA deixou
        self.destroy()

    def destroy(self):
        # o laco de _drenar se reagenda sozinho: sem cancelar, ele ainda roda depois da janela
        # fechada, sem os comandos dela ("invalid command name ..._drenar")
        try:
            self.after_cancel(self._depois_drenar)
        except (AttributeError, tk.TclError, ValueError):
            pass
        super().destroy()


def nitido_com_o_zoom_do_windows():
    """Avisa o Windows que o programa desenha no tamanho de verdade da tela. Sem isso, com o
    zoom em 125% ou 150%, o Windows estica a janela inteira e a letra fica borrada; avisado,
    o Tk recebe o zoom e o tema aumenta tudo na mesma proporcao (tema.px). E o aviso da tela
    toda, nao o por monitor: o Tk 8.6 nao se redesenha ao passar para outro monitor."""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)     # o zoom da tela principal
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()       # Windows antigo (antes do 8.1)
        except (AttributeError, OSError):
            pass


def main():
    nitido_com_o_zoom_do_windows()
    App().mainloop()
