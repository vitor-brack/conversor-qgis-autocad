# -*- coding: utf-8 -*-
"""
O visual do programa: cores, letras e o desenho dos botoes, cartoes, abas e caixas de marcar.

Feito para quem enxerga menos que antes: letra de 11 pontos (a do Windows e 9), botoes e
caixas de marcar grandes e contraste alto. Tudo e medido em pontos ou passa por Tema.px, que
segue o "tk scaling": com o zoom do Windows em 125% ou 150% os botoes crescem junto com as
letras.

Os desenhos (cantos arredondados, o visto da caixa de marcar) saem daqui mesmo, com numpy,
como PNG na memoria. Os icones sao os da fonte de icones do Windows (Segoe Fluent Icons no
Windows 11, Segoe MDL2 Assets no 10), desenhados pelo proprio Windows numa imagem; sem a
fonte, os botoes ficam so com o texto.

Cada interpretador do Tk (a janela do programa, a raiz dos testes) recebe o tema uma vez:
aplicar() guarda o Tema na raiz e devolve o mesmo nas chamadas seguintes.
"""
import base64
import struct
import sys
import tkinter as tk
import zlib
from tkinter import font as tkfont
from tkinter import ttk

import numpy as np

NOME_DO_TEMA = "conversor"

# ---------------------------------------------------------------- cores
FUNDO = "#eef1f5"                 # a janela, entre os cartoes
CARTAO = "#ffffff"
BORDA_CARTAO = "#d5dbe3"
TEXTO = "#17202a"
TEXTO_SUAVE = "#4b5563"           # 7:1 no branco
PRIMARIA = "#0a5fc2"              # o azul dos botoes principais (6:1 com letra branca)
PRIMARIA_HOVER = "#084f9f"
PRIMARIA_APERTADA = "#073f80"
PRIMARIA_CLARA = "#e5effb"
BOTAO = "#f1f4f8"
BOTAO_HOVER = "#e3e9f1"
BOTAO_APERTADO = "#d3dce8"
BORDA_BOTAO = "#98a3b0"
BORDA_CAMPO = "#8a94a0"
BORDA_CAMPO_HOVER = "#5f6b79"
CAMPO_DESLIGADO = "#f1f3f6"
BORDA_DESLIGADA = "#c5ccd5"
DESLIGADO_TEXTO = "#6b7480"
TRILHO = "#eef1f5"                # o fundo da barra de rolagem e da de progresso
POLEGAR = "#b7c0cb"
POLEGAR_HOVER = "#8f9aa7"
CABECALHO = "#f4f6f9"             # o titulo das colunas da lista
SUCESSO = "#166534"
SUCESSO_FUNDO = "#e8f5ec"
SUCESSO_BORDA = "#a9d5b8"
AVISO = "#8a4b00"
AVISO_FUNDO = "#fff5e1"
AVISO_BORDA = "#ecd09a"
ERRO = "#b42318"
ERRO_FUNDO = "#fdeceb"
ERRO_BORDA = "#efbcb6"

# ---------------------------------------------------------------- letras
# O miolo das imagens que esticam (botoes, cartao, faixas, abas), em pixels a 100%. O ttk nao
# estica o miolo: repete-o ate cobrir a peca, e cada repeticao de uma imagem com transparencia
# custa caro no Windows (o Tk le de volta o que esta embaixo para misturar). Com miolo de 2
# pixels, um cartao pedia dezenas de milhares de repeticoes a cada desenho e a janela levava
# minutos para aparecer. O tamanho minimo das pecas continua o da borda (ver _minimos).
MIOLO_DAS_IMAGENS = 128

FAMILIA = "Segoe UI"
FAMILIA_FORTE = "Segoe UI Semibold"
FAMILIAS_DE_ICONES = ("Segoe Fluent Icons", "Segoe MDL2 Assets")

# nome -> (familia forte?, pontos)
FONTES = {
    "ConversorTitulo": (True, 18),
    "ConversorSecao": (True, 13),
    "ConversorForte": (True, 11),
    "ConversorBotaoGrande": (True, 13),
    "ConversorAba": (True, 12),
    "ConversorPequena": (False, 10),
    "ConversorPequenaForte": (True, 10),
}

ICONES = {
    "pasta": "", "abrir": "", "arquivo": "", "seta": "",
    "ajuda": "", "ok": "", "erro": "", "aviso": "", "info": "",
    "buscar": "", "adicionar": "", "remover": "", "limpar": "",
    "ampliar": "", "reduzir": "", "ver_tudo": "", "baixo": "",
    "cima": "", "camadas": "", "marcar_todas": "", "visto": "",
    "editar": "", "mapa": "", "globo": "",
    "desmarcar": "\ue8e6", "repetir": "\ue72c",
}


def _rgb(cor):
    cor = cor.lstrip("#")
    return np.array([int(cor[i:i + 2], 16) for i in (0, 2, 4)], dtype=float) / 255.0


# ---------------------------------------------------------------- desenhos
def _grade(largura, altura):
    ys, xs = np.mgrid[0:altura, 0:largura].astype(float)
    return xs + 0.5, ys + 0.5


def _retangulo(xs, ys, x0, y0, x1, y1, raio, suave=1.0):
    """Cobertura (0 a 1) do retangulo de cantos arredondados, com a borda suavizada."""
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    mx, my = (x1 - x0) / 2.0, (y1 - y0) / 2.0
    r = max(0.0, min(raio, mx, my))
    qx = np.abs(xs - cx) - (mx - r)
    qy = np.abs(ys - cy) - (my - r)
    d = (np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))
         + np.minimum(np.maximum(qx, qy), 0) - r)
    return np.clip(0.5 - d / suave, 0.0, 1.0)


