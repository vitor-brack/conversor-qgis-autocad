# -*- coding: utf-8 -*-
"""
Relatorio da triagem em lote: junta os .json de resultados numa pagina HTML (miniaturas, o que
foi achado, filtro) e numa planilha CSV. Os piores desenhos vem primeiro.

A pagina e um arquivo so, sem nada de fora (CSS e JavaScript dentro dela, miniaturas ao lado,
na pasta "miniaturas"): abre com dois cliques, offline, e a pasta pode ser copiada inteira.
"""
import csv
import glob
import html
import json
import os
import time

from . import textos, triagem

ARQUIVO_HTML = "relatorio.html"
ARQUIVO_CSV = "relatorio.csv"
ARQUIVO_ANDAMENTO = "triagem.json"
GRAVIDADES = ("falhou", "alerta", "sem_alertas")
ROTULO_DA_GRAVIDADE = {"falhou": "Falhou", "alerta": "Atenção", "sem_alertas": "Sem alertas"}
EXEMPLOS = 3


# ---------------------------------------------------------------------------
# Os dados
# ---------------------------------------------------------------------------

def gravar_andamento(pasta_saida, pasta, total):
    """Anota o que a triagem esta fazendo (pasta analisada e quantos desenhos ha), para o
    relatorio dizer 'em andamento' e mostrar os caminhos a partir da pasta."""
    triagem._gravar_json(os.path.join(pasta_saida, ARQUIVO_ANDAMENTO),
                         {"pasta": pasta, "total": total})


def carregar_andamento(pasta_saida):
    try:
        with open(os.path.join(pasta_saida, ARQUIVO_ANDAMENTO), encoding="utf-8") as f:
            dados = json.load(f)
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def carregar(pasta_saida):
    """Os resultados gravados, do mais suspeito para o menos. O que esta pela metade (um .tmp,
    um .json estragado) e ignorado: a triagem refaz esse desenho."""
    achados = []
    for caminho in glob.glob(os.path.join(pasta_saida, "resultados", "*.json")):
        try:
            with open(caminho, encoding="utf-8") as f:
                res = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(res, dict) and "id" in res and "nome" in res:
            achados.append(res)
    return sorted(achados, key=lambda r: (-r.get("pontos", 0), r["nome"].lower()))


def resumir(resultados):
    """Os totais: desenhos, por gravidade e por motivo (os mais graves primeiro)."""
    por_gravidade = {g: 0 for g in GRAVIDADES}
    por_motivo = {}
    for res in resultados:
        por_gravidade[res.get("gravidade", "sem_alertas")] += 1
        for m in res.get("motivos", ()):
            item = por_motivo.setdefault(m["codigo"], {
                "codigo": m["codigo"], "rotulo": triagem.ROTULO[m["codigo"]],
                "arquivos": 0, "exemplos": []})
            item["arquivos"] += 1
            if len(item["exemplos"]) < EXEMPLOS:
                item["exemplos"].append(res["nome"])
    ordem = sorted(por_motivo.values(),
                   key=lambda i: (-triagem.PESO[i["codigo"]], -i["arquivos"]))
    return {"total": len(resultados), "por_gravidade": por_gravidade, "por_motivo": ordem,
            "segundos": round(sum(r.get("segundos") or 0 for r in resultados), 1)}


def _decimal(valor):
    return ("%.1f" % valor).replace(".", ",")


def _megas(tamanho):
    return _decimal((tamanho or 0) / 1048576.0)


def _milhar(n):
    return "{:,}".format(n).replace(",", ".")


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------

def _gravar_csv(destino, resultados):
    # utf-8 com BOM e ponto e virgula: e assim que o Excel em portugues abre sem pedir nada
    with open(destino, "w", encoding="utf-8-sig", newline="") as f:
        saida = csv.writer(f, delimiter=";")
        saida.writerow(["Arquivo", "Situação", "Pontos", "Motivos", "Feições", "Camadas",
                        "Tamanho (MB)", "Segundos", "Cópia de", "Miniatura", "Caminho completo"])
        for r in resultados:
            saida.writerow([
                r["nome"], ROTULO_DA_GRAVIDADE[r.get("gravidade", "sem_alertas")],
                r.get("pontos", 0), " | ".join(m["texto"] for m in r.get("motivos", ())),
                "" if r.get("feicoes") is None else r["feicoes"],
                "" if r.get("camadas") is None else r["camadas"],
                _megas(r.get("tamanho")), _decimal(r.get("segundos") or 0),
                os.path.basename(r.get("copia_de") or ""),
                r.get("miniatura") or "", r.get("caminho", "")])


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

