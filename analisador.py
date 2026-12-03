"""M4 - Parser (analisador sintático) descendente recursivo.

create  := CREATE TABLE ident '(' coluna (',' coluna)* ')' [';']
coluna  := ident (INT | INTEGER | VARCHAR '(' inteiro ')' | CHAR '(' inteiro ')')
insert  := INSERT INTO ident VALUES tupla (',' tupla)* [';']
tupla   := '(' literal (',' literal)* ')'
index   := CREATE INDEX ident ON ident '(' ident ')' [';']
explain := EXPLAIN [ANALYZE] select
select  := SELECT ('*' | ident (',' ident)*) FROM ident [WHERE expr] [';']

expr    := termo (OR termo)*                      OR tem a menor precedência
termo   := fator (AND fator)*
fator   := NOT fator | '(' expr ')' | operando op operando
operando:= ident | literal
op      := = | <> | != | < | <= | > | >=
"""
from dataclasses import dataclass

from tokenizador import ErroSintaxe, tokeniza


@dataclass
class DefColuna:
    nome: str
    tipo: str      # "INT" ou "VARCHAR"
    tamanho: int = 8


@dataclass
class CriaTabela:
    tabela: str
    colunas: list


@dataclass
class Insere:
    tabela: str
    linhas: list


@dataclass
class CriaIndice:
    nome: str
    tabela: str
    coluna: str


# ---------- árvore da expressão do WHERE ----------
@dataclass
class Col:
    nome: str

    def __str__(self):
        return self.nome


@dataclass
class Lit:
    valor: object

    def __str__(self):
        if isinstance(self.valor, str):
            return "'" + self.valor.replace("'", "''") + "'"
        return str(self.valor)


@dataclass
class Comparacao:
    op: str          # "=", "<>", "<", "<=", ">", ">="  ("!=" vira "<>")
    esq: object      # Col ou Lit
    dir: object

    def __str__(self):
        return f"{self.esq} {self.op} {self.dir}"


@dataclass
class E:
    esq: object
    dir: object

    def __str__(self):
        return f"{self.esq} AND {self.dir}"


@dataclass
class Ou:
    esq: object
    dir: object

    def __str__(self):
        return f"({self.esq} OR {self.dir})"


@dataclass
class Nao:
    expr: object

    def __str__(self):
        return f"NOT ({self.expr})"


@dataclass
class Seleciona:
    tabela: str
    filtro: object = None     # árvore da expressão do WHERE ou None
    colunas: list = None      # None significa '*'


@dataclass
class Explica:
    consulta: Seleciona
    executa: bool = False     # EXPLAIN ANALYZE executa a consulta e conta páginas


