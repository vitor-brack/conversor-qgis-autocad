# -*- coding: utf-8 -*-
"""Triagem em lote: rodar a pasta inteira, um processo por desenho."""
import json
import os
import subprocess
import sys
import time

import pytest

from conversor import triagem
from test_triagem_analisar import desenho_bom

# Processos de mentira no lugar do programa: o que se quer provar aqui e o que o lote faz
# com um desenho que trava, demora ou fecha o programa, sem esperar um desenho de verdade.
SO_DORME = [sys.executable, "-c", "import time; time.sleep(60)"]
SAI_COM_ERRO = [sys.executable, "-c", "import sys; sys.stderr.write('Boom\\n'); sys.exit(3)"]
COM_NETO = [sys.executable, "-c", """
import os, subprocess, sys, time
saida = sys.argv[3]
neto = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
with open(os.path.join(saida, "neto.pid"), "w") as f:
    f.write(str(neto.pid))
with open(os.path.join(saida, "temp.txt"), "w") as f:
    f.write(os.environ["TEMP"])
with open(os.path.join(os.environ["TEMP"], "lixo.txt"), "w") as f:
    f.write("x")
time.sleep(60)
"""]


def vivo(pid):
    saida = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"],
                           capture_output=True).stdout
    return str(pid) in saida.decode("cp850", errors="replace")


def pasta_com(tmp_path, *nomes):
    origem = tmp_path / "obras"
    origem.mkdir()
    for nome in nomes:
        destino = origem
        for parte in nome.split("/")[:-1]:
            destino = destino / parte
            destino.mkdir(exist_ok=True)
        desenho_bom(destino, nome.split("/")[-1])
    return str(origem)


def lido(saida):
    pasta = os.path.join(saida, "resultados")
    return {json.load(open(os.path.join(pasta, n), encoding="utf-8"))["nome"]:
            json.load(open(os.path.join(pasta, n), encoding="utf-8"))
            for n in os.listdir(pasta) if n.endswith(".json")}


