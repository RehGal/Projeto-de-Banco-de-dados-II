"""M3 - Árvore B+ em disco: busca e inserção com divisão de nó.

Cada nó ocupa uma página de 4096 bytes e todo acesso passa pelo CachePaginas (M2).

Cabeçalho do nó (16 bytes, mesmo tamanho do cabeçalho de página do M1):
    tipo u8 | reservado u8 | num_chaves u16 | ligacao u32 | reservado 8 bytes (LSN futuro)
    ligacao = próxima folha (folha) ou filho mais à direita (nó interno)
Folha:   [chave i64 | valor (tam_valor bytes)] * n
Interno: [filho u32 | chave i64] * n   (+ filho da direita no cabeçalho)

Convenção: filhos[i] guarda chaves < chaves[i]; filhos[i+1] guarda chaves >= chaves[i].
A raiz nunca muda de página, então o catálogo só precisa guardar o número dela uma vez.

Índice secundário (tópico 1): com permite_duplicadas=True a mesma chave pode aparecer
várias vezes. Uma chave repetida entra depois das iguais (bisect_right), e uma divisão
pode deixar cópias dela na folha da esquerda. Por isso varre_desde() desce com bisect_left:
assim ela chega na primeira ocorrência e segue pelas folhas ligadas.
"""
import struct
from bisect import bisect_left, bisect_right

from pager import TAM_PAGINA, TAM_CABECALHO

FOLHA, INTERNO = 1, 2
SEM_PAGINA = 0xFFFFFFFF
CABECALHO = struct.Struct("<BBHI8x")
CHAVE = struct.Struct("<q")
CELULA_INTERNA = struct.Struct("<Iq")
assert CABECALHO.size == TAM_CABECALHO


class ChaveDuplicadaError(Exception):
    pass


class No:
    __slots__ = ("pagina", "folha", "chaves", "valores", "filhos", "proxima")

    def __init__(self, pagina, folha):
        self.pagina = pagina
        self.folha = folha
        self.chaves = []
        self.valores = []      # só em folha
        self.filhos = []       # só em nó interno (len = len(chaves) + 1)
        self.proxima = SEM_PAGINA


