"""Ponto de entrada do minidb.

Uso:
    python minidb.py dados.db < consultas.sql                      (CMD, Linux, macOS)
    Get-Content consultas.sql | python minidb.py dados.db          (PowerShell)
    python minidb.py dados.db --eco < demo.sql                     (repete cada comando antes da saída)
"""
import sys

from executor import BancoDeDados


def main():
    args = sys.argv[1:]
    eco = "--eco" in args
    args = [a for a in args if a != "--eco"]
    if len(args) != 1:
        print("uso: python minidb.py <arquivo.db> [--eco]", file=sys.stderr)
        return 2
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    banco = BancoDeDados(args[0])
    try:
        for linha in sys.stdin:
            linha = linha.strip().lstrip("﻿")
            if not linha:
                continue
            if linha.startswith("--"):
                if eco:
                    print(linha)
                continue
            if eco:
                print(f"\nminidb> {linha}")
            for saida in banco.executa(linha):
                print(saida)
    finally:
        banco.fecha()
    return 0


if __name__ == "__main__":
    sys.exit(main())
