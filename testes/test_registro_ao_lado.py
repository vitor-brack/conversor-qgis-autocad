# -*- coding: utf-8 -*-
"""
Com o desenho aberto ao lado dos passos (aba AutoCAD -> QGIS, "Escolher as camadas"), o
quadro "O que aconteceu" sai de baixo das abas, onde ocupava a largura toda da janela, e vai
para baixo dos passos, na coluna deles (onde sobrava espaco). O desenho fica com a altura toda
da janela. Na outra aba, ou com o desenho fechado, o quadro volta para baixo. Ampliado, ele
some, como antes.

O quadro so aparece depois que a primeira conversao comeca (antes nao ha o que dizer, e a tela
pequena precisa do espaco para os passos); o fim da conversao fica nele, sem caixa de dialogo.

A janela nasce escondida: nada aparece na tela de quem roda os testes.
"""
import time

import pytest

import gerar_camadas
from conversor import config


@pytest.fixture(scope="module")
def janela(tmp_path_factory):
    """Uma janela so para o arquivo: criar varios Tk no mesmo processo falha de vez em quando
    (ver conftest.py)."""
    tk = pytest.importorskip("tkinter")
    pasta = tmp_path_factory.mktemp("registro")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config, "PASTA", str(pasta))
        mp.setattr(config, "ARQUIVO", str(pasta / "config.json"))
        original = tk.Tk.__init__

        def nasce_escondida(self, *args, **kwargs):
            original(self, *args, **kwargs)
            self.withdraw()

        mp.setattr(tk.Tk, "__init__", nasce_escondida)
        from conversor.gui import App
        try:
            j = App()
        except tk.TclError as erro:
            pytest.skip("sem ambiente grafico: %s" % erro)
        j.geometry("1400x960")
        j.dxf, _ = gerar_camadas.gerar(str(pasta / "d"))
        yield j                      # as preferencias de verdade ficam fora ate o fim
        j.destroy()


@pytest.fixture
def app(janela):
    """A janela depois de uma conversao (o quadro "O que aconteceu" a vista), com o desenho
    fechado, na primeira aba (AutoCAD -> QGIS)."""
    janela._caixa_do_registro.sucesso("Pronto! 1 feição convertida.", "Arquivo: x.gpkg.")
    aba = janela.aba2
    if aba.painel.ampliado:
        aba.painel.ampliar(False)
    if aba.escolher_camadas.get():
        aba.escolher_camadas.set(False)
        aba._alternar_camadas()
    aba.entrada.delete(0, "end")
    janela._abas.select(janela.aba2)
    janela.update()
    return janela


def esperar(janela, condicao, segundos=15):
    fim = time.time() + segundos
    while time.time() < fim:
        janela.update()
        if condicao():
            return True
        time.sleep(0.02)
    return False


def abrir_o_desenho(app):
    aba = app.aba2
    app._abas.select(aba)
    aba.entrada.insert(0, app.dxf)
    aba.escolher_camadas.set(True)
    aba._alternar_camadas()
    assert esperar(app, lambda: aba.painel.estado == "pronto"), aba.painel.estado
    app.update()
    return aba


def onde_esta_o_registro(app):
    caixa = app._caixa_do_registro
    gerente = caixa.winfo_manager()
    if gerente == "grid":
        return "aba2" if caixa.grid_info().get("in") is app.aba2 else "grid fora da aba"
    return gerente or "escondido"


def test_antes_da_primeira_conversao_o_quadro_nao_aparece(app):
    caixa = app._caixa_do_registro
    caixa.inicio()
    app.update()
    assert onde_esta_o_registro(app) == "escondido", "sem o que dizer, o espaço é dos passos"
    caixa.comecar()
    app.update()
    assert onde_esta_o_registro(app) == "pack"


def test_sem_o_desenho_o_registro_fica_embaixo_das_abas(app):
    app.update()
    assert onde_esta_o_registro(app) == "pack"


def test_com_o_desenho_aberto_o_registro_vai_para_baixo_dos_passos(app):
    aba = abrir_o_desenho(app)
    assert onde_esta_o_registro(app) == "aba2"
    info = app._caixa_do_registro.grid_info()
    assert int(info["column"]) == 0 and int(info["row"]) == aba.linha_do_registro
    assert app._caixa_do_registro.winfo_y() > aba.botao.winfo_y(), "embaixo do CONVERTER"


