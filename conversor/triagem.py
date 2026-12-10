# -*- coding: utf-8 -*-
"""
Triagem em lote: olha muitos desenhos de uma vez e diz quais merecem atencao.

Para cada .dwg/.dxf de uma pasta o programa faz o que a pessoa faria (converte para o QGIS e
desenha a previa), mas sem abrir janela e sem parar no primeiro defeito. O resultado de cada
desenho vai para um .json na pasta de saida; o relatorio (triagem_relatorio.py) junta todos e
poe no topo os mais suspeitos. Os originais so sao lidos, nunca alterados.
"""
import collections
import copy
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

from . import (convert, crs_presets, dwg, dxf_estilo, dxf_extras, imagens_cad,
               limite_de_memoria, previa, previa_ezdxf, previa_raster, textos)

EXTENSOES = (".dwg", ".dxf")
# o que o AutoCAD e o Windows deixam ao lado do desenho: nunca sao o desenho
_PREFIXOS_DE_TEMPORARIO = ("~", "$")


class ErroTriagem(Exception):
    pass


def varrer(pasta, ignorar=()):
    """Os .dwg e .dxf de `pasta` e das subpastas, em ordem alfabetica do caminho.

    `ignorar` sao pastas em que nao se entra (a de saida da propria triagem, que fica
    dentro da pasta varrida quando a pessoa nao escolhe outra)."""
    if not os.path.isdir(pasta):
        raise ErroTriagem("A pasta '%s' não existe." % pasta)
    pular = {os.path.normcase(os.path.abspath(p)) for p in ignorar}
    achados = []
    for atual, subpastas, arquivos in os.walk(pasta):
        subpastas[:] = [s for s in subpastas
                        if os.path.normcase(os.path.abspath(os.path.join(atual, s))) not in pular]
        for nome in arquivos:
            if nome.startswith(_PREFIXOS_DE_TEMPORARIO):
                continue
            if os.path.splitext(nome)[1].lower() in EXTENSOES:
                achados.append(os.path.join(atual, nome))
    return sorted(achados, key=lambda c: c.lower())


# ---------------------------------------------------------------------------
# Inventario: o que ha no desenho e o que o programa nao leva
# ---------------------------------------------------------------------------

# Os tipos de entidade que a conversao entrega (medidos: um de cada, convertido, deu feicao).
# Qualquer outro tipo no espaco do modelo e o programa deixar de fora sem avisar.
LEVADOS = frozenset({
    "LINE", "LWPOLYLINE", "POLYLINE", "CIRCLE", "ARC", "ELLIPSE", "SPLINE", "POINT", "TEXT",
    "MTEXT", "3DFACE", "SOLID", "TRACE", "HATCH", "INSERT", "LEADER", "MLINE", "DIMENSION",
    "ARC_DIMENSION", "LARGE_RADIAL_DIMENSION", "MULTILEADER",
})
# Tratados a parte (imagem ligada, figura colada) ou que so existem dentro de outra entidade.
_A_PARTE = frozenset({"IMAGE", "OLE2FRAME", "VIEWPORT", "VERTEX", "SEQEND", "ATTRIB", "ATTDEF"})
_PROGRAMA_DO_OLE = re.compile(rb"[A-Za-z][A-Za-z0-9]{2,}(?:\.[A-Za-z][A-Za-z0-9]*)+\.\d+")


def _programa_do_ole(dados):
    achado = _PROGRAMA_DO_OLE.search(dados)
    return achado.group(0).decode("ascii") if achado else "desconhecido"


def _figura_ou_programa(hexas):
    """(True, None) se o OLE e uma figura que o programa le; senao (False, nome do programa)."""
    try:
        dados = bytes.fromhex("".join(hexas))
    except ValueError:
        return False, "desconhecido"
    try:
        if previa_ezdxf.imagem_do_ole(dados) is not None:
            return True, None
    except Exception:
        pass
    return False, _programa_do_ole(dados)


