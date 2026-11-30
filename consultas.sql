CREATE TABLE aluno (id INT, matricula INT, nome VARCHAR(30));
INSERT INTO aluno VALUES (1, 20260001, 'Kaique'), (2, 20260002, 'Renata');
INSERT INTO aluno VALUES (3, 20260003, 'Ana');
SELECT * FROM aluno;
SELECT * FROM aluno WHERE id = 1;
