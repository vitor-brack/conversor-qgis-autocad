# -*- coding: utf-8 -*-
"""Triagem em lote: a linha de comando e o .exe de console."""
import os
import subprocess
import sys

from conversor import triagem, triagem_cli
from test_triagem_analisar import desenho_bom

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def python_m_conversor(*args):
    return subprocess.run([sys.executable, "-X", "utf8", "-m", "conversor", *args], cwd=RAIZ,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


def pasta_com_um_desenho(tmp_path):
    origem = tmp_path / "obras"
    origem.mkdir()
    desenho_bom(origem, "casa.dxf")
    return str(origem)


def test_triagem_pela_linha_de_comando_conta_o_que_fez_e_diz_onde_esta_o_relatorio(tmp_path):
    pasta = pasta_com_um_desenho(tmp_path)
    saida = str(tmp_path / "saida")
    feito = python_m_conversor("triagem", pasta, "--saida", saida)
    assert feito.returncode == 0, feito.stderr
    assert "[1/1] casa.dxf: sem alertas" in feito.stdout
    assert "Relatório: " + os.path.join(saida, "relatorio.html") in feito.stdout
    assert "1 analisado" in feito.stdout and "0 pulados" in feito.stdout
    assert os.path.isfile(os.path.join(saida, "relatorio.html"))


def test_o_andamento_tambem_fica_gravado_num_arquivo_de_registro(tmp_path):
    pasta = pasta_com_um_desenho(tmp_path)
    saida = str(tmp_path / "saida")
    python_m_conversor("triagem", pasta, "--saida", saida)
    with open(os.path.join(saida, "triagem.log"), encoding="utf-8") as f:
        assert "[1/1] casa.dxf" in f.read()


def test_pasta_que_nao_existe_da_erro_curto_sem_traceback(tmp_path):
    feito = python_m_conversor("triagem", str(tmp_path / "nada"))
    assert feito.returncode == 1
    assert "ERRO: A pasta" in feito.stderr and "Traceback" not in feito.stderr


def test_sem_o_oda_a_linha_de_comando_avisa_e_nao_cria_pasta_nenhuma(tmp_path, monkeypatch, capsys):
    from conversor import dwg
    monkeypatch.setattr(dwg, "disponivel", lambda: False)
    pasta = tmp_path / "obras"
    pasta.mkdir()
    (pasta / "obra.dwg").write_bytes(b"x")
    assert triagem_cli.main([str(pasta)]) == 1
    assert "ODA File Converter" in capsys.readouterr().err
    assert os.listdir(pasta) == ["obra.dwg"]                 # nem a pasta de saída nem o registro


def test_a_opcao_memoria_chega_na_triagem_em_bytes(tmp_path, monkeypatch):
    pasta = pasta_com_um_desenho(tmp_path)
    chamadas = []
    monkeypatch.setattr(triagem, "rodar", lambda *a, **k: chamadas.append(k) or {
        "total": 0, "analisados": 0, "pulados": 0, "relatorio": "r.html", "pasta_de_saida": "s",
        "por_gravidade": {"falhou": 0, "alerta": 0, "sem_alertas": 0}})
    triagem_cli.main([pasta, "--memoria", "2.5"])
    triagem_cli.main([pasta])
    triagem_cli.main([pasta, "--memoria", "0"])
    assert [k["memoria"] for k in chamadas] == [int(2.5 * 1024 ** 3), None, 0]


def test_a_ajuda_do_programa_lista_a_triagem():
    assert "triagem" in python_m_conversor("--help").stdout


# ---------------------------------------------------------------------------
def test_o_exe_de_console_pergunta_a_pasta_quando_abre_sem_nada(tmp_path, monkeypatch):
    pasta = pasta_com_um_desenho(tmp_path)
    perguntas = []
    chamadas = []

    def pedir(pergunta=""):
        perguntas.append(pergunta)
        return '"%s"' % pasta if len(perguntas) == 1 else ""

    monkeypatch.setattr(triagem, "rodar", lambda *a, **k: chamadas.append((a, k)) or {
        "total": 1, "analisados": 1, "pulados": 0, "relatorio": "r.html", "pasta_de_saida": "s",
        "por_gravidade": {"falhou": 0, "alerta": 0, "sem_alertas": 1}})
    assert triagem_cli.main_do_exe([], pedir=pedir, interativo=True) == 0
    assert chamadas[0][0][0] == pasta                          # as aspas do arrastar e soltar caem
    assert "Arraste" in perguntas[0] and "Enter" in perguntas[1]  # e a janela espera antes de fechar


def test_o_exe_de_console_sem_resposta_nao_faz_nada(monkeypatch):
    chamadas = []
    monkeypatch.setattr(triagem, "rodar", lambda *a, **k: chamadas.append(1))
    assert triagem_cli.main_do_exe([], pedir=lambda *_: "  ", interativo=True) == 1
    assert chamadas == []


def sem_teclado(*_):
    raise EOFError


def test_o_exe_de_console_sem_teclado_nao_quebra_nem_na_pergunta_nem_na_pausa(tmp_path, monkeypatch):
    monkeypatch.setattr(triagem, "rodar", lambda *a, **k: {
        "total": 0, "analisados": 0, "pulados": 0, "relatorio": "r.html", "pasta_de_saida": "s",
        "por_gravidade": {"falhou": 0, "alerta": 0, "sem_alertas": 0}})
    pasta = pasta_com_um_desenho(tmp_path)
    assert triagem_cli.main_do_exe([pasta], pedir=sem_teclado, interativo=True) == 0   # pausa
    assert triagem_cli.main_do_exe([], pedir=sem_teclado, interativo=True) == 1        # pergunta


def test_o_exe_de_console_aceita_a_pasta_arrastada_sobre_o_icone(tmp_path, monkeypatch):
    pasta = pasta_com_um_desenho(tmp_path)
    chamadas = []
    monkeypatch.setattr(triagem, "rodar", lambda *a, **k: chamadas.append(a) or {
        "total": 0, "analisados": 0, "pulados": 0, "relatorio": "r.html", "pasta_de_saida": "s",
        "por_gravidade": {"falhou": 0, "alerta": 0, "sem_alertas": 0}})
    assert triagem_cli.main_do_exe([pasta], pedir=lambda *_: "", interativo=False) == 0
    assert chamadas[0][0] == pasta
