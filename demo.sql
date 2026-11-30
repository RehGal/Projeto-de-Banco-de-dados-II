-- ===== 1. WHERE completo: comparações, AND, OR, NOT e projeção =====
SELECT id, nome, nota FROM aluno WHERE id <= 5;
SELECT id, nome FROM aluno WHERE nota = 10 AND nome = 'Kaique' AND id < 300;
SELECT id, nota FROM aluno WHERE (id = 1 OR id = 2) AND NOT nota < 0;
-- ===== 2. Sem índice: varredura sequencial lê a tabela toda =====
EXPLAIN SELECT * FROM aluno WHERE matricula = 20272345;
EXPLAIN ANALYZE SELECT * FROM aluno WHERE matricula = 20272345;
-- ===== 3. Cria o índice e o mesmo SELECT passa a usar varredura por índice =====
CREATE INDEX idx_matricula ON aluno (matricula);
EXPLAIN ANALYZE SELECT * FROM aluno WHERE matricula = 20272345;
SELECT * FROM aluno WHERE matricula = 20272345;
-- ===== 4. Faixa no índice + filtro com o resto do WHERE =====
EXPLAIN SELECT nome FROM aluno WHERE matricula >= 20260010 AND matricula < 20260020 AND nota > 5;
SELECT id, nome, nota FROM aluno WHERE matricula >= 20260010 AND matricula < 20260020 AND nota > 5;
-- ===== 5. OR e <> não usam o índice =====
EXPLAIN SELECT * FROM aluno WHERE matricula = 20260001 OR nota = 10;
-- ===== 6. INSERT novo entra no índice =====
INSERT INTO aluno VALUES (99999, 20299999, 10, 'Novo');
SELECT * FROM aluno WHERE matricula = 20299999;
-- ===== 7. Erros =====
SELECT * FROM aluno WHERE nota = 'dez';
CREATE INDEX idx_nome ON aluno (nome);