def _circulo(xs, ys, cx, cy, r):
    return np.clip(0.5 - (np.hypot(xs - cx, ys - cy) - r), 0.0, 1.0)


def _traco(xs, ys, pontos, grossura):
    """Cobertura da linha pelos `pontos`, com `grossura` pixels e pontas redondas."""
    d = np.full(xs.shape, 1e9)
    for (ax, ay), (bx, by) in zip(pontos, pontos[1:]):
        dx, dy = bx - ax, by - ay
        t = np.clip(((xs - ax) * dx + (ys - ay) * dy) / float(dx * dx + dy * dy), 0, 1)
        d = np.minimum(d, np.hypot(xs - ax - t * dx, ys - ay - t * dy))
    return np.clip(grossura / 2.0 + 0.5 - d, 0.0, 1.0)


def _compor(largura, altura, camadas):
    """Empilha as camadas (cobertura, cor, opacidade), de baixo para cima. Devolve RGBA."""
    cor = np.zeros((altura, largura, 3))
    alfa = np.zeros((altura, largura))
    for cobertura, c, opacidade in camadas:
        a = cobertura * opacidade
        cor = _rgb(c) * a[..., None] + cor * (1 - a[..., None])
        alfa = a + alfa * (1 - a)
    rgb = cor / np.maximum(alfa, 1e-9)[..., None]
    rgba = np.dstack([rgb, alfa[..., None]]) * 255.0
    return np.clip(np.round(rgba), 0, 255).astype(np.uint8)


def png(rgba):
    """RGBA (numpy, uint8) -> bytes de um PNG."""
    altura, largura = rgba.shape[:2]
    canais = rgba.shape[2]
    linhas = np.zeros((altura, largura * canais + 1), dtype=np.uint8)
    linhas[:, 1:] = rgba.reshape(altura, largura * canais)

    def bloco(tipo, dados):
        return (struct.pack(">I", len(dados)) + tipo + dados
                + struct.pack(">I", zlib.crc32(tipo + dados) & 0xffffffff))
    tipo_de_cor = 6 if canais == 4 else 2
    return (b"\x89PNG\r\n\x1a\n"
            + bloco(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 8, tipo_de_cor, 0, 0, 0))
            + bloco(b"IDAT", zlib.compress(linhas.tobytes(), 9))
            + bloco(b"IEND", b""))


def _caixa(largura, altura, raio, fundo, borda=None, grossura=1.0, margem=(0, 0, 0, 0),
           sombra=0.0, anel=None):
    """Retangulo arredondado com borda, dentro das margens transparentes (esq, cima, dir,
    baixo). `sombra`: opacidade de uma sombra suave embaixo. `anel`: (cor, grossura) de um
    contorno por dentro (o foco do teclado)."""
    xs, ys = _grade(largura, altura)
    e, c, d, b = margem
    x0, y0, x1, y1 = e, c, largura - d, altura - b
    camadas = []
    if sombra:
        camadas.append((_retangulo(xs, ys, x0, y0 + 1.5, x1, y1 + 1.5, raio, suave=2.0),
                        "#000000", sombra))
    fora = _retangulo(xs, ys, x0, y0, x1, y1, raio)
    if borda:
        camadas.append((fora, borda, 1.0))
        dentro = _retangulo(xs, ys, x0 + grossura, y0 + grossura, x1 - grossura,
                            y1 - grossura, max(0.0, raio - grossura))
        camadas.append((dentro, fundo, 1.0))
    else:
        camadas.append((fora, fundo, 1.0))
    if anel:
        cor_anel, g = anel
        externo = _retangulo(xs, ys, x0 + g, y0 + g, x1 - g, y1 - g, max(0.0, raio - g))
        interno = _retangulo(xs, ys, x0 + 2 * g, y0 + 2 * g, x1 - 2 * g, y1 - 2 * g,
                             max(0.0, raio - 2 * g))
        camadas.append((np.clip(externo - interno, 0, 1), cor_anel, 1.0))
    return _compor(largura, altura, camadas)


