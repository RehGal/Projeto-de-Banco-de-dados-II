"""Testes do Tópico 1 - Executor e filtro.

python test_topico1.py
"""
import os
import random
import subprocess
import sys

from analisador import analisa, Comparacao, Col, Lit, E, Ou, Nao, Seleciona
from executor import BancoDeDados
from operadores import VarreduraSequencial, Filtro, executa
from planejador import planeja

PASTA = os.path.dirname(os.path.abspath(__file__))


def limpa_arquivo(caminho):
    if os.path.exists(caminho):
        os.remove(caminho)


def roda_sql(arquivo_db, sql):
    r = subprocess.run(
        [sys.executable, os.path.join(PASTA, "minidb.py"), arquivo_db],
        input=sql, capture_output=True, text=True, encoding="utf-8", check=True)
    return r.stdout.splitlines()


def teste_1_parser_where():
    f = analisa("SELECT * FROM t WHERE a = 1 OR b > 2 AND NOT c <> 'x'").filtro
    # AND liga mais forte que OR, e NOT mais forte que AND
    assert f == Ou(Comparacao("=", Col("a"), Lit(1)),
                   E(Comparacao(">", Col("b"), Lit(2)),
                     Nao(Comparacao("<>", Col("c"), Lit("x"))))), f
    f = analisa("SELECT * FROM t WHERE (a = 1 OR b = 2) AND c != 3").filtro
    assert f == E(Ou(Comparacao("=", Col("a"), Lit(1)), Comparacao("=", Col("b"), Lit(2))),
                  Comparacao("<>", Col("c"), Lit(3))), f
    for op in ("<", "<=", ">", ">=", "=", "<>"):
        assert analisa(f"SELECT * FROM t WHERE a {op} -5").filtro.op == op
    assert analisa("SELECT a, b FROM t").colunas == ["a", "b"]
    for ruim in ("SELECT * FROM t WHERE", "SELECT * FROM t WHERE a", "SELECT * FROM t WHERE a = 1 AND",
                 "SELECT * FROM t WHERE (a = 1", "SELECT * FROM t WHERE a ! 1"):
        try:
            analisa(ruim)
            assert False, f"deveria falhar: {ruim}"
        except Exception as e:
            assert type(e).__name__ == "ErroSintaxe", (ruim, e)
    print("[OK] Teste 1 - Parser do WHERE (precedência de NOT, AND, OR e parênteses)")


def teste_2_modelo_iterador_e_preguicoso():
    db = "test_t1_iterador.db"
    limpa_arquivo(db)
    banco = BancoDeDados(db)
    banco.executa("CREATE TABLE t (a INT, b INT)")
    banco.executa("INSERT INTO t VALUES " + ", ".join(f"({i}, {i % 10})" for i in range(5000)))
    tabela = banco.catalogo.obtem("t")

    op = Filtro(VarreduraSequencial(banco.cache, tabela), tabela, analisa("SELECT * FROM t WHERE b = 3").filtro)
    op.abre()
    antes = banco.cache.acertos + banco.cache.faltas
    assert op.proximo() == [3, 3]
    assert op.proximo() == [13, 3]
    lidas = banco.cache.acertos + banco.cache.faltas - antes
    op.fecha()
    # Duas linhas saíram lendo só a descida até a primeira folha, não a tabela inteira.
    assert lidas <= 3, lidas

    todas = list(executa(op))                   # reabre e consome tudo
    assert len(todas) == 500 and all(l[1] == 3 for l in todas)
    assert op.filhos[0].linhas == 5000 and op.linhas == 500
    banco.fecha()
    limpa_arquivo(db)
    print("[OK] Teste 2 - Modelo iterador: abre/proximo/fecha devolvem uma linha por vez")


def _consultas_aleatorias(rng, n):
    ops = ["=", "<>", "<", "<=", ">", ">="]
    for _ in range(n):
        partes = []
        for _ in range(rng.randint(1, 3)):
            col = rng.choice(["id", "grupo", "nota", "nome"])
            if col == "nome":
                partes.append(f"nome {rng.choice(ops)} '{rng.choice('abcde')}'")
            else:
                partes.append(f"{col} {rng.choice(ops)} {rng.randint(-2, 60)}")
        liga = rng.choice([" AND ", " AND ", " OR "])
        yield "SELECT * FROM t WHERE " + liga.join(partes)


def _avalia_python(where, linha):
    id_, grupo, nota, nome = linha
    expr = (where.replace("<>", "!=").replace("=", "==").replace("<==", "<=")
            .replace(">==", ">=").replace("!==", "!=").replace(" AND ", " and ").replace(" OR ", " or "))
    return eval(expr, {}, {"id": id_, "grupo": grupo, "nota": nota, "nome": nome})


