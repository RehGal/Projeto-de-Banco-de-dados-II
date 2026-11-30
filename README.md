# minidb 

Camada de armazenamento em disco do **minidb**, um banco de dados didático. O `Pager` gerencia um arquivo dividido em páginas de tamanho fixo (4096 bytes), oferecendo leitura, escrita e alocação de páginas, sem usar nenhuma biblioteca externa de banco de dados.

## Visão geral

- **Linguagem:** Python 3
- **Dependências:** nenhuma (apenas biblioteca padrão: `os`)
- **Tamanho da página:** 4096 bytes
- **Cabeçalho da página:** 16 bytes (reservados; bytes 8–15 guardam espaço para um LSN futuro)
- **Tamanho do registro:** 8 bytes

## Estrutura do arquivo

```
| Página 0 | Página 1 | Página 2 | ... | Página N-1 |
|  4096 B  |  4096 B  |  4096 B  |     |   4096 B   |
```

Cada página:

```
| Cabeçalho (16 B) | Slot 0 (8 B) | Slot 1 (8 B) | ... |
```

O deslocamento de um registro no arquivo é:

```python
deslocamento(pagina, slot) = pagina * 4096 + 16 + slot * 8
```

Exemplo: o slot 0 da página 2 fica em `2 * 4096 + 16 + 0 * 8 = 8208`.

## API

| Método | Descrição |
|---|---|
| `Pager(caminho)` | Abre o arquivo (cria se não existir) e calcula o número de páginas. |
| `le_pagina(n)` | Retorna a página `n` como `bytearray` de 4096 bytes. |
| `escreve_pagina(n, buf)` | Grava `buf` (exatamente 4096 bytes) na página `n`. |
| `aloca()` | Acrescenta uma página zerada ao fim do arquivo e retorna seu número. |
| `sync()` | Faz `flush` + `fsync`, forçando a escrita em disco. |
| `close()` | Chama `sync()` e fecha o arquivo. |

### Validações (falha alta)

- Acessar uma página inexistente levanta `ValueError`.
- Escrever um buffer com tamanho diferente de 4096 bytes levanta `ValueError`.
- Ler uma página truncada levanta `IOError`.

## Exemplo de uso

```python
from pager import Pager, TAM_PAGINA

pager = Pager("teste.db")

for _ in range(4):
    pager.aloca()

pager.escreve_pagina(2, b"A" * TAM_PAGINA)
pager.escreve_pagina(3, b"B" * TAM_PAGINA)
pager.close()

pager = Pager("teste.db")
print(pager.le_pagina(2) == b"A" * TAM_PAGINA)  # True
pager.close()
```

## Testes

O script de teste (bloco `if __name__ == "__main__"`) verifica:

1. **Ida e volta:** a página 2 lida após reabrir o arquivo tem 4096 bytes e conteúdo igual ao gravado.
2. **Vizinha intacta:** o primeiro byte da página 3 continua `B`.
3. **Alinhamento:** o tamanho do arquivo é múltiplo de 4096.

Para executar:

```bash
python pager.py
```

Saída esperada:

```
Tamanho e igualdade da Pág 2 (Ida e volta): 4096 True
Primeiro byte da Pág 3 (Vizinha intacta): b'B'
Tamanho do arquivo é múltiplo de 4096? True
```

## Decisão de projeto mais difícil

Definir como gerenciar a criação do arquivo e a alocação de páginas vazias de forma segura. Optamos por uma classe `Pager` que encapsula o arquivo aberto e valida estritamente todas as entradas de `le_pagina` e `escreve_pagina`. O desafio foi garantir que o programa falhasse alto, com exceções claras, caso o buffer não tivesse exatamente 4096 bytes, em vez de corrigir o tamanho silenciosamente, o que poderia mascarar bugs de corrupção de dados mais adiante.

## Byte do registro de teste

O registro do slot 0 da página 2 foi parar no **byte 8208** do arquivo:

- Início da página 2: `2 * 4096 = 8192`
- Pulo do cabeçalho: `8192 + 16 = 8208`
- Início do slot 0: `8208 + 0 * 8 = 8208`

------------------------------------------------------------------------------------------------------------------------------------------------------------


## Módulo 2 — Cache de Páginas (Buffer Pool)

