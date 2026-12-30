"""Formulário de referência: a última gravação de cada seção e a ordem das linhas do arquivo."""
import os

import duckdb

from pipeline import cvm, fre


def test_numera_as_linhas_do_csv(tmp_path):
    origem = tmp_path / "fre_cia_aberta_capital_social_2026.csv"
    origem.write_bytes("ID_Documento;Nome\r\n7;Ação\r\n\r\n7;B\r\n8;C".encode("utf-8"))
    copia = cvm._numbered(origem)
    assert copia.name == "fre_cia_aberta_capital_social_2026.linhas.csv"
    # o cabeçalho ganha a coluna; linha em branco não conta; o conteúdo de cada linha fica como veio
    assert copia.read_bytes() == "linha;ID_Documento;Nome\r\n1;7;Ação\r\n2;7;B\r\n3;8;C".encode("utf-8")
    assert duckdb.connect().execute(f"SELECT linha, Nome FROM {cvm.csv(copia)} ORDER BY CAST(linha AS INTEGER)").fetchall() == [
        ("1", "Ação"), ("2", "B"), ("3", "C")]
    # a cópia só é refeita quando o arquivo de origem muda
    quando = copia.stat().st_mtime_ns
    assert cvm._numbered(origem).stat().st_mtime_ns == quando
    origem.write_bytes(b"ID_Documento;Nome\n9;Z\n")
    os.utime(origem, ns=(quando + 10**9, quando + 10**9))
    assert cvm._numbered(origem).read_bytes() == b"linha;ID_Documento;Nome\n1;9;Z\n"


def test_ultimo_trecho():
    # uma gravação só: nada a cortar, mesmo com a mesma pessoa em linhas vizinhas
    assert fre.ultimo_trecho([]) == (0, 1, True)
    assert fre.ultimo_trecho(list("abcd")) == (0, 1, True)
    assert fre.ultimo_trecho(list("abbcd")) == (0, 1, True)
    # três gravações iguais: vale a terceira
    assert fre.ultimo_trecho(list("abc" * 3)) == (6, 3, True)
    # a composição muda de uma gravação para outra (entra d, sai b; depois entra e no começo)
    assert fre.ultimo_trecho(list("abc" + "adc" + "eadc")) == (6, 3, False)
    assert fre.ultimo_trecho(list("abc" + "adc" + "adce")) == (6, 3, True)
    # a mesma pessoa duas vezes seguidas dentro da última gravação não abre gravação nova
    assert fre.ultimo_trecho(list("abc" + "abbc")) == (3, 2, True)
    # quem saiu sem que ninguém volte logo depois: o trecho final leva linhas da gravação anterior, e fica marcado
    inicio, gravacoes, seguro = fre.ultimo_trecho(list("abcx" + "yzbc"))
    assert (inicio, seguro) == (3, False) and gravacoes == 2


def _secao(con, pasta, nome, coluna, linhas):
    con.execute(f"CREATE OR REPLACE TABLE t (ID_Documento VARCHAR, {coluna} VARCHAR, valor VARCHAR)")
    con.executemany("INSERT INTO t VALUES (?, ?, ?)", linhas)
    con.execute(f"COPY t TO '{pasta}/fre_{nome}.parquet' (FORMAT parquet)")


def test_ultima_gravacao_pela_numeracao(tmp_path):
    con = duckdb.connect()
    _secao(con, tmp_path, "acionistas", "ID_Acionista", [
        # documento 10: uma gravação (saltos pequenos são da própria árvore de acionistas)
        ("10", "500", "a"), ("10", "501", "b"), ("10", "509", "c"),
        # documento 20: três gravações; a última tem uma linha a mais
        ("20", "1000", "x1"), ("20", "1001", "y1"),
        ("20", "5000", "x2"), ("20", "5001", "y2"),
        ("20", "9000", "x3"), ("20", "9001", "y3"), ("20", "9040", "z3"),
        # documento 30: uma linha só
        ("30", "77", "u"),
    ])
    got = con.execute(f"SELECT ID_Documento, valor FROM {fre.secao(tmp_path, 'acionistas')} ORDER BY 1, 2").fetchall()
    assert got == [("10", "a"), ("10", "b"), ("10", "c"), ("20", "x3"), ("20", "y3"), ("20", "z3"), ("30", "u")]
    # as colunas são as do arquivo, sem as auxiliares
    cols = [c[0] for c in con.execute(f"DESCRIBE SELECT * FROM {fre.secao(tmp_path, 'acionistas')}").fetchall()]
    assert cols == ["ID_Documento", "ID_Acionista", "valor"]
    # o salto que separa duas gravações é bem maior que o de dentro de uma
    assert fre.SALTO >= 50