_CSS = """
:root{--fundo:#f5f6f8;--cartao:#fff;--texto:#1c2430;--suave:#566170;--linha:#dde1e7;
--foco:#1d4ed8;--falhou-fundo:#fdeaea;--falhou-texto:#9a1b1b;--alerta-fundo:#fff2d6;
--alerta-texto:#774400;--ok-fundo:#e4f3e8;--ok-texto:#1b6431}
*{box-sizing:border-box}
body{margin:0;background:var(--fundo);color:var(--texto);
font:16px/1.5 "Segoe UI",system-ui,-apple-system,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:1.6rem;margin:0 0 4px}h2{font-size:1.1rem;margin:32px 0 12px}
.sub{color:var(--suave);margin:0 0 20px;overflow-wrap:anywhere}
.banner{background:var(--alerta-fundo);color:var(--alerta-texto);border-radius:8px;
padding:10px 14px;margin:0 0 20px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;
list-style:none;padding:0;margin:0}
.stats li{background:var(--cartao);border:1px solid var(--linha);border-radius:10px;
padding:12px 14px}
.stats b{display:block;font-size:1.5rem;line-height:1.2}
.chips{display:flex;flex-wrap:wrap;gap:8px;list-style:none;padding:0;margin:0}
.chip{font:inherit;color:var(--texto);background:var(--cartao);border:1px solid var(--linha);
border-radius:999px;padding:6px 14px;min-height:44px;cursor:pointer;text-align:left}
.chip:hover{border-color:var(--suave)}
.chip[aria-pressed=true]{background:var(--texto);color:#fff;border-color:var(--texto)}
.filters{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;margin:0 0 12px}
.filters label{display:flex;flex-direction:column;gap:4px;font-size:.9rem;color:var(--suave)}
.filters input,.filters select,.btn{font:inherit;min-height:44px;border:1px solid var(--linha);
border-radius:8px;padding:6px 10px;background:var(--cartao);color:var(--texto)}
.filters input{min-width:240px}
.btn{cursor:pointer}
:focus-visible{outline:3px solid var(--foco);outline-offset:2px}
.count{color:var(--suave);margin:0 0 12px}
.list{list-style:none;padding:0;margin:0;display:grid;gap:12px}
.item{background:var(--cartao);border:1px solid var(--linha);border-radius:12px;padding:12px;
display:grid;grid-template-columns:240px 1fr;gap:16px;content-visibility:auto;
contain-intrinsic-size:auto 180px}
.item[hidden]{display:none}
.thumb{display:block;width:240px;aspect-ratio:3/2;background:#fff;border:1px solid var(--linha);
border-radius:8px;overflow:hidden}
.thumb img{display:block;width:100%;height:100%;object-fit:contain}
.thumb.empty{display:flex;align-items:center;justify-content:center;color:var(--suave);
font-size:.9rem;background:var(--fundo)}
.name{margin:0;font-size:1.05rem;overflow-wrap:anywhere}
.path{margin:0 0 8px;color:var(--suave);font-size:.9rem;overflow-wrap:anywhere}
.badge{display:inline-block;border-radius:6px;padding:2px 10px;font-weight:600;font-size:.9rem}
.g-falhou .badge{background:var(--falhou-fundo);color:var(--falhou-texto)}
.g-alerta .badge{background:var(--alerta-fundo);color:var(--alerta-texto)}
.g-sem_alertas .badge{background:var(--ok-fundo);color:var(--ok-texto)}
.pts{color:var(--suave);margin-left:8px;font-size:.9rem}
.why{margin:8px 0;padding-left:20px}.why li{margin:2px 0;overflow-wrap:anywhere}
.none{color:var(--suave);margin:8px 0}
.meta{display:flex;flex-wrap:wrap;gap:4px 20px;margin:8px 0 0;color:var(--suave);font-size:.9rem}
.meta div{display:flex;gap:6px}.meta dt{margin:0}.meta dd{margin:0;color:var(--texto)}
.state{background:var(--cartao);border:1px dashed var(--linha);border-radius:12px;
padding:24px;text-align:center}
.state[hidden]{display:none}
@media(max-width:720px){.item{grid-template-columns:1fr}.thumb{width:100%}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;scroll-behavior:auto!important}}
"""

