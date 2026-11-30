import os
import random
import struct

from pager import Pager
from cache import CachePaginas
from arvore_bmais import ArvoreBMais, ChaveDuplicadaError

TAM_VALOR = 8


def valor(k):
    return struct.pack("<q", k * 10)


def limpa_arquivo(caminho):
    if os.path.exists(caminho):
        os.remove(caminho)


def nova_arvore(arquivo, **kw):
    limpa_arquivo(arquivo)
    pager = Pager(arquivo)
    pager.aloca()  # página 0 reservada para o catálogo (M4)
    cache = CachePaginas(pager, capacidade=8)
    raiz = ArvoreBMais.cria(cache)
    return cache, ArvoreBMais(cache, raiz, TAM_VALOR, **kw)


def teste_1_busca_e_insercao_sem_divisao():
    arquivo = "test_m3_simples.db"
    cache, arv = nova_arvore(arquivo)
    assert arv.busca(42) is None
    assert list(arv.varre()) == []
    for k in (5, 1, 3):
        arv.insere(k, valor(k))
    assert arv.busca(3) == valor(3)
    assert arv.busca(4) is None
    assert [k for k, _ in arv.varre()] == [1, 3, 5]
    assert arv.altura() == 1
    cache.fecha()
    limpa_arquivo(arquivo)
    print("[OK] Teste 1 - Busca e inserção em folha sem divisão")


def teste_2_divisao_de_folha():
    arquivo = "test_m3_folha.db"
    cache, arv = nova_arvore(arquivo, max_folha=3, max_interno=3)
    for k in range(1, 5):  # a 4ª chave estoura a folha
        arv.insere(k, valor(k))
    assert arv.altura() == 2, "A divisão da folha deveria criar uma nova raiz"
    assert [k for k, _ in arv.varre()] == [1, 2, 3, 4]
    for k in range(1, 5):
        assert arv.busca(k) == valor(k)
    cache.fecha()
    limpa_arquivo(arquivo)
    print("[OK] Teste 2 - Divisão de folha cria nova raiz")


def teste_3_divisao_de_no_interno():
    arquivo = "test_m3_interno.db"
    cache, arv = nova_arvore(arquivo, max_folha=3, max_interno=3)
    raiz_original = arv.raiz
    for k in range(1, 100):
        arv.insere(k, valor(k))
    assert arv.altura() >= 3, "Deveria haver divisão de nó interno"
    assert arv.raiz == raiz_original, "A raiz deve continuar na mesma página"
    assert [k for k, _ in arv.varre()] == list(range(1, 100))
    altura = arv.altura()
    cache.fecha()
    limpa_arquivo(arquivo)
    print(f"[OK] Teste 3 - Divisão de nó interno (altura {altura}, raiz na mesma página)")


def teste_4_chave_duplicada():
    arquivo = "test_m3_dup.db"
    cache, arv = nova_arvore(arquivo)
    arv.insere(7, valor(7))
    erro = False
    try:
        arv.insere(7, valor(7))
    except ChaveDuplicadaError:
        erro = True
    assert erro, "Inserir chave repetida deveria levantar ChaveDuplicadaError"
    cache.fecha()
    limpa_arquivo(arquivo)
    print("[OK] Teste 4 - Chave duplicada levanta erro")


def teste_5_insercao_aleatoria():
    arquivo = "test_m3_aleatorio.db"
    random.seed(1)
    chaves = random.sample(range(-100000, 100000), 5000)
    cache, arv = nova_arvore(arquivo, max_folha=4, max_interno=4)
    for k in chaves:
        arv.insere(k, valor(k))
    assert [k for k, _ in arv.varre()] == sorted(chaves)
    for k in chaves[::37]:
        assert arv.busca(k) == valor(k)
    assert arv.busca(100001) is None
    cache.fecha()
    limpa_arquivo(arquivo)
    print("[OK] Teste 5 - 5000 chaves aleatórias: varredura ordenada e buscas corretas")


def teste_6_fanout_real_e_persistencia():
    arquivo = "test_m3_persist.db"
    cache, arv = nova_arvore(arquivo)
    raiz = arv.raiz
    assert arv.max_folha == 255 and arv.max_interno == 340
    for k in range(2000):
        arv.insere(k, valor(k))
    assert arv.altura() == 2
    cache.fecha()

    # Reabre em uma nova instância (simulando outro processo)
    cache = CachePaginas(Pager(arquivo), capacidade=8)
    arv = ArvoreBMais(cache, raiz, TAM_VALOR)
    assert sum(1 for _ in arv.varre()) == 2000
    assert arv.busca(1999) == valor(1999)
    cache.fecha()
    limpa_arquivo(arquivo)
    print("[OK] Teste 6 - Fanout real (255 por folha, 340 por nó interno) e persistência após reabrir")


if __name__ == "__main__":
    teste_1_busca_e_insercao_sem_divisao()
    teste_2_divisao_de_folha()
    teste_3_divisao_de_no_interno()
    teste_4_chave_duplicada()
    teste_5_insercao_aleatoria()
    teste_6_fanout_real_e_persistencia()
    print("\nTodos os testes do M3 passaram com sucesso!")
