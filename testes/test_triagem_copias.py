# -*- coding: utf-8 -*-
"""Triagem em lote: copias identicas de um desenho (mesmo conteudo, mesma pasta) sao analisadas
uma vez so. Num lote real, 925 de 3608 desenhos eram copias exatas de outro (um terco do
trabalho): os nomes do tipo 'projeto (2).dwg' e 'projeto (3).dwg'."""
import os
import shutil
import sys

from conversor import triagem, triagem_cli, triagem_relatorio
from test_triagem_analisar import desenho_bom
from test_triagem_relatorio import guardar, inventario, ler_csv, ler_html, resultado
from test_triagem_rodar import lido, pasta_com

# Um "programa" de mentira que so conta quantas vezes foi chamado: uma letra por desenho.
CONTA_LANCAMENTOS = [sys.executable, "-c",
                     "import sys; open(sys.argv[3] + '/lancou.txt', 'a').write('x')"]


def lancamentos(saida):
    caminho = os.path.join(saida, "lancou.txt")
    if not os.path.exists(caminho):
        return 0
    with open(caminho) as f:
        return len(f.read())


def rodar(pasta, saida, **opcoes):
    linhas = []
    opcoes.setdefault("comando", CONTA_LANCAMENTOS)
    resumo = triagem.rodar(pasta, saida, registrar=linhas.append, **opcoes)
    return resumo, linhas


def copiar(pasta, de, para):
    os.makedirs(os.path.dirname(os.path.join(pasta, para)), exist_ok=True)
    shutil.copyfile(os.path.join(pasta, de), os.path.join(pasta, para))


def pasta_com_copias(tmp_path):
    """a (2).dxf, a (3).dxf e a.dxf sao o mesmo desenho; b.dxf e outro."""
    pasta = pasta_com(tmp_path, "a.dxf")
    copiar(pasta, "a.dxf", "a (2).dxf")
    copiar(pasta, "a.dxf", "a (3).dxf")
    desenho_bom(pasta, "b.dxf", mexer=lambda doc, msp: msp.add_point((400001, 6700001)))
    return pasta


# ---------------------------------------------------------------------------
def test_so_um_de_cada_grupo_de_copias_identicas_e_analisado(tmp_path):
    pasta = pasta_com_copias(tmp_path)
    saida = str(tmp_path / "saida")
    resumo, _ = rodar(pasta, saida)
    assert lancamentos(saida) == 2                       # o grupo das tres copias, e o b.dxf
    assert (resumo["total"], resumo["analisados"], resumo["copias"]) == (4, 2, 2)
    assert sorted(lido(saida)) == ["a (2).dxf", "a (3).dxf", "a.dxf", "b.dxf"]   # todos aparecem


def test_a_copia_leva_o_mesmo_resultado_do_original_e_diz_de_quem_e(tmp_path):
    pasta = pasta_com_copias(tmp_path)
    saida = str(tmp_path / "saida")
    rodar(pasta, saida)
    r = lido(saida)
    original = r["a (2).dxf"]                            # o primeiro na ordem da pasta
    assert "copia_de" not in original
    for nome in ("a (3).dxf", "a.dxf"):
        copia = r[nome]
        assert copia["copia_de"] == os.path.join(pasta, "a (2).dxf")
        assert (copia["status"], copia["mensagem"], copia["pontos"], copia["gravidade"]) == (
            original["status"], original["mensagem"], original["pontos"], original["gravidade"])
        assert copia["motivos"] == original["motivos"]
        assert copia["id"] != original["id"] and copia["nome"] == nome
        assert copia["caminho"] == os.path.join(pasta, nome) and copia["segundos"] == 0
        assert copia["tamanho"] == os.path.getsize(os.path.join(pasta, nome))
    assert "copia_de" not in r["b.dxf"]