_JS = """
(function () {
  var itens = Array.prototype.slice.call(document.querySelectorAll('.item'));
  var busca = document.getElementById('busca');
  var gravidade = document.getElementById('gravidade');
  var motivo = document.getElementById('motivo');
  var contagem = document.getElementById('contagem');
  var semResultado = document.getElementById('sem-resultado');
  var chips = Array.prototype.slice.call(document.querySelectorAll('.chip'));
  function filtrar() {
    var q = busca.value.trim().toLowerCase(), g = gravidade.value, m = motivo.value, n = 0;
    itens.forEach(function (li) {
      var certo = (!q || li.dataset.busca.indexOf(q) >= 0) &&
                  (!g || li.dataset.gravidade === g) &&
                  (!m || (' ' + li.dataset.motivos + ' ').indexOf(' ' + m + ' ') >= 0);
      li.hidden = !certo;
      if (certo) { n++; }
    });
    contagem.textContent = 'Mostrando ' + n + ' de ' + itens.length +
                           (itens.length === 1 ? ' desenho' : ' desenhos');
    semResultado.hidden = n !== 0 || itens.length === 0;
    chips.forEach(function (c) { c.setAttribute('aria-pressed', String(c.dataset.motivo === m)); });
  }
  function limpar() { busca.value = ''; gravidade.value = ''; motivo.value = ''; filtrar(); }
  busca.addEventListener('input', filtrar);
  gravidade.addEventListener('change', filtrar);
  motivo.addEventListener('change', filtrar);
  chips.forEach(function (c) {
    c.addEventListener('click', function () {
      motivo.value = motivo.value === c.dataset.motivo ? '' : c.dataset.motivo;
      filtrar();
    });
  });
  Array.prototype.forEach.call(document.querySelectorAll('[data-limpar]'),
    function (b) { b.addEventListener('click', limpar); });
  filtrar();
})();
"""


def _e(texto):
    return html.escape(str(texto), quote=True)


def _caminho_relativo(res, pasta):
    """A pasta do desenho, a partir da pasta analisada (se ela e conhecida)."""
    pasta_do_arquivo = os.path.dirname(res.get("caminho", ""))
    if pasta:
        try:
            relativa = os.path.relpath(pasta_do_arquivo, pasta)
        except ValueError:
            return pasta_do_arquivo
        return "" if relativa == "." else relativa
    return pasta_do_arquivo


def _item(res, pasta):
    gravidade = res.get("gravidade", "sem_alertas")
    motivos = res.get("motivos", [])
    codigos = " ".join(m["codigo"] for m in motivos)
    busca = ("%s %s" % (res["nome"], _caminho_relativo(res, pasta))).lower()
    if res.get("miniatura"):
        miniatura = ('<a class="thumb" href="%s" target="_blank" rel="noopener">'
                     '<img src="%s" width="%d" height="%d" loading="lazy" '
                     'alt="Miniatura do desenho %s"></a>'
                     % (_e(res["miniatura"]), _e(res["miniatura"]), triagem.MINIATURA[0],
                        triagem.MINIATURA[1], _e(res["nome"])))
    else:
        miniatura = '<div class="thumb empty">sem miniatura</div>'
    if motivos:
        porque = '<ul class="why">%s</ul>' % "".join("<li>%s</li>" % _e(m["texto"]) for m in motivos)
    else:
        porque = '<p class="none">Nada que a triagem saiba medir.</p>'
    meta = []
    if res.get("feicoes") is not None:
        meta.append(("Feições", _milhar(res["feicoes"])))
    if res.get("camadas") is not None:
        meta.append(("Camadas", _milhar(res["camadas"])))
    meta.append(("Tamanho", "%s MB" % _megas(res.get("tamanho"))))
    if res.get("copia_de"):
        meta.append(("Cópia idêntica de", os.path.basename(res["copia_de"])))
    else:
        meta.append(("Tempo", "%s s" % _decimal(res.get("segundos") or 0)))
    return (
        '<li class="item g-%s" data-gravidade="%s" data-motivos="%s" data-busca="%s">%s'
        '<div><h3 class="name">%s</h3><p class="path">%s</p>'
        '<p><span class="badge">%s</span><span class="pts">%s</span></p>%s'
        '<dl class="meta">%s</dl></div></li>'
        % (gravidade, gravidade, _e(codigos), _e(busca), miniatura, _e(res["nome"]),
           _e(_caminho_relativo(res, pasta)), ROTULO_DA_GRAVIDADE[gravidade],
           textos.quantos(res.get("pontos", 0), "ponto", "pontos"), porque,
           "".join("<div><dt>%s</dt><dd>%s</dd></div>" % (_e(k), _e(v)) for k, v in meta)))


