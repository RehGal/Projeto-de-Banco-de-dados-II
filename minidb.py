"""Ponto de entrada do minidb.

Uso:
    python minidb.py dados.db < consultas.sql                      (CMD, Linux, macOS)
    Get-Content consultas.sql | python minidb.py dados.db          (PowerShell)
"""
import sys

from executor import BancoDeDados


def main():
    if len(sys.argv) != 2:
        print("uso: python minidb.py <arquivo.db>", file=sys.stderr)
        return 2
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    banco = BancoDeDados(sys.argv[1])
    try:
        for linha in sys.stdin:
            linha = linha.strip().lstrip("﻿")
            if not linha or linha.startswith("--"):
                continue
            for saida in banco.executa(linha):
                print(saida)
    finally:
        banco.fecha()
    return 0


if __name__ == "__main__":
    sys.exit(main())
