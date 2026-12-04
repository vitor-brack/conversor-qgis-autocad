# -*- coding: utf-8 -*-
"""Cortina: a janela troca de arrumacao de uma vez, sem mostrar os passos do meio.

Quando o painel do desenho abre ou fecha (e em outras trocas grandes), o Tk rearruma a
janela em umas dez rodadas, uma depois da outra, e o Windows mostra cada uma: por uns 400 ms
aparecem quadros pela metade (o botao no lugar antigo e no novo, os passos cortados, pedacos
copiados para o lado).

A cortina e uma foto da janela como ela estava, numa janelinha propria posta por cima dela
no instante da troca. A rearrumacao acontece por baixo; quando nada mais muda, a janela de
baixo e pintada inteira (ainda coberta) e so entao a cortina some. Quem olha ve a janela de
antes e, em seguida, a de depois.

Por que uma janela propria, e nao um rotulo dentro da janela: o Windows guarda a imagem de
cada janela (com tudo o que esta dentro dela) separada das outras. Coberta por um rotulo, a
parte de baixo nao e guardada, e ao tirar o rotulo tudo tem de ser repintado a vista: uns
50 ms de desenho novo por cima da foto, aos pedacos. Coberta por outra janela, ela e pintada
por inteiro antes, e a troca e de uma vez.

Enquanto a cortina esta de pe:
- a janela de baixo nao se pinta (WM_SETREDRAW): cada rodada da rearrumacao pintaria tudo o
  que mudou, uns 80 ms por vez, para nada; ela e pintada uma vez so, no fim;
- "assentar" e nenhuma peca mudar de tamanho nem entrar na tela (<Configure>, <Map>); o que
  ia acontecer um pouco depois (antes_de_sair: a barra da coluna, o mapa no tamanho novo)
  acontece antes de a cortina sair;
- a cortina so cresce: a janela que encolhe continua inteira na foto ate a troca;
- os cliques que caem nela se perdem (a troca leva uns 0,1 a 0,5 s);
- depois de LIMITE ms ela sai de qualquer jeito.

Funciona so no Windows; em outro sistema, ou se a foto ou a janelinha falharem, a troca
acontece sem cortina, como antes.
"""
import ctypes
import sys
import time
import tkinter as tk

OLHAR_A_CADA = 20        # ms entre uma olhada e outra
RODADAS_POR_OLHADA = 6   # em cada olhada, arruma e confere ate tantas vezes
PINTURAS = 4             # a pintura final confere ate tantas vezes (ver _pintar_tudo)
LIMITE = 900             # ms: depois disso a cortina sai de qualquer jeito


def de_uma_vez(widget, funcao):
    """Roda `funcao` (que muda a arrumacao da janela de `widget`) por tras da cortina."""
    cortina = _da_janela(widget, criar=True)
    if cortina is None:
        funcao()
    else:
        cortina.durante(funcao)


def vai_mudar_a_janela(widget, largura, altura, x, y):
    """Avisa, antes de `topo.geometry(...)`, o tamanho e o lugar novos da janela: a cortina
    ja os cobre, e a parte nova da janela nao aparece vazia (preta) por um instante."""
    cortina = _da_janela(widget)
    if cortina is not None and cortina.de_pe:
        topo = cortina.topo
        dx, dy = topo.winfo_rootx() - topo.winfo_x(), topo.winfo_rooty() - topo.winfo_y()
        cortina.cobrir((x + dx, y + dy, largura, altura))


def vai_maximizar(widget):
    """Avisa, antes de `topo.state("zoomed")`: a cortina ja cobre a area de trabalho do
    monitor, onde a janela maximizada vai ficar. Sem isso, a parte nova da janela (que, com
    a cortina de pe, nao se pinta) ficava a mostra ate a cortina crescer."""
    cortina = _da_janela(widget)
    if cortina is not None and cortina.de_pe:
        rect = _area_do_monitor(cortina.topo)
        if rect is not None:
            cortina.cobrir(rect)


def janela_mudou(widget):
    """Avisa, logo depois de maximizar ou restaurar a janela, para a cortina cobrir o novo
    tamanho dela."""
    cortina = _da_janela(widget)
    if cortina is not None and cortina.de_pe:
        rect = _area_de_dentro(cortina.topo)
        if rect is not None:
            cortina.cobrir(rect)