def test_o_desenho_ganha_a_altura_que_era_do_registro(app):
    aba = abrir_o_desenho(app)
    ao_lado = aba.painel.tela.winfo_height()
    app.registro_ao_lado(None)                       # como era antes
    app.update()
    embaixo = aba.painel.tela.winfo_height()
    altura_do_quadro = app._caixa_do_registro.winfo_height()
    assert altura_do_quadro > 40
    assert ao_lado >= embaixo + altura_do_quadro, (embaixo, ao_lado, altura_do_quadro)


def test_na_outra_aba_o_registro_volta_para_baixo(app):
    abrir_o_desenho(app)
    app._abas.select(app.aba1)
    app.update()
    assert onde_esta_o_registro(app) == "pack"
    app._abas.select(app.aba2)
    app.update()
    assert onde_esta_o_registro(app) == "aba2"


def test_ampliado_o_registro_some_e_volta_para_o_mesmo_lugar(app):
    aba = abrir_o_desenho(app)
    aba.painel.botao_ampliar.invoke()
    app.update()
    assert onde_esta_o_registro(app) == "escondido"
    assert aba.rolagem.winfo_manager() == "", "os passos saem, como antes"
    aba.painel.botao_ampliar.invoke()
    app.update()
    assert onde_esta_o_registro(app) == "aba2"
    assert aba.rolagem.winfo_manager() == "grid" and aba.botao.winfo_manager() == "grid"


def test_fechar_o_desenho_devolve_o_registro_para_baixo(app):
    aba = abrir_o_desenho(app)
    aba.escolher_camadas.set(False)
    aba._alternar_camadas()
    app.update()
    assert onde_esta_o_registro(app) == "pack"


def test_fechar_o_desenho_ampliado_devolve_o_registro_para_baixo(app):
    aba = abrir_o_desenho(app)
    aba.painel.botao_ampliar.invoke()
    aba.escolher_camadas.set(False)
    aba._alternar_camadas()
    app.update()
    assert onde_esta_o_registro(app) == "pack"
    assert aba.rolagem.winfo_manager() == "grid"


def test_o_registro_continua_escrevendo(app):
    abrir_o_desenho(app)
    app.registrar("mensagem de teste")
    assert "mensagem de teste" in app.log.get("1.0", "end")


# ---------------------------------------------------------------------------
# O fim de uma conversao avisa as abas. O aviso "ja existe, sera substituido" do passo
# "Onde salvar" depende disso: a conversao grava o arquivo sem escrever em nenhum campo
# (e quem converte uma camada de cada vez, sem trocar o nome, e quem mais precisa do aviso).
def _sem_janelas_de_aviso(monkeypatch):
    from conversor import gui
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a, **k: False)
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: None)


def test_o_fim_da_conversao_atualiza_o_aviso_de_substituir(app, monkeypatch, tmp_path):
    _sem_janelas_de_aviso(monkeypatch)
    aba = app.aba2
    destino = tmp_path / "camada_um.gpkg"
    aba.formato.set("GPKG")
    aba.saida.definir_saida(str(destino))
    assert "substitu" not in aba.saida.aviso.cget("text").lower()

    def tarefa(registrar):
        destino.write_bytes(b"x")
        return {"feicoes": 1, "arquivos": [str(destino)]}

    app.executar(aba.botao, tarefa)
    assert esperar(app, lambda: "substitu" in aba.saida.aviso.cget("text").lower())


def test_a_conversao_que_falha_no_meio_tambem_atualiza_o_aviso(app, monkeypatch, tmp_path):
    # falhou depois de gravar: o arquivo parcial existe e o proximo CONVERTER o substitui
    from conversor import convert
    _sem_janelas_de_aviso(monkeypatch)
    aba = app.aba2
    destino = tmp_path / "camada_dois.gpkg"
    aba.formato.set("GPKG")
    aba.saida.definir_saida(str(destino))

    def tarefa(registrar):
        destino.write_bytes(b"x")
        raise convert.ErroConversao("falhou no meio")

    app.executar(aba.botao, tarefa)
    assert esperar(app, lambda: "substitu" in aba.saida.aviso.cget("text").lower())


# --------------------------------------------------------------- sem "Reprojetar"
# Na aba AutoCAD -> QGIS a caixa 2 so DECLARA em que sistema o desenho esta, e o arquivo sai
# nesse mesmo sistema. Nao ha mais "Reprojetar para outro sistema": mudar a caixa 2 nao
# transforma numero nenhum, so troca o que o QGIS entende que eles sao. (O motor continua
# sabendo reprojetar: a linha de comando usa.)
def _textos_da_tela(widget):
    achados = []
    for filho in widget.winfo_children():
        try:
            achados.append(str(filho.cget("text")))
        except Exception:
            pass                        # nem todo widget tem texto
        achados.extend(_textos_da_tela(filho))
    return achados