Camada de gerenciamento de memória (*buffer pool*) do **minidb**. O `CachePaginas` atua acima do `Pager` (M1), mantendo páginas de 4096 bytes em *frames* na memória principal para evitar leituras e escritas repetidas em disco, sem usar nenhuma biblioteca externa de banco de dados.

### Visão geral

- **Linguagem:** Python 3
- **Dependências:** nenhuma (apenas biblioteca padrão: `os` e `collections.OrderedDict`)
- **Tamanho do frame:** 4096 bytes (mesmo tamanho da página em disco)
- **Política de substituição:** LRU (*Least Recently Used*)
- **Política de escrita:** *write-back* com bit de sujeira (*dirty*) na expulsão

### Arquitetura do cache

Toda leitura ou escrita de página passa exclusivamente pelo cache, nunca direto pelo arquivo em disco:


```

Arquivo (.db)   [ p0 ][ p1 ][ p2 ][ p3 ] ... [ p19 ]   (4096 bytes cada)
|           |
v           v
Cache (RAM)     [ frame 0 ][ frame 1 ][ frame 2 ]      (bytearray mutável)
p1         p3        livre

Tabela de páginas: { 1: 0, 3: 1 }   (pagina -> frame)

```

#### Política de substituição (LRU)

Quando o cache enche, sai a página **lida/acessada há mais tempo** (que não esteja fixada). Cada novo acerto (*hit*) move a página para o fim da fila:


```

Capacidade: 3 frames | Sequência de acessos: 1, 2, 3, 1, 4

acesso   fila LRU    ação do cache
1      [1]         falta (miss) -> leu do disco
2      [1, 2]      falta (miss) -> leu do disco
3      [1, 2, 3]   falta (miss) -> cache encheu
1      [2, 3, 1]   acerto (hit) -> sem tocar no disco (pág. 1 foi para o fim)
4      [3, 1, 4]   falta (miss) -> expulsou a pág. 2 (menos usada recentemente)

```

### API

| Método / Função | Descrição |
|---|---|
| `CachePaginas(pager, capacidade=16)` | Inicializa o *buffer pool* com `capacidade` *frames* de 4096 bytes. |
| `fixa(n)` | Fixa (*pin*) a página `n` em memória e devolve a referência direta ao `bytearray` do *frame*. |
| `marca_suja(n)` | Marca a página `n` como modificada (*dirty*) em memória. |
| `solta(n, suja=False)` | Libera (*unpin*) a página `n` para que possa ser expulsa futuramente (opcionalmente marcando como suja). |
| `sincroniza()` | Grava no disco todas as páginas sujas em memória e executa `fsync`. |
| `fecha()` | Chama `sincroniza()` e fecha o arquivo do `Pager`. |
| `varre_registros(cache, n_paginas)` | Percorre todos os registros fixando cada página uma única vez e soltando com `try/finally`. |

#### Validações e garantias (falha alta)

- Solicitar uma página inexistente levanta `ValueError`.
- Se o cache estiver cheio e **todas** as páginas estiverem fixadas (`pin_count > 0`), a próxima falta levanta `RuntimeError` em vez de expulsar uma página em uso.
- Chamar `solta(n)` em uma página não carregada ou já solta levanta `ValueError` / `RuntimeError`.
- Páginas marcadas como sujas são gravadas obrigatoriamente no disco via `Pager.escreve_pagina` antes de o *frame* ser reutilizado na expulsão.
- A soma `acertos + faltas` é sempre igual ao número total de chamadas feitas a `fixa`.

### Exemplo de uso

```python
from pager import Pager
from cache import CachePaginas, escreve_registro_em_buffer, le_registro_do_buffer

pager = Pager("teste.db")
pager.aloca()

cache = CachePaginas(pager, capacidade=4)

# Fixa a página 0, altera o slot 0 e garante o solta() no finally
buf = cache.fixa(0)
try:
    escreve_registro_em_buffer(buf, 0, b"12345678")
finally:
    cache.solta(0, suja=True)

cache.fecha()

# Reabre em outro processo e lê de volta
pager = Pager("teste.db")
cache = CachePaginas(pager, capacidade=4)
buf = cache.fixa(0)
try:
    print(le_registro_do_buffer(buf, 0))  # b'12345678'
finally:
    cache.solta(0)
cache.fecha()

```