def antes_de_sair(widget, funcao):
    """O que ia acontecer daqui a pouco (a barra que espera a janela assentar, o mapa
    redesenhado no tamanho novo), com a cortina de pe, acontece antes de ela sair: `funcao`
    roda quando a janela assentar, ainda coberta. Sem isso, a cortina saia e, um instante
    depois, a barra aparecia ou o mapa mudava, a vista. Quem chama mantem a propria espera
    (`after`): sem cortina, e ela que vale; `funcao` deve cancelar essa espera."""
    cortina = _da_janela(widget)
    if cortina is not None and cortina.de_pe:
        cortina.pendentes[funcao] = None


def _da_janela(widget, criar=False):
    if sys.platform != "win32":
        return None
    topo = widget.winfo_toplevel()
    cortina = getattr(topo, "_cortina", None)
    if cortina is None and criar:
        cortina = topo._cortina = Cortina(topo)
    return cortina


class Cortina:

    def __init__(self, topo):
        self.topo = topo
        self.de_pe = False
        self._janela = None                  # a janelinha (_Sobreposta), criada na 1a vez
        self._foto = None
        self._depois = None
        self._inicio = 0.0
        self._mudou = False
        self.pendentes = {}                  # funcao -> None (ver antes_de_sair)
        topo.bind("<Configure>", self._ao_mudar, add="+")
        # o que entra na tela tambem e mudanca: a coluna que rola (um Canvas) so poe os
        # passos na tela quando ela mesma e pintada, ja depois de a janela assentar
        topo.bind("<Map>", self._ao_mostrar, add="+")
        topo.bind("<Destroy>", self._ao_destruir, add="+")

    # ------------------------------------------------------------------ a troca
    def durante(self, funcao):
        if self.de_pe:
            # ja esta de pe (um segundo clique antes de assentar): a foto continua a de
            # antes da primeira troca; so espera de novo
            funcao()
            return
        if not self._levantar():
            funcao()
            return
        try:
            funcao()
        finally:
            # a rearrumacao fica para o laco do Tk (a olhada): feita aqui de uma vez, ela
            # segurava tudo, inclusive o que o Windows manda para a janela
            self._agendar(1)

    def _levantar(self):
        topo = self.topo
        try:
            if not topo.winfo_viewable():
                return False
            if not _Api.obter().user32.IsWindowEnabled(_Api.obter().w.HWND(
                    int(topo.wm_frame(), 16))):
                # uma janela de escolher arquivo (ou outra que prende o programa) esta
                # aberta: a cortina ficaria por cima dela, comendo os cliques
                return False
            # o que o clique ja mudou (a marca na caixa) entra na foto: sem isso, a cortina
            # mostrava a caixa ainda vazia e o clique parecia nao ter pegado
            topo.update_idletasks()
            rect = (topo.winfo_rootx(), topo.winfo_rooty(),
                    topo.winfo_width(), topo.winfo_height())
            foto = _Foto.tirar(topo.winfo_id(), rect)
            if foto is None:
                return False
            if self._janela is None:
                self._janela = _Sobreposta(int(topo.wm_frame(), 16))
            self._foto = foto
            self._cor = _cor(topo)
            self._janela.mostrar(foto, rect, self._cor)
        except Exception:  # noqa: BLE001 - sem cortina, a troca acontece como antes
            self._soltar_a_foto()
            return False
        # por baixo da cortina, a janela nao se pinta: cada rodada da rearrumacao pintava
        # tudo o que mudou (uns 80 ms por vez), e e tudo pintado de novo no fim
        _pintura(topo, False)
        self.de_pe = True
        self._inicio = time.perf_counter()
        return True

    def cobrir(self, rect):
        """A cortina passa a cobrir tambem `rect` (x, y, largura, altura, na tela): a foto
        fica onde estava, e o que sobra, na cor do fundo. Ela so cresce: a janela que
        encolhe (o painel fechando, o desenho ampliado voltando) continua inteira na foto ate
        a troca, e o que estava atras dela aparece junto com a janela nova."""
        if self.de_pe and self._janela is not None and self._foto is not None:
            if self._janela.rect is not None:
                rect = _juntar(self._janela.rect, rect)
            try:
                self._janela.mostrar(self._foto, rect, self._cor)
            except Exception:  # noqa: BLE001
                pass

    def _ao_mudar(self, evento):
        self._mudou = True
        if self.de_pe and evento.widget is self.topo:
            # reforco: a janela mudou sem aviso (o Windows, por exemplo); cobre tambem o novo
            # tamanho, uma rodada depois
            self.cobrir((self.topo.winfo_rootx(), self.topo.winfo_rooty(),
                         evento.width, evento.height))

    def _ao_mostrar(self, _evento):
        self._mudou = True

    def _agendar(self, espera=OLHAR_A_CADA):
        if self._depois is None:
            self._depois = self.topo.after(espera, self._olhar)

    def _olhar(self):
        self._depois = None
        if not self.de_pe:
            return
        try:
            self._olhar_agora()
        except BaseException:
            # um erro aqui deixaria a cortina de pe e a janela sem se pintar, para sempre
            self.baixar()
            raise

    def _olhar_agora(self):
        # o que falta arrumar, arruma agora, por baixo da cortina, ate nada mais mudar
        for _ in range(RODADAS_POR_OLHADA):
            self._mudou = False
            self.topo.update_idletasks()
            _tratar_os_eventos_da_janela(self.topo)
            if not self._mudou or not self.de_pe:
                break
        if not self.de_pe:
            return
        passou = (time.perf_counter() - self._inicio) * 1000
        if passou >= LIMITE:
            self.baixar()
        elif self._mudou:
            self._agendar()
        elif self.pendentes:
            # assentou, mas ha o que ia acontecer logo depois: acontece agora, e a janela
            # assenta de novo por baixo
            pendentes, self.pendentes = list(self.pendentes), {}
            try:
                for funcao in pendentes:
                    funcao()
            finally:
                self._agendar()
        else:
            self.baixar()

    def baixar(self):
        if self._depois is not None:
            try:
                self.topo.after_cancel(self._depois)
            except tk.TclError:
                pass
            self._depois = None
        if not self.de_pe:
            return
        self.de_pe = False
        self.pendentes = {}                  # cada uma ainda tem a propria espera
        try:
            # a janela de baixo pintada inteira, ainda coberta: quando a cortina sai, ela ja
            # esta pronta
            self._pintar_tudo()
        finally:
            if self._janela is not None:
                self._janela.esconder()
            self._soltar_a_foto()

    def _pintar_tudo(self):
        _pintura(self.topo, True)
        repintar_tudo(self.topo)
        # a pintura pode por na tela o que ainda nao estava (os passos dentro da coluna que
        # rola, que e um Canvas): eles tambem sao pintados antes de a cortina sair
        for _ in range(PINTURAS):
            self._mudou = False
            _tratar_os_eventos_da_janela(self.topo)
            self.topo.update_idletasks()
            if not self._mudou:
                break
        _gdi_flush()

    def _soltar_a_foto(self):
        if self._foto is not None:
            self._foto.liberar()
            self._foto = None

    def _ao_destruir(self, evento):
        if evento.widget is not self.topo:
            return
        self.de_pe = False
        if self._depois is not None:
            try:
                self.topo.after_cancel(self._depois)
            except tk.TclError:
                pass
            self._depois = None
        if self._janela is not None:
            self._janela.destruir()
            self._janela = None
        self._soltar_a_foto()