def test_a_aba_do_autocad_nao_oferece_reprojetar(app):
    textos = _textos_da_tela(app.aba2)
    assert any("Em que coordenadas" in t for t in textos), "a caixa 2 continua la"
    assert not [t for t in textos if "eprojet" in t], \
        "nenhum texto da aba fala em reprojetar: %s" % [t for t in textos if "eprojet" in t]


@pytest.mark.parametrize("epsg", [31982, 4674])
def test_o_sistema_da_caixa_2_so_declara_de_onde_o_desenho_vem(app, monkeypatch, tmp_path,
                                                               epsg):
    # guarda de regressao: ja passava antes de o checkbox sair, e tem de continuar passando
    from conversor import convert
    chamadas = []

    def falsa(**opcoes):
        chamadas.append(opcoes)
        return {"feicoes": 0, "arquivos": []}

    monkeypatch.setattr(convert, "cad_para_qgis", falsa)
    avisos, tarefas = [], []
    monkeypatch.setattr("conversor.gui.messagebox.showwarning",
                        lambda *a, **k: avisos.append(a))
    # a tarefa le as variaveis do Tk de dentro da thread, o que so funciona com o mainloop
    # rodando (no programa roda; aqui so ha update()): ela e chamada daqui mesmo
    monkeypatch.setattr(app, "executar", lambda botao, tarefa: tarefas.append(tarefa))
    aba = app.aba2
    sistema_antes = aba.crs_origem.obter()
    try:
        aba.entrada.insert(0, app.dxf)
        aba.crs_origem.definir(epsg)
        aba.saida.definir_saida(str(tmp_path / "declarado.gpkg"))
        aba.converter()
        assert not avisos, "a janela reclamou: %s" % (avisos,)
        assert len(tarefas) == 1, "o CONVERTER comecou a conversao"
        tarefas[0](lambda *_: None)
    finally:
        aba.entrada.delete(0, "end")
        aba.crs_origem.definir(sistema_antes)
    assert chamadas[0]["epsg_origem"] == epsg
    assert chamadas[0].get("epsg_destino") is None, "o arquivo sai no sistema declarado"


# ---------------------------------------------------------------------------
# Contagem no singular nas telas: "1 feição", nao "1 feições".
def test_o_fim_da_conversao_conta_uma_feicao_no_singular(app, tmp_path):
    caixa = app._caixa_do_registro
    arquivo = str(tmp_path / "x.gpkg")
    app._avisar_sucesso({"feicoes": 1, "arquivos": [arquivo]})
    assert "Pronto! 1 feição convertida." in app.log.get("1.0", "end")
    assert caixa.titulo.cget("text") == "Pronto! 1 feição convertida."
    app._avisar_sucesso({"feicoes": 3, "arquivos": [arquivo]})
    assert "Pronto! 3 feições convertidas." in app.log.get("1.0", "end")
    assert caixa.titulo.cget("text") == "Pronto! 3 feições convertidas."


def test_o_fim_da_conversao_fica_na_janela_sem_caixa_de_dialogo(app, monkeypatch, tmp_path):
    # antes, uma caixa "Concluído" esperava resposta; agora o quadro embaixo do botão diz
    # quantas feições, onde estão e oferece abrir a pasta (e o projeto, se houver)
    from conversor import gui
    janelas = []
    for nome in ("askyesno", "showinfo", "showerror", "showwarning"):
        monkeypatch.setattr(gui.messagebox, nome, lambda *a, **k: janelas.append(a))
    projeto = str(tmp_path / "x.qgs")
    app._avisar_sucesso({"feicoes": 2, "arquivos": [str(tmp_path / "x.gpkg")],
                         "projeto": projeto})
    app.update()
    caixa = app._caixa_do_registro
    assert not janelas, "nenhuma janela esperando resposta: %s" % janelas
    assert caixa.estado == "sucesso" and onde_esta_o_registro(app) == "pack"
    assert [b.cget("text") for b in caixa._botoes_das_acoes] == ["Abrir a pasta",
                                                                 "Abrir no QGIS"]
    assert "x.qgs" in caixa.texto.cget("text")
    app._avisar_sucesso({"feicoes": 2, "arquivos": [str(tmp_path / "x.gpkg")]})
    assert [b.cget("text") for b in caixa._botoes_das_acoes] == ["Abrir a pasta"]
    assert "arraste" in caixa.texto.cget("text"), "sem projeto, diz como abrir no QGIS"