# ---------------------------------------------------------------------------
def test_roda_cada_desenho_das_subpastas_com_o_programa_de_verdade_e_gera_o_relatorio(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf", "2024/b.dxf")
    saida = str(tmp_path / "saida")
    linhas = []
    resumo = triagem.rodar(pasta, saida, registrar=linhas.append)
    assert (resumo["total"], resumo["analisados"], resumo["pulados"]) == (2, 2, 0)
    assert {n: r["status"] for n, r in lido(saida).items()} == {"a.dxf": "ok", "b.dxf": "ok"}
    assert os.path.isfile(os.path.join(saida, "relatorio.html"))
    assert os.path.isfile(os.path.join(saida, "relatorio.csv"))
    assert resumo["relatorio"] == os.path.join(saida, "relatorio.html")
    assert resumo["por_gravidade"] == {"falhou": 0, "alerta": 0, "sem_alertas": 2}
    assert any(l.startswith("[1/2]") for l in linhas) and any(l.startswith("[2/2]") for l in linhas)
    assert not os.path.exists(os.path.join(saida, "tmp"))                    # nada ficou pelo caminho


def test_rodar_de_novo_pula_o_que_ja_foi_feito_e_refaz_o_que_mudou(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    saida = str(tmp_path / "saida")
    triagem.rodar(pasta, saida, registrar=lambda *_: None)
    segundo = triagem.rodar(pasta, saida, registrar=lambda *_: None)
    assert (segundo["analisados"], segundo["pulados"]) == (0, 1)
    desenho_bom(pasta, "a.dxf", mexer=lambda doc, msp: msp.add_point((400001, 6700001)))
    terceiro = triagem.rodar(pasta, saida, registrar=lambda *_: None)
    assert (terceiro["analisados"], terceiro["pulados"]) == (1, 0)
    quarto = triagem.rodar(pasta, saida, refazer=True, registrar=lambda *_: None)
    assert (quarto["analisados"], quarto["pulados"]) == (1, 0)


def test_a_pasta_de_saida_dentro_da_analisada_nao_e_analisada(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    saida = os.path.join(pasta, "Triagem Geo")
    os.makedirs(os.path.join(saida, "copias"))
    desenho_bom(os.path.join(saida, "copias"), "intruso.dxf")
    resumo = triagem.rodar(pasta, comando=SAI_COM_ERRO, registrar=lambda *_: None)
    assert resumo["total"] == 1
    assert os.path.isdir(saida)                                  # a saida padrao e esta


# ---------------------------------------------------------------------------
def test_desenho_que_passa_do_limite_vira_tempo_esgotado_e_o_lote_segue(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf", "b.dxf")
    saida = str(tmp_path / "saida")
    inicio = time.monotonic()
    resumo = triagem.rodar(pasta, saida, limite=1, comando=SO_DORME, registrar=lambda *_: None)
    assert time.monotonic() - inicio < 30
    assert [r["status"] for r in lido(saida).values()] == ["tempo_esgotado"] * 2
    assert all(r["gravidade"] == "falhou" for r in lido(saida).values())
    assert resumo["por_gravidade"]["falhou"] == 2 and resumo["analisados"] == 2


def test_o_limite_mata_tambem_os_processos_que_o_filho_abriu_e_limpa_o_temp(tmp_path):
    """O ODA File Converter e um processo filho do filho: se ficasse vivo, mil desenhos
    travados deixariam mil processos rodando."""
    pasta = pasta_com(tmp_path, "a.dxf")
    saida = str(tmp_path / "saida")
    triagem.rodar(pasta, saida, limite=2, comando=COM_NETO, registrar=lambda *_: None)
    with open(os.path.join(saida, "neto.pid")) as f:
        neto = int(f.read())
    for _ in range(20):
        if not vivo(neto):
            break
        time.sleep(0.25)
    assert not vivo(neto)
    with open(os.path.join(saida, "temp.txt")) as f:
        assert f.read().startswith(os.path.join(saida, "tmp"))     # o TEMP do filho era so dele
    assert not os.path.exists(os.path.join(saida, "tmp"))          # e foi apagado


def test_programa_que_fecha_sem_dizer_nada_vira_travou_com_o_codigo_e_a_mensagem(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    saida = str(tmp_path / "saida")
    triagem.rodar(pasta, saida, comando=SAI_COM_ERRO, registrar=lambda *_: None)
    (res,) = lido(saida).values()
    assert res["status"] == "travou" and "3" in res["mensagem"] and "Boom" in res["mensagem"]


def test_tempo_esgotado_e_refeito_se_o_limite_novo_for_maior(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    saida = str(tmp_path / "saida")
    triagem.rodar(pasta, saida, limite=1, comando=SO_DORME, registrar=lambda *_: None)
    de_novo = triagem.rodar(pasta, saida, limite=1, comando=SO_DORME, registrar=lambda *_: None)
    assert (de_novo["analisados"], de_novo["pulados"]) == (0, 1)      # mesmo limite: nao adianta
    maior = triagem.rodar(pasta, saida, limite=120, registrar=lambda *_: None)
    assert (maior["analisados"], maior["pulados"]) == (1, 0)
    assert lido(saida)["a.dxf"]["status"] == "ok"


def test_cortada_no_meio_a_triagem_ainda_grava_o_relatorio_do_que_ja_fez(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf", "b.dxf")
    saida = str(tmp_path / "saida")

    def cortar_no_segundo(linha):
        if linha.startswith("[2/2]"):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        triagem.rodar(pasta, saida, comando=SAI_COM_ERRO, registrar=cortar_no_segundo)
    with open(os.path.join(saida, "relatorio.html"), encoding="utf-8") as f:
        assert "a.dxf" in f.read()


MB = 1024 ** 2
PEDE_MEMORIA = [sys.executable, "-c", "x = bytearray(1500 * 1024 * 1024)"]
PRIORIDADE = [sys.executable, "-c", """
import ctypes, os, sys
k = ctypes.windll.kernel32
k.GetCurrentProcess.restype = ctypes.c_void_p
k.GetPriorityClass.argtypes = [ctypes.c_void_p]
with open(os.path.join(sys.argv[3], "prioridade.txt"), "w") as f:
    f.write(hex(k.GetPriorityClass(k.GetCurrentProcess())))
"""]


def test_desenho_que_passa_do_teto_de_memoria_nao_derruba_o_lote_e_diz_o_porque(tmp_path):
    """Um unico desenho de 3 MB chegou a 46 GB de memoria e travou o computador inteiro."""
    pasta = pasta_com(tmp_path, "a.dxf", "b.dxf")
    saida = str(tmp_path / "saida")
    resumo = triagem.rodar(pasta, saida, comando=PEDE_MEMORIA, memoria=300 * MB,
                           registrar=lambda *_: None)
    resultados = lido(saida)
    assert resumo["analisados"] == 2 and resumo["por_gravidade"]["falhou"] == 2
    for res in resultados.values():
        assert res["status"] == "travou"
        assert "limite de memória" in res["mensagem"] and "0,3 GB" in res["mensagem"]


def test_se_o_windows_nao_deixar_prender_o_desenho_ao_teto_a_triagem_para_em_vez_de_rodar_sem(
        tmp_path, monkeypatch):
    """Um teto que so existe no papel e o pior caso: o log diria 'ate 6 GB' e cada desenho
    rodaria solto. Se nao der para prender o processo, nada roda."""
    from conversor import limite_de_memoria
    monkeypatch.setattr(limite_de_memoria.Teto, "prender", lambda self, processo: False)
    pasta = pasta_com(tmp_path, "a.dxf", "b.dxf")
    saida = str(tmp_path / "saida")
    with pytest.raises(triagem.ErroTriagem, match="limitar a memória"):
        triagem.rodar(pasta, saida, comando=SO_DORME, memoria=300 * MB, registrar=lambda *_: None)
    resultados = os.path.join(saida, "resultados")
    assert not os.path.isdir(resultados) or not os.listdir(resultados)   # nenhum desenho analisado
    assert not os.path.exists(os.path.join(saida, "tmp"))                # e o filho solto morreu


def test_a_previsao_do_que_falta_nao_se_diz_maximo_porque_e_so_uma_estimativa(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    linhas = []
    triagem.rodar(pasta, str(tmp_path / "saida"), comando=SAI_COM_ERRO, registrar=linhas.append)
    andamento = [l for l in linhas if l.startswith("[1/1]")]
    assert "previsão do que falta:" in andamento[0] and "no máximo" not in andamento[0]


def test_dentro_do_teto_ou_sem_teto_a_mensagem_de_memoria_nao_aparece(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    for memoria, saida in ((4096 * MB, "com"), (0, "sem")):
        triagem.rodar(pasta, str(tmp_path / saida), comando=SAI_COM_ERRO, memoria=memoria,
                      registrar=lambda *_: None)
        (res,) = lido(str(tmp_path / saida)).values()
        assert "memória" not in res["mensagem"] and "Boom" in res["mensagem"]


def test_a_triagem_diz_no_comeco_quanto_cada_desenho_pode_usar(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    linhas = []
    triagem.rodar(pasta, str(tmp_path / "saida"), comando=SAI_COM_ERRO, memoria=2048 * MB,
                  registrar=linhas.append)
    assert any("2,0 GB" in l and "memória" in l for l in linhas[:3])


def test_os_filhos_da_triagem_rodam_em_prioridade_baixa_para_o_computador_seguir_usavel(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    saida = str(tmp_path / "saida")
    triagem.rodar(pasta, saida, comando=PRIORIDADE, registrar=lambda *_: None)
    with open(os.path.join(saida, "prioridade.txt")) as f:
        assert f.read() == "0x4000"                       # BELOW_NORMAL_PRIORITY_CLASS


def test_com_dwg_na_pasta_e_sem_o_oda_a_triagem_nem_comeca(tmp_path, monkeypatch):
    """Sem o ODA File Converter cada .dwg falharia do mesmo jeito: centenas de entradas iguais
    depois de uma noite inteira. Melhor parar na hora e dizer o que falta."""
    from conversor import dwg
    monkeypatch.setattr(dwg, "disponivel", lambda: False)
    pasta = pasta_com(tmp_path)
    open(os.path.join(pasta, "obra.dwg"), "wb").write(b"x")
    saida = str(tmp_path / "saida")
    with pytest.raises(triagem.ErroTriagem, match="ODA File Converter") as erro:
        triagem.rodar(pasta, saida, comando=SAI_COM_ERRO, registrar=lambda *_: None)
    assert "1 arquivo .dwg" in str(erro.value)
    assert not os.path.exists(saida)                      # e nada ficou criado


def test_sem_o_oda_mas_so_com_dxf_a_triagem_roda_normalmente(tmp_path, monkeypatch):
    from conversor import dwg
    monkeypatch.setattr(dwg, "disponivel", lambda: False)
    pasta = pasta_com(tmp_path, "a.dxf")
    resumo = triagem.rodar(pasta, str(tmp_path / "saida"), comando=SAI_COM_ERRO,
                           registrar=lambda *_: None)
    assert resumo["total"] == 1 and resumo["analisados"] == 1


def test_pasta_que_nao_existe_e_erro_claro(tmp_path):
    with pytest.raises(triagem.ErroTriagem, match="não existe"):
        triagem.rodar(str(tmp_path / "nada"), str(tmp_path / "saida"))


@pytest.mark.parametrize("segundos, texto", [
    (4, "4 s"), (59.4, "59 s"), (60, "1 min"), (125, "2 min"), (3600, "1 h 00 min"),
    (7500, "2 h 05 min"),
])
def test_duracao_em_palavras_que_a_pessoa_le(segundos, texto):
    assert triagem.duracao(segundos) == texto