def _ler_o_desenho(caminho_dxf):
    """Percorre o DXF uma vez so, sem montar o desenho na memoria. Devolve
    (entidades do modelo, entidades da folha, OLE [(lida, programa)], referencias externas)."""
    modelo, papel = collections.Counter(), collections.Counter()
    oles, externas = [], []
    codec, _ = dxf_estilo.detectar_codificacao(caminho_dxf)
    secao, proximo_e_secao, bloco = None, False, None
    tipo, reg = None, None

    def fechar():
        nonlocal bloco
        if tipo is None or tipo in ("SECTION", "ENDSEC", "ENDBLK", "EOF"):
            return
        if tipo == "BLOCK":
            bloco = reg.get(2, "")
            try:
                if int(reg.get(70, 0)) & 4 and reg.get(1):
                    externas.append(reg[1])
            except ValueError:
                pass
            return
        if tipo in ("SEQEND", "VERTEX", "ATTRIB", "ATTDEF"):
            return
        if secao == "ENTITIES":
            na_folha = str(reg.get(67, "")).strip() == "1"
        elif secao == "BLOCKS" and bloco and bloco.upper().startswith("*PAPER_SPACE"):
            na_folha = True
        else:
            return
        (papel if na_folha else modelo)[tipo] += 1
        if tipo == "OLE2FRAME" and not na_folha:
            oles.append(_figura_ou_programa(reg["310"]))

    for codigo, valor in dxf_estilo._pares(caminho_dxf, codec):
        if codigo == 0:
            fechar()
            if valor == "ENDBLK":
                bloco = None
            proximo_e_secao = valor == "SECTION"
            tipo, reg = valor, {"310": []}
            continue
        if proximo_e_secao and codigo == 2:
            secao, proximo_e_secao = valor, False
            continue
        if reg is None:
            continue
        if codigo == 310:
            reg["310"].append(valor)
        elif codigo in (1, 2, 67, 70) and codigo not in reg:
            reg[codigo] = valor
    fechar()
    return modelo, papel, oles, externas


def _sem_repetir(itens):
    return list(dict.fromkeys(itens))


def inventariar(caminho_dxf, pasta_do_desenho=None):
    """O que ha no DXF e o que o programa nao leva. As imagens e as referencias externas se
    procuram nos mesmos lugares que a conversao procura (ver imagens_cad.localizar): junto do
    desenho original, `pasta_do_desenho`."""
    modelo, papel, oles, externas = _ler_o_desenho(caminho_dxf)
    pastas = [pasta_do_desenho, os.path.dirname(os.path.abspath(caminho_dxf))]

    extras = dxf_extras.ler(caminho_dxf)
    gravados = [extras["arquivos"].get(i["definicao"]) for i in extras["imagens"]]
    faltando = [g or "(o desenho não informa o arquivo)" for g in gravados
                if not g or not imagens_cad.localizar(g, pastas)]
    xrefs_faltando = [x for x in externas
                      if not (imagens_cad.localizar(x, pastas)
                              or imagens_cad.localizar(x + ".dwg", pastas))]
    return {
        "modelo": dict(modelo), "papel": dict(papel),
        "tipos_fora": {t: n for t, n in modelo.items() if t not in LEVADOS and t not in _A_PARTE},
        "ole_lidas": sum(1 for lida, _ in oles if lida),
        "ole_nao_lidas": [programa for lida, programa in oles if not lida],
        "imagens": len(extras["imagens"]), "imagens_faltando": _sem_repetir(faltando),
        "xrefs": len(externas), "xrefs_faltando": _sem_repetir(xrefs_faltando),
    }


# ---------------------------------------------------------------------------
# Pontuacao: quem merece olhar primeiro, e por que
# ---------------------------------------------------------------------------

PESO = {"falhou": 100, "tempo_esgotado": 100, "travou": 100, "sem_feicoes": 90,
        "so_na_folha": 60, "ole_nao_lida": 60, "imagem_faltando": 50, "xref_faltando": 50,
        "tipos_fora": 40, "fora_da_area": 30, "aviso": 20}
ROTULO = {"falhou": "A conversão falhou",
          "tempo_esgotado": "Passou do tempo limite",
          "travou": "O programa fechou no meio da leitura",
          "sem_feicoes": "Nenhuma feição saiu",
          "so_na_folha": "Desenho só na folha de impressão",
          "ole_nao_lida": "Objeto colado que o programa não leva (planilha, por exemplo)",
          "imagem_faltando": "Imagem ligada que não foi achada",
          "xref_faltando": "Referência externa (xref) que não foi achada",
          "tipos_fora": "Tipos de objeto que o programa não leva",
          "fora_da_area": "Feições longe do desenho",
          "aviso": "Avisos da conversão"}