def test_o_erro_aparece_na_janela_e_o_detalhe_fica_no_registro(app, monkeypatch):
    from conversor import convert, gui
    janelas = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: janelas.append(a))
    aba = app.aba2
    texto_do_botao = aba.botao.cget("text")

    def tarefa(registrar):
        raise convert.ErroConversao("O arquivo está aberto em outro programa.\n\n"
                                    "Feche o QGIS e tente de novo.")

    app.executar(aba.botao, tarefa)
    assert aba.botao.cget("text") == "Convertendo…" and aba.botao.instate(["disabled"])
    caixa = app._caixa_do_registro
    assert esperar(app, lambda: caixa.estado == "erro")
    assert not janelas, "o erro fica na janela, sem caixa de diálogo"
    assert "aberto em outro programa" in caixa.texto.cget("text")
    assert "Feche o QGIS" not in caixa.texto.cget("text"), "só a primeira linha"
    assert "Feche o QGIS" in app.log.get("1.0", "end"), "o resto fica nos detalhes"
    assert aba.botao.cget("text") == texto_do_botao and not aba.botao.instate(["disabled"])


def test_a_lista_de_camadas_do_qgis_conta_uma_feicao_no_singular(app, monkeypatch, tmp_path):
    import fiona
    from fiona.crs import from_epsg
    from conversor import gui
    gpkg = str(tmp_path / "um.gpkg")
    with fiona.open(gpkg, "w", driver="GPKG", layer="p", crs=from_epsg(31982),
                    schema={"geometry": "Point", "properties": {"n": "int"}}) as c:
        c.write({"type": "Feature", "properties": {"n": 1},
                 "geometry": {"type": "Point", "coordinates": (412000.0, 6712000.0)}})
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda *a, **k: gpkg)
    aba = app.aba1
    aba.adicionar()
    try:
        assert aba.lista.get(0).endswith("(1 feição)"), aba.lista.get(0)
    finally:
        aba.lista.delete(0, "end")
        aba.itens.clear()


def test_a_primeira_aba_e_autocad_para_qgis(janela):
    """O sentido mais usado abre primeiro: a ordem das abas, da esquerda para a direita."""
    abas = janela._abas
    ordem = [str(a) for a in abas.tabs()]
    assert ordem == [str(janela.aba2), str(janela.aba1)]
    textos = [" ".join(abas.tab(a, "text").split()) for a in abas.tabs()]
    assert textos == ["AutoCAD → QGIS", "QGIS → AutoCAD"]


def test_o_titulo_da_janela_e_so_o_nome_do_programa(janela):
    assert janela.title() == "Conversor Geo"


# ---------------------------------------------------------------------------
# a janela cabe na tela (1366 x 768 com a barra de tarefas embaixo)
def _pedidos_de_tamanho(janela, monkeypatch, tela=(1366, 768), atual=(840, 678, 263, 20)):
    """Faz a janela "estar" numa tela do tamanho `tela` e guarda os tamanhos que ela pede (a
    janela escondida dos testes nao aplica o tamanho pedido)."""
    pedidos = []
    largura, altura, x, y = atual
    monkeypatch.setattr(janela, "winfo_screenwidth", lambda: tela[0])
    monkeypatch.setattr(janela, "winfo_screenheight", lambda: tela[1])
    monkeypatch.setattr(janela, "winfo_width", lambda: largura)
    monkeypatch.setattr(janela, "winfo_height", lambda: altura)
    monkeypatch.setattr(janela, "winfo_x", lambda: x)
    monkeypatch.setattr(janela, "winfo_y", lambda: y)
    monkeypatch.setattr(janela, "state", lambda *a: "normal")
    monkeypatch.setattr(janela, "minsize", lambda *a: None)
    monkeypatch.setattr(janela, "geometry", lambda *a: pedidos.append(a[0]) if a else "")
    return pedidos


def _medidas(pedido):
    import re
    m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", pedido)
    assert m, "o pedido diz o tamanho e o lugar: %r" % pedido
    return tuple(int(v) for v in m.groups())


def _cabe_na_tela(janela, pedido, tela):
    """A janela inteira (com a barra de titulo) fica dentro da tela e acima da barra de
    tarefas."""
    t = janela._t
    largura, altura, x, y = _medidas(pedido)
    assert x >= 0 and x + largura <= tela[0], ("passa do lado direito", pedido)
    assert y >= 0 and y + t.px(32) + altura <= tela[1] - t.px(48), \
        ("fica atras da barra de tarefas", pedido)


