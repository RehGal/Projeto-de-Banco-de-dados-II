import os
import subprocess
import sys

from tokenizador import ErroSintaxe, tokeniza
from analisador import CriaTabela, DefColuna, Insere, Seleciona, Comparacao, Col, Lit, analisa

PASTA = os.path.dirname(os.path.abspath(__file__))


def limpa_arquivo(caminho):
    if os.path.exists(caminho):
        os.remove(caminho)


def roda_sql(arquivo_db, sql):
    r = subprocess.run(
        [sys.executable, os.path.join(PASTA, "minidb.py"), arquivo_db],
        input=sql, capture_output=True, text=True, encoding="utf-8", check=True)
    return r.stdout.splitlines()


def teste_1_tokenizador():
    toks = tokeniza("INSERT INTO Aluno VALUES (1, -20, 'Ana''s');")
    assert [(t.tipo, t.valor) for t in toks] == [
        ("PALAVRA", "INSERT"), ("PALAVRA", "INTO"), ("IDENT", "aluno"),
        ("PALAVRA", "VALUES"), ("SIMBOLO", "("), ("INTEIRO", 1), ("SIMBOLO", ","),
        ("INTEIRO", -20), ("SIMBOLO", ","), ("TEXTO", "Ana's"), ("SIMBOLO", ")"),
        ("SIMBOLO", ";"), ("FIM", None)]
    assert tokeniza("select")[0].valor == "SELECT"
    for ruim in ("'abc", "SELECT # FROM t"):
        try:
            tokeniza(ruim)
            assert False, f"deveria falhar: {ruim}"
        except ErroSintaxe:
            pass
    print("[OK] Teste 1 - Tokenizador (palavras-chave, identificadores, números, textos, erros)")


def teste_2_parser():
    assert analisa("CREATE TABLE aluno (id INT, nome VARCHAR(20));") == CriaTabela(
        "aluno", [DefColuna("id", "INT", 8), DefColuna("nome", "VARCHAR", 20)])
    assert analisa("INSERT INTO t VALUES (1, 2), (3, 4)") == Insere("t", [[1, 2], [3, 4]])
    assert analisa("SELECT * FROM t;") == Seleciona("t")
    assert analisa("SELECT * FROM t WHERE id = 1") == Seleciona("t", Comparacao("=", Col("id"), Lit(1)))
    for ruim in ("CREATE TABLE t ()", "INSERT INTO t (1)", "SELECT FROM t",
                 "SELECT * FROM t extra", "DROP TABLE t", "CREATE TABLE t (a FLOAT)"):
        try:
            analisa(ruim)
            assert False, f"deveria falhar: {ruim}"
        except ErroSintaxe:
            pass
    print("[OK] Teste 2 - Parser de CREATE TABLE, INSERT e SELECT (e erros de sintaxe)")


def teste_3_exemplo_do_enunciado():
    db = "test_m4_exemplo.db"
    limpa_arquivo(db)
    saida = roda_sql(db,
        "CREATE TABLE aluno (id INT, matricula INT);\n"
        "INSERT INTO aluno VALUES (1, 20260001);\n"
        "SELECT * FROM aluno WHERE id = 1;\n")
    assert saida == ["OK", "OK 1", "1|20260001", "(1 linha)"], saida
    limpa_arquivo(db)
    print("[OK] Teste 3 - Exemplo do enunciado de ponta a ponta")


def teste_4_select_estrela():
    db = "test_m4_select.db"
    limpa_arquivo(db)
    saida = roda_sql(db,
        "CREATE TABLE t (a INT, nome VARCHAR(10));\n"
        "SELECT * FROM t;\n"
        "INSERT INTO t VALUES (1, 'ana'), (2, 'bia');\n"
        "SELECT * FROM t;\n")
    assert saida == ["OK", "(0 linhas)", "OK 2", "1|ana", "2|bia", "(2 linhas)"], saida
    limpa_arquivo(db)
    print("[OK] Teste 4 - SELECT * com tabela vazia e com várias linhas")


def teste_5_catalogo_em_disco():
    db = "test_m4_catalogo.db"
    limpa_arquivo(db)
    roda_sql(db, "CREATE TABLE t (a INT);\nINSERT INTO t VALUES (10);\n")
    roda_sql(db, "INSERT INTO t VALUES (20);\n")          # novo processo
    assert roda_sql(db, "SELECT * FROM t;\n") == ["10", "20", "(2 linhas)"]
    assert roda_sql(db, "CREATE TABLE t (b INT);\n") == ["ERRO: tabela 't' já existe"]
    limpa_arquivo(db)
    print("[OK] Teste 5 - Catálogo persiste em disco entre execuções")


def teste_6_muitas_linhas():
    db = "test_m4_muitas.db"
    limpa_arquivo(db)
    n = 3000
    tuplas = ", ".join(f"({i}, {i * 2})" for i in range(n))
    saida = roda_sql(db, f"CREATE TABLE t (a INT, b INT);\nINSERT INTO t VALUES {tuplas};\nSELECT * FROM t;\n")
    assert saida[1] == f"OK {n}"
    assert saida[-1] == f"({n} linhas)"
    assert saida[2:-1] == [f"{i}|{i * 2}" for i in range(n)]
    limpa_arquivo(db)
    print(f"[OK] Teste 6 - {n} linhas (divisões na árvore B+) lidas em ordem de inserção")


def teste_7_erros_semanticos():
    db = "test_m4_erros.db"
    limpa_arquivo(db)
    saida = roda_sql(db,
        "SELECT * FROM nada;\n"
        "CREATE TABLE t (a INT, s VARCHAR(3));\n"
        "INSERT INTO t VALUES (1);\n"
        "INSERT INTO t VALUES ('x', 'y');\n"
        "INSERT INTO t VALUES (1, 'longo');\n"
        "SELECT * FROM t WHERE zz = 1;\n"
        "SELECT * FROM t;\n")
    assert saida == [
        "ERRO: tabela 'nada' não existe",
        "OK",
        "ERRO: 't' tem 2 colunas, mas foram dados 1 valores",
        "ERRO: coluna 'a' espera INT, recebeu 'x'",
        "ERRO: valor grande demais para 's' (VARCHAR(3))",
        "ERRO: coluna 'zz' não existe em 't'",
        "(0 linhas)",
    ], saida
    limpa_arquivo(db)
    print("[OK] Teste 7 - Erros de tabela, coluna, tipo e tamanho")


if __name__ == "__main__":
    teste_1_tokenizador()
    teste_2_parser()
    teste_3_exemplo_do_enunciado()
    teste_4_select_estrela()
    teste_5_catalogo_em_disco()
    teste_6_muitas_linhas()
    teste_7_erros_semanticos()
    print("\nTodos os testes do M4 passaram com sucesso!")