# ---------------------------------------------------------------- icones (fonte do Windows)
def _cobertura_do_glifo(caractere, familia, lado):
    """A cobertura (0 a 1) do caractere da fonte de icones, desenhado pelo Windows com `lado`
    pixels de altura, centrado num quadrado `lado` x `lado`. None se nao der (outro sistema,
    fonte sem o desenho)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes as w

    class TEXTMETRICW(ctypes.Structure):
        _fields_ = [(n, ctypes.c_long) for n in (
            "tmHeight", "tmAscent", "tmDescent", "tmInternalLeading", "tmExternalLeading",
            "tmAveCharWidth", "tmMaxCharWidth", "tmWeight", "tmOverhang",
            "tmDigitizedAspectX", "tmDigitizedAspectY")] + [
            ("tmFirstChar", ctypes.c_wchar), ("tmLastChar", ctypes.c_wchar),
            ("tmDefaultChar", ctypes.c_wchar), ("tmBreakChar", ctypes.c_wchar),
            ("tmItalic", ctypes.c_ubyte), ("tmUnderlined", ctypes.c_ubyte),
            ("tmStruckOut", ctypes.c_ubyte), ("tmPitchAndFamily", ctypes.c_ubyte),
            ("tmCharSet", ctypes.c_ubyte)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG),
                    ("biPlanes", w.WORD), ("biBitCount", w.WORD), ("biCompression", w.DWORD),
                    ("biSizeImage", w.DWORD), ("biXPelsPerMeter", w.LONG),
                    ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD),
                    ("biClrImportant", w.DWORD)]

    gdi = ctypes.WinDLL("gdi32")          # instancia propria: os tipos abaixo nao vazam
    gdi.CreateCompatibleDC.argtypes = [w.HDC]
    gdi.CreateCompatibleDC.restype = w.HDC
    gdi.CreateFontW.argtypes = [ctypes.c_int] * 5 + [w.DWORD] * 8 + [w.LPCWSTR]
    gdi.CreateFontW.restype = w.HFONT
    gdi.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
    gdi.SelectObject.restype = w.HGDIOBJ
    gdi.GetTextMetricsW.argtypes = [w.HDC, ctypes.POINTER(TEXTMETRICW)]
    gdi.GetTextExtentPoint32W.argtypes = [w.HDC, w.LPCWSTR, ctypes.c_int,
                                          ctypes.POINTER(w.SIZE)]
    gdi.GetGlyphIndicesW.argtypes = [w.HDC, w.LPCWSTR, ctypes.c_int,
                                     ctypes.POINTER(w.WORD), w.DWORD]
    gdi.GetGlyphIndicesW.restype = w.DWORD
    gdi.CreateDIBSection.argtypes = [w.HDC, ctypes.c_void_p, w.UINT,
                                     ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD]
    gdi.CreateDIBSection.restype = w.HBITMAP
    gdi.SetTextColor.argtypes = [w.HDC, w.COLORREF]
    gdi.SetBkMode.argtypes = [w.HDC, ctypes.c_int]
    gdi.TextOutW.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int, w.LPCWSTR, ctypes.c_int]
    gdi.DeleteObject.argtypes = [w.HGDIOBJ]
    gdi.DeleteDC.argtypes = [w.HDC]

    dc = gdi.CreateCompatibleDC(None)
    if not dc:
        return None
    fonte = bitmap = antiga_fonte = antigo_bitmap = None
    try:
        # altura negativa: o "em" da fonte tem `lado` pixels; 4 = ANTIALIASED_QUALITY (tons de
        # cinza, sem as franjas coloridas do ClearType)
        fonte = gdi.CreateFontW(-lado, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 4, 0, familia)
        if not fonte:
            return None
        antiga_fonte = gdi.SelectObject(dc, fonte)
        indice = w.WORD()
        if gdi.GetGlyphIndicesW(dc, caractere, 1, ctypes.byref(indice), 1) == 0xFFFFFFFF \
                or indice.value == 0xFFFF:
            return None                                   # a fonte nao tem esse desenho
        metricas = TEXTMETRICW()
        gdi.GetTextMetricsW(dc, ctypes.byref(metricas))
        tamanho = w.SIZE()
        gdi.GetTextExtentPoint32W(dc, caractere, 1, ctypes.byref(tamanho))
        largura = max(tamanho.cx, lado) + 4
        altura = max(metricas.tmHeight, lado) + 4
        cabecalho = BITMAPINFOHEADER()
        cabecalho.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        cabecalho.biWidth, cabecalho.biHeight = largura, -altura
        cabecalho.biPlanes, cabecalho.biBitCount = 1, 32
        bits = ctypes.c_void_p()
        bitmap = gdi.CreateDIBSection(dc, ctypes.byref(cabecalho), 0, ctypes.byref(bits),
                                      None, 0)
        if not bitmap or not bits.value:
            return None
        antigo_bitmap = gdi.SelectObject(dc, bitmap)
        gdi.SetTextColor(dc, 0x00FFFFFF)
        gdi.SetBkMode(dc, 1)                              # TRANSPARENT: o fundo fica preto
        gdi.TextOutW(dc, 2, 2, caractere, 1)
        ctypes.windll.gdi32.GdiFlush()
        crus = ctypes.string_at(bits.value, largura * altura * 4)
        pixels = np.frombuffer(crus, dtype=np.uint8).reshape(altura, largura, 4)
        cobertura = pixels[..., :3].max(axis=2).astype(float) / 255.0
    finally:
        if antigo_bitmap:
            gdi.SelectObject(dc, antigo_bitmap)
        if antiga_fonte:
            gdi.SelectObject(dc, antiga_fonte)
        if bitmap:
            gdi.DeleteObject(bitmap)
        if fonte:
            gdi.DeleteObject(fonte)
        gdi.DeleteDC(dc)

    linhas = np.where(cobertura.max(axis=1) > 0.02)[0]
    colunas = np.where(cobertura.max(axis=0) > 0.02)[0]
    if not len(linhas) or not len(colunas):
        return None
    tinta = cobertura[linhas[0]:linhas[-1] + 1, colunas[0]:colunas[-1] + 1]
    quadrado = np.zeros((lado, lado))
    a, l = min(tinta.shape[0], lado), min(tinta.shape[1], lado)
    y, x = (lado - a) // 2, (lado - l) // 2
    quadrado[y:y + a, x:x + l] = tinta[:a, :l]
    return quadrado


# ---------------------------------------------------------------- o tema
class Tema:
    """O que o tema criou num interpretador do Tk: a escala, as fontes e as imagens (o Tk
    apaga a imagem que o Python deixa de guardar)."""

    def __init__(self, raiz):
        self.raiz = raiz
        try:
            escala = float(raiz.tk.call("tk", "scaling")) / (96.0 / 72.0)
        except (tk.TclError, ValueError):
            escala = 1.0
        self.escala = max(1.0, escala)
        self.fontes = {}
        self.imagens = {}
        self._icones = {}
        self.familia_de_icones = None

    def px(self, n):
        """`n` pixels de uma tela comum (96 pontos por polegada) nesta tela."""
        return int(round(n * self.escala))

    # ------------------------------------------------------------ imagens
    def _foto(self, nome, rgba):
        foto = tk.PhotoImage(master=self.raiz, format="png",
                             data=base64.b64encode(png(rgba)).decode("ascii"))
        self.imagens[nome] = foto
        return foto

    def imagem(self, nome):
        return self.imagens[nome]

    def icone(self, nome, cor=TEXTO, tamanho=16):
        """A imagem do icone `nome` (ver ICONES) na `cor`, `tamanho` pixels numa tela comum.
        None se o Windows nao tem a fonte de icones: quem usa fica so com o texto."""
        chave = (nome, cor, tamanho)
        if chave in self._icones:
            return self._icones[chave]
        foto = None
        if self.familia_de_icones and nome in ICONES:
            try:
                lado = self.px(tamanho)
                cobertura = _cobertura_do_glifo(ICONES[nome], self.familia_de_icones, lado)
            except Exception:
                cobertura = None
            if cobertura is not None:
                rgba = np.zeros((lado, lado, 4), dtype=np.uint8)
                rgba[..., :3] = np.round(_rgb(cor) * 255).astype(np.uint8)
                rgba[..., 3] = np.round(cobertura * 255).astype(np.uint8)
                foto = tk.PhotoImage(master=self.raiz, format="png",
                                     data=base64.b64encode(png(rgba)).decode("ascii"))
        self._icones[chave] = foto
        return foto

    # ------------------------------------------------------------ montagem
    def montar(self):
        self._montar_fontes()
        self._montar_imagens()
        self._montar_logo()
        self._montar_estilos()
        self._montar_opcoes()

    def _montar_fontes(self):
        raiz = self.raiz
        familias = set(tkfont.families(raiz))
        forte = FAMILIA_FORTE if FAMILIA_FORTE in familias else FAMILIA
        peso = "normal" if forte == FAMILIA_FORTE else "bold"
        # as fontes do proprio Tk: tudo que nao diz a fonte cresce junto
        for nome, pontos in (("TkDefaultFont", 11), ("TkTextFont", 11), ("TkMenuFont", 11),
                             ("TkCaptionFont", 11), ("TkIconFont", 11),
                             ("TkSmallCaptionFont", 10), ("TkTooltipFont", 10)):
            tkfont.nametofont(nome, root=raiz).configure(family=FAMILIA, size=pontos)
        tkfont.nametofont("TkHeadingFont", root=raiz).configure(family=forte, size=10,
                                                                weight=peso)
        tkfont.nametofont("TkFixedFont", root=raiz).configure(family="Consolas", size=10)
        existentes = set(tkfont.names(raiz))
        for nome, (e_forte, pontos) in FONTES.items():
            familia = forte if e_forte else FAMILIA
            opcoes = dict(family=familia, size=pontos,
                          weight=peso if e_forte else "normal")
            if nome in existentes:
                fonte = tkfont.Font(root=raiz, name=nome, exists=True)
                fonte.configure(**opcoes)
            else:
                fonte = tkfont.Font(root=raiz, name=nome, **opcoes)
            self.fontes[nome] = fonte
        self.familia_de_icones = next((f for f in FAMILIAS_DE_ICONES if f in familias), None)

    def _montar_imagens(self):
        px, s = self.px, self.escala
        um = max(1.0, round(s))                              # a grossura das bordas
        miolo = px(MIOLO_DAS_IMAGENS)

        # botao comum: cinza-claro com borda, para parecer botao em cima do cartao branco
        r = 6 * s
        b = int(np.ceil(r)) + 2
        lado = 2 * b + miolo
        for nome, fundo, borda, anel in (
                ("botao", BOTAO, BORDA_BOTAO, None),
                ("botao_hover", BOTAO_HOVER, BORDA_CAMPO_HOVER, None),
                ("botao_apertado", BOTAO_APERTADO, BORDA_CAMPO_HOVER, None),
                ("botao_desligado", CAMPO_DESLIGADO, BORDA_DESLIGADA, None),
                ("botao_foco", BOTAO, PRIMARIA, None)):
            g = 2 * um if nome == "botao_foco" else um
            self._foto(nome, _caixa(lado, lado, r, fundo, borda, g, anel=anel))
        self.borda_do_botao = b
        self.minimo_do_botao = 2 * b + 2

        # botao principal: azul cheio
        r = 8 * s
        b = int(np.ceil(r)) + 2
        lado = 2 * b + miolo
        for nome, fundo, anel in (("primario", PRIMARIA, None),
                                  ("primario_hover", PRIMARIA_HOVER, None),
                                  ("primario_apertado", PRIMARIA_APERTADA, None),
                                  ("primario_desligado", "#d9e0e8", None),
                                  ("primario_foco", PRIMARIA, ("#ffffff", 1.5 * um))):
            self._foto(nome, _caixa(lado, lado, r, fundo, anel=anel))
        self.borda_do_primario = b
        self.minimo_do_primario = 2 * b + 2

        # cartao: branco, borda fina e uma sombra bem leve embaixo
        r = 10 * s
        b = int(np.ceil(r)) + 3
        lado = 2 * b + miolo
        self._foto("cartao", _caixa(lado, lado, r, CARTAO, BORDA_CARTAO, um,
                                    margem=(1, 0, 1, 2), sombra=0.07))
        self.borda_do_cartao = b
        self.minimo_do_cartao = 2 * b + 2

        # faixas de aviso (sucesso, erro, aviso, informacao)
        r = 8 * s
        b = int(np.ceil(r)) + 2
        lado = 2 * b + miolo
        for nome, fundo, borda in (("faixa_sucesso", SUCESSO_FUNDO, SUCESSO_BORDA),
                                   ("faixa_erro", ERRO_FUNDO, ERRO_BORDA),
                                   ("faixa_aviso", AVISO_FUNDO, AVISO_BORDA),
                                   ("faixa_info", PRIMARIA_CLARA, "#bcd3ef")):
            self._foto(nome, _caixa(lado, lado, r, fundo, borda, um))
        self.borda_da_faixa = b
        self.minimo_da_faixa = 2 * b + 2

        # abas: pilulas lado a lado, a escolhida em azul
        r = 10 * s
        m = px(4)                                            # o vao entre uma aba e outra
        b = int(np.ceil(r)) + 2
        largura, altura = 2 * (b + m) + miolo, 2 * b + miolo
        for nome, fundo, borda in (("aba", CARTAO, BORDA_BOTAO),
                                   ("aba_hover", PRIMARIA_CLARA, PRIMARIA),
                                   ("aba_escolhida", PRIMARIA, None)):
            self._foto(nome, _caixa(largura, altura, r, fundo, borda, um,
                                    margem=(m, 0, m, 0)))
        self.borda_da_aba = (b + m, b, b + m, b)
        self.minimo_da_aba = (2 * (b + m) + 2, 2 * b + 2)
        self.folga_da_aba = (m + px(2), px(2), m + px(2), px(2))

        # caixa de marcar e bolinha de escolher: 20 pixels, o dobro da do Windows antigo
        c = px(20)
        vao = px(10)                                         # ate o texto
        xs, ys = _grade(c + vao, c)
        raio = 4 * s
        g = 1.5 * s

        def marca(fundo, borda, visto=None, traco=None):
            camadas = []
            fora = _retangulo(xs, ys, 0.5, 0.5, c - 0.5, c - 0.5, raio)
            if borda:
                camadas.append((fora, borda, 1.0))
                camadas.append((_retangulo(xs, ys, 0.5 + g, 0.5 + g, c - 0.5 - g, c - 0.5 - g,
                                           max(0.0, raio - g)), fundo, 1.0))
            else:
                camadas.append((fora, fundo, 1.0))
            if visto:
                pontos = [(0.25 * c, 0.53 * c), (0.43 * c, 0.71 * c), (0.76 * c, 0.31 * c)]
                camadas.append((_traco(xs, ys, pontos, 2.1 * s), visto, 1.0))
            if traco:
                pontos = [(0.28 * c, 0.5 * c), (0.72 * c, 0.5 * c)]
                camadas.append((_traco(xs, ys, pontos, 2.2 * s), traco, 1.0))
            return _compor(c + vao, c, camadas)

        self._foto("marca_vazia", marca(CARTAO, "#5f6b79"))
        self._foto("marca_vazia_hover", marca(PRIMARIA_CLARA, PRIMARIA))
        self._foto("marca_cheia", marca(PRIMARIA, None, visto="#ffffff"))
        self._foto("marca_cheia_hover", marca(PRIMARIA_HOVER, None, visto="#ffffff"))
        self._foto("marca_parcial", marca(PRIMARIA, None, traco="#ffffff"))
        self._foto("marca_desligada", marca(CAMPO_DESLIGADO, BORDA_DESLIGADA))
        self._foto("marca_desligada_cheia", marca(BORDA_DESLIGADA, None, visto="#ffffff"))

        def bolinha(fundo, borda, miolo=None):
            cx = cy = c / 2.0
            rr = c / 2.0 - 0.5
            camadas = [(_circulo(xs, ys, cx, cy, rr), borda or fundo, 1.0)]
            if borda:
                camadas.append((_circulo(xs, ys, cx, cy, rr - g), fundo, 1.0))
            if miolo:
                camadas.append((_circulo(xs, ys, cx, cy, 0.22 * c), miolo, 1.0))
            return _compor(c + vao, c, camadas)

        self._foto("bolinha_vazia", bolinha(CARTAO, "#5f6b79"))
        self._foto("bolinha_vazia_hover", bolinha(PRIMARIA_CLARA, PRIMARIA))
        self._foto("bolinha_cheia", bolinha(PRIMARIA, None, miolo="#ffffff"))
        self._foto("bolinha_cheia_hover", bolinha(PRIMARIA_HOVER, None, miolo="#ffffff"))
        self._foto("bolinha_desligada", bolinha(CAMPO_DESLIGADO, BORDA_DESLIGADA))
        self._foto("bolinha_desligada_cheia", bolinha(BORDA_DESLIGADA, None, miolo="#ffffff"))

        # a seta da caixa de escolha
        la, al = px(30), px(18)
        xs3, ys3 = _grade(la, al)
        meio = la - px(15)
        for nome, cor in (("seta_combo", TEXTO_SUAVE), ("seta_combo_desligada", BORDA_DESLIGADA)):
            pontos = [(meio - 5 * s, al / 2.0 - 2.5 * s), (meio, al / 2.0 + 2.5 * s),
                      (meio + 5 * s, al / 2.0 - 2.5 * s)]
            self._foto(nome, _compor(la, al, [(_traco(xs3, ys3, pontos, 1.6 * s), cor, 1.0)]))

        # o numero do passo: um circulo azul
        d = px(28)
        xs2, ys2 = _grade(d, d)
        self._foto("passo", _compor(d, d, [(_circulo(xs2, ys2, d / 2.0, d / 2.0, d / 2.0 - 0.5),
                                           PRIMARIA, 1.0)]))

    def _montar_logo(self):
        """O quadrado azul com o globo branco, ao lado do nome do programa. Sem a fonte de
        icones nao ha logotipo."""
        lado, icone = self.px(40), self.px(24)
        if not self.familia_de_icones:
            return None
        try:
            globo = _cobertura_do_glifo(ICONES["globo"], self.familia_de_icones, icone)
        except Exception:
            globo = None
        if globo is None:
            return None
        xs, ys = _grade(lado, lado)
        miolo = np.zeros((lado, lado))
        y = x = (lado - icone) // 2
        miolo[y:y + icone, x:x + icone] = globo
        return self._foto("logo", _compor(lado, lado, [
            (_retangulo(xs, ys, 0, 0, lado, lado, 10 * self.escala), PRIMARIA, 1.0),
            (miolo, "#ffffff", 1.0)]))

    def _montar_estilos(self):
        raiz, px, img = self.raiz, self.px, self.imagens
        e = ttk.Style(raiz)
        if NOME_DO_TEMA not in e.theme_names():
            e.theme_create(NOME_DO_TEMA, parent="clam")
        e.theme_use(NOME_DO_TEMA)
        ja_tem = set(e.element_names())

        def elemento(nome, *args, **opcoes):
            if nome not in ja_tem:
                e.element_create(nome, "image", *args, **opcoes)

        e.configure(".", background=CARTAO, foreground=TEXTO, font="TkDefaultFont",
                    bordercolor=BORDA_CAMPO, lightcolor=CARTAO, darkcolor=CARTAO,
                    troughcolor=TRILHO, focuscolor=PRIMARIA, selectbackground=PRIMARIA,
                    selectforeground="#ffffff", insertcolor=TEXTO, fieldbackground=CARTAO,
                    arrowcolor=TEXTO_SUAVE)
        e.map(".", foreground=[("disabled", DESLIGADO_TEXTO)])

        # ---- fundos e cartoes
        e.configure("TFrame", background=CARTAO)
        e.configure("Fundo.TFrame", background=FUNDO)
        elemento("Conversor.cartao", str(img["cartao"]), border=self.borda_do_cartao,
                 padding=0, sticky="nsew", width=self.minimo_do_cartao,
                 height=self.minimo_do_cartao)
        e.layout("Cartao.TFrame", [("Conversor.cartao", {"sticky": "nsew"})])
        e.configure("Cartao.TFrame", background=FUNDO)
        for tipo in ("sucesso", "erro", "aviso", "info"):
            elemento("Conversor.faixa_" + tipo, str(img["faixa_" + tipo]),
                     border=self.borda_da_faixa, padding=0, sticky="nsew",
                     width=self.minimo_da_faixa, height=self.minimo_da_faixa)
            e.layout("Faixa%s.TFrame" % tipo.capitalize(),
                     [("Conversor.faixa_" + tipo, {"sticky": "nsew"})])
        # as faixas ficam no fundo cinza da janela; dentro delas, o fundo e a cor da faixa
        for tipo, fundo in (("Sucesso", SUCESSO_FUNDO), ("Erro", ERRO_FUNDO),
                            ("Aviso", AVISO_FUNDO), ("Info", PRIMARIA_CLARA)):
            e.configure("Faixa%s.TFrame" % tipo, background=FUNDO)
            e.configure("%s.TFrame" % tipo, background=fundo)
        e.configure("TSeparator", background=BORDA_CARTAO)

        # ---- textos
        e.configure("TLabel", background=CARTAO, foreground=TEXTO)
        e.configure("Fundo.TLabel", background=FUNDO)
        e.configure("Titulo.TLabel", background=FUNDO, font="ConversorTitulo")
        e.configure("Subtitulo.TLabel", background=FUNDO, foreground=TEXTO_SUAVE)
        e.configure("Secao.TLabel", font="ConversorSecao")
        e.configure("Forte.TLabel", font="ConversorForte")
        e.configure("Ajuda.TLabel", foreground=TEXTO_SUAVE)
        e.configure("Pequena.TLabel", foreground=TEXTO_SUAVE, font="ConversorPequena")
        e.configure("Aviso.TLabel", foreground=AVISO)
        e.configure("Erro.TLabel", foreground=ERRO)
        e.configure("Sucesso.TLabel", foreground=SUCESSO)
        e.configure("Passo.TLabel", foreground="#ffffff", font="ConversorForte",
                    anchor="center")
        e.configure("Resumo.TLabel", foreground=TEXTO, font="ConversorForte")
        for tipo, fundo, cor in (("Sucesso", SUCESSO_FUNDO, SUCESSO),
                                 ("Erro", ERRO_FUNDO, ERRO), ("Aviso", AVISO_FUNDO, AVISO),
                                 ("Info", PRIMARIA_CLARA, TEXTO)):
            e.configure("Faixa%s.TLabel" % tipo, background=fundo, foreground=cor)
            e.configure("Faixa%sForte.TLabel" % tipo, background=fundo, foreground=cor,
                        font="ConversorForte")

        # ---- botoes
        elemento("Conversor.botao", str(img["botao"]),
                 ("disabled", str(img["botao_desligado"])),
                 ("pressed", str(img["botao_apertado"])),
                 ("active", str(img["botao_hover"])),
                 ("focus", str(img["botao_foco"])),
                 border=self.borda_do_botao, padding=px(1), sticky="nsew",
                 width=self.minimo_do_botao, height=self.minimo_do_botao)
        miolo_do_botao = [("Button.padding", {"sticky": "nsew", "children": [
            ("Button.label", {"sticky": "nsew"})]})]
        e.layout("TButton", [("Conversor.botao", {"sticky": "nsew",
                                                  "children": miolo_do_botao})])
        e.configure("TButton", background=CARTAO, foreground=TEXTO, anchor="center",
                    padding=(px(14), px(7)), compound="left", space=px(8))
        e.map("TButton", foreground=[("disabled", DESLIGADO_TEXTO)])
        e.configure("Fundo.TButton", background=FUNDO)
        for tipo, fundo in (("Sucesso", SUCESSO_FUNDO), ("Erro", ERRO_FUNDO),
                            ("Aviso", AVISO_FUNDO), ("Info", PRIMARIA_CLARA)):
            e.configure("Faixa%s.TButton" % tipo, background=fundo)

        elemento("Conversor.primario", str(img["primario"]),
                 ("disabled", str(img["primario_desligado"])),
                 ("pressed", str(img["primario_apertado"])),
                 ("active", str(img["primario_hover"])),
                 ("focus", str(img["primario_foco"])),
                 border=self.borda_do_primario, padding=px(2), sticky="nsew",
                 width=self.minimo_do_primario, height=self.minimo_do_primario)
        e.layout("Primario.TButton", [("Conversor.primario", {"sticky": "nsew",
                                                              "children": miolo_do_botao})])
        e.configure("Primario.TButton", background=FUNDO, foreground="#ffffff",
                    font="ConversorBotaoGrande", padding=(px(24), px(11)), space=px(10))
        e.map("Primario.TButton", foreground=[("disabled", DESLIGADO_TEXTO)])

        # ---- caixa de marcar e bolinha
        elemento("Conversor.marca", str(img["marca_vazia"]),
                 ("disabled", "selected", str(img["marca_desligada_cheia"])),
                 ("disabled", str(img["marca_desligada"])),
                 ("alternate", str(img["marca_parcial"])),
                 ("active", "selected", str(img["marca_cheia_hover"])),
                 ("selected", str(img["marca_cheia"])),
                 ("active", str(img["marca_vazia_hover"])),
                 sticky="w")
        e.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nsew", "children": [
            ("Conversor.marca", {"side": "left", "sticky": ""}),
            ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [
                ("Checkbutton.label", {"sticky": "nsew"})]})]})])
        e.configure("TCheckbutton", background=CARTAO, foreground=TEXTO,
                    padding=(0, px(4)), focusthickness=1)
        e.configure("Fundo.TCheckbutton", background=FUNDO)

        elemento("Conversor.bolinha", str(img["bolinha_vazia"]),
                 ("disabled", "selected", str(img["bolinha_desligada_cheia"])),
                 ("disabled", str(img["bolinha_desligada"])),
                 ("active", "selected", str(img["bolinha_cheia_hover"])),
                 ("selected", str(img["bolinha_cheia"])),
                 ("active", str(img["bolinha_vazia_hover"])),
                 sticky="w")
        e.layout("TRadiobutton", [("Radiobutton.padding", {"sticky": "nsew", "children": [
            ("Conversor.bolinha", {"side": "left", "sticky": ""}),
            ("Radiobutton.focus", {"side": "left", "sticky": "w", "children": [
                ("Radiobutton.label", {"sticky": "nsew"})]})]})])
        e.configure("TRadiobutton", background=CARTAO, foreground=TEXTO,
                    padding=(0, px(4)), focusthickness=1)

        # ---- campos
        mapa_da_borda = dict(
            bordercolor=[("disabled", BORDA_DESLIGADA), ("focus", PRIMARIA),
                         ("hover", BORDA_CAMPO_HOVER)],
            lightcolor=[("disabled", CAMPO_DESLIGADO), ("focus", PRIMARIA)],
            darkcolor=[("disabled", CAMPO_DESLIGADO), ("focus", PRIMARIA)])
        e.configure("TEntry", fieldbackground=CARTAO, foreground=TEXTO, bordercolor=BORDA_CAMPO,
                    lightcolor=CARTAO, darkcolor=CARTAO, padding=(px(8), px(6)),
                    insertwidth=max(1, px(1)))
        # o campo desligado continua legivel (a Pasta de "Onde salvar" e lida, nao editada)
        e.map("TEntry", fieldbackground=[("disabled", CAMPO_DESLIGADO)],
              foreground=[("disabled", TEXTO_SUAVE)], **mapa_da_borda)
        e.configure("TCombobox", fieldbackground=CARTAO, foreground=TEXTO, background=CARTAO,
                    bordercolor=BORDA_CAMPO, lightcolor=CARTAO, darkcolor=CARTAO,
                    arrowcolor=TEXTO_SUAVE, arrowsize=px(14), padding=(px(8), px(6)))
        elemento("Conversor.seta_combo", str(img["seta_combo"]),
                 ("disabled", str(img["seta_combo_desligada"])), sticky="")
        e.layout("TCombobox", [("Combobox.field", {"sticky": "nsew", "children": [
            ("Conversor.seta_combo", {"side": "right", "sticky": ""}),
            ("Combobox.padding", {"expand": "1", "sticky": "nsew", "children": [
                ("Combobox.textarea", {"sticky": "nsew"})]})]})])
        e.map("TCombobox",
              fieldbackground=[("readonly", CARTAO), ("disabled", CAMPO_DESLIGADO)],
              foreground=[("disabled", TEXTO_SUAVE)],
              selectbackground=[("readonly", CARTAO)],
              selectforeground=[("readonly", TEXTO)],
              background=[("disabled", CAMPO_DESLIGADO), ("pressed", PRIMARIA_CLARA),
                          ("active", PRIMARIA_CLARA)],
              arrowcolor=[("disabled", BORDA_DESLIGADA)],
              **mapa_da_borda)

        # ---- barras
        for orientacao, lado in (("Vertical", "ns"), ("Horizontal", "we")):
            e.layout("%s.TScrollbar" % orientacao, [
                ("%s.Scrollbar.trough" % orientacao, {"sticky": lado, "children": [
                    ("%s.Scrollbar.thumb" % orientacao, {"expand": "1", "sticky": "nsew"})]})])
        e.configure("TScrollbar", troughcolor=TRILHO, background=POLEGAR, bordercolor=TRILHO,
                    lightcolor=POLEGAR, darkcolor=POLEGAR, arrowsize=px(12), gripcount=0)
        e.map("TScrollbar", background=[("pressed", POLEGAR_HOVER), ("active", POLEGAR_HOVER)],
              lightcolor=[("pressed", POLEGAR_HOVER), ("active", POLEGAR_HOVER)],
              darkcolor=[("pressed", POLEGAR_HOVER), ("active", POLEGAR_HOVER)])
        e.configure("TProgressbar", troughcolor=TRILHO, background=PRIMARIA,
                    bordercolor=TRILHO, lightcolor=PRIMARIA, darkcolor=PRIMARIA,
                    thickness=px(6))

        # ---- lista (Treeview)
        e.configure("Treeview", background=CARTAO, fieldbackground=CARTAO, foreground=TEXTO,
                    bordercolor=BORDA_CARTAO, lightcolor=CARTAO, darkcolor=CARTAO,
                    rowheight=px(30))
        e.map("Treeview", background=[("selected", PRIMARIA_CLARA)],
              foreground=[("selected", TEXTO)])
        e.configure("Treeview.Heading", background=CABECALHO, foreground=TEXTO_SUAVE,
                    font="ConversorPequenaForte", bordercolor=BORDA_CARTAO,
                    lightcolor=CABECALHO, darkcolor=CABECALHO, padding=(px(8), px(5)),
                    relief="flat")
        e.map("Treeview.Heading", background=[("active", "#e8ecf1")],
              lightcolor=[("active", "#e8ecf1")], darkcolor=[("active", "#e8ecf1")])

        # ---- abas: pilulas no meio, em cima
        elemento("Conversor.aba", str(img["aba"]),
                 ("selected", str(img["aba_escolhida"])),
                 ("active", str(img["aba_hover"])),
                 border=self.borda_da_aba, padding=self.folga_da_aba, sticky="nsew",
                 width=self.minimo_da_aba[0], height=self.minimo_da_aba[1])
        e.layout("TNotebook.Tab", [("Conversor.aba", {"sticky": "nsew", "children": [
            ("Notebook.padding", {"sticky": "nsew", "children": [
                ("Notebook.label", {"sticky": ""})]})]})])
        e.configure("TNotebook", background=FUNDO, bordercolor=FUNDO, lightcolor=FUNDO,
                    darkcolor=FUNDO, tabmargins=(0, 0, 0, px(10)), tabposition="n")
        e.configure("TNotebook.Tab", background=FUNDO, foreground=TEXTO, font="ConversorAba",
                    padding=(px(24), px(7)), expand=(0, 0, 0, 0))
        e.map("TNotebook.Tab", foreground=[("selected", "#ffffff")],
              expand=[("selected", (0, 0, 0, 0))])

    def _montar_opcoes(self):
        raiz = self.raiz
        # a lista que desce da caixa de escolha e os widgets do tk puro nao seguem o ttk
        for chave, valor in (("*TCombobox*Listbox.font", "TkDefaultFont"),
                             ("*TCombobox*Listbox.background", CARTAO),
                             ("*TCombobox*Listbox.foreground", TEXTO),
                             ("*TCombobox*Listbox.selectBackground", PRIMARIA_CLARA),
                             ("*TCombobox*Listbox.selectForeground", TEXTO)):
            raiz.option_add(chave, valor)
        # a roda do mouse em cima de uma caixa de escolha trocava o que estava escolhido (o
        # sistema de coordenadas!) sem a pessoa perceber: ela so rola a janela
        raiz.unbind_class("TCombobox", "<MouseWheel>")


def aplicar(widget):
    """Aplica o tema ao interpretador do `widget` (uma vez so) e devolve o Tema."""
    raiz = widget._root()
    tema = getattr(raiz, "_conversor_tema", None)
    if tema is None:
        tema = Tema(raiz)
        tema.montar()
        raiz._conversor_tema = tema
    return tema