def _juntar(a, b):
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    x1, y1 = max(a[0] + a[2], b[0] + b[2]), max(a[1] + a[3], b[1] + b[3])
    return (x0, y0, x1 - x0, y1 - y0)


def _cor(topo):
    r, g, b = (v // 257 for v in topo.winfo_rgb(topo.cget("background")))
    return r | (g << 8) | (b << 16)


def _tratar_os_eventos_da_janela(topo):
    """Trata o que o Windows ja mandou para a janela (tamanho, pintura), sem esperar."""
    import _tkinter
    for _ in range(500):
        if not topo.tk.dooneevent(_tkinter.WINDOW_EVENTS | _tkinter.DONT_WAIT):
            break


# ------------------------------------------------------------------ Windows
WM_SETREDRAW = 0x000B
MONITOR_DEFAULTTONEAREST = 2
RDW_INVALIDATE = 0x0001
RDW_ALLCHILDREN = 0x0080
RDW_UPDATENOW = 0x0100
SRCCOPY = 0x00CC0020
WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
ULW_OPAQUE = 0x00000004
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER = 0x0001, 0x0002, 0x0004
SWP_NOACTIVATE, SWP_SHOWWINDOW, SWP_HIDEWINDOW = 0x0010, 0x0040, 0x0080
IDC_ARROW = 32512


class _Api:
    """As funcoes do Windows que a cortina usa, com os tipos certos (sem eles, o ctypes corta
    os ponteiros de 64 bits)."""
    _pronta = None

    @classmethod
    def obter(cls):
        if cls._pronta is None:
            cls._pronta = cls()
        return cls._pronta

    def __init__(self):
        from ctypes import wintypes as w
        self.w = w
        u, g, k = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.kernel32
        self.user32, self.gdi32 = u, g

        def tipos(f, res, *args):
            f.restype, f.argtypes = res, list(args)

        tipos(u.GetDC, w.HDC, w.HWND)
        tipos(u.ReleaseDC, ctypes.c_int, w.HWND, w.HDC)
        tipos(u.RedrawWindow, w.BOOL, w.HWND, ctypes.c_void_p, w.HRGN, w.UINT)
        tipos(u.SendMessageW, w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        tipos(u.FillRect, ctypes.c_int, w.HDC, ctypes.POINTER(w.RECT), w.HBRUSH)
        tipos(u.CreateWindowExW, w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int,
              ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE,
              ctypes.c_void_p)
        tipos(u.DestroyWindow, w.BOOL, w.HWND)
        tipos(u.SetWindowPos, w.BOOL, w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
              ctypes.c_int, w.UINT)
        tipos(u.UpdateLayeredWindow, w.BOOL, w.HWND, w.HDC, ctypes.POINTER(w.POINT),
              ctypes.POINTER(w.SIZE), w.HDC, ctypes.POINTER(w.POINT), w.COLORREF,
              ctypes.c_void_p, w.DWORD)
        tipos(u.LoadCursorW, w.HANDLE, w.HINSTANCE, ctypes.c_void_p)
        tipos(u.GetClientRect, w.BOOL, w.HWND, ctypes.POINTER(w.RECT))
        tipos(u.IsWindowEnabled, w.BOOL, w.HWND)
        tipos(u.MonitorFromWindow, w.HMONITOR, w.HWND, w.DWORD)

        class Monitor(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT),
                        ("dwFlags", w.DWORD)]

        tipos(u.GetMonitorInfoW, w.BOOL, w.HMONITOR, ctypes.POINTER(Monitor))
        self.Monitor = Monitor
        tipos(u.ClientToScreen, w.BOOL, w.HWND, ctypes.POINTER(w.POINT))
        tipos(g.CreateCompatibleDC, w.HDC, w.HDC)
        tipos(g.CreateCompatibleBitmap, w.HBITMAP, w.HDC, ctypes.c_int, ctypes.c_int)
        tipos(g.SelectObject, w.HGDIOBJ, w.HDC, w.HGDIOBJ)
        tipos(g.BitBlt, w.BOOL, w.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
              w.HDC, ctypes.c_int, ctypes.c_int, w.DWORD)
        tipos(g.GetPixel, w.COLORREF, w.HDC, ctypes.c_int, ctypes.c_int)
        tipos(g.CreateSolidBrush, w.HBRUSH, w.COLORREF)
        tipos(g.DeleteObject, w.BOOL, w.HGDIOBJ)
        tipos(g.DeleteDC, w.BOOL, w.HDC)
        tipos(g.GdiFlush, w.BOOL)
        tipos(k.GetModuleHandleW, w.HMODULE, w.LPCWSTR)
        self.instancia = k.GetModuleHandleW(None)

        class Classe(ctypes.Structure):
            _fields_ = [("cbSize", w.UINT), ("style", w.UINT), ("lpfnWndProc", ctypes.c_void_p),
                        ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                        ("hInstance", w.HINSTANCE), ("hIcon", w.HANDLE),
                        ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH),
                        ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR),
                        ("hIconSm", w.HANDLE)]

        tipos(u.RegisterClassExW, w.ATOM, ctypes.POINTER(Classe))
        self.Classe = Classe
        self.classe = None

    def registrar_a_classe(self):
        """A classe da janelinha: quem trata as mensagens dela e o proprio Windows
        (DefWindowProcW), sem nenhuma funcao em Python."""
        if self.classe is None:
            nome = "ConversorGeoCortina"
            c = self.Classe()
            c.cbSize = ctypes.sizeof(self.Classe)
            c.lpfnWndProc = ctypes.cast(self.user32.DefWindowProcW, ctypes.c_void_p).value
            c.hInstance = self.instancia
            c.hCursor = self.user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
            c.lpszClassName = nome
            if not self.user32.RegisterClassExW(ctypes.byref(c)) \
                    and ctypes.GetLastError() != 1410:     # ja registrada: tudo bem
                raise OSError("RegisterClassExW falhou")
            self._c = c
            self.classe = nome
        return self.classe


