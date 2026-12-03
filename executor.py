"""Execução de ponta a ponta: SQL -> tokenizador -> parser -> catálogo -> árvore B+ -> cache -> disco.

Tópico 1: o SELECT agora é planejado (planejador.py) e executado como uma árvore de
operadores no modelo iterador (operadores.py). CREATE INDEX cria um índice secundário,
que todo INSERT passa a manter, e EXPLAIN mostra o plano escolhido.
"""
from pager import Pager
from cache import CachePaginas
from arvore_bmais import ArvoreBMais
from catalogo import Catalogo, ErroCatalogo, INT64
from analisador import CriaTabela, CriaIndice, Insere, Explica, analisa
from planejador import planeja
from operadores import executa
from tokenizador import ErroSintaxe


class BancoDeDados:
    def __init__(self, caminho, capacidade_cache=64):
        self.cache = CachePaginas(Pager(caminho), capacidade=capacidade_cache)
        self.catalogo = Catalogo(self.cache)

    def _arvore(self, tabela):
        return ArvoreBMais(self.cache, tabela.raiz, tabela.tam_linha)

    def executa(self, sql):
        """Executa um comando e devolve as linhas de saída. Erros viram 'ERRO: ...'."""
        try:
            comando = analisa(sql)
            if isinstance(comando, CriaTabela):
                saida = self._cria_tabela(comando)
            elif isinstance(comando, CriaIndice):
                saida = self._cria_indice(comando)
            elif isinstance(comando, Insere):
                saida = self._insere(comando)
            elif isinstance(comando, Explica):
                saida = self._explica(comando)
            else:
                saida = self._seleciona(comando)
            self.cache.sincroniza()      # cada comando bem-sucedido vai para o disco
            return saida
        except (ErroSintaxe, ErroCatalogo) as e:
            return [f"ERRO: {e}"]

    def _cria_tabela(self, cmd):
        self.catalogo.cria_tabela(cmd.tabela, cmd.colunas)
        return ["OK"]

    def _arvore_indice(self, indice):
        return ArvoreBMais(self.cache, indice.raiz, 8, permite_duplicadas=True)

    def _cria_indice(self, cmd):
        tabela = self.catalogo.obtem(cmd.tabela)
        indice = self.catalogo.cria_indice(cmd.nome, cmd.tabela, cmd.coluna)
        pos = tabela.indice_coluna(cmd.coluna)
        arvore = self._arvore_indice(indice)
        n = 0
        for rowid, bruto in self._arvore(tabela).varre():      # preenche com as linhas que já existem
            arvore.insere(tabela.decodifica_linha(bruto)[pos], INT64.pack(rowid))
            n += 1
        self.catalogo.salva()
        return [f"OK {n}"]

    def _insere(self, cmd):
        tabela = self.catalogo.obtem(cmd.tabela)
        linhas = [tabela.codifica_linha(v) for v in cmd.linhas]   # valida tudo antes de gravar
        arvore = self._arvore(tabela)
        indices = [(tabela.indice_coluna(c), self._arvore_indice(i)) for c, i in tabela.indices.items()]
        for valores, linha in zip(cmd.linhas, linhas):
            rowid = tabela.proximo_rowid
            arvore.insere(rowid, linha)
            for pos, arvore_indice in indices:                     # mantém os índices em dia
                arvore_indice.insere(valores[pos], INT64.pack(rowid))
            tabela.proximo_rowid += 1
        self.catalogo.salva()
        return [f"OK {len(linhas)}"]

    def _seleciona(self, cmd):
        tabela = self.catalogo.obtem(cmd.tabela)
        plano = planeja(self.cache, tabela, cmd)
        saida = ["|".join(str(v) for v in linha) for linha in executa(plano)]
        n = len(saida)
        saida.append(f"({n} linha)" if n == 1 else f"({n} linhas)")
        return saida

    def _explica(self, cmd):
        """EXPLAIN mostra o plano. EXPLAIN ANALYZE também executa e conta as páginas fixadas."""
        tabela = self.catalogo.obtem(cmd.consulta.tabela)
        plano = planeja(self.cache, tabela, cmd.consulta)
        if not cmd.executa:
            return plano.plano()
        antes = self.cache.acertos + self.cache.faltas
        for _ in executa(plano):
            pass
        paginas = self.cache.acertos + self.cache.faltas - antes
        return plano.plano(com_linhas=True) + [f"páginas lidas: {paginas}"]

    def fecha(self):
        self.cache.fecha()