def test_a_janela_abre_dentro_da_tela_pequena(janela, monkeypatch):
    pedidos = _pedidos_de_tamanho(janela, monkeypatch)
    janela._tamanho_inicial()
    _cabe_na_tela(janela, pedidos[-1], (1366, 768))


def test_abrir_o_desenho_alarga_a_janela_sem_sair_da_tela(app, monkeypatch):
    aba = app.aba2
    pedidos = _pedidos_de_tamanho(app, monkeypatch)
    try:
        aba._ajustar_janela(True)
        largura, _, _, _ = _medidas(pedidos[-1])
        assert largura > 840, "alarga para caber o desenho ao lado"
        _cabe_na_tela(app, pedidos[-1], (1366, 768))
        aba._ajustar_janela(False)
        assert _medidas(pedidos[-1]) == (840, 678, 263, 20), "fechando, volta como estava"
    finally:
        aba._geometria_antes = None


def test_fechar_a_janela_nao_deixa_o_laco_da_fila_agendado(janela):
    """O laco que le a fila da conversao se reagenda a cada 100 ms; fechada a janela, ele nao
    pode ficar agendado (rodaria sem a janela: "invalid command name ..._drenar")."""
    from conversor.gui import App
    outra = App()                    # a fixture deixa as preferencias e a janela escondida
    outra.update()
    outra.destroy()
    agendados = [str(outra.tk.call("after", "info", id_)[0])
                 for id_ in outra.tk.call("after", "info")]
    assert not [s for s in agendados if "_drenar" in s], agendados


# ---------------------------------------------------------------------------
# janela baixa (o zoom de 125% numa tela de 1366 x 768): o nome do programa sai de cima
def _tamanho(janela, largura, altura):
    """Avisa a janela de que ela mudou de tamanho (a janela escondida dos testes nao muda)."""
    from types import SimpleNamespace
    t = janela._t
    janela._ao_mudar_o_tamanho(SimpleNamespace(widget=janela, width=t.px(largura),
                                               height=t.px(altura)))
    janela.update_idletasks()


def test_janela_baixa_o_nome_sai_e_o_como_usar_vai_para_as_abas(janela):
    """Com uns 530 pontos de altura, o nome do programa (titulo e subtitulo, uns 80 pontos)
    sai, para os passos e a lista de camadas terem a altura; o nome continua na barra de
    titulo da janela, e o "Como usar" fica a direita das abas."""
    if janela.botao_ajuda is None:
        pytest.skip("sem o COMO USAR.txt nao ha botao de ajuda")
    try:
        _tamanho(janela, 1080, 530)
        assert not janela._cabecalho.winfo_manager()
        assert janela._ajuda_nas_abas.winfo_manager() == "place"
        assert janela._ajuda_nas_abas.place_info()["in"] == janela._abas
        # ampliado: nada em cima; voltando, a janela continua baixa
        janela.mostrar_cabecalho(False)
        assert not janela._cabecalho.winfo_manager()
        assert not janela._ajuda_nas_abas.winfo_manager()
        janela.mostrar_cabecalho(True)
        assert not janela._cabecalho.winfo_manager()
        assert janela._ajuda_nas_abas.winfo_manager() == "place"
    finally:
        _tamanho(janela, 1400, 960)
    assert janela._cabecalho.winfo_manager() == "pack", "alta, o nome volta"
    assert not janela._ajuda_nas_abas.winfo_manager()


def test_janela_baixa_e_estreita_o_nome_fica(janela):
    """Estreita, o "Como usar" encostaria nas abas (que ficam no meio): o nome fica."""
    try:
        _tamanho(janela, 640, 530)
        assert janela._cabecalho.winfo_manager() == "pack"
        if janela._ajuda_nas_abas is not None:
            assert not janela._ajuda_nas_abas.winfo_manager()
    finally:
        _tamanho(janela, 1400, 960)


def test_o_nome_so_depende_do_tamanho_da_janela(janela):
    """Esconder o nome nao muda o tamanho da janela, e so o tamanho da janela decide: nada vai
    e volta. Eventos de pecas de dentro (o mesmo bind recebe os delas) nao contam."""
    from types import SimpleNamespace
    try:
        _tamanho(janela, 1400, 960)
        janela._ao_mudar_o_tamanho(SimpleNamespace(widget=janela._abas, width=10, height=10))
        assert janela._cabecalho.winfo_manager() == "pack"
        janela._ao_mudar_o_tamanho(SimpleNamespace(widget=janela, width=1, height=1))
        assert janela._cabecalho.winfo_manager() == "pack", "1 x 1: a janela ainda nao abriu"
    finally:
        _tamanho(janela, 1400, 960)
