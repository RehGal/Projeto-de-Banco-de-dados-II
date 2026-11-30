"""M4 - Execução de ponta a ponta: SQL -> tokenizador -> parser -> catálogo -> árvore B+ -> cache -> disco."""
from pager import Pager
from cache import CachePaginas
from arvore_bmais import ArvoreBMais
from catalogo import Catalogo, ErroCatalogo, codifica_valor
from analisador import CriaTabela, Insere, analisa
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
            elif isinstance(comando, Insere):
                saida = self._insere(comando)
            else:
                saida = self._seleciona(comando)
            self.cache.sincroniza()      # cada comando bem-sucedido vai para o disco
            return saida
        except (ErroSintaxe, ErroCatalogo) as e:
            return [f"ERRO: {e}"]

    def _cria_tabela(self, cmd):
        self.catalogo.cria_tabela(cmd.tabela, cmd.colunas)
        return ["OK"]

    def _insere(self, cmd):
        tabela = self.catalogo.obtem(cmd.tabela)
        linhas = [tabela.codifica_linha(v) for v in cmd.linhas]   # valida tudo antes de gravar
        arvore = self._arvore(tabela)
        for linha in linhas:
            arvore.insere(tabela.proximo_rowid, linha)
            tabela.proximo_rowid += 1
        self.catalogo.salva()
        return [f"OK {len(linhas)}"]

    def _seleciona(self, cmd):
        tabela = self.catalogo.obtem(cmd.tabela)
        filtro = None
        if cmd.filtro:
            coluna, valor = cmd.filtro
            i = tabela.indice_coluna(coluna)
            codifica_valor(tabela.colunas[i], valor)   # confere o tipo do literal
            filtro = (i, valor)
        saida = []
        for _, bruto in self._arvore(tabela).varre():
            linha = tabela.decodifica_linha(bruto)
            if filtro and linha[filtro[0]] != filtro[1]:
                continue
            saida.append("|".join(str(v) for v in linha))
        n = len(saida)
        saida.append(f"({n} linha)" if n == 1 else f"({n} linhas)")
        return saida

    def fecha(self):
        self.cache.fecha()
