# -*- coding: utf-8 -*-
"""Triagem em lote: o relatório que junta os resultados."""
import csv
import os

from conversor import triagem, triagem_relatorio


def resultado(nome, status="ok", feicoes=10, inventario=None, caminho=None, miniatura=True,
              avisos=(), fora_da_area=0, mensagem="", tamanho=1572864, segundos=2.5):
    res = {"versao": triagem.VERSAO, "id": triagem.identificador(caminho or nome),
           "caminho": caminho or nome, "nome": nome, "tamanho": tamanho, "modificado": 1.0,
           "status": status, "mensagem": mensagem, "feicoes": feicoes, "camadas": 3,
           "avisos": list(avisos), "fora_da_area": fora_da_area,
           "inventario": inventario, "miniatura": None, "segundos": segundos}
    if miniatura:
        res["miniatura"] = "miniaturas/%s.png" % res["id"]
    res["pontos"], res["motivos"] = triagem.avaliar(res)
    res["gravidade"] = triagem.gravidade(res["motivos"])
    return res


def inventario(**mudancas):
    base = {"modelo": {"LINE": 3}, "papel": {}, "tipos_fora": {}, "ole_lidas": 0,
            "ole_nao_lidas": [], "imagens": 0, "imagens_faltando": [], "xrefs": 0,
            "xrefs_faltando": []}
    base.update(mudancas)
    return base


def guardar(saida, *resultados):
    for res in resultados:
        triagem._gravar_json(triagem.caminho_do_resultado(str(saida), res["id"]), res)


def tres_desenhos(saida):
    ok = resultado("limpo.dwg", inventario=inventario())
    planilha = resultado("com planilha.dwg",
                         inventario=inventario(ole_nao_lidas=["Excel.Sheet.8", "Excel.Sheet.8"]))
    quebrado = resultado("quebrado.dwg", status="erro", mensagem="arquivo corrompido",
                         feicoes=None, miniatura=False)
    guardar(saida, ok, planilha, quebrado)
    return ok, planilha, quebrado


# ---------------------------------------------------------------------------
def test_carregar_poe_os_piores_primeiro_e_ignora_o_que_esta_pela_metade(tmp_path):
    ok, planilha, quebrado = tres_desenhos(tmp_path)
    pasta = tmp_path / "resultados"
    (pasta / "lixo.json").write_text("{ nao e json", encoding="utf-8")
    (pasta / "meio.json.tmp").write_text("{}", encoding="utf-8")
    assert [r["nome"] for r in triagem_relatorio.carregar(str(tmp_path))] == [
        "quebrado.dwg", "com planilha.dwg", "limpo.dwg"]


def test_carregar_de_uma_pasta_sem_resultados_devolve_lista_vazia(tmp_path):
    assert triagem_relatorio.carregar(str(tmp_path)) == []


def test_resumo_conta_os_desenhos_por_gravidade_e_por_motivo(tmp_path):
    tres_desenhos(tmp_path)
    resumo = triagem_relatorio.resumir(triagem_relatorio.carregar(str(tmp_path)))
    assert resumo["total"] == 3
    assert resumo["por_gravidade"] == {"falhou": 1, "alerta": 1, "sem_alertas": 1}
    por_motivo = {m["codigo"]: m for m in resumo["por_motivo"]}
    assert por_motivo["ole_nao_lida"]["arquivos"] == 1
    assert por_motivo["ole_nao_lida"]["exemplos"] == ["com planilha.dwg"]
    assert por_motivo["falhou"]["rotulo"] == triagem.ROTULO["falhou"]
    assert [m["codigo"] for m in resumo["por_motivo"]] == ["falhou", "ole_nao_lida"]
    assert resumo["segundos"] == 7.5


# ---------------------------------------------------------------------------
def ler_csv(caminho):
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f, delimiter=";"))


