"""M4 - Catálogo persistido na página 0 do arquivo de dados.

Página 0:
    bytes 0-7   : assinatura "MINIDB01"
    bytes 8-15  : reservados (mesmo cabeçalho de 16 bytes do M1)
    bytes 16+   : num_tabelas u16, e para cada tabela:
        tam u8 | nome | raiz u32 | proximo_rowid u64 | num_colunas u16
        para cada coluna: tam u8 | nome | tipo u8 (1=INT, 2=VARCHAR) | tamanho u16
    logo depois das tabelas (tópico 1): num_indices u16, e para cada índice:
        tam u8 | nome | tam u8 | tabela | tam u8 | coluna | raiz u32
    Bancos antigos têm zeros depois das tabelas, então abrem com 0 índices.

Índice secundário: árvore B+ com chaves repetidas, chave = valor da coluna (INT)
e valor = rowid (8 bytes) da linha na árvore da tabela.
"""
import struct
from dataclasses import dataclass, field

from pager import TAM_PAGINA, TAM_CABECALHO
from arvore_bmais import ArvoreBMais

ASSINATURA = b"MINIDB01"
CODIGO_TIPO = {"INT": 1, "VARCHAR": 2}
NOME_TIPO = {v: k for k, v in CODIGO_TIPO.items()}
INT64 = struct.Struct("<q")


class ErroCatalogo(Exception):
    pass


@dataclass
class Coluna:
    nome: str
    tipo: str
    tamanho: int


@dataclass
class Indice:
    nome: str
    tabela: str
    coluna: str
    raiz: int


@dataclass
class Tabela:
    nome: str
    colunas: list
    raiz: int
    proximo_rowid: int = 1
    indices: dict = field(default_factory=dict)    # nome da coluna -> Indice

    @property
    def tam_linha(self):
        return sum(c.tamanho for c in self.colunas)

    def indice_coluna(self, nome):
        for i, c in enumerate(self.colunas):
            if c.nome == nome:
                return i
        raise ErroCatalogo(f"coluna '{nome}' não existe em '{self.nome}'")

    def codifica_linha(self, valores):
        if len(valores) != len(self.colunas):
            raise ErroCatalogo(
                f"'{self.nome}' tem {len(self.colunas)} colunas, mas foram dados {len(valores)} valores")
        return b"".join(codifica_valor(c, v) for c, v in zip(self.colunas, valores))

    def decodifica_linha(self, dados):
        valores, pos = [], 0
        for c in self.colunas:
            bruto = dados[pos:pos + c.tamanho]
            pos += c.tamanho
            if c.tipo == "INT":
                valores.append(INT64.unpack(bruto)[0])
            else:
                valores.append(bruto.rstrip(b"\x00").decode("utf-8"))
        return valores


def codifica_valor(coluna, v):
    if coluna.tipo == "INT":
        if not isinstance(v, int):
            raise ErroCatalogo(f"coluna '{coluna.nome}' espera INT, recebeu '{v}'")
        if not -2**63 <= v < 2**63:
            raise ErroCatalogo(f"valor fora do intervalo de INT: {v}")
        return INT64.pack(v)
    if not isinstance(v, str):
        raise ErroCatalogo(f"coluna '{coluna.nome}' espera VARCHAR, recebeu {v}")
    bruto = v.encode("utf-8")
    if len(bruto) > coluna.tamanho or b"\x00" in bruto:
        raise ErroCatalogo(f"valor grande demais para '{coluna.nome}' (VARCHAR({coluna.tamanho}))")
    return bruto.ljust(coluna.tamanho, b"\x00")