def test_prepara_escolhe_o_documento_e_registra_as_gravacoes(tmp_path):
    con = duckdb.connect()
    con.execute("""CREATE TABLE idx (CD_CVM VARCHAR, ID_DOC VARCHAR, DT_REFER VARCHAR, VERSAO VARCHAR, DT_RECEB VARCHAR,
                                    LINK_DOC VARCHAR)""")
    con.execute("""INSERT INTO idx VALUES
        ('000001', '10', '2025-12-31', '9', '2026-01-10', 'a'), ('000001', '11', '2026-12-31', '2', '2026-06-01', 'b'),
        ('000001', '12', '2026-12-31', '10', '2026-09-01', 'c'),
        -- duas entregas com o mesmo exercício e a mesma versão: vale a recebida por último
        ('000002', '20', '2026-12-31', '1', '2026-03-05', 'd'), ('000002', '21', '2026-12-31', '1', '2026-05-29', 'e'),
        ('000003', '30', '2026-12-31', '1', '2026-05-29', 'f')""")
    con.execute(f"COPY idx TO '{tmp_path}/fre_idx.parquet' (FORMAT parquet)")
    _secao(con, tmp_path, "acionistas", "ID_Acionista", [
        ("12", "100", "a"), ("12", "101", "b"),
        ("21", "1000", "x1"), ("21", "1001", "y1"), ("21", "7000", "x2"), ("21", "7001", "y2"), ("21", "7002", "z2"),
        ("20", "10", "velho"), ("20", "900", "velho")])
    _secao(con, tmp_path, "participacoes", "ID_Sociedade", [("21", "40", "s1"), ("21", "41", "s2")])
    _secao(con, tmp_path, "capital", "ID_Capital_Social", [("21", "1", "k1"), ("21", "600", "k2"), ("21", "1300", "k3")])
    _secao(con, tmp_path, "auditor", "ID_Auditor", [("12", "5", "aud")])
    con.execute("""CREATE TABLE adm (ID_Documento VARCHAR, Nome VARCHAR, Orgao_Administracao VARCHAR,
                                    Cargo_Eletivo_Ocupado VARCHAR, ano_arquivo INTEGER, linha BIGINT)""")
    nomes = ["Ana", "Bia", "Caio"] + ["Ana", "Davi", "Caio"]          # duas gravações: sai Bia, entra Davi
    con.executemany("INSERT INTO adm VALUES ('21', ?, 'Diretoria', 'Diretor', 2026, ?)", [(n, 50 + i) for i, n in enumerate(nomes)])
    # documento de uma gravação só: a mesma pessoa duas vezes não é cortada
    con.executemany("INSERT INTO adm VALUES ('12', ?, 'Diretoria', 'Diretor', 2026, ?)", [(n, 10 + i) for i, n in enumerate("ABAC")])
    con.execute(f"COPY adm TO '{tmp_path}/fre_administradores.parquet' (FORMAT parquet)")

    fre.prepara(con, tmp_path)
    assert con.execute("SELECT cd_cvm, id_doc, link FROM fre_doc ORDER BY 1").fetchall() == [(1, "12", "c"), (2, "21", "e"), (3, "30", "f")]
    assert con.execute("SELECT * FROM fre_gravacao ORDER BY cd_cvm, secao").fetchall() == [
        (2, "acionistas", 2, 5, 3, True), (2, "administradores", 2, 6, 3, True), (2, "capital", 3, 3, 1, True)]
    assert con.execute("SELECT * FROM fre_admin_corte").fetchall() == [(2, 53)]
    nivel, texto = fre.descreve([r[1:] for r in con.execute("SELECT * FROM fre_gravacao WHERE cd_cvm = 2").fetchall()])
    assert nivel == "nota" and texto.count("vezes") == 3
    assert "acionistas 2 vezes (3 de 5 linhas ficam); capital social 3 vezes (1 de 3 linhas ficam); administradores 2 vezes" in texto


def test_descreve():
    assert fre.descreve([])[0] == "ok"
    nivel, texto = fre.descreve([("administradores", 3, 36, 15, False), ("acionistas", 3, 30, 10, True)])
    assert nivel == "atencao" and "ponto de corte não é certo" in texto
    assert texto.index("acionistas 3 vezes") < texto.index("administradores 3 vezes")
    # a seção de auditores serve para reconhecer o documento, mas o terminal não a lê: fica fora do aviso
    nivel, texto = fre.descreve([("auditor", 3, 6, 2, True), ("capital", 3, 10, 4, True)])
    assert nivel == "nota" and "capital social 3 vezes (4 de 10 linhas ficam)" in texto and "auditores" not in texto
    nivel, texto = fre.descreve([("auditor", 2, 2, 1, True)])
    assert nivel == "ok" and texto.endswith("gravada mais de uma vez, só a de auditores.")