# os motivos de quem nao chegou a converter
CODIGOS_DE_FALHA = frozenset({"falhou", "tempo_esgotado", "travou", "sem_feicoes"})


def _nomes(itens, mostrar=3):
    lista = "; ".join(itens[:mostrar])
    return lista + (" (e mais %d)" % (len(itens) - mostrar) if len(itens) > mostrar else "")


def avaliar(res):
    """(pontos, motivos) de um resultado da triagem. Cada motivo e {'codigo', 'peso', 'texto'},
    do mais grave para o menos; os pontos sao a soma dos pesos. Zero pontos: a triagem nao
    achou nada que ela saiba medir."""
    motivos = []

    def motivo(codigo, texto):
        motivos.append({"codigo": codigo, "peso": PESO[codigo], "texto": texto})

    status = res.get("status")
    if status == "erro":
        motivo("falhou", "A conversão falhou: %s" % res.get("mensagem", ""))
    elif status == "tempo_esgotado":
        motivo("tempo_esgotado", "Passou do tempo limite sem terminar: o arquivo pode estar "
                                 "corrompido ou ser enorme.")
    elif status == "travou":
        motivo("travou", "O programa fechou no meio da leitura (%s)." % res.get("mensagem", ""))
    elif res.get("feicoes") == 0:
        motivo("sem_feicoes", "Nenhuma feição saiu na conversão.")

    inv = res.get("inventario")
    if inv:
        if not inv["modelo"] and inv["papel"]:
            motivo("so_na_folha", "O desenho está só na folha de impressão (aba Layout), "
                                  "sem nada na aba Model.")
        if inv["ole_nao_lidas"]:
            n = len(inv["ole_nao_lidas"])
            motivo("ole_nao_lida", "%s que o programa não leva (%s): o AutoCAD mostra, o QGIS "
                   "não." % (textos.quantos(n, "objeto colado", "objetos colados"),
                             ", ".join(_sem_repetir(inv["ole_nao_lidas"]))))
        if inv["imagens_faltando"]:
            n = len(inv["imagens_faltando"])
            motivo("imagem_faltando", "%s não %s: %s"
                   % (textos.quantos(n, "imagem ligada a arquivo", "imagens ligadas a arquivos"),
                      textos.forma(n, "foi achada", "foram achadas"),
                      _nomes(inv["imagens_faltando"])))
        if inv["xrefs_faltando"]:
            n = len(inv["xrefs_faltando"])
            motivo("xref_faltando", "%s não %s: %s"
                   % (textos.quantos(n, "referência externa (xref)", "referências externas (xref)"),
                      textos.forma(n, "foi achada", "foram achadas"),
                      _nomes(inv["xrefs_faltando"])))
        if inv["tipos_fora"]:
            ordem = sorted(inv["tipos_fora"].items(), key=lambda kv: (-kv[1], kv[0]))
            motivo("tipos_fora", "Tipos de objeto que o programa não leva: %s."
                   % ", ".join("%s (%d)" % kv for kv in ordem))
    if res.get("fora_da_area"):
        n = res["fora_da_area"]
        motivo("fora_da_area", "%s longe do desenho %s de fora."
               % (textos.feicoes(n), textos.forma(n, "ficou", "ficaram")))
    if res.get("avisos"):
        extra = len(res["avisos"]) - 1
        motivo("aviso", "Avisos da conversão: %s%s"
               % (res["avisos"][0], " (e mais %d)" % extra if extra else ""))
    motivos.sort(key=lambda m: -m["peso"])
    return sum(m["peso"] for m in motivos), motivos


def gravidade(motivos):
    """'falhou' (nao converteu), 'alerta' (converteu, mas ha o que olhar) ou 'sem_alertas'.
    Um desenho que converteu e perdeu muita coisa sobe na lista pelos pontos, mas nao se diz
    que falhou: a conversao funcionou."""
    codigos = {m["codigo"] for m in motivos}
    if codigos & CODIGOS_DE_FALHA:
        return "falhou"
    return "alerta" if codigos else "sem_alertas"


