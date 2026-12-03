"""Tópico 1 - Planejador: escolhe entre varredura sequencial e varredura por índice.

Regra (sem custo; estimar custo seria o tópico 9):
1. Quebra o WHERE nas partes ligadas por AND do nível de cima.
2. Uma parte serve ao índice se for  coluna_indexada  op  inteiro  (ou  inteiro op coluna),
   com op em =, <, <=, >, >=. '<>' e partes dentro de OR ou NOT não servem.
3. Se alguma coluna indexada tiver parte que serve, usa VarreduraIndice nela
   (preferindo a coluna que tem '='). As partes da mesma coluna viram uma faixa só:
   id >= 10 AND id < 20  ->  10 <= id < 20.
4. O que sobrou do WHERE vira um Filtro em cima da varredura.
5. Sem índice que sirva: VarreduraSequencial + Filtro com o WHERE inteiro.
"""
from analisador import Col, Lit, Comparacao, E
from operadores import VarreduraSequencial, VarreduraIndice, Filtro, Projecao, compila

INVERTE = {"=": "=", "<": ">", "<=": ">=", ">": "<", ">=": "<="}


def planeja(cache, tabela, consulta):
    """Monta a árvore de operadores para um SELECT."""
    if consulta.filtro is not None:
        compila(consulta.filtro, tabela)          # confere colunas e tipos antes de tudo

    partes = _partes_and(consulta.filtro)
    candidatas = {}                               # coluna -> [(posição da parte, op, valor)]
    for pos, parte in enumerate(partes):
        uso = _serve_ao_indice(parte, tabela)
        if uso:
            coluna, op, valor = uso
            candidatas.setdefault(coluna, []).append((pos, op, valor))

    if candidatas:
        coluna = next((c for c, usos in candidatas.items() if any(op == "=" for _, op, _ in usos)),
                      next(iter(candidatas)))
        usos = candidatas[coluna]
        inicio, fim = _faixa([(op, v) for _, op, v in usos])
        raiz = VarreduraIndice(cache, tabela, tabela.indices[coluna], inicio, fim)
        usadas = {pos for pos, _, _ in usos}
        resto = [p for i, p in enumerate(partes) if i not in usadas]
    else:
        raiz = VarreduraSequencial(cache, tabela)
        resto = partes

    if resto:
        raiz = Filtro(raiz, tabela, _junta_and(resto))
    return Projecao(raiz, tabela, consulta.colunas)


def _partes_and(expr):
    if expr is None:
        return []
    if isinstance(expr, E):
        return _partes_and(expr.esq) + _partes_and(expr.dir)
    return [expr]


def _junta_and(partes):
    expr = partes[0]
    for p in partes[1:]:
        expr = E(expr, p)
    return expr


def _serve_ao_indice(parte, tabela):
    """Devolve (coluna, op, valor) se a parte pode virar faixa num índice, senão None."""
    if not isinstance(parte, Comparacao) or parte.op not in INVERTE:
        return None
    esq, dir_, op = parte.esq, parte.dir, parte.op
    if isinstance(esq, Lit) and isinstance(dir_, Col):     # 5 < id  vira  id > 5
        esq, dir_, op = dir_, esq, INVERTE[op]
    if (isinstance(esq, Col) and isinstance(dir_, Lit)
            and esq.nome in tabela.indices and isinstance(dir_.valor, int)):
        return esq.nome, op, dir_.valor
    return None


def _faixa(condicoes):
    """Junta as condições de uma coluna numa faixa (inicio, fim) para a VarreduraIndice."""
    inicio = fim = None                          # (valor, inclusivo)
    for op, v in condicoes:
        if op in ("=", ">", ">="):
            novo = (v, op != ">")
            if inicio is None or novo[0] > inicio[0] or (novo[0] == inicio[0] and not novo[1]):
                inicio = novo
        if op in ("=", "<", "<="):
            novo = (v, op != "<")
            if fim is None or novo[0] < fim[0] or (novo[0] == fim[0] and not novo[1]):
                fim = novo
    return inicio, fim
