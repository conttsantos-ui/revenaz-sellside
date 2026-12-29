"""Vínculo entre as bases: chave de nome, limpeza dos nomes do CADE e a tabela de vínculos."""
import duckdb
import pytest

from pipeline import entidades
from pipeline.deals import limpa
from pipeline.util import chave_sql


@pytest.fixture()
def con():
    c = duckdb.connect()
    yield c
    c.close()


def chave(con, texto):
    return con.execute(f"SELECT {chave_sql('?')}", [texto]).fetchone()[0]


@pytest.mark.parametrize("nome, esperado", [
    ("Vale S.A.", "VALE"),
    ("JBS S/A", "JBS"),
    ("TIM S A", "TIM"),
    ("Raízen Energia S.A.", "RAIZEN ENERGIA"),
    ("Oi S.A. - Em Recuperação Judicial", "OI"),
    ("Distribuidora Exemplo Ltda.", "DISTRIBUIDORA EXEMPLO"),
    ("Exemplo Comércio EIRELI", "EXEMPLO COMERCIO"),
    # a chave é estrita: "Holding" e "Participações" fazem parte do nome
    ("Itaúsa Holding Participações S.A.", "ITAUSA HOLDING PARTICIPACOES"),
    ("  Açúcar & Álcool   Ltda ", "ACUCAR ALCOOL"),
])
def test_chave_estrita(con, nome, esperado):
    assert chave(con, nome) == esperado


def test_chave_nao_confunde_nomes_parecidos(con):
    assert chave(con, "Alfa Energia S.A.") != chave(con, "Alfa Energia Participações S.A.")
    assert chave(con, "Alfa Energia S.A.") == chave(con, "ALFA ENERGIA SA")


@pytest.mark.parametrize("bruto, limpo", [
    ("Grupo Rede D%u2019Or", "Grupo Rede D’Or"),
    ("BMG GRANITO SOLUC&#807;O&#771;ES EM PAGAMENTO S.A.", "BMG GRANITO SOLUÇÕES EM PAGAMENTO S.A."),
    ('GlaxoSmithKline plc (&quot;GSK&quot;)', 'GlaxoSmithKline plc ("GSK")'),
    (". Grupo TOTVS", "Grupo TOTVS"),
    ("%u201CGrupo Lormont", "Grupo Lormont"),
    ("Grupo Sete Brasil%u201D", "Grupo Sete Brasil"),
    ("Vale S.A.", "Vale S.A."),
    ("  A   B ", "A B"),
    ("“Grupo Y”", "“Grupo Y”"),
    ("   ", None),
    (None, None),
])
def test_limpa(bruto, limpo):
    assert limpa(bruto) == limpo


@pytest.mark.parametrize("nome, esperado", [
    ("Pátria Infraestrutura IV Fundo de Investimento em Participações Multiestratégia", "PATRIA IV"),
    ("FIP Exemplo Capital Semente", "EXEMPLO"),
    ("Exemplo Capital FIP", "EXEMPLO CAPITAL"),
])
def test_chave_de_fundo(con, nome, esperado):
    assert con.execute(f"SELECT {entidades.chave_fip_sql('?')}", [nome]).fetchone()[0] == esperado


def test_vinculos(con):
    con.execute("""
        CREATE TABLE deal AS SELECT * FROM (VALUES ('1'), ('2'), ('3')) t(num);
        CREATE TABLE deal_parte AS SELECT * FROM (VALUES
            ('1', 1, 'Alfa Energia S.A.'),
            ('1', 2, 'Beta Comércio Ltda.'),
            ('2', 1, 'Atlântico Fundo de Investimento em Participações Multiestratégia'),
            ('2', 2, 'Delta Desconhecida Inc.'),
            ('2', 3, 'Gama FIP'),
            ('3', 1, 'Ômega Fundo de Investimento Imobiliário')) t(num, ordem, nome);
        CREATE TABLE empresa AS SELECT * FROM (VALUES
            (100, 'ALFA ENERGIA S.A.', '11.111.111/0001-11', DATE '2010-01-01')) t(cd_cvm, razao_social, cnpj, dt_registro);
        CREATE TABLE fip AS SELECT * FROM (VALUES
            ('ATLANTICO FUNDO DE INVESTIMENTO EM PARTICIPACOES MULTIESTRATEGIA', 'Gestora Um', '22222222000122', 'GESTORA UM'),
            ('GAMA FIP', 'Gestora Um', '22222222000122', 'GESTORA UM'),
            ('OMEGA FUNDO DE INVESTIMENTO EM PARTICIPACOES', 'Gestora Dois', '33333333000133', 'GESTORA DOIS')) t(nome, gestor, cnpj_gestor, gestor_norm);
        CREATE TABLE parte_raiz AS SELECT * FROM (VALUES
            ('Alfa Energia S.A.', '11111111'), ('Beta Comércio Ltda.', '44444444')) t(nome, raiz);
        CREATE TABLE privada AS SELECT * FROM (VALUES ('44444444'), ('11111111')) t(raiz);
    """)
    entidades.build(con)
    v = {nome: (cd, raiz, gid) for nome, cd, raiz, gid in con.execute("SELECT nome, cd_cvm, raiz, gid FROM parte_vinculo").fetchall()}
    assert v["Alfa Energia S.A."] == (100, "11111111", None)
    assert v["Beta Comércio Ltda."] == (None, "44444444", None)
    assert v["Atlântico Fundo de Investimento em Participações Multiestratégia"] == (None, None, "22222222000122")
    assert v["Delta Desconhecida Inc."] == (None, None, None)
    # nome de fundo curto demais para servir de chave fica sem vínculo
    assert v["Gama FIP"] == (None, None, None)
    # um fundo imobiliário não é ligado a uma gestora de FIPs, mesmo com nome parecido
    assert v["Ômega Fundo de Investimento Imobiliário"] == (None, None, None)
    assert con.execute("SELECT num, cd_cvm FROM deal_empresa").fetchall() == [("1", 100)]
    assert sorted(con.execute("SELECT num, raiz FROM deal_privada").fetchall()) == [("1", "11111111"), ("1", "44444444")]
    assert con.execute("SELECT num, gid FROM deal_gestora").fetchall() == [("2", "22222222000122")]
    assert entidades.export(con) == {"deals_com_aberta": 1, "deals_com_fechada": 1, "deals_com_gestora": 1}