### Testes

O script de testes (`test_m2.py`) configura caches reduzidos (3 *frames*) para forçar expulsões e valida:

1. **Acerto (*hit*):** ler a mesma página duas vezes realiza apenas 1 leitura física no disco e devolve a mesma referência de memória.
2. **Expulsão LRU:** com 3 *frames*, acessar `1, 2, 3, 1, 4` expulsa a página `2`.
3. **Página suja (*dirty*):** alterar uma página em memória, forçar sua expulsão, encerrar o programa e reabrir o arquivo confirma que o dado foi persistido em disco.
4. **Proteção contra expulsão fixada:** fixar todos os *frames* e pedir uma página ausente levanta `RuntimeError`.
5. **Medição antes e depois:** compara o total de leituras físicas em duas varreduras completas sobre 20 páginas (510 slots/página) sem cache e com cache.

Para executar:

```bash
python test_m2.py

```

Saída esperada:

```
[OK] Teste 1 - Acerto (hit) e referência única
[OK] Teste 2 - Expulsão LRU
[OK] Teste 3 - Página suja gravada na expulsão e validada após reabertura
[OK] Teste 4 - Erro explícito quando todas as páginas estão fixadas
[OK] Teste 5 - Medição Antes/Depois (2 varreduras em 20 páginas): Sem cache = 20400 leituras | Com cache = 20 leituras

Todos os testes do M2 passaram com sucesso!

```

### Medição antes e depois

Em um cenário com **20 páginas** (510 slots de 8 bytes por página) percorridas em **2 varreduras completas**:

* **Sem cache (lendo o disco a cada registro):** `20.400` leituras físicas de disco.
* **Com cache (20 frames + fixação por página):** `20` leituras físicas na primeira varredura (`faltas = 20`) e `0` leituras físicas na segunda varredura (`acertos = 20`), reduzindo o acesso ao disco em mais de **1.000x**.

### Decisão de projeto mais difícil

Garantir o controle de posse e ciclo de vida dos *frames* em memória por meio do par `fixa` e `solta` (*pin/unpin*) combinado com a devolução direta da referência mutável (`bytearray`) do *frame*, em vez de retornar cópias. Como várias operações podem ler ou alterar a mesma página antes que ela desça ao disco, manter um contador de fixação (`pin_count`) por *frame* e integrar a política LRU (`OrderedDict`) exigiu cuidado para nunca expulsar uma página ainda em uso e, ao mesmo tempo, garantir que qualquer página marcada como suja (`dirty`) seja gravada no disco via `Pager` antes de o *frame* ser reutilizado.

------------------------------------------------------------------------------------------------------------------------------------------------------------


## Módulo 3 — Árvore B+

Índice em disco do **minidb**. A `ArvoreBMais` guarda pares `(chave inteira de 8 bytes, valor de tamanho fixo)` em nós de uma página cada. Todo acesso a página passa pelo `CachePaginas` (M2), com `fixa`/`solta`, e nunca direto pelo `Pager`.

### Formato do nó

```
| Cabeçalho (16 B)                                              | Células ...              |
| tipo u8 | reservado u8 | num_chaves u16 | ligação u32 | 8 B reservados (LSN) |
```

| Tipo | Ligação | Célula | Capacidade (página de 4096 B) |
|---|---|---|---|
| Folha | próxima folha | `chave i64` + `valor` | 255 células com valor de 8 B |
| Interno | filho mais à direita | `filho u32` + `chave i64` | 340 chaves |

O cabeçalho tem os mesmos 16 bytes do M1, e os bytes 8–15 continuam reservados para o LSN.

Convenção das chaves: `filhos[i]` guarda as chaves `< chaves[i]` e `filhos[i+1]` guarda as chaves `>= chaves[i]`.

### Inserção com divisão

```
Folha cheia (máx. 3) recebe 4:   [1 2 3 4]
                                     │ divide ao meio
                     [1 2] ──próxima──► [3 4]      a chave 3 é COPIADA para o pai
                            \        /
                              [ 3 ]                 nova raiz (mesma página da antiga)

Nó interno cheio:  a chave do meio SOBE para o pai e sai do nó.
```

