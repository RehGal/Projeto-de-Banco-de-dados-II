"""Gera o SQL da tabela usada na demonstração do Tópico 1.

python gera_dados_demo.py | python minidb.py demo.db
"""
import random
import sys

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
rng = random.Random(2026)
nomes = ["Ana", "Bia", "Caio", "Duda", "Enzo", "Gabi", "Hugo", "Iara", "Joao", "Kaique", "Leo", "Renata"]

print("CREATE TABLE aluno (id INT, matricula INT, nota INT, nome VARCHAR(20));")
for inicio in range(0, N, 1000):
    tuplas = ", ".join(
        f"({i}, {20260000 + i}, {rng.randint(0, 10)}, '{rng.choice(nomes)}')"
        for i in range(inicio + 1, min(inicio + 1000, N) + 1))
    print(f"INSERT INTO aluno VALUES {tuplas};")
