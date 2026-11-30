"""M4 - Parser (analisador sintático) descendente recursivo.

create  := CREATE TABLE ident '(' coluna (',' coluna)* ')' [';']
coluna  := ident (INT | INTEGER | VARCHAR '(' inteiro ')' | CHAR '(' inteiro ')')
insert  := INSERT INTO ident VALUES tupla (',' tupla)* [';']
tupla   := '(' literal (',' literal)* ')'
select  := SELECT '*' FROM ident [WHERE ident '=' literal] [';']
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
class Seleciona:
    tabela: str
    filtro: tuple = None    # (coluna, valor) ou None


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
        self._espera("SIMBOLO", "*")
        self._espera("PALAVRA", "FROM")
        nome = self._espera("IDENT").valor
        filtro = None
        if self._aceita("PALAVRA", "WHERE"):
            coluna = self._espera("IDENT").valor
            self._espera("SIMBOLO", "=")
            filtro = (coluna, self._literal())
        return Seleciona(nome, filtro)


def analisa(sql):
    return Analisador(sql).analisa()
