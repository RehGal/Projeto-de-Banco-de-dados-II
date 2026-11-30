"""Tópico 1 - Operadores do executor no modelo iterador (Volcano).

Todo operador tem a mesma interface:
    abre()     prepara o operador (e abre os filhos)
    proximo()  devolve a próxima linha (lista de valores) ou None quando acabou
    fecha()    libera o operador (e fecha os filhos)

A consulta vira uma árvore de operadores. Quem está no topo pede uma linha por vez
ao filho, que pede ao filho dele, até chegar numa varredura que lê a árvore B+.
Nenhum operador monta a lista inteira de linhas em memória: cada linha sobe
assim que fica pronta, e a varredura só carrega a próxima folha quando precisa.

    Projecao  ──proximo()──►  Filtro  ──proximo()──►  VarreduraSequencial / VarreduraIndice
                                                          └─► ArvoreBMais ─► CachePaginas
"""
import operator
import struct

from arvore_bmais import ArvoreBMais
from analisador import Col, Comparacao, E, Ou, Nao
from catalogo import ErroCatalogo

INT64 = struct.Struct("<q")
MENOR_INT, MAIOR_INT = -2**63, 2**63 - 1

COMPARA = {
    "=": operator.eq, "<>": operator.ne,
    "<": operator.lt, "<=": operator.le,
    ">": operator.gt, ">=": operator.ge,
}


class Operador:
    """Base: guarda os filhos e conta quantas linhas o operador já devolveu."""

    def __init__(self, *filhos):
        self.filhos = list(filhos)
        self.linhas = 0

    def abre(self):
        self.linhas = 0
        for f in self.filhos:
            f.abre()

    def proximo(self):
        raise NotImplementedError

    def fecha(self):
        for f in self.filhos:
            f.fecha()

    def descricao(self):
        raise NotImplementedError

    def plano(self, nivel=0, com_linhas=False):
        """Linhas de texto do EXPLAIN, com dois espaços de recuo por nível."""
        texto = "  " * nivel + self.descricao()
        if com_linhas:
            texto += f"  [linhas={self.linhas}]"
        saida = [texto]
        for f in self.filhos:
            saida += f.plano(nivel + 1, com_linhas)
        return saida


class VarreduraSequencial(Operador):
    """Lê todas as linhas da tabela em ordem de rowid, folha por folha."""

    def __init__(self, cache, tabela):
        super().__init__()
        self.cache, self.tabela = cache, tabela
        self._cursor = None

    def abre(self):
        super().abre()
        arvore = ArvoreBMais(self.cache, self.tabela.raiz, self.tabela.tam_linha)
        self._cursor = arvore.varre()            # gerador: carrega uma folha por vez

    def proximo(self):
        par = next(self._cursor, None)
        if par is None:
            return None
        self.linhas += 1
        return self.tabela.decodifica_linha(par[1])

    def fecha(self):
        self._cursor = None
        super().fecha()

    def descricao(self):
        return f"VarreduraSequencial({self.tabela.nome})"


class VarreduraIndice(Operador):
    """Percorre só a faixa [inicio, fim] do índice e busca cada linha pelo rowid.

    inicio e fim são (valor, inclusivo) ou None (sem limite daquele lado).
    """

    def __init__(self, cache, tabela, indice, inicio=None, fim=None):
        super().__init__()
        self.cache, self.tabela, self.indice = cache, tabela, indice
        self.inicio, self.fim = inicio, fim
        self._cursor = None
        self._dados = None

    def abre(self):
        super().abre()
        arvore_indice = ArvoreBMais(self.cache, self.indice.raiz, 8, permite_duplicadas=True)
        self._dados = ArvoreBMais(self.cache, self.tabela.raiz, self.tabela.tam_linha)
        comeco = self.inicio[0] if self.inicio else MENOR_INT
        self._cursor = arvore_indice.varre_desde(comeco)

    def proximo(self):
        for chave, valor in self._cursor:
            if self.inicio and not self.inicio[1] and chave == self.inicio[0]:
                continue                                   # limite de baixo exclusivo (>)
            if self.fim and (chave > self.fim[0] or (chave == self.fim[0] and not self.fim[1])):
                self._cursor = iter(())                    # passou do fim da faixa: para
                return None
            rowid = INT64.unpack(valor)[0]
            self.linhas += 1
            return self.tabela.decodifica_linha(self._dados.busca(rowid))
        return None

    def fecha(self):
        self._cursor = self._dados = None
        super().fecha()

    def descricao(self):
        col = self.indice.coluna
        if self.inicio and self.fim and self.inicio == self.fim:
            faixa = f"{col} = {self.inicio[0]}"
        else:
            partes = []
            if self.inicio:
                partes.append(f"{self.inicio[0]} {'<=' if self.inicio[1] else '<'} ")
            partes.append(col)
            if self.fim:
                partes.append(f" {'<=' if self.fim[1] else '<'} {self.fim[0]}")
            faixa = "".join(partes)
        return f"VarreduraIndice({self.tabela.nome}.{self.indice.nome}: {faixa})"


