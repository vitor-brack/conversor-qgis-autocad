# -*- coding: utf-8 -*-
"""A _ordem_das_linhas como era ANTES de ser consertada, copiada sem mudar nada (menos o nome).

Serve de referencia nos testes: a versao nova tem de dar a mesma ordem. NAO use no programa: esta
guarda todos os pares comparados num conjunto e, num desenho com muitas linhas na mesma celula da
grade, passa de 40 GB de memoria."""
import math

from conversor.convert import CAMPO_COR, _nome_grupo


def ordem_de_referencia(grupos, posicoes, limite=2000000):
    """Ordem das camadas de linha no QGIS: {chave do grupo: posicao, 0 = por cima}.

    No QGIS cada camada do AutoCAD vira uma camada, e a de cima no painel
    cobre as de baixo; no AutoCAD cobre quem e desenhado depois. Quando duas
    linhas de cores diferentes passam uma por cima da outra, isso decide a
    cor que se ve: no Desm_Ext.Condominio o contorno dos lotes existe em roxo
    na camada "0" e em verde na "terreno", desenhada depois. O AutoCAD mostra
    verde; o QGIS, com as camadas em ordem alfabetica, mostrava roxo (e uma
    linha azul virava roxa do mesmo jeito).

    Cada trecho em que duas camadas se sobrepoem com cores diferentes vale um
    voto, do tamanho do trecho, para a que o AutoCAD desenha por cima; as
    camadas seguem os votos (o mais forte decide quando eles se contradizem).
    Camada que nao disputa trecho nenhum fica na ordem alfabetica.
    """
    import heapq

    chaves = sorted((c for c in grupos if c[2] == "LineString"), key=_nome_grupo)
    padrao = {c: i for i, c in enumerate(chaves)}
    if len(chaves) < 2:
        return padrao
    trechos = []          # (grupo, cor, posicao no desenho, x1, y1, x2, y2)
    for g, chave in enumerate(chaves):
        for f in grupos[chave]:
            cor = f["properties"].get(CAMPO_COR)
            pos = posicoes.get(id(f), 0)
            geom = f["geometry"]
            partes = ([geom["coordinates"]] if geom["type"] == "LineString"
                      else geom["coordinates"])
            for parte in partes:
                for a, b in zip(parte, parte[1:]):
                    if a[0] != b[0] or a[1] != b[1]:
                        trechos.append((g, cor, pos, a[0], a[1], b[0], b[1]))
    if len(trechos) > limite:
        return padrao                          # desenho enorme: fica como estava
    xs = [t[3] for t in trechos] + [t[5] for t in trechos]
    ys = [t[4] for t in trechos] + [t[6] for t in trechos]
    diagonal = math.hypot(max(xs) - min(xs), max(ys) - min(ys)) or 1.0
    tol = max(diagonal * 2e-5, 1e-9)           # duas linhas "juntas"
    lado = max(diagonal / 512.0, tol * 20)     # celulas da grade de busca
    x0, y0 = min(xs), min(ys)

    celulas = {}
    for i, (_g, _c, _p, ax, ay, bx, by) in enumerate(trechos):
        for cx in range(int((min(ax, bx) - tol - x0) // lado), int((max(ax, bx) + tol - x0) // lado) + 1):
            for cy in range(int((min(ay, by) - tol - y0) // lado),
                            int((max(ay, by) + tol - y0) // lado) + 1):
                celulas.setdefault((cx, cy), []).append(i)

    votos = {}
    vistos = set()
    for indices in celulas.values():
        if len(indices) < 2:
            continue
        for n, i in enumerate(indices):
            gi, ci, pi, ax, ay, bx, by = trechos[i]
            comp = math.hypot(bx - ax, by - ay)
            ux, uy = (bx - ax) / comp, (by - ay) / comp
            for j in indices[n + 1:]:
                gj, cj, pj, cx_, cy_, dx_, dy_ = trechos[j]
                if gi == gj or ci == cj or pi == pj or (i, j) in vistos:
                    continue
                vistos.add((i, j))
                # as duas pontas do outro trecho em cima da reta deste?
                d1 = abs(-(cx_ - ax) * uy + (cy_ - ay) * ux)
                d2 = abs(-(dx_ - ax) * uy + (dy_ - ay) * ux)
                if d1 > tol or d2 > tol:
                    continue
                t1 = (cx_ - ax) * ux + (cy_ - ay) * uy
                t2 = (dx_ - ax) * ux + (dy_ - ay) * uy
                junto = min(comp, max(t1, t2)) - max(0.0, min(t1, t2))
                if junto > tol:
                    cima, baixo = (gi, gj) if pi > pj else (gj, gi)
                    votos[(cima, baixo)] = votos.get((cima, baixo), 0.0) + junto

    # saldo de cada par; os mais fortes entram primeiro, sem criar ciclo
    acima = {g: set() for g in range(len(chaves))}

    def alcanca(origem, destino):
        pilha, visto = [origem], {origem}
        while pilha:
            g = pilha.pop()
            if g == destino:
                return True
            for h in acima[g] - visto:
                visto.add(h)
                pilha.append(h)
        return False

    saldos = sorted(((w - votos.get((b, a), 0.0), a, b) for (a, b), w in votos.items()),
                    reverse=True)
    for saldo, a, b in saldos:
        if saldo > 0 and not alcanca(b, a):
            acima[a].add(b)
    entrada = {g: 0 for g in acima}
    for g in acima:
        for h in acima[g]:
            entrada[h] += 1
    fila = [g for g in acima if entrada[g] == 0]
    heapq.heapify(fila)
    ordem = []
    while fila:
        g = heapq.heappop(fila)
        ordem.append(g)
        for h in acima[g]:
            entrada[h] -= 1
            if entrada[h] == 0:
                heapq.heappush(fila, h)
    return {chaves[g]: i for i, g in enumerate(ordem)}