class Catalogo:
    def __init__(self, cache):
        self.cache = cache
        self.tabelas = {}
        if cache.pager.n_paginas == 0:
            cache.pager.aloca()          # página 0 reservada para o catálogo
            self.salva()
        else:
            self._carrega()

    def _carrega(self):
        buf = self.cache.fixa(0)
        try:
            dados = bytes(buf)
        finally:
            self.cache.solta(0)
        if dados[:8] != ASSINATURA:
            raise ErroCatalogo("o arquivo não é um banco minidb")
        pos = TAM_CABECALHO
        (n_tabelas,) = struct.unpack_from("<H", dados, pos)
        pos += 2
        for _ in range(n_tabelas):
            nome, pos = _le_nome(dados, pos)
            raiz, proximo, n_colunas = struct.unpack_from("<IQH", dados, pos)
            pos += 14
            colunas = []
            for _ in range(n_colunas):
                cnome, pos = _le_nome(dados, pos)
                codigo, tamanho = struct.unpack_from("<BH", dados, pos)
                pos += 3
                colunas.append(Coluna(cnome, NOME_TIPO[codigo], tamanho))
            self.tabelas[nome] = Tabela(nome, colunas, raiz, proximo)
        (n_indices,) = struct.unpack_from("<H", dados, pos)
        pos += 2
        for _ in range(n_indices):
            nome, pos = _le_nome(dados, pos)
            tabela, pos = _le_nome(dados, pos)
            coluna, pos = _le_nome(dados, pos)
            (raiz,) = struct.unpack_from("<I", dados, pos)
            pos += 4
            self.tabelas[tabela].indices[coluna] = Indice(nome, tabela, coluna, raiz)

    def salva(self):
        dados = bytearray(ASSINATURA) + bytes(TAM_CABECALHO - len(ASSINATURA))
        dados += struct.pack("<H", len(self.tabelas))
        for t in self.tabelas.values():
            dados += _nome(t.nome)
            dados += struct.pack("<IQH", t.raiz, t.proximo_rowid, len(t.colunas))
            for c in t.colunas:
                dados += _nome(c.nome)
                dados += struct.pack("<BH", CODIGO_TIPO[c.tipo], c.tamanho)
        indices = [i for t in self.tabelas.values() for i in t.indices.values()]
        dados += struct.pack("<H", len(indices))
        for i in indices:
            dados += _nome(i.nome) + _nome(i.tabela) + _nome(i.coluna)
            dados += struct.pack("<I", i.raiz)
        if len(dados) > TAM_PAGINA:
            raise ErroCatalogo("o catálogo não cabe na página 0")
        buf = self.cache.fixa(0)
        try:
            buf[:] = bytes(dados).ljust(TAM_PAGINA, b"\x00")
        finally:
            self.cache.solta(0, suja=True)

    def cria_tabela(self, nome, defs_colunas):
        if nome in self.tabelas:
            raise ErroCatalogo(f"tabela '{nome}' já existe")
        vistos = set()
        for c in defs_colunas:
            if c.nome in vistos:
                raise ErroCatalogo(f"coluna '{c.nome}' duplicada")
            vistos.add(c.nome)
        tabela = Tabela(nome, [Coluna(c.nome, c.tipo, c.tamanho) for c in defs_colunas], 0)
        try:
            ArvoreBMais(self.cache, 0, tabela.tam_linha)   # só valida se a linha cabe na página
        except ValueError as e:
            raise ErroCatalogo(str(e))
        tabela.raiz = ArvoreBMais.cria(self.cache)
        self.tabelas[nome] = tabela
        self.salva()
        return tabela

    def cria_indice(self, nome, nome_tabela, nome_coluna):
        """Registra um índice novo e aloca a raiz. Quem preenche é o executor."""
        tabela = self.obtem(nome_tabela)
        coluna = tabela.colunas[tabela.indice_coluna(nome_coluna)]
        if coluna.tipo != "INT":
            raise ErroCatalogo(f"índice só é suportado em coluna INT ('{nome_coluna}' é {coluna.tipo})")
        for t in self.tabelas.values():
            if any(i.nome == nome for i in t.indices.values()):
                raise ErroCatalogo(f"índice '{nome}' já existe")
        if nome_coluna in tabela.indices:
            raise ErroCatalogo(f"a coluna '{nome_coluna}' já tem o índice '{tabela.indices[nome_coluna].nome}'")
        indice = Indice(nome, nome_tabela, nome_coluna, ArvoreBMais.cria(self.cache))
        tabela.indices[nome_coluna] = indice
        return indice

    def obtem(self, nome):
        if nome not in self.tabelas:
            raise ErroCatalogo(f"tabela '{nome}' não existe")
        return self.tabelas[nome]


def _nome(s):
    bruto = s.encode("utf-8")
    if len(bruto) > 255:
        raise ErroCatalogo(f"nome grande demais: {s}")
    return bytes([len(bruto)]) + bruto


def _le_nome(dados, pos):
    n = dados[pos]
    return dados[pos + 1:pos + 1 + n].decode("utf-8"), pos + 1 + n