def test_a_copia_aproveita_a_miniatura_do_original(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    copiar(pasta, "a.dxf", "a (2).dxf")
    saida = str(tmp_path / "saida")
    triagem.rodar(pasta, saida, registrar=lambda *_: None)          # com o programa de verdade
    r = lido(saida)
    assert r["a (2).dxf"]["status"] == "ok" and r["a.dxf"]["copia_de"]
    assert r["a.dxf"]["miniatura"] == r["a (2).dxf"]["miniatura"]
    assert os.path.isfile(os.path.join(saida, *r["a.dxf"]["miniatura"].split("/")))


def test_rodar_de_novo_nao_analisa_nem_as_copias_outra_vez(tmp_path):
    pasta = pasta_com_copias(tmp_path)
    saida = str(tmp_path / "saida")
    rodar(pasta, saida)
    segundo, _ = rodar(pasta, saida)
    assert (segundo["analisados"], segundo["copias"], segundo["pulados"]) == (0, 0, 4)
    assert lancamentos(saida) == 2


def test_refazer_analisa_o_original_de_novo_e_refaz_as_copias_a_partir_dele(tmp_path):
    pasta = pasta_com_copias(tmp_path)
    saida = str(tmp_path / "saida")
    rodar(pasta, saida)
    de_novo, _ = rodar(pasta, saida, refazer=True)
    assert (de_novo["analisados"], de_novo["copias"]) == (2, 2)
    assert lancamentos(saida) == 4


def test_copia_em_outra_pasta_nao_e_copia_porque_as_imagens_ligadas_podem_dar_outro_resultado(
        tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    copiar(pasta, "a.dxf", "outra/a.dxf")
    saida = str(tmp_path / "saida")
    resumo, _ = rodar(pasta, saida)
    assert (resumo["analisados"], resumo["copias"]) == (2, 0) and lancamentos(saida) == 2


def test_mesmo_tamanho_mas_conteudo_diferente_nao_e_copia(tmp_path):
    pasta = pasta_com(tmp_path)
    for nome, letra in (("a.dxf", b"x"), ("b.dxf", b"y")):
        with open(os.path.join(pasta, nome), "wb") as f:
            f.write(letra * 500)
    saida = str(tmp_path / "saida")
    resumo, _ = rodar(pasta, saida)
    assert (resumo["analisados"], resumo["copias"]) == (2, 0) and lancamentos(saida) == 2


def test_arquivo_que_nao_da_para_ler_na_comparacao_e_analisado_normalmente(tmp_path, monkeypatch):
    pasta = pasta_com_copias(tmp_path)

    def nao_le(caminho):
        raise OSError("sem acesso")

    monkeypatch.setattr(triagem, "_hash_do_arquivo", nao_le)
    resumo, _ = rodar(pasta, str(tmp_path / "saida"))
    assert (resumo["analisados"], resumo["copias"]) == (4, 0)


# ---------------------------------------------------------------------------
def test_o_andamento_diz_que_e_copia_e_a_previsao_nao_conta_as_copias(tmp_path):
    pasta = pasta_com(tmp_path, "a.dxf")
    for k in range(2, 5):
        copiar(pasta, "a.dxf", "a (%d).dxf" % k)
    _, linhas = rodar(pasta, str(tmp_path / "saida"))
    andamento = [l for l in linhas if l.startswith("[")]
    assert "previsão do que falta: 0 s" in andamento[0]       # so restam copias: nada a analisar
    assert all("cópia idêntica de a (2).dxf" in l for l in andamento[1:])
    assert len(andamento) == 4


def test_o_windows_nao_dorme_sozinho_enquanto_o_lote_roda_e_volta_ao_normal_no_fim(
        tmp_path, monkeypatch):
    """Um lote de uma noite inteira para se o computador entrar em suspensao no meio."""
    chamadas = []
    monkeypatch.setattr(triagem, "_manter_acordado", lambda ligar: chamadas.append(ligar) or True)
    pasta = pasta_com(tmp_path, "a.dxf")
    _, linhas = rodar(pasta, str(tmp_path / "saida"))
    assert chamadas == [True, False]
    assert any("não vai dormir" in l for l in linhas)


def test_o_windows_nao_dorme_sozinho_tambem_quando_o_lote_e_cortado_no_meio(tmp_path, monkeypatch):
    chamadas = []
    monkeypatch.setattr(triagem, "_manter_acordado", lambda ligar: chamadas.append(ligar) or True)
    pasta = pasta_com(tmp_path, "a.dxf", "b.dxf")

    def cortar(linha):
        if linha.startswith("[1/2]"):
            raise KeyboardInterrupt

    try:
        triagem.rodar(pasta, str(tmp_path / "saida"), comando=CONTA_LANCAMENTOS, registrar=cortar)
    except KeyboardInterrupt:
        pass
    assert chamadas == [True, False]                      # soltou mesmo cortado


def test_pedir_para_o_windows_nao_dormir_e_soltar_nao_quebram():
    assert triagem._manter_acordado(True) in (True, False)
    assert triagem._manter_acordado(False) in (True, False)


def test_o_peso_de_um_desenho_para_a_previsao_cresce_com_o_tamanho(tmp_path):
    vazio = tmp_path / "vazio.dxf"
    vazio.write_bytes(b"")
    quatro = tmp_path / "quatro.dxf"
    quatro.write_bytes(b"x" * 4 * 1024 * 1024)
    assert triagem._peso_do_desenho(str(vazio)) == 2
    assert triagem._peso_do_desenho(str(quatro)) == 34
    assert triagem._peso_do_desenho(str(tmp_path / "nao existe.dxf")) == 2


def test_a_linha_de_comando_conta_as_copias_aproveitadas(tmp_path, capsys):
    pasta = pasta_com(tmp_path, "a.dxf")
    copiar(pasta, "a.dxf", "a (2).dxf")
    copiar(pasta, "a.dxf", "a (3).dxf")
    assert triagem_cli.main([pasta, "--saida", str(tmp_path / "saida")]) == 0
    assert "2 cópias idênticas aproveitadas" in capsys.readouterr().out


# ---------------------------------------------------------------------------
def test_o_relatorio_mostra_de_qual_desenho_e_copia_no_html_e_no_csv(tmp_path):
    original = resultado("obra (2).dwg", inventario=inventario())
    copia = resultado("obra.dwg", inventario=inventario())
    copia["copia_de"] = original["caminho"]
    guardar(tmp_path, original, copia)
    pagina = ler_html(tmp_path)
    assert "Cópia idêntica de" in pagina and "obra (2).dwg" in pagina
    _, caminho_csv = triagem_relatorio.gerar(str(tmp_path))
    linhas = ler_csv(caminho_csv)
    coluna = linhas[0].index("Cópia de")
    assert {l[0]: l[coluna] for l in linhas[1:]} == {"obra (2).dwg": "", "obra.dwg": "obra (2).dwg"}
