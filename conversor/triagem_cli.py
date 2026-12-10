# -*- coding: utf-8 -*-
"""
A triagem em lote pela linha de comando e pelo .exe de console (TriagemGeo.exe).

  conversor triagem <pasta> [--saida PASTA] [--limite SEGUNDOS] [--refazer] [--memoria GB]

O TriagemGeo.exe e o mesmo programa com janela de console: abrindo sem nada ele pergunta a
pasta (da para arrastar a pasta para dentro da janela) e espera uma tecla no fim, para a janela
nao fechar na cara de quem a abriu com dois cliques.
"""
import argparse
import os
import sys
import time

from . import textos, triagem


def _imprimir(texto, erro=False):
    """Escreve no console, se ha um (o .exe sem console nao tem) e sem quebrar por um acento
    que a pagina de codigo do Windows nao conhece."""
    fluxo = sys.stderr if erro else sys.stdout
    if fluxo is None:
        return
    try:
        print(texto, file=fluxo, flush=True)
    except UnicodeEncodeError:
        print(texto.encode("ascii", "replace").decode("ascii"), file=fluxo, flush=True)


def _montar_parser():
    ap = argparse.ArgumentParser(
        prog="conversor triagem",
        description="Olha todos os desenhos (.dwg e .dxf) de uma pasta e diz quais merecem "
                    "atenção. Os originais só são lidos, nunca alterados.")
    ap.add_argument("pasta", help="a pasta com os desenhos (as subpastas entram)")
    ap.add_argument("--saida", default=None,
                    help="onde guardar o relatório (padrão: a pasta '%s' dentro da analisada)"
                         % triagem.PASTA_DE_SAIDA)
    ap.add_argument("--limite", type=int, default=triagem.LIMITE_PADRAO,
                    help="segundos que um desenho pode levar antes de ser dado como travado "
                         "(padrão: %(default)s)")
    ap.add_argument("--refazer", action="store_true",
                    help="analisar de novo também o que já foi analisado")
    ap.add_argument("--memoria", type=float, default=None, metavar="GB",
                    help="o máximo de memória, em GB, que cada desenho pode usar; passando disso "
                         "ele é dado como pesado demais (padrão: 40%% da RAM, entre 1,5 e 6 GB; "
                         "0 = sem limite)")
    return ap


def main(argv=None):
    args = _montar_parser().parse_args(argv)
    saida = os.path.abspath(args.saida or os.path.join(os.path.abspath(args.pasta),
                                                       triagem.PASTA_DE_SAIDA))

    def registrar(texto):
        _imprimir(texto)
        if os.path.isdir(saida):          # a pasta só existe depois que a triagem começa de fato
            with open(os.path.join(saida, "triagem.log"), "a", encoding="utf-8") as registro:
                registro.write("%s %s\n" % (time.strftime("%H:%M:%S"), texto))

    try:
        if not os.path.isdir(args.pasta):
            raise triagem.ErroTriagem("A pasta '%s' não existe." % args.pasta)
        memoria = None if args.memoria is None else int(args.memoria * 1024 ** 3)
        resumo = triagem.rodar(args.pasta, saida, limite=args.limite, refazer=args.refazer,
                               registrar=registrar, memoria=memoria)
    except triagem.ErroTriagem as erro:
        _imprimir("ERRO: %s" % erro, erro=True)
        return 1
    except KeyboardInterrupt:
        _imprimir("Interrompido. O relatório do que já foi analisado está gravado; rode de novo "
                  "o mesmo comando para continuar de onde parou.")
        return 130
    g = resumo["por_gravidade"]
    copias = resumo.get("copias", 0)
    _imprimir("Pronto: %s, %s%s. Falharam %d, pedem atenção %d, sem alertas %d."
              % (textos.quantos(resumo["analisados"], "analisado", "analisados"),
                 textos.quantos(resumo["pulados"], "pulado", "pulados"),
                 ", " + textos.quantos(copias, "cópia idêntica aproveitada",
                                       "cópias idênticas aproveitadas") if copias else "",
                 g["falhou"], g["alerta"], g["sem_alertas"]))
    _imprimir("Relatório: %s" % resumo["relatorio"])
    return 0


def _perguntar(pedir, texto):
    """Le uma linha do teclado; sem teclado (a entrada fechou) ou com Ctrl+C, e como se a
    pessoa tivesse apertado so o Enter."""
    try:
        return pedir(texto)
    except (EOFError, KeyboardInterrupt):
        return ""


def main_do_exe(argv=None, pedir=input, interativo=None):
    """O ponto de entrada do TriagemGeo.exe. `pedir` le uma linha do teclado."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if interativo is None:
        interativo = sys.stdin is not None and sys.stdin.isatty()
    codigo = 0
    if not argv:
        _imprimir("TriagemGeo: olha muitos desenhos de uma vez e diz quais merecem atenção.")
        _imprimir("Os desenhos originais só são lidos, nunca alterados.")
        _imprimir("")
        resposta = _perguntar(pedir, "Arraste a pasta dos desenhos para esta janela e aperte Enter: ")
        pasta = resposta.strip().strip('"').strip()
        if pasta:
            argv = [pasta]
        else:
            _imprimir("Nenhuma pasta informada. Nada foi feito.")
            codigo = 1
    if argv:
        codigo = main(argv)
    if interativo:
        _perguntar(pedir, "Aperte Enter para fechar esta janela.")
    return codigo