class _Foto:
    """O que a janela mostra agora, guardado num bitmap do Windows (sem passar pelo Tk)."""

    def __init__(self, rect, dc, bitmap, antigo):
        self.rect = rect                     # x, y, largura, altura, na tela
        self.dc, self.bitmap, self._antigo = dc, bitmap, antigo

    @classmethod
    def tirar(cls, hwnd, rect):
        a = _Api.obter()
        u, g, w = a.user32, a.gdi32, a.w
        _x, _y, largura, altura = rect
        if largura <= 1 or altura <= 1:
            return None
        g.GdiFlush()                         # o que acabou de ser desenhado, ja na janela
        janela = w.HWND(hwnd)
        tela = u.GetDC(janela)
        if not tela:
            return None
        dc = bitmap = antigo = None
        try:
            dc = g.CreateCompatibleDC(tela)
            bitmap = g.CreateCompatibleBitmap(tela, largura, altura)
            if not dc or not bitmap:
                raise OSError("sem memória para a foto")
            antigo = g.SelectObject(dc, bitmap)
            if not g.BitBlt(dc, 0, 0, largura, altura, tela, 0, 0, SRCCOPY):
                raise OSError("BitBlt falhou")
        except Exception:  # noqa: BLE001
            if antigo:
                g.SelectObject(dc, antigo)
            if bitmap:
                g.DeleteObject(bitmap)
            if dc:
                g.DeleteDC(dc)
            return None
        finally:
            u.ReleaseDC(janela, tela)
        foto = cls(rect, dc, bitmap, antigo)
        if foto.de_uma_cor_so():
            foto.liberar()
            return None
        return foto

    def de_uma_cor_so(self):
        """Uma cor so (preto, por exemplo): a copia nao pegou a janela."""
        g = _Api.obter().gdi32
        _x, _y, largura, altura = self.rect
        cores = {g.GetPixel(self.dc, largura * i // 6, altura * j // 6)
                 for i in range(1, 6) for j in range(1, 6)}
        return len(cores) <= 1

    def liberar(self):
        if self.dc:
            g = _Api.obter().gdi32
            g.SelectObject(self.dc, self._antigo)
            g.DeleteObject(self.bitmap)
            g.DeleteDC(self.dc)
            self.dc = self.bitmap = None


class _Sobreposta:
    """A janelinha da cortina: sem moldura, fora da barra de tarefas, nao pega o foco e fica
    sempre por cima da janela dona dela. Os cliques que caem nela se perdem."""

    def __init__(self, dono):
        a = _Api.obter()
        self.hwnd = a.user32.CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, a.registrar_a_classe(), "",
            WS_POPUP, 0, 0, 1, 1, a.w.HWND(dono), None, a.instancia, None)
        if not self.hwnd:
            raise OSError("CreateWindowExW falhou")
        self.visivel = False
        self.rect = None

    def mostrar(self, foto, rect, cor):
        """Mostra a foto onde ela foi tirada, numa janelinha do tamanho `rect`; o que nao e
        foto fica na `cor`. O Windows recebe a imagem pronta: a janelinha nunca aparece
        vazia."""
        a = _Api.obter()
        u, g, w = a.user32, a.gdi32, a.w
        x, y, largura, altura = (int(v) for v in rect)
        tela = u.GetDC(None)
        dc = g.CreateCompatibleDC(tela)
        bitmap = g.CreateCompatibleBitmap(tela, largura, altura)
        u.ReleaseDC(None, tela)
        antigo = g.SelectObject(dc, bitmap)
        try:
            pincel = g.CreateSolidBrush(cor)
            u.FillRect(dc, ctypes.byref(w.RECT(0, 0, largura, altura)), pincel)
            g.DeleteObject(pincel)
            fx, fy, fl, fa = foto.rect
            g.BitBlt(dc, fx - x, fy - y, fl, fa, foto.dc, 0, 0, SRCCOPY)
            if not u.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(w.POINT(x, y)),
                                         ctypes.byref(w.SIZE(largura, altura)), dc,
                                         ctypes.byref(w.POINT(0, 0)), 0, None, ULW_OPAQUE):
                raise OSError("UpdateLayeredWindow falhou")
        finally:
            g.SelectObject(dc, antigo)
            g.DeleteObject(bitmap)
            g.DeleteDC(dc)
        if not self.visivel:
            u.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER
                           | SWP_NOACTIVATE | SWP_SHOWWINDOW)
            self.visivel = True
        self.rect = (x, y, largura, altura)

    def esconder(self):
        if self.visivel:
            _Api.obter().user32.SetWindowPos(
                self.hwnd, None, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_HIDEWINDOW)
            self.visivel = False

    def destruir(self):
        if self.hwnd:
            _Api.obter().user32.DestroyWindow(self.hwnd)
            self.hwnd = None
            self.visivel = False