def _pagina(resultados, resumo, andamento):
    pasta = andamento.get("pasta")
    total = andamento.get("total") or 0
    gravidades = resumo["por_gravidade"]
    topo = ['<h1>Triagem de desenhos</h1>',
            '<p class="sub">%s Relatório de %s.</p>'
            % (("Pasta analisada: %s." % _e(pasta)) if pasta else "", time.strftime("%d/%m/%Y %H:%M"))]
    if total > len(resultados):
        topo.append('<p class="banner" role="status">Triagem em andamento: %d de %d desenhos '
                    'analisados. O arquivo é regravado de tempos em tempos: abra de novo '
                    'a página para ver o que já saiu.</p>'
                    % (len(resultados), total))
    if not resultados:
        corpo = ('<section class="state"><h2>Nenhum desenho analisado ainda</h2>'
                 '<p>Rode a triagem sobre uma pasta com desenhos (.dwg ou .dxf). Este relatório '
                 'se preenche à medida que cada desenho é analisado.</p></section>')
        return _documento("".join(topo) + corpo, com_filtro=False)

    estatisticas = (
        '<ul class="stats"><li><b>%s</b>analisados</li><li><b>%d</b>falharam</li>'
        '<li><b>%d</b>pedem atenção</li><li><b>%d</b>sem alertas</li></ul>'
        % (textos.quantos(resumo["total"], "desenho", "desenhos"), gravidades["falhou"],
           gravidades["alerta"], gravidades["sem_alertas"]))
    if resumo["por_motivo"]:
        chips = "".join(
            '<li><button type="button" class="chip" data-motivo="%s" aria-pressed="false" '
            'title="Por exemplo: %s">%s: <b>%s</b></button></li>'
            % (m["codigo"], _e(", ".join(m["exemplos"])), _e(m["rotulo"]),
               textos.quantos(m["arquivos"], "desenho", "desenhos"))
            for m in resumo["por_motivo"])
        problemas = ('<h2>O que mais aparece</h2><ul class="chips">%s</ul>' % chips)
    else:
        problemas = '<h2>O que mais aparece</h2><p class="none">Nenhum problema encontrado.</p>'
    opcoes = "".join('<option value="%s">%s</option>' % (m["codigo"], _e(m["rotulo"]))
                     for m in resumo["por_motivo"])
    filtros = (
        '<h2>Desenhos</h2><div class="filters">'
        '<label>Procurar pelo nome<input id="busca" type="search" autocomplete="off"></label>'
        '<label>Situação<select id="gravidade"><option value="">Todas</option>'
        '<option value="falhou">Falhou</option><option value="alerta">Atenção</option>'
        '<option value="sem_alertas">Sem alertas</option></select></label>'
        '<label>Problema<select id="motivo"><option value="">Todos</option>%s</select></label>'
        '<button type="button" class="btn" data-limpar>Limpar filtros</button></div>'
        '<p class="count" id="contagem" role="status" aria-live="polite"></p>' % opcoes)
    lista = '<ol class="list">%s</ol>' % "".join(_item(r, pasta) for r in resultados)
    vazio = ('<section class="state" id="sem-resultado" hidden><h2>Nenhum desenho com esses '
             'filtros</h2><p>Tente outro nome ou outro problema.</p>'
             '<button type="button" class="btn" data-limpar>Limpar filtros</button></section>')
    return _documento("".join(topo) + estatisticas + problemas + filtros + lista + vazio,
                      com_filtro=True)


def _documento(corpo, com_filtro):
    return ('<!DOCTYPE html>\n<html lang="pt-BR"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>Triagem de desenhos</title><style>%s</style></head><body><main>%s</main>%s'
            '</body></html>\n' % (_CSS, corpo, ("<script>%s</script>" % _JS) if com_filtro else ""))


# ---------------------------------------------------------------------------

def gerar(pasta_saida):
    """Escreve o relatorio.html e o relatorio.csv em `pasta_saida` com tudo o que a triagem ja
    analisou. Devolve (caminho do html, caminho do csv)."""
    resultados = carregar(pasta_saida)
    resumo = resumir(resultados)
    andamento = carregar_andamento(pasta_saida)
    destino_html = os.path.join(pasta_saida, ARQUIVO_HTML)
    destino_csv = os.path.join(pasta_saida, ARQUIVO_CSV)
    os.makedirs(pasta_saida, exist_ok=True)
    with open(destino_html, "w", encoding="utf-8", newline="\n") as f:
        f.write(_pagina(resultados, resumo, andamento))
    _gravar_csv(destino_csv, resultados)
    return destino_html, destino_csv