def test_csv_abre_no_excel_em_portugues_e_segue_a_ordem_da_triagem(tmp_path):
    tres_desenhos(tmp_path)
    _, caminho_csv = triagem_relatorio.gerar(str(tmp_path))
    with open(caminho_csv, "rb") as f:
        assert f.read(3) == b"\xef\xbb\xbf"                       # o BOM que o Excel pede
    linhas = ler_csv(caminho_csv)
    assert linhas[0][:4] == ["Arquivo", "Situação", "Pontos", "Motivos"]
    assert [l[0] for l in linhas[1:]] == ["quebrado.dwg", "com planilha.dwg", "limpo.dwg"]
    assert linhas[1][1] == "Falhou" and linhas[3][1] == "Sem alertas"
    assert "arquivo corrompido" in linhas[1][3]
    assert "Excel.Sheet.8" in linhas[2][3]
    cabecalho = linhas[0]
    assert linhas[3][cabecalho.index("Tamanho (MB)")] == "1,5"     # vírgula decimal


# ---------------------------------------------------------------------------
def ler_html(saida):
    caminho_html, _ = triagem_relatorio.gerar(str(saida))
    with open(caminho_html, encoding="utf-8") as f:
        return f.read()


def test_html_lista_os_desenhos_do_pior_para_o_melhor_e_nao_chama_nada_de_fora(tmp_path):
    tres_desenhos(tmp_path)
    html = ler_html(tmp_path)
    assert html.startswith("<!DOCTYPE html>") and '<html lang="pt-BR">' in html
    assert html.index("quebrado.dwg") < html.index("com planilha.dwg") < html.index("limpo.dwg")
    assert "http://" not in html and "https://" not in html


def test_html_escapa_o_que_vem_do_nome_do_arquivo(tmp_path):
    guardar(tmp_path, resultado("A&B <obra>.dwg", inventario=inventario()))
    html = ler_html(tmp_path)
    assert "A&amp;B &lt;obra&gt;.dwg" in html and "<obra>" not in html


def test_html_resume_por_motivo_e_por_gravidade(tmp_path):
    tres_desenhos(tmp_path)
    html = ler_html(tmp_path)
    assert "3 desenhos" in html
    assert triagem.ROTULO["ole_nao_lida"] in html and triagem.ROTULO["falhou"] in html


def test_html_mostra_miniatura_quando_ha_e_um_aviso_quando_nao_ha(tmp_path):
    ok, _, quebrado = tres_desenhos(tmp_path)
    html = ler_html(tmp_path)
    assert 'src="%s"' % ok["miniatura"] in html and 'loading="lazy"' in html
    assert html.count("<img ") == 2                                 # o quebrado não tem
    assert "sem miniatura" in html


def test_html_diz_o_motivo_em_palavras_e_o_que_o_filtro_faz(tmp_path):
    tres_desenhos(tmp_path)
    html = ler_html(tmp_path)
    assert "A conversão falhou: arquivo corrompido" in html
    assert 'type="search"' in html and "<label" in html
    assert "Nenhum desenho com esses filtros" in html and "Limpar filtros" in html


def test_html_sem_nenhum_resultado_explica_o_que_fazer(tmp_path):
    html = ler_html(tmp_path)
    assert "Nenhum desenho analisado ainda" in html


def test_html_avisa_que_a_triagem_ainda_esta_andando(tmp_path):
    tres_desenhos(tmp_path)
    triagem_relatorio.gravar_andamento(str(tmp_path), pasta="D:\\obras", total=10)
    html = ler_html(tmp_path)
    assert "Triagem em andamento: 3 de 10" in html


def test_html_mostra_o_caminho_a_partir_da_pasta_analisada(tmp_path):
    caminho = os.path.join("D:\\obras", "2024", "casa.dwg")
    guardar(tmp_path, resultado("casa.dwg", caminho=caminho, inventario=inventario()))
    triagem_relatorio.gravar_andamento(str(tmp_path), pasta="D:\\obras", total=1)
    html = ler_html(tmp_path)
    assert "2024" in html and "D:\\obras\\2024" not in html


def test_gerar_escreve_os_dois_arquivos_na_pasta_de_saida(tmp_path):
    tres_desenhos(tmp_path)
    caminho_html, caminho_csv = triagem_relatorio.gerar(str(tmp_path))
    assert os.path.dirname(caminho_html) == os.path.dirname(caminho_csv) == str(tmp_path)
    assert os.path.basename(caminho_html) == "relatorio.html"
    assert os.path.basename(caminho_csv) == "relatorio.csv"
