# -*- coding: utf-8 -*-
"""Arquivo que o PyInstaller empacota como TriagemGeo.exe (o mesmo programa, com console).

Abrindo sem nada, pergunta a pasta dos desenhos; arrastando uma pasta sobre o icone, analisa
essa pasta. O processo filho da triagem (um por desenho) chama este mesmo .exe com
"triagem-um", e quem trata isso e o __main__ do programa."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) > 1 and sys.argv[1] == "triagem-um":
        from conversor.__main__ import main
        sys.exit(main())
    from conversor.triagem_cli import main_do_exe
    sys.exit(main_do_exe())