class Analisador:
    def __init__(self, sql):
        self.tokens = tokeniza(sql)
        self.i = 0

    @property
    def atual(self):
        return self.tokens[self.i]

    def _avanca(self):
        tok = self.atual
        self.i += 1
        return tok

    def _aceita(self, tipo, valor=None):
        if self.atual.tipo == tipo and (valor is None or self.atual.valor == valor):
            return self._avanca()
        return None

    def _espera(self, tipo, valor=None):
        tok = self._aceita(tipo, valor)
        if tok is None:
            esperado = valor if valor is not None else tipo
            achado = self.atual.valor if self.atual.tipo != "FIM" else "fim da linha"
            raise ErroSintaxe(f"esperado {esperado}, encontrado {achado} (posição {self.atual.pos})")
        return tok

    def analisa(self):
        tok = self.atual
        if tok.tipo == "PALAVRA" and tok.valor == "CREATE":
            comando = self._create()
        elif tok.tipo == "PALAVRA" and tok.valor == "EXPLAIN":
            self._avanca()
            executa = self._aceita("PALAVRA", "ANALYZE") is not None
            comando = Explica(self._select(), executa)
        elif tok.tipo == "PALAVRA" and tok.valor == "INSERT":
            comando = self._insert()
        elif tok.tipo == "PALAVRA" and tok.valor == "SELECT":
            comando = self._select()
        else:
            raise ErroSintaxe(f"comando desconhecido: {tok.valor}")
        self._aceita("SIMBOLO", ";")
        self._espera("FIM")
        return comando

    def _create(self):
        self._espera("PALAVRA", "CREATE")
        if self._aceita("PALAVRA", "INDEX"):
            nome = self._espera("IDENT").valor
            self._espera("PALAVRA", "ON")
            tabela = self._espera("IDENT").valor
            self._espera("SIMBOLO", "(")
            coluna = self._espera("IDENT").valor
            self._espera("SIMBOLO", ")")
            return CriaIndice(nome, tabela, coluna)
        self._espera("PALAVRA", "TABLE")
        nome = self._espera("IDENT").valor
        self._espera("SIMBOLO", "(")
        colunas = [self._coluna()]
        while self._aceita("SIMBOLO", ","):
            colunas.append(self._coluna())
        self._espera("SIMBOLO", ")")
        return CriaTabela(nome, colunas)

    def _coluna(self):
        nome = self._espera("IDENT").valor
        if self._aceita("PALAVRA", "INT") or self._aceita("PALAVRA", "INTEGER"):
            return DefColuna(nome, "INT", 8)
        if self._aceita("PALAVRA", "VARCHAR") or self._aceita("PALAVRA", "CHAR"):
            self._espera("SIMBOLO", "(")
            tamanho = self._espera("INTEIRO").valor
            self._espera("SIMBOLO", ")")
            if not 1 <= tamanho <= 255:
                raise ErroSintaxe("tamanho de VARCHAR deve estar entre 1 e 255")
            return DefColuna(nome, "VARCHAR", tamanho)
        raise ErroSintaxe(f"tipo inválido para a coluna {nome}: {self.atual.valor}")

    def _insert(self):
        self._espera("PALAVRA", "INSERT")
        self._espera("PALAVRA", "INTO")
        nome = self._espera("IDENT").valor
        self._espera("PALAVRA", "VALUES")
        linhas = [self._tupla()]
        while self._aceita("SIMBOLO", ","):
            linhas.append(self._tupla())
        return Insere(nome, linhas)

    def _tupla(self):
        self._espera("SIMBOLO", "(")
        valores = [self._literal()]
        while self._aceita("SIMBOLO", ","):
            valores.append(self._literal())
        self._espera("SIMBOLO", ")")
        return valores

    def _literal(self):
        tok = self._aceita("INTEIRO") or self._aceita("TEXTO")
        if tok is None:
            raise ErroSintaxe(f"esperado valor literal, encontrado {self.atual.valor}")
        return tok.valor

    def _select(self):
        self._espera("PALAVRA", "SELECT")
        colunas = None
        if not self._aceita("SIMBOLO", "*"):
            colunas = [self._espera("IDENT").valor]
            while self._aceita("SIMBOLO", ","):
                colunas.append(self._espera("IDENT").valor)
        self._espera("PALAVRA", "FROM")
        nome = self._espera("IDENT").valor
        filtro = None
        if self._aceita("PALAVRA", "WHERE"):
            filtro = self._expr()
        return Seleciona(nome, filtro, colunas)

    # ---------- expressão do WHERE (descendente recursivo, por precedência) ----------
    def _expr(self):
        no = self._termo()
        while self._aceita("PALAVRA", "OR"):
            no = Ou(no, self._termo())
        return no

    def _termo(self):
        no = self._fator()
        while self._aceita("PALAVRA", "AND"):
            no = E(no, self._fator())
        return no

    def _fator(self):
        if self._aceita("PALAVRA", "NOT"):
            return Nao(self._fator())
        if self._aceita("SIMBOLO", "("):
            no = self._expr()
            self._espera("SIMBOLO", ")")
            return no
        esq = self._operando()
        tok = self.atual
        if tok.tipo != "SIMBOLO" or tok.valor not in OPERADORES:
            achado = tok.valor if tok.tipo != "FIM" else "fim da linha"
            raise ErroSintaxe(f"esperado operador de comparação, encontrado {achado} (posição {tok.pos})")
        self._avanca()
        op = "<>" if tok.valor == "!=" else tok.valor
        return Comparacao(op, esq, self._operando())

    def _operando(self):
        tok = self._aceita("IDENT")
        if tok:
            return Col(tok.valor)
        return Lit(self._literal())


OPERADORES = {"=", "<>", "!=", "<", "<=", ">", ">="}


def analisa(sql):
    return Analisador(sql).analisa()