def _area_de_dentro(topo):
    """A parte de dentro da janela (sem a moldura), na tela, como o Windows a ve agora."""
    try:
        a = _Api.obter()
        w = a.w
        moldura = w.HWND(int(topo.wm_frame(), 16))
        r = w.RECT()
        canto = w.POINT(0, 0)
        if not a.user32.GetClientRect(moldura, ctypes.byref(r)) \
                or not a.user32.ClientToScreen(moldura, ctypes.byref(canto)):
            return None
        return (canto.x, canto.y, r.right - r.left, r.bottom - r.top)
    except Exception:  # noqa: BLE001
        return None


def _area_do_monitor(topo):
    """A area de trabalho (sem a barra de tarefas) do monitor da janela, na tela."""
    try:
        a = _Api.obter()
        monitor = a.user32.MonitorFromWindow(a.w.HWND(int(topo.wm_frame(), 16)),
                                             MONITOR_DEFAULTTONEAREST)
        info = a.Monitor()
        info.cbSize = ctypes.sizeof(a.Monitor)
        if not monitor or not a.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        r = info.rcWork
        return (r.left, r.top, r.right - r.left, r.bottom - r.top)
    except Exception:  # noqa: BLE001
        return None


def _pintura(topo, ligada):
    """Liga ou desliga a pintura da janela (o miolo dela; a moldura e o titulo continuam)."""
    if sys.platform != "win32":
        return
    try:
        a = _Api.obter()
        a.user32.SendMessageW(a.w.HWND(topo.winfo_id()), WM_SETREDRAW, 1 if ligada else 0, 0)
    except Exception:  # noqa: BLE001
        pass


def _gdi_flush():
    try:
        _Api.obter().gdi32.GdiFlush()
    except Exception:  # noqa: BLE001
        pass


def repintar_tudo(topo):
    """Pinta a janela inteira, com tudo o que esta dentro dela, antes de voltar."""
    if sys.platform != "win32":
        return
    try:
        a = _Api.obter()
        a.user32.RedrawWindow(a.w.HWND(topo.winfo_id()), None, None,
                              RDW_INVALIDATE | RDW_ALLCHILDREN | RDW_UPDATENOW)
        _tratar_os_eventos_da_janela(topo)       # o pedido de pintura de cada peca
        topo.update_idletasks()                  # e a pintura
        a.gdi32.GdiFlush()
    except Exception:  # noqa: BLE001 - sem isso, o laco pinta do mesmo jeito, so mais devagar
        pass
