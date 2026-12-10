# -*- coding: utf-8 -*-
"""Triagem em lote: quem vai para o topo da lista e por quê."""
from conversor import triagem


def inventario(**mudancas):
    base = {"modelo": {"LINE": 10}, "papel": {}, "tipos_fora": {}, "ole_lidas": 0,
            "ole_nao_lidas": [], "imagens": 0, "imagens_faltando": [], "xrefs": 0,
            "xrefs_faltando": []}
    base.update(mudancas)
    return base


def resultado(**mudancas):
    base = {"status": "ok", "mensagem": "", "feicoes": 10, "camadas": 2, "avisos": [],
            "fora_da_area": 0, "inventario": inventario(), "segundos": 1.0}
    base.update(mudancas)
    return base


def codigos(res):
    return [m["codigo"] for m in triagem.avaliar(res)[1]]


def test_desenho_sem_nenhum_problema_fica_com_zero_e_sem_motivos():
    assert triagem.avaliar(resultado()) == (0, [])


def test_conversao_que_falhou_vai_para_o_topo_com_a_mensagem():
    pontos, motivos = triagem.avaliar(resultado(status="erro", mensagem="arquivo corrompido",
                                                feicoes=None, inventario=None))
    assert pontos >= 100
    assert motivos[0]["codigo"] == "falhou"
    assert "arquivo corrompido" in motivos[0]["texto"]


def test_tempo_esgotado_e_programa_que_fechou_sao_motivos_proprios():
    assert codigos(resultado(status="tempo_esgotado", feicoes=None, inventario=None)) == ["tempo_esgotado"]
    assert codigos(resultado(status="travou", mensagem="código 3", feicoes=None, inventario=None)) == ["travou"]


def test_nenhuma_feicao_e_motivo_grave():
    pontos, motivos = triagem.avaliar(resultado(feicoes=0))
    assert [m["codigo"] for m in motivos] == ["sem_feicoes"] and pontos >= 90


def test_desenho_so_na_folha_de_impressao_e_avisado():
    inv = inventario(modelo={}, papel={"LINE": 4})
    assert "so_na_folha" in codigos(resultado(inventario=inv))


def test_planilha_colada_diz_qual_programa_e_conta_no_plural():
    inv = inventario(ole_nao_lidas=["Excel.Sheet.8", "Excel.Sheet.8"])
    (motivo,) = triagem.avaliar(resultado(inventario=inv))[1]
    assert motivo["codigo"] == "ole_nao_lida"
    assert "2 objetos colados" in motivo["texto"] and "Excel.Sheet.8" in motivo["texto"]


def test_imagem_e_referencia_que_faltam_listam_os_nomes():
    inv = inventario(imagens=1, imagens_faltando=["F:\\X\\logo.jpg"], xrefs=1,
                     xrefs_faltando=["base\\terreno.dwg"])
    por_codigo = {m["codigo"]: m["texto"] for m in triagem.avaliar(resultado(inventario=inv))[1]}
    assert "F:\\X\\logo.jpg" in por_codigo["imagem_faltando"]
    assert por_codigo["imagem_faltando"].startswith("1 imagem ligada a arquivo não foi achada")
    assert "base\\terreno.dwg" in por_codigo["xref_faltando"]


def test_tipos_que_o_programa_nao_leva_dizem_quantos_de_cada():
    inv = inventario(tipos_fora={"3DSOLID": 2, "XLINE": 1})
    (motivo,) = triagem.avaliar(resultado(inventario=inv))[1]
    assert motivo["codigo"] == "tipos_fora"
    assert "3DSOLID (2)" in motivo["texto"] and "XLINE (1)" in motivo["texto"]


def test_feicoes_longe_do_desenho_e_avisos_da_conversao_contam_pouco():
    res = resultado(fora_da_area=9, avisos=["Aviso: não consegui acertar o tamanho de alguns textos."])
    pontos, motivos = triagem.avaliar(res)
    assert [m["codigo"] for m in motivos] == ["fora_da_area", "aviso"]
    assert 0 < pontos < 60


def test_quem_tem_mais_problemas_pontua_mais_e_os_motivos_vem_do_mais_grave():
    inv = inventario(ole_nao_lidas=["Excel.Sheet.8"], imagens=1, imagens_faltando=["a.jpg"])
    pontos, motivos = triagem.avaliar(resultado(inventario=inv))
    so_um, _ = triagem.avaliar(resultado(inventario=inventario(imagens=1, imagens_faltando=["a.jpg"])))
    assert pontos > so_um
    assert [m["peso"] for m in motivos] == sorted((m["peso"] for m in motivos), reverse=True)


def test_falhou_e_so_o_que_nao_converteu_o_que_converteu_com_perdas_e_alerta():
    def com(*codigos):
        return [{"codigo": c} for c in codigos]
    assert triagem.gravidade([]) == "sem_alertas"
    assert triagem.gravidade(com("ole_nao_lida", "imagem_faltando", "tipos_fora")) == "alerta"
    for codigo in ("falhou", "tempo_esgotado", "travou", "sem_feicoes"):
        assert triagem.gravidade(com("aviso", codigo)) == "falhou"


def test_o_desenho_que_converteu_mas_perdeu_muita_coisa_nao_aparece_como_falha():
    inv = inventario(ole_nao_lidas=["Excel.Sheet.8"], imagens=1, imagens_faltando=["a.jpg"])
    res = resultado(inventario=inv)
    pontos, motivos = triagem.avaliar(res)
    assert pontos >= triagem.PESO["sem_feicoes"]           # sobe na lista...
    assert triagem.gravidade(motivos) == "alerta"          # ...mas nao se diz que falhou
