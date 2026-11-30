"""M4 - Tokenizador: transforma uma linha de SQL em uma lista de tokens."""
from dataclasses import dataclass

PALAVRAS_CHAVE = {
    "CREATE", "TABLE", "INSERT", "INTO", "VALUES", "SELECT", "FROM", "WHERE",
    "INT", "INTEGER", "VARCHAR", "CHAR",
    "AND", "OR", "NOT", "INDEX", "ON", "EXPLAIN", "ANALYZE",
}
SIMBOLOS = set("(),;*=<>")
SIMBOLOS_DUPLOS = {"<=", ">=", "<>", "!="}


class ErroSintaxe(Exception):
    pass


@dataclass(frozen=True)
class Token:
    tipo: str      # PALAVRA, IDENT, INTEIRO, TEXTO, SIMBOLO, FIM
    valor: object
    pos: int


def tokeniza(sql):
    tokens, i, n = [], 0, len(sql)
    while i < n:
        c = sql[i]
        if c.isspace():
            i += 1
        elif c.isalpha() or c == "_":
            inicio = i
            while i < n and (sql[i].isalnum() or sql[i] == "_"):
                i += 1
            palavra = sql[inicio:i]
            if palavra.upper() in PALAVRAS_CHAVE:
                tokens.append(Token("PALAVRA", palavra.upper(), inicio))
            else:
                tokens.append(Token("IDENT", palavra.lower(), inicio))
        elif c.isdigit() or (c == "-" and i + 1 < n and sql[i + 1].isdigit()):
            inicio = i
            i += 1
            while i < n and sql[i].isdigit():
                i += 1
            tokens.append(Token("INTEIRO", int(sql[inicio:i]), inicio))
        elif c == "'":
            inicio, i, chars = i, i + 1, []
            while True:
                if i >= n:
                    raise ErroSintaxe(f"texto não terminado na posição {inicio}")
                if sql[i] == "'":
                    if i + 1 < n and sql[i + 1] == "'":   # '' representa uma aspa
                        chars.append("'")
                        i += 2
                        continue
                    i += 1
                    break
                chars.append(sql[i])
                i += 1
            tokens.append(Token("TEXTO", "".join(chars), inicio))
        elif sql[i:i + 2] in SIMBOLOS_DUPLOS:
            tokens.append(Token("SIMBOLO", sql[i:i + 2], i))
            i += 2
        elif c in SIMBOLOS:
            tokens.append(Token("SIMBOLO", c, i))
            i += 1
        else:
            raise ErroSintaxe(f"caractere inesperado '{c}' na posição {i}")
    tokens.append(Token("FIM", None, n))
    return tokens