# ---------------------------------------------------------------------------
# Um desenho de ponta a ponta
# ---------------------------------------------------------------------------

VERSAO = 1                      # muda quando o formato do resultado muda: o que e velho se refaz
MINIATURA = (420, 280)          # largura, altura em pixels


def identificador(caminho):
    """Um nome curto e estavel para o desenho (o caminho completo, sem diferenciar maiusculas)."""
    chave = os.path.normcase(os.path.abspath(caminho)).encode("utf-8")
    return hashlib.sha1(chave).hexdigest()[:12]


def caminho_do_resultado(pasta_saida, ident):
    return os.path.join(pasta_saida, "resultados", ident + ".json")


def _gravar_json(destino, dados):
    """Grava inteiro ou nao grava: um corte no meio nao deixa um .json pela metade."""
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    provisorio = destino + ".tmp"
    with open(provisorio, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
    os.replace(provisorio, destino)


def _primeira_linha(erro):
    if isinstance(erro, MemoryError):
        return "faltou memória"
    texto = (str(erro).strip().splitlines() or [type(erro).__name__])[0]
    return texto if len(texto) <= 300 else texto[:297] + "..."


def _desenhar_a_previa(res, dxf, pasta_saida):
    """Le o desenho como a janela le: guarda quantas camadas ha e quantas feicoes estao longe
    e desenha a miniatura (o que o AutoCAD mostra, as camadas escondidas ficam de fora)."""
    visao = previa.ler(dxf)
    nomes = {c.nome for c in visao.camadas}
    res["camadas"] = len([n for n in nomes if n != visao.nome_das_imagens])
    res["fora_da_area"] = int(visao.fora_total or 0)
    caixa = visao.caixa_de(nomes, com_ocultas=False)
    if caixa is None:
        return
    indice = {c.nome: i for i, c in enumerate(visao.camadas)}
    desenhos = previa_raster.montar_desenhos(visao, nomes, indice, com_ocultas=False)
    largura, altura = MINIATURA
    vista = previa_raster.ajustar(caixa, largura, altura, margem=8)
    imagem, _ = previa_raster.desenhar(desenhos, vista, largura, altura)
    relativo = "miniaturas/%s.png" % res["id"]
    destino = os.path.join(pasta_saida, *relativo.split("/"))
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino, "wb") as f:
        f.write(imagens_cad.png(imagem))
    res["miniatura"] = relativo


def _avisos_da_conversao(linhas):
    """Do que a conversao conta, so o que e problema (o resto e andamento)."""
    return [l.strip() for l in linhas
            if l.lower().startswith("aviso") or "sem geometria" in l.lower()]


def _converter(res, caminho, dxf):
    """Faz a conversao de verdade, para um .gpkg que logo some: o que interessa e saber se ela
    funciona e quantas feicoes entrega."""
    pasta = tempfile.mkdtemp(prefix="triagem_")
    try:
        linhas = []
        feito = convert.cad_para_qgis(
            entrada=caminho, saida=os.path.join(pasta, "saida.gpkg"),
            epsg_origem=crs_presets.PADRAO, gerar_projeto=False, dxf_pronto=dxf,
            registrar=lambda texto="", *a: linhas.append(str(texto)))
        res["feicoes"] = feito["feicoes"]
        res["avisos"] += _avisos_da_conversao(linhas)
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


def _sem_derrubar(res, o_que, funcao, *args):
    """Roda uma etapa que ajuda mas nao e essencial: se falha, vira aviso e o resto segue."""
    try:
        return funcao(*args)
    except Exception as erro:
        res["avisos"].append("Aviso: não consegui %s (%s)." % (o_que, _primeira_linha(erro)))
        return None


def _novo_resultado(caminho):
    """O resultado de um desenho antes de qualquer etapa: tudo o que a triagem ainda nao sabe."""
    caminho = os.path.abspath(caminho)
    res = {"versao": VERSAO, "id": identificador(caminho), "caminho": caminho,
           "nome": os.path.basename(caminho), "tamanho": None, "modificado": None,
           "status": "ok", "mensagem": "", "feicoes": None, "camadas": None, "avisos": [],
           "fora_da_area": 0, "inventario": None, "miniatura": None, "segundos": 0.0}
    try:
        info = os.stat(caminho)
        res["tamanho"], res["modificado"] = info.st_size, info.st_mtime
    except OSError:
        pass
    return res