def teste_3_resultado_igual_com_e_sem_indice():
    rng = random.Random(42)
    linhas = [(i, rng.randint(0, 20), rng.randint(0, 50), rng.choice("abcde")) for i in range(1500)]
    valores = ", ".join(f"({a}, {b}, {c}, '{d}')" for a, b, c, d in linhas)
    sem, com = "test_t1_sem.db", "test_t1_com.db"
    for db in (sem, com):
        limpa_arquivo(db)
    b_sem, b_com = BancoDeDados(sem), BancoDeDados(com)
    for b in (b_sem, b_com):
        b.executa("CREATE TABLE t (id INT, grupo INT, nota INT, nome VARCHAR(5))")
        b.executa(f"INSERT INTO t VALUES {valores}")
    b_com.executa("CREATE INDEX idx_grupo ON t (grupo)")
    b_com.executa("CREATE INDEX idx_nota ON t (nota)")

    usou_indice = 0
    for sql in _consultas_aleatorias(rng, 300):
        where = sql.split(" WHERE ", 1)[1]
        esperado = sorted(f"{a}|{b}|{c}|{d}" for a, b, c, d in linhas if _avalia_python(where, (a, b, c, d)))
        r_sem, r_com = b_sem.executa(sql), b_com.executa(sql)
        assert sorted(r_sem[:-1]) == esperado, sql
        assert sorted(r_com[:-1]) == esperado, sql
        assert r_sem[-1] == r_com[-1]
        if any("VarreduraIndice" in l for l in b_com.executa("EXPLAIN " + sql)):
            usou_indice += 1
    assert usou_indice > 50, usou_indice
    b_sem.fecha()
    b_com.fecha()
    for db in (sem, com):
        limpa_arquivo(db)
    print(f"[OK] Teste 3 - 300 WHERE aleatórios: mesmo resultado com e sem índice ({usou_indice} usaram índice)")


def teste_4_indice_le_menos_paginas():
    db = "test_t1_paginas.db"
    limpa_arquivo(db)
    banco = BancoDeDados(db)
    banco.executa("CREATE TABLE t (id INT, grupo INT)")
    banco.executa("INSERT INTO t VALUES " + ", ".join(f"({i}, {i % 100})" for i in range(20000)))
    sql = "SELECT * FROM t WHERE id = 12345"
    seq = banco.executa("EXPLAIN ANALYZE " + sql)
    banco.executa("CREATE INDEX idx_id ON t (id)")
    idx = banco.executa("EXPLAIN ANALYZE " + sql)
    pag_seq = int(seq[-1].split(": ")[1])
    pag_idx = int(idx[-1].split(": ")[1])
    assert "VarreduraSequencial(t)" in seq[2] and "VarreduraIndice(t.idx_id: id = 12345)" in idx[1], (seq, idx)
    assert pag_idx * 20 < pag_seq, (pag_seq, pag_idx)
    assert banco.executa(sql) == ["12345|45", "(1 linha)"]
    banco.fecha()
    limpa_arquivo(db)
    print(f"[OK] Teste 4 - id = 12345 em 20000 linhas: {pag_seq} páginas sem índice, {pag_idx} com índice")


def teste_5_plano_faixa_e_filtro_restante():
    db = "test_t1_plano.db"
    limpa_arquivo(db)
    saida = roda_sql(db,
        "CREATE TABLE t (id INT, nota INT, nome VARCHAR(10));\n"
        "CREATE INDEX idx_nota ON t (nota);\n"
        "EXPLAIN SELECT nome FROM t WHERE nota >= 5 AND nota < 8 AND nome = 'ana';\n"
        "EXPLAIN SELECT * FROM t WHERE 5 < nota;\n"
        "EXPLAIN SELECT * FROM t WHERE nota = 5 OR id = 1;\n"
        "EXPLAIN SELECT * FROM t WHERE nota <> 5;\n"
        "EXPLAIN SELECT * FROM t;\n")
    assert saida == [
        "OK", "OK 0",
        "Projecao(nome)", "  Filtro(nome = 'ana')", "    VarreduraIndice(t.idx_nota: 5 <= nota < 8)",
        "Projecao(*)", "  VarreduraIndice(t.idx_nota: 5 < nota)",
        "Projecao(*)", "  Filtro((nota = 5 OR id = 1))", "    VarreduraSequencial(t)",
        "Projecao(*)", "  Filtro(nota <> 5)", "    VarreduraSequencial(t)",
        "Projecao(*)", "  VarreduraSequencial(t)",
    ], saida
    limpa_arquivo(db)
    print("[OK] Teste 5 - EXPLAIN: faixa no índice, filtro com o resto, OR e <> sem índice")