class Filtro(Operador):
    """Pede linhas ao filho e só deixa passar as que satisfazem o predicado."""

    def __init__(self, filho, tabela, predicado):
        super().__init__(filho)
        self.predicado = predicado
        self._avalia = compila(predicado, tabela)

    def proximo(self):
        while True:
            linha = self.filhos[0].proximo()
            if linha is None:
                return None
            if self._avalia(linha):
                self.linhas += 1
                return linha

    def descricao(self):
        return f"Filtro({self.predicado})"


class Projecao(Operador):
    """Escolhe as colunas pedidas no SELECT (ou todas, no caso do '*')."""

    def __init__(self, filho, tabela, colunas=None):
        super().__init__(filho)
        self.nomes = colunas
        self.posicoes = None if colunas is None else [tabela.indice_coluna(c) for c in colunas]

    def proximo(self):
        linha = self.filhos[0].proximo()
        if linha is None:
            return None
        self.linhas += 1
        if self.posicoes is None:
            return linha
        return [linha[i] for i in self.posicoes]

    def descricao(self):
        return f"Projecao({'*' if self.nomes is None else ', '.join(self.nomes)})"


# ---------------- predicado: árvore da expressão -> função(linha) -> bool ----------------
def compila(expr, tabela):
    """Transforma a expressão do WHERE numa função que recebe a linha.

    Os nomes das colunas viram posições e os tipos são conferidos aqui, uma vez só,
    em vez de a cada linha.
    """
    if isinstance(expr, E):
        a, b = compila(expr.esq, tabela), compila(expr.dir, tabela)
        return lambda linha: a(linha) and b(linha)
    if isinstance(expr, Ou):
        a, b = compila(expr.esq, tabela), compila(expr.dir, tabela)
        return lambda linha: a(linha) or b(linha)
    if isinstance(expr, Nao):
        a = compila(expr.expr, tabela)
        return lambda linha: not a(linha)
    if isinstance(expr, Comparacao):
        esq, tipo_esq = _operando(expr.esq, tabela)
        dir_, tipo_dir = _operando(expr.dir, tabela)
        if tipo_esq != tipo_dir:
            raise ErroCatalogo(f"tipos incompatíveis em '{expr}': {tipo_esq} e {tipo_dir}")
        f = COMPARA[expr.op]
        return lambda linha: f(esq(linha), dir_(linha))
    raise TypeError(f"expressão desconhecida: {expr!r}")


def _operando(no, tabela):
    """Devolve (função que lê o valor da linha, tipo do valor)."""
    if isinstance(no, Col):
        i = tabela.indice_coluna(no.nome)
        return (lambda linha: linha[i]), tabela.colunas[i].tipo
    valor = no.valor
    return (lambda linha: valor), ("INT" if isinstance(valor, int) else "VARCHAR")


def executa(raiz):
    """Puxa todas as linhas do topo da árvore de operadores (abre/proximo/fecha)."""
    raiz.abre()
    try:
        while True:
            linha = raiz.proximo()
            if linha is None:
                return
            yield linha
    finally:
        raiz.fecha()