- A inserção é recursiva. Quando um nó divide, ele devolve `(chave_separadora, página_direita)` ao pai, e por isso os nós não precisam de ponteiro para o pai.
- Quando a raiz divide, o conteúdo dela é copiado para uma página nova e a página original vira um nó interno. **A raiz nunca muda de página.**
- As folhas são ligadas entre si, então `varre()` lê todos os registros em ordem sem voltar aos nós internos.

### API

| Método | Descrição |
|---|---|
| `ArvoreBMais.cria(cache)` | Aloca uma raiz vazia e devolve o número da página. |
| `ArvoreBMais(cache, raiz, tam_valor, max_folha=None, max_interno=None)` | Abre a árvore. O fanout padrão vem do tamanho da página; os testes usam valores pequenos para forçar divisões. |
| `busca(chave)` | Devolve o valor, ou `None` se a chave não existir. |
| `insere(chave, valor)` | Insere a chave, dividindo os nós que estourarem. Chave repetida levanta `ChaveDuplicadaError`. |
| `varre()` | Gera os pares `(chave, valor)` em ordem crescente. |
| `altura()` | Número de níveis da árvore. |

### Testes

```bash
python test_m3.py
```

```
[OK] Teste 1 - Busca e inserção em folha sem divisão
[OK] Teste 2 - Divisão de folha cria nova raiz
[OK] Teste 3 - Divisão de nó interno (altura 5, raiz na mesma página)
[OK] Teste 4 - Chave duplicada levanta erro
[OK] Teste 5 - 5000 chaves aleatórias: varredura ordenada e buscas corretas
[OK] Teste 6 - Fanout real (255 por folha, 340 por nó interno) e persistência após reabrir

Todos os testes do M3 passaram com sucesso!
```

------------------------------------------------------------------------------------------------------------------------------------------------------------


## Módulo 4 — Tokenizador, parser e catálogo

Primeira versão do **minidb** que executa SQL de ponta a ponta. O programa lê comandos da entrada padrão, um por linha, e imprime o resultado no formato do enunciado.

### Como rodar

```bash
python minidb.py dados.db < consultas.sql                    # CMD, Linux, macOS
Get-Content consultas.sql | python minidb.py dados.db        # PowerShell
```

```
CREATE TABLE aluno (id INT, matricula INT);   →  OK
INSERT INTO aluno VALUES (1, 20260001);       →  OK 1
SELECT * FROM aluno WHERE id = 1;             →  1|20260001
                                                 (1 linha)
```

- Tipos: `INT` (8 bytes) e `VARCHAR(n)` (n bytes, de 1 a 255).
- `INSERT` aceita várias tuplas: `VALUES (1, 2), (3, 4)` → `OK 2`.
- `WHERE coluna = valor` funciona como filtro simples, sobre uma varredura completa.
- Erros saem como `ERRO: <mensagem>`. Linhas vazias e linhas que começam com `--` são ignoradas.

### Caminho de um comando

```
stdin ──► minidb.py
            └─► executor.BancoDeDados.executa(sql)
                  ├─► analisador.analisa() ──► tokenizador.tokeniza()
                  ├─► catalogo.Catalogo      (tabelas, colunas, raiz, próximo rowid)   página 0
                  └─► arvore_bmais.ArvoreBMais (insere / varre)                         páginas 1+
                        └─► cache.CachePaginas (fixa / solta / sincroniza)
                              └─► pager.Pager (le_pagina / escreve_pagina / aloca)  ──► dados.db
```

| Arquivo | Papel |
|---|---|
| `tokenizador.py` | Quebra a linha em tokens: palavras-chave, identificadores, inteiros, textos `'...'` e símbolos `( ) , ; * =`. |
| `analisador.py` | Parser descendente recursivo que gera `CriaTabela`, `Insere` ou `Seleciona`. |
| `catalogo.py` | Esquema das tabelas, guardado na página 0, e conversão das linhas para bytes (e de volta). |
| `executor.py` | Executa cada comando e grava no disco (`sincroniza`) ao final de cada comando bem-sucedido. |
| `minidb.py` | Ponto de entrada: lê o stdin e imprime as saídas. |

### Catálogo em disco (página 0)