class ArvoreBMais:
    def __init__(self, cache, raiz, tam_valor, max_folha=None, max_interno=None,
                 permite_duplicadas=False):
        self.cache = cache
        self.permite_duplicadas = permite_duplicadas
        self.raiz = raiz
        self.tam_valor = tam_valor
        espaco = TAM_PAGINA - TAM_CABECALHO
        self.max_folha = max_folha or espaco // (CHAVE.size + tam_valor)
        self.max_interno = max_interno or espaco // CELULA_INTERNA.size
        if self.max_folha < 3 or self.max_interno < 3:
            raise ValueError("Registro grande demais: cabem menos de 3 por página.")

    @staticmethod
    def cria(cache):
        """Aloca uma raiz vazia (folha) e devolve o número da página."""
        pagina = cache.pager.aloca()
        ArvoreBMais._grava_no(cache, No(pagina, True), 0)
        return pagina

    # ---------------- serialização ----------------
    def _carrega(self, pagina):
        buf = self.cache.fixa(pagina)
        try:
            dados = bytes(buf)
        finally:
            self.cache.solta(pagina)

        tipo, _, n, ligacao = CABECALHO.unpack_from(dados, 0)
        if tipo not in (FOLHA, INTERNO):
            raise IOError(f"Página {pagina} não é um nó de árvore B+.")
        no = No(pagina, tipo == FOLHA)
        pos = CABECALHO.size
        if no.folha:
            no.proxima = ligacao
            for _ in range(n):
                no.chaves.append(CHAVE.unpack_from(dados, pos)[0])
                pos += CHAVE.size
                no.valores.append(dados[pos:pos + self.tam_valor])
                pos += self.tam_valor
        else:
            for _ in range(n):
                filho, chave = CELULA_INTERNA.unpack_from(dados, pos)
                no.filhos.append(filho)
                no.chaves.append(chave)
                pos += CELULA_INTERNA.size
            no.filhos.append(ligacao)
        return no

    def _grava(self, no):
        self._grava_no(self.cache, no, self.tam_valor)

    @staticmethod
    def _grava_no(cache, no, tam_valor):
        dados = bytearray(TAM_PAGINA)
        n = len(no.chaves)
        pos = CABECALHO.size
        if no.folha:
            CABECALHO.pack_into(dados, 0, FOLHA, 0, n, no.proxima)
            for chave, valor in zip(no.chaves, no.valores):
                CHAVE.pack_into(dados, pos, chave)
                pos += CHAVE.size
                dados[pos:pos + tam_valor] = valor
                pos += tam_valor
        else:
            CABECALHO.pack_into(dados, 0, INTERNO, 0, n, no.filhos[-1])
            for i in range(n):
                CELULA_INTERNA.pack_into(dados, pos, no.filhos[i], no.chaves[i])
                pos += CELULA_INTERNA.size

        buf = cache.fixa(no.pagina)
        try:
            buf[:] = dados
        finally:
            cache.solta(no.pagina, suja=True)

    # ---------------- busca ----------------
    def busca(self, chave):
        no = self._carrega(self.raiz)
        while not no.folha:
            no = self._carrega(no.filhos[bisect_right(no.chaves, chave)])
        i = bisect_left(no.chaves, chave)
        if i < len(no.chaves) and no.chaves[i] == chave:
            return no.valores[i]
        return None

    def varre(self):
        """Devolve (chave, valor) em ordem, seguindo as ligações entre folhas."""
        no = self._carrega(self.raiz)
        while not no.folha:
            no = self._carrega(no.filhos[0])
        while True:
            yield from zip(no.chaves, no.valores)
            if no.proxima == SEM_PAGINA:
                return
            no = self._carrega(no.proxima)

    def varre_desde(self, chave):
        """Devolve (chave, valor) em ordem, começando na primeira chave >= chave.

        É a base da varredura por índice: desce uma vez da raiz até a folha certa
        e depois só anda pelas ligações entre folhas, sem voltar aos nós internos.
        """
        no = self._carrega(self.raiz)
        while not no.folha:
            no = self._carrega(no.filhos[bisect_left(no.chaves, chave)])
        i = bisect_left(no.chaves, chave)
        while True:
            yield from zip(no.chaves[i:], no.valores[i:])
            if no.proxima == SEM_PAGINA:
                return
            no = self._carrega(no.proxima)
            i = 0

    def altura(self):
        h, no = 1, self._carrega(self.raiz)
        while not no.folha:
            no = self._carrega(no.filhos[0])
            h += 1
        return h

    # ---------------- inserção ----------------
    def insere(self, chave, valor):
        if len(valor) != self.tam_valor:
            raise ValueError(f"Valor deve ter exatamente {self.tam_valor} bytes.")
        divisao = self._insere(self.raiz, chave, valor)
        if divisao is None:
            return
        # A raiz dividiu: o conteúdo dela vai para uma página nova (filho esquerdo)
        # e a página da raiz vira um nó interno com uma única chave.
        separadora, pagina_direita = divisao
        antiga = self._carrega(self.raiz)
        antiga.pagina = self.cache.pager.aloca()
        self._grava(antiga)
        nova_raiz = No(self.raiz, False)
        nova_raiz.chaves = [separadora]
        nova_raiz.filhos = [antiga.pagina, pagina_direita]
        self._grava(nova_raiz)

    def _insere(self, pagina, chave, valor):
        """Insere na subárvore. Devolve (chave_separadora, pagina_direita) se o nó dividiu."""
        no = self._carrega(pagina)
        if no.folha:
            if self.permite_duplicadas:
                i = bisect_right(no.chaves, chave)       # repetida entra depois das iguais
            else:
                i = bisect_left(no.chaves, chave)
                if i < len(no.chaves) and no.chaves[i] == chave:
                    raise ChaveDuplicadaError(f"Chave {chave} já existe.")
            no.chaves.insert(i, chave)
            no.valores.insert(i, valor)
            if len(no.chaves) <= self.max_folha:
                self._grava(no)
                return None
            return self._divide_folha(no)

        i = bisect_right(no.chaves, chave)
        divisao = self._insere(no.filhos[i], chave, valor)
        if divisao is None:
            return None
        separadora, pagina_direita = divisao
        no.chaves.insert(i, separadora)
        no.filhos.insert(i + 1, pagina_direita)
        if len(no.chaves) <= self.max_interno:
            self._grava(no)
            return None
        return self._divide_interno(no)

    def _divide_folha(self, no):
        meio = len(no.chaves) // 2
        direita = No(self.cache.pager.aloca(), True)
        direita.chaves, no.chaves = no.chaves[meio:], no.chaves[:meio]
        direita.valores, no.valores = no.valores[meio:], no.valores[:meio]
        direita.proxima, no.proxima = no.proxima, direita.pagina
        self._grava(no)
        self._grava(direita)
        return direita.chaves[0], direita.pagina   # chave é COPIADA para o pai

    def _divide_interno(self, no):
        meio = len(no.chaves) // 2
        promovida = no.chaves[meio]                  # chave SOBE e sai do nó
        direita = No(self.cache.pager.aloca(), False)
        direita.chaves = no.chaves[meio + 1:]
        direita.filhos = no.filhos[meio + 1:]
        no.chaves = no.chaves[:meio]
        no.filhos = no.filhos[:meio + 1]
        self._grava(no)
        self._grava(direita)
        return promovida, direita.pagina