def _fechar_resultado(res, pasta_saida, segundos):
    """Poe no resultado o tempo, os pontos e os motivos, e o grava."""
    res["segundos"] = round(segundos, 2)
    res["pontos"], res["motivos"] = avaliar(res)
    res["gravidade"] = gravidade(res["motivos"])
    _gravar_json(caminho_do_resultado(pasta_saida, res["id"]), res)
    return res


def analisar_arquivo(caminho, pasta_saida):
    """Analisa um desenho e grava o resultado em `pasta_saida` (o .json e a miniatura). Devolve
    o resultado, que nunca e uma excecao: o que falhou vira status 'erro' com a mensagem."""
    caminho = os.path.abspath(caminho)
    res = _novo_resultado(caminho)
    inicio = time.monotonic()
    copia_do_dwg = None
    try:
        if not os.path.isfile(caminho):
            raise ErroTriagem("O arquivo '%s' não foi encontrado." % os.path.basename(caminho))
        dxf = caminho
        if os.path.splitext(caminho)[1].lower() == ".dwg":
            copia_do_dwg = dxf = dwg.dwg_para_dxf(caminho)
        res["inventario"] = _sem_derrubar(res, "contar o que há no desenho", inventariar,
                                          dxf, os.path.dirname(caminho))
        _sem_derrubar(res, "desenhar a miniatura", _desenhar_a_previa, res, dxf, pasta_saida)
        _converter(res, caminho, dxf)
    except Exception as erro:
        res["status"] = "erro"
        res["mensagem"] = _primeira_linha(erro)
    finally:
        if copia_do_dwg:
            dwg.apagar_temporario(copia_do_dwg)
    return _fechar_resultado(res, pasta_saida, time.monotonic() - inicio)


# ---------------------------------------------------------------------------
# O lote: um processo por desenho
# ---------------------------------------------------------------------------

LIMITE_PADRAO = 900             # segundos que um desenho pode levar antes de ser dado como travado
RELATORIO_A_CADA = 25           # de quantos em quantos desenhos o relatorio e regravado
PASTA_DE_SAIDA = "Triagem Geo"
_SEM_JANELA = 0x08000000        # CREATE_NO_WINDOW: o filho nao abre console
OPCAO_DE_MEMORIA = "--memoria"  # a opcao da linha de comando que muda o teto (ver triagem_cli)
_PRIORIDADE_BAIXA = 0x00004000  # BELOW_NORMAL: o computador segue usavel durante o lote (o ODA
                                # e os outros filhos herdam)