```
| "MINIDB01" (8 B) | reservado (8 B) | num_tabelas u16 | tabela 1 | tabela 2 | ...
tabela = tam u8 | nome | raiz u32 | próximo_rowid u64 | num_colunas u16 | colunas...
coluna = tam u8 | nome | tipo u8 (1=INT, 2=VARCHAR) | tamanho u16
```

Cada tabela é uma árvore B+ (M3) cuja chave é um `rowid` interno, que cresce a cada inserção. O valor guardado é a linha codificada com tamanho fixo.

### Testes

```bash
python test_m4.py
```

```
[OK] Teste 1 - Tokenizador (palavras-chave, identificadores, números, textos, erros)
[OK] Teste 2 - Parser de CREATE TABLE, INSERT e SELECT (e erros de sintaxe)
[OK] Teste 3 - Exemplo do enunciado de ponta a ponta
[OK] Teste 4 - SELECT * com tabela vazia e com várias linhas
[OK] Teste 5 - Catálogo persiste em disco entre execuções
[OK] Teste 6 - 3000 linhas (divisões na árvore B+) lidas em ordem de inserção
[OK] Teste 7 - Erros de tabela, coluna, tipo e tamanho

Todos os testes do M4 passaram com sucesso!
```

------------------------------------------------------------------------------------------------------------------------------------------------------------


## Tópico 1 — Executor e filtro

O `SELECT` deixou de ser um laço fixo no executor. Agora ele vira uma **árvore de operadores no modelo iterador** (Volcano), e um planejador escolhe entre **varredura sequencial** e **varredura por índice**.

### O que o minidb passa a fazer

```sql
SELECT id, nome FROM aluno WHERE nota >= 7 AND (id < 10 OR nome = 'Ana');   -- WHERE completo + projeção
CREATE INDEX idx_matricula ON aluno (matricula);                           -- índice secundário (INT)
EXPLAIN SELECT * FROM aluno WHERE matricula = 20260001;                    -- mostra o plano
EXPLAIN ANALYZE SELECT * FROM aluno WHERE matricula = 20260001;            -- executa e conta páginas
```

- Comparações `=`, `<>` (ou `!=`), `<`, `<=`, `>`, `>=` entre coluna e valor, ou entre duas colunas.
- `AND`, `OR`, `NOT` e parênteses. Precedência: `NOT` > `AND` > `OR`.
- `SELECT col1, col2` além de `SELECT *`.
- `CREATE INDEX` responde `OK n`, com `n` = linhas já indexadas. Todo `INSERT` seguinte mantém o índice.

### Modelo iterador

Todo operador tem `abre()`, `proximo()` e `fecha()`. O topo pede uma linha por vez, e cada operador pede ao filho. Nenhum operador monta a lista inteira em memória.

```
Projecao(nome)                         escolhe as colunas
  Filtro(nota > 5)                     deixa passar só o que satisfaz o resto do WHERE
    VarreduraIndice(aluno.idx: 10 <= matricula < 20)
        └─ índice (árvore B+ com repetidas): desce uma vez, anda pelas folhas da faixa
        └─ para cada rowid: busca a linha na árvore da tabela
```

| Operador | O que faz |
|---|---|
| `VarreduraSequencial` | Lê a árvore da tabela folha por folha (ordem de rowid). |
| `VarreduraIndice` | Percorre só a faixa `[início, fim]` do índice e busca cada linha pelo rowid. |
| `Filtro` | Avalia o predicado (compilado uma vez, com tipos já conferidos). |
| `Projecao` | Monta a linha só com as colunas pedidas. |

### Como o planejador escolhe

1. Quebra o `WHERE` nas partes ligadas por `AND` do nível de cima.
2. Uma parte serve ao índice se for `coluna_indexada op inteiro` (ou `inteiro op coluna`), com `op` em `=`, `<`, `<=`, `>`, `>=`.
3. Se houver, usa `VarreduraIndice` (preferindo a coluna com `=`). As partes da mesma coluna viram uma faixa: `id >= 10 AND id < 20` → `10 <= id < 20`.
4. O resto do `WHERE` vira um `Filtro` em cima.
5. `OR`, `NOT`, `<>` e colunas sem índice ficam com `VarreduraSequencial` + `Filtro`.