def teste_6_indice_persiste_e_e_mantido():
    db = "test_t1_persiste.db"
    limpa_arquivo(db)
    roda_sql(db, "CREATE TABLE t (id INT, grupo INT);\nINSERT INTO t VALUES (1, 10), (2, 20);\n"
                 "CREATE INDEX idx_grupo ON t (grupo);\n")
    roda_sql(db, "INSERT INTO t VALUES (3, 10), (4, 30);\n")               # outro processo
    saida = roda_sql(db, "EXPLAIN SELECT * FROM t WHERE grupo = 10;\nSELECT * FROM t WHERE grupo = 10;\n"
                         "SELECT id FROM t WHERE grupo > 15;\n")
    assert saida == ["Projecao(*)", "  VarreduraIndice(t.idx_grupo: grupo = 10)",
                     "1|10", "3|10", "(2 linhas)", "2", "4", "(2 linhas)"], saida
    limpa_arquivo(db)
    print("[OK] Teste 6 - Índice persiste no catálogo e é mantido pelos INSERT seguintes")


def teste_7_muitas_chaves_repetidas():
    db = "test_t1_repetidas.db"
    limpa_arquivo(db)
    banco = BancoDeDados(db)
    banco.executa("CREATE TABLE t (id INT, grupo INT)")
    banco.executa("CREATE INDEX idx_grupo ON t (grupo)")
    # 3 valores para 6000 linhas: cada valor ocupa várias folhas do índice
    banco.executa("INSERT INTO t VALUES " + ", ".join(f"({i}, {i % 3})" for i in range(6000)))
    for g in range(3):
        r = banco.executa(f"SELECT id FROM t WHERE grupo = {g}")
        assert r[-1] == "(2000 linhas)"
        assert [int(x) for x in r[:-1]] == list(range(g, 6000, 3))     # ordem de rowid entre iguais
    assert banco.executa("SELECT id FROM t WHERE grupo > 2") == ["(0 linhas)"]
    assert banco.executa("SELECT id FROM t WHERE grupo >= 1 AND grupo < 1") == ["(0 linhas)"]
    banco.fecha()
    limpa_arquivo(db)
    print("[OK] Teste 7 - Índice com 2000 repetições por chave espalhadas em várias folhas")


def teste_8_erros():
    db = "test_t1_erros.db"
    limpa_arquivo(db)
    saida = roda_sql(db,
        "CREATE TABLE t (id INT, nome VARCHAR(5));\n"
        "SELECT * FROM t WHERE id = 'a';\n"
        "SELECT * FROM t WHERE nome > 3;\n"
        "SELECT * FROM t WHERE zz < 1;\n"
        "SELECT zz FROM t;\n"
        "CREATE INDEX i ON t (nome);\n"
        "CREATE INDEX i ON t (zz);\n"
        "CREATE INDEX i ON nada (id);\n"
        "CREATE INDEX i ON t (id);\n"
        "CREATE INDEX i ON t (id);\n"
        "CREATE INDEX j ON t (id);\n")
    assert saida == [
        "OK",
        "ERRO: tipos incompatíveis em 'id = 'a'': INT e VARCHAR",
        "ERRO: tipos incompatíveis em 'nome > 3': VARCHAR e INT",
        "ERRO: coluna 'zz' não existe em 't'",
        "ERRO: coluna 'zz' não existe em 't'",
        "ERRO: índice só é suportado em coluna INT ('nome' é VARCHAR)",
        "ERRO: coluna 'zz' não existe em 't'",
        "ERRO: tabela 'nada' não existe",
        "OK 0",
        "ERRO: índice 'i' já existe",
        "ERRO: a coluna 'id' já tem o índice 'i'",
    ], saida
    limpa_arquivo(db)
    print("[OK] Teste 8 - Erros de tipo, coluna, tabela e índice repetido")


if __name__ == "__main__":
    teste_1_parser_where()
    teste_2_modelo_iterador_e_preguicoso()
    teste_3_resultado_igual_com_e_sem_indice()
    teste_4_indice_le_menos_paginas()
    teste_5_plano_faixa_e_filtro_restante()
    teste_6_indice_persiste_e_e_mantido()
    teste_7_muitas_chaves_repetidas()
    teste_8_erros()
    print("\nTodos os testes do Tópico 1 passaram com sucesso!")