def duracao(segundos):
    """'4 s', '12 min', '2 h 05 min': o tempo como a pessoa le."""
    segundos = int(round(segundos))
    if segundos < 60:
        return "%d s" % segundos
    minutos = segundos // 60
    if minutos < 60:
        return "%d min" % minutos
    return "%d h %02d min" % (minutos // 60, minutos % 60)


def _raiz_do_pacote():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _comando_do_filho():
    """Como se chama este mesmo programa para analisar um desenho: o .exe, ou o Python."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-X", "utf8", "-m", "conversor"]


def _matar_a_arvore(processo):
    """Encerra o filho e os filhos dele (o ODA File Converter e um): sem isto, cada desenho
    travado deixaria um processo rodando a noite inteira."""
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(processo.pid)],
                   capture_output=True, creationflags=_SEM_JANELA)
    try:
        processo.wait(timeout=10)
    except subprocess.TimeoutExpired:
        processo.kill()


def _ultima_linha(caminho):
    try:
        with open(caminho, encoding="utf-8", errors="replace") as f:
            linhas = [l.strip() for l in f.read().splitlines() if l.strip()]
    except OSError:
        return ""
    return linhas[-1][:200] if linhas else ""


def _resultado_gravado(pasta_saida, caminho, limite=None):
    """O resultado ja gravado do desenho, se ainda vale: e da versao atual, o arquivo nao mudou
    desde entao e (se foi tempo esgotado) o limite de agora nao e maior que o daquela vez."""
    try:
        with open(caminho_do_resultado(pasta_saida, identificador(caminho)), encoding="utf-8") as f:
            res = json.load(f)
        info = os.stat(caminho)
    except (OSError, ValueError):
        return None
    if not isinstance(res, dict) or res.get("versao") != VERSAO:
        return None
    if res.get("tamanho") != info.st_size or res.get("modificado") != info.st_mtime:
        return None
    if (limite is not None and res.get("status") == "tempo_esgotado"
            and (res.get("limite") or 0) < limite):
        return None
    return res


def _gigas(bytes_):
    return ("%.1f" % (bytes_ / limite_de_memoria.GB)).replace(".", ",") + " GB"


def _executar_um(caminho, pasta_saida, limite, comando, memoria=0):
    """Analisa um desenho num processo a parte, com limite de tempo e de memoria (`memoria`, em
    bytes; 0 = sem teto), e devolve o resultado. Cada filho tem um TEMP so dele, dentro da pasta
    de saida: o que ele deixar la (a copia do DWG feita pelo ODA, por exemplo) some junto,
    mesmo que o filho seja morto."""
    ident = identificador(caminho)
    try:
        os.remove(caminho_do_resultado(pasta_saida, ident))    # so vale o que este filho gravar
    except OSError:
        pass
    pasta_temp = os.path.join(pasta_saida, "tmp")
    temp = os.path.join(pasta_temp, ident)
    os.makedirs(temp, exist_ok=True)
    ambiente = dict(os.environ, TEMP=temp, TMP=temp, PYTHONIOENCODING="utf-8")
    inicio = time.monotonic()
    processo, codigo, queixa, estourou = None, None, "", False
    teto = limite_de_memoria.criar(memoria)
    try:
        with open(os.path.join(temp, "erro.txt"), "wb") as erro:
            processo = subprocess.Popen(
                list(comando) + ["triagem-um", caminho, pasta_saida], env=ambiente,
                cwd=None if getattr(sys, "frozen", False) else _raiz_do_pacote(),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=erro,
                creationflags=_SEM_JANELA | _PRIORIDADE_BAIXA)
            if teto is not None and not teto.prender(processo):
                # um teto que so existe no papel e pior que nenhum: o log diria "ate 6 GB" e o
                # desenho rodaria solto. Melhor parar o lote.
                _matar_a_arvore(processo)
                raise ErroTriagem(
                    "Não consegui limitar a memória do desenho (o Windows recusou). Parei a "
                    "triagem para não arriscar o computador; rode de novo com %s 0 só "
                    "se quiser mesmo rodar sem limite." % OPCAO_DE_MEMORIA)
            # (preso, o ODA e os outros filhos dele ficam presos tambem)
            try:
                codigo = processo.wait(timeout=limite)
            except subprocess.TimeoutExpired:
                _matar_a_arvore(processo)
        queixa = _ultima_linha(os.path.join(temp, "erro.txt"))
        estourou = teto is not None and teto.passou()
    except BaseException:                       # inclusive o Ctrl+C da pessoa
        if processo is not None and processo.poll() is None:
            _matar_a_arvore(processo)
        raise
    finally:
        if teto is not None:
            teto.fechar()
        shutil.rmtree(temp, ignore_errors=True)
        try:
            os.rmdir(pasta_temp)
        except OSError:
            pass
    segundos = time.monotonic() - inicio

    if codigo is None:
        res = _novo_resultado(caminho)
        res["status"], res["limite"] = "tempo_esgotado", limite
        return _fechar_resultado(res, pasta_saida, segundos)
    gravado = _resultado_gravado(pasta_saida, caminho)
    if gravado is not None:
        return gravado
    res = _novo_resultado(caminho)
    res["status"] = "travou"
    if estourou:
        res["mensagem"] = ("passou do limite de memória (%s): o desenho é pesado demais para a "
                           "triagem" % _gigas(memoria))
    else:
        res["mensagem"] = "código de saída %s%s" % (codigo, ": " + queixa if queixa else "")
    return _fechar_resultado(res, pasta_saida, segundos)


def _linha_do_andamento(n, total, nome, res, restante):
    motivos = res.get("motivos", [])
    if not motivos:
        situacao = "sem alertas"
    else:
        extra = len(motivos) - 1
        situacao = "%s - %s%s" % ("FALHOU" if res["gravidade"] == "falhou" else "atenção",
                                  motivos[0]["texto"],
                                  " (e mais %d)" % extra if extra else "")
    fim = " [leva %s; previsão do que falta: %s]" % (duracao(res["segundos"]), duracao(restante))
    return "[%d/%d] %s: %s%s" % (n, total, nome, situacao, fim)


def _manter_acordado(ligar):
    """Pede ao Windows para nao dormir sozinho enquanto o lote roda (uma noite inteira, sem
    ninguem mexendo no computador); soltar devolve o comportamento normal. Nao muda nenhuma
    configuracao do sistema: vale so para esta thread e some sozinho se o programa terminar.
    Devolve False se o Windows nao atendeu."""
    if os.name != "nt":
        return False
    try:
        continuo, sistema_em_uso = 0x80000000, 0x00000001
        return bool(ctypes.windll.kernel32.SetThreadExecutionState(
            continuo | (sistema_em_uso if ligar else 0)))
    except Exception:
        return False


def _hash_do_arquivo(caminho):
    resumo = hashlib.sha1()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            resumo.update(bloco)
    return resumo.hexdigest()


def _agrupar_copias(desenhos):
    """{caminho da copia: caminho do original} para os desenhos de mesmo conteudo NA MESMA PASTA.
    O original e o primeiro da lista. Na mesma pasta porque as imagens ligadas e as xrefs sao
    procuradas a partir da pasta do desenho: uma copia em outra pasta pode dar outro resultado.
    So le o conteudo dos que tem o mesmo tamanho; o que nao der para ler segue como desenho
    normal."""
    por_tamanho = collections.defaultdict(list)
    for d in desenhos:
        try:
            por_tamanho[(os.path.dirname(d), os.path.getsize(d))].append(d)
        except OSError:
            pass
    copias = {}
    for grupo in por_tamanho.values():
        if len(grupo) < 2:
            continue
        vistos = {}
        for d in grupo:
            try:
                marca = _hash_do_arquivo(d)
            except OSError:
                continue
            if marca in vistos:
                copias[d] = vistos[marca]
            else:
                vistos[marca] = d
    return copias


def _resultado_da_copia(caminho, original, res_original):
    """O resultado do original, com o que e do arquivo da copia (nome, tamanho, data) trocado e
    uma marca dizendo de quem ele veio. Aponta para a mesma miniatura do original."""
    res = copy.deepcopy(res_original)
    proprio = _novo_resultado(caminho)
    for campo in ("id", "caminho", "nome", "tamanho", "modificado"):
        res[campo] = proprio[campo]
    res["copia_de"] = os.path.abspath(original)
    res["segundos"] = 0.0
    return res


def _peso_do_desenho(caminho):
    """O quanto um desenho pesa na previsao de tempo: uns 2 s os minusculos, 35 s os de 4 MB e
    uns 4,5 min os de 66 MB (medido num lote real). So a forma importa: a previsao escala isto
    pelo tempo que o computador de fato levou."""
    try:
        megas = os.path.getsize(caminho) / 1048576
    except OSError:
        return 2
    return 2 + min(8 * megas, 40 + 3.5 * megas)


def rodar(pasta, pasta_saida=None, limite=LIMITE_PADRAO, refazer=False, registrar=print,
          comando=None, relatorio_a_cada=RELATORIO_A_CADA, memoria=None):
    """Analisa todos os desenhos de `pasta`, um por processo, e mantem o relatorio em dia em
    `pasta_saida` (padrao: uma pasta 'Triagem Geo' dentro de `pasta`). Quem ja foi analisado e
    nao mudou e pulado: da para interromper e continuar depois. Cada desenho tem um teto de
    memoria (`memoria`, em bytes; None = o padrao do computador, ver limite_de_memoria; 0 = sem
    teto). Devolve o resumo."""
    from . import triagem_relatorio              # importa este modulo: por isso aqui dentro
    pasta = os.path.abspath(pasta)
    saida = os.path.abspath(pasta_saida or os.path.join(pasta, PASTA_DE_SAIDA))
    desenhos = varrer(pasta, ignorar=[saida])
    # sem o ODA cada .dwg falharia do mesmo jeito: melhor parar antes de criar qualquer coisa
    arquivos_dwg = [d for d in desenhos if d.lower().endswith(".dwg")]
    if arquivos_dwg and not dwg.disponivel():
        raise ErroTriagem(
            "A pasta tem %s, e o ODA File Converter, que lê esse formato, não está instalado "
            "neste computador. Instale-o (é gratuito: veja o COMO USAR.txt) e rode de novo, "
            "ou salve os desenhos como DXF no AutoCAD."
            % textos.quantos(len(arquivos_dwg), "arquivo .dwg", "arquivos .dwg"))
    comando = comando or _comando_do_filho()
    if memoria is None:
        memoria = limite_de_memoria.teto_da_maquina()
    os.makedirs(saida, exist_ok=True)
    triagem_relatorio.gravar_andamento(saida, pasta, len(desenhos))
    registrar("%s em %s." % (textos.quantos(len(desenhos), "desenho encontrado",
                                            "desenhos encontrados"), pasta))
    if not memoria:
        registrar("Aviso: sem teto de memória por desenho (foi pedido teto zero).")
    else:
        sonda = limite_de_memoria.criar(memoria)
        if sonda is None:
            registrar("Aviso: este Windows não deixou limitar a memória de cada desenho.")
            memoria = 0
        else:
            sonda.fechar()
            registrar("Cada desenho pode usar até %s de memória (mais que isso, ele é dado como "
                      "pesado demais); a triagem roda em prioridade baixa, então o computador "
                      "continua utilizável." % _gigas(memoria))

    def regravar():
        try:
            triagem_relatorio.gerar(saida)
        except Exception as erro:
            registrar("Aviso: não consegui regravar o relatório (%s)." % _primeira_linha(erro))

    copias = _agrupar_copias(desenhos)
    if copias:
        registrar("%s: mesmo conteúdo de outro desenho da mesma pasta, então o resultado do "
                  "primeiro vale para todos e elas não são analisadas de novo."
                  % textos.quantos(len(copias), "cópia idêntica", "cópias idênticas"))
    # o que ainda vai ser analisado de verdade (nem ja feito, nem copia): base da previsao
    fila = {d: _peso_do_desenho(d) for d in desenhos if d not in copias
            and (refazer or _resultado_gravado(saida, d, limite) is None)}
    peso_restante, peso_feito = sum(fila.values()), 0.0

    analisados = pulados = aproveitadas = 0
    gastos = 0.0
    if _manter_acordado(True):
        registrar("O Windows não vai dormir sozinho enquanto a triagem roda.")
    try:
        for n, caminho in enumerate(desenhos, 1):
            nome = os.path.relpath(caminho, pasta)
            if not refazer and _resultado_gravado(saida, caminho, limite) is not None:
                pulados += 1
                registrar("[%d/%d] %s: já analisado, pulei." % (n, len(desenhos), nome))
                continue
            original = copias.get(caminho)
            res_original = _resultado_gravado(saida, original) if original else None
            if res_original is not None:
                res = _resultado_da_copia(caminho, original, res_original)
                _gravar_json(caminho_do_resultado(saida, res["id"]), res)
                aproveitadas += 1
                registrar("[%d/%d] %s: cópia idêntica de %s, aproveitei o resultado."
                          % (n, len(desenhos), nome, os.path.relpath(original, pasta)))
                continue
            res = _executar_um(caminho, saida, limite, comando, memoria)
            analisados += 1
            gastos += res["segundos"]
            peso_restante -= fila.pop(caminho, 0)
            peso_feito += _peso_do_desenho(caminho)
            restante = gastos * peso_restante / peso_feito
            registrar(_linha_do_andamento(n, len(desenhos), nome, res, restante))
            if analisados % relatorio_a_cada == 0:
                regravar()
    finally:
        _manter_acordado(False)
        regravar()
    deste_lote = {identificador(c) for c in desenhos}
    resultados = [r for r in triagem_relatorio.carregar(saida) if r["id"] in deste_lote]
    return {"total": len(desenhos), "analisados": analisados, "pulados": pulados,
            "copias": aproveitadas,
            "por_gravidade": triagem_relatorio.resumir(resultados)["por_gravidade"],
            "relatorio": os.path.join(saida, triagem_relatorio.ARQUIVO_HTML),
            "pasta_de_saida": saida}