### Índice secundário

- É uma árvore B+ do M3 com `permite_duplicadas=True`: chave = valor da coluna, valor = rowid (8 bytes).
- Fica registrado no catálogo (página 0), logo depois das tabelas. Bancos antigos abrem com 0 índices.
- Só em colunas `INT`, porque a chave da árvore é um inteiro de 8 bytes.

### Demonstração

```bash
python gera_dados_demo.py | python minidb.py demo.db     # cria a tabela aluno com 20000 linhas
python minidb.py demo.db --eco < demo.sql                # roteiro da apresentação
```

Trecho da saída:

```
minidb> EXPLAIN ANALYZE SELECT * FROM aluno WHERE matricula = 20272345;
Projecao(*)  [linhas=1]
  Filtro(matricula = 20272345)  [linhas=1]
    VarreduraSequencial(aluno)  [linhas=20000]
páginas lidas: 514

minidb> CREATE INDEX idx_matricula ON aluno (matricula);
OK 20000

minidb> EXPLAIN ANALYZE SELECT * FROM aluno WHERE matricula = 20272345;
Projecao(*)  [linhas=1]
  VarreduraIndice(aluno.idx_matricula: matricula = 20272345)  [linhas=1]
páginas lidas: 5
```

### Arquivos novos e alterados

| Arquivo | Mudança |
|---|---|
| `operadores.py` | **Novo.** Operadores iteradores e compilação do predicado. |
| `planejador.py` | **Novo.** Escolha entre varredura sequencial e por índice. |
| `tokenizador.py` | Operadores `< <= > >= <> !=` e palavras `AND OR NOT INDEX ON EXPLAIN ANALYZE`. |
| `analisador.py` | Árvore de expressão do `WHERE`, projeção, `CREATE INDEX` e `EXPLAIN`. |
| `arvore_bmais.py` | Chaves repetidas e `varre_desde(chave)`. |
| `catalogo.py` | Índices guardados na página 0. |
| `executor.py` | `SELECT` pela árvore de operadores; cria e mantém índices; `EXPLAIN`. |
| `minidb.py` | Opção `--eco` para a demonstração. |

### Testes

```bash
python test_topico1.py
```

```
[OK] Teste 1 - Parser do WHERE (precedência de NOT, AND, OR e parênteses)
[OK] Teste 2 - Modelo iterador: abre/proximo/fecha devolvem uma linha por vez
[OK] Teste 3 - 300 WHERE aleatórios: mesmo resultado com e sem índice (139 usaram índice)
[OK] Teste 4 - id = 12345 em 20000 linhas: 236 páginas sem índice, 4 com índice
[OK] Teste 5 - EXPLAIN: faixa no índice, filtro com o resto, OR e <> sem índice
[OK] Teste 6 - Índice persiste no catálogo e é mantido pelos INSERT seguintes
[OK] Teste 7 - Índice com 2000 repetições por chave espalhadas em várias folhas
[OK] Teste 8 - Erros de tipo, coluna, tabela e índice repetido

Todos os testes do Tópico 1 passaram com sucesso!
```

------------------------------------------------------------------------------------------------------------------------------------------------------------


## Estrutura do repositório

```
.
├── pager.py          # M1 - páginas de 4096 bytes em disco
├── cache.py          # M2 - buffer pool LRU com pin/unpin e bit de sujeira
├── arvore_bmais.py   # M3 - árvore B+ (busca, inserção, divisão de nó)
├── tokenizador.py    # M4 - tokenizador SQL
├── analisador.py     # M4 - parser
├── catalogo.py       # M4 - catálogo na página 0
├── executor.py       # M4 + T1 - execução dos comandos
├── operadores.py     # T1 - operadores no modelo iterador
├── planejador.py     # T1 - varredura sequencial ou por índice
├── minidb.py         # M4 - ponto de entrada (stdin -> stdout)
├── consultas.sql     # exemplo de entrada
├── demo.sql          # T1 - roteiro da apresentação
├── gera_dados_demo.py# T1 - gera as 20000 linhas da demonstração
├── test_m2.py
├── test_m3.py
├── test_m4.py
├── test_topico1.py
├── NOTES.md
└── README.md
```
