"""Documentos eventuais da CVM: o que é repetição sai, documento diferente fica; a ordem não depende da leitura."""
from datetime import date as D

import duckdb
import pytest

from pipeline import documentos, export, fundos

LINK = ("https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?Tela=ext&descTipo=IPE&CodigoInstituicao=1"
        "&numProtocolo={p}&numSequencia={s}&numVersao={v}")
PART = "Aquisição/Alienação de Participação Acionária (art. 12 da Res. CVM 44)"


def doc(cd, dia, protocolo, versao=1, *, categoria="Fato Relevante", tipo=None, especie=None, assunto="Aquisição da Alvo S.A."):
    return (cd, f"Companhia {cd}", dia, dia, categoria, tipo, especie, assunto, f"IPE{protocolo}", versao,
            LINK.format(p=protocolo, s=protocolo + 7, v=versao))


def eventos(tmp_path, monkeypatch, linhas):
    """Roda o estágio sobre um índice de mentira e devolve a base com a tabela ``evento``."""
    (tmp_path / "cvm").mkdir(exist_ok=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE ipe (cd_cvm INTEGER, companhia VARCHAR, dt_referencia DATE, dt_entrega DATE, categoria VARCHAR, "
                "tipo VARCHAR, especie VARCHAR, assunto VARCHAR, protocolo VARCHAR, versao INTEGER, link VARCHAR)")
    con.executemany("INSERT INTO ipe VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", linhas)
    con.execute(f"COPY ipe TO '{tmp_path / 'cvm' / 'ipe.parquet'}' (FORMAT parquet)")
    monkeypatch.setattr(documentos, "W", tmp_path / "cvm")
    documentos.build(con)
    return con


def protocolos(con, where="true"):
    return [p for (p,) in con.execute(f"SELECT protocolo FROM evento WHERE {where} ORDER BY protocolo").fetchall()]


def test_documentos_diferentes_no_mesmo_dia_ficam_todos(tmp_path, monkeypatch):
    dia = D(2026, 12, 22)
    con = eventos(tmp_path, monkeypatch, [
        # duas declarações de participação relevante no mesmo dia, de acionistas diferentes, sem assunto
        doc(1, dia, 1603596, categoria="Comunicado ao Mercado", tipo=PART, especie="Aquisição", assunto=None),
        doc(1, dia, 1604159, categoria="Comunicado ao Mercado", tipo=PART, especie="Aquisição", assunto=None),
        # o acordo de acionistas e o seu aditivo
        doc(2, dia, 1700001, categoria="Acordo de Acionistas", assunto=""),
        doc(2, dia, 1700002, categoria="Acordo de Acionistas", assunto=""),
        # o mesmo comunicado em português e em inglês
        doc(3, dia, 1800001, categoria="Comunicado ao Mercado", assunto="Participação em live"),
        doc(3, dia, 1800002, categoria="Comunicado ao Mercado", assunto="Participação em live"),
    ])
    assert protocolos(con) == [1603596, 1604159, 1700001, 1700002, 1800001, 1800002]
    assert con.execute("SELECT count(*) FROM evento WHERE classe = 'PART' AND list_contains(tags, 'compra_participacao')").fetchone()[0] == 2


def test_reapresentacao_no_mesmo_dia_fica_a_ultima_versao(tmp_path, monkeypatch):
    dia = D(2026, 9, 18)
    con = eventos(tmp_path, monkeypatch, [
        doc(1, dia, 100, 1), doc(1, dia, 101, 2),                                  # corrigido no mesmo dia: fica a versão 2
        doc(2, dia, 200, 1), doc(2, dia, 201, 2), doc(2, dia, 202, 3),              # fila de três versões: fica a 3
        doc(3, dia, 300, 1), doc(3, D(2026, 9, 20), 301, 2),                        # reapresentado dois dias depois: os dois ficam
        doc(4, dia, 400, 1), doc(4, dia, 401, 2, assunto="Aquisição da Alvo S.A. (republicação)"),  # assunto mudou: os dois
        doc(5, dia, 500, 1), doc(5, dia, 501, 1), doc(5, dia, 502, 2),              # dois documentos e uma reapresentação: não
    ])                                                                             # dá para saber qual foi trocado, ficam os três
    assert protocolos(con, "cd_cvm = 1") == [101]
    assert protocolos(con, "cd_cvm = 2") == [202]
    assert protocolos(con, "cd_cvm = 3") == [300, 301]
    assert protocolos(con, "cd_cvm = 4") == [400, 401]
    assert protocolos(con, "cd_cvm = 5") == [500, 501, 502]


def test_linha_repetida_do_mesmo_protocolo_conta_uma_vez(tmp_path, monkeypatch):
    dia = D(2026, 6, 24)
    con = eventos(tmp_path, monkeypatch, [doc(1, dia, 900), doc(1, dia, 900), doc(1, dia, 900)])
    assert protocolos(con) == [900]


def test_documento_antigo_sem_versao_no_indice(tmp_path, monkeypatch):
    """Até 2010 o índice não traz versão nem protocolo de entrega; o número do link basta."""
    dia = D(2010, 1, 4)
    linhas = [(7, "Antiga S.A.", dia, dia, "Fato Relevante", None, None, "Incorporação da Controlada", None, None,
               LINK.format(p=p, s=0, v=0)) for p in (226439, 226442)]
    con = eventos(tmp_path, monkeypatch, linhas)
    assert protocolos(con) == [226439, 226442]
    assert con.execute("SELECT bool_and(ma) FROM evento").fetchone()[0]


@pytest.mark.parametrize("ordem", [1, -1])
def test_ordem_dos_documentos_nao_depende_da_leitura(tmp_path, monkeypatch, ordem):
    """No mesmo dia vale o protocolo de entrega (o último primeiro), venha o índice na ordem que vier."""
    dia = D(2026, 11, 11)
    linhas = [doc(1, dia, p, assunto=a) for p, a in ((1587981, "Remuneração aos acionistas"), (1587982, "Projeções revisadas"),
                                                    (999, "Aquisição de controle da Alvo"))]
    con = eventos(tmp_path, monkeypatch, linhas[::ordem])
    con.execute("CREATE TABLE empresa (cd_cvm INTEGER)")
    con.execute("INSERT INTO empresa VALUES (1)")
    vistos = [p for (p,) in con.execute(f"SELECT protocolo FROM evento ORDER BY {export.RECENTE}").fetchall()]
    assert vistos == [1587982, 1587981, 999]


def test_gestora_tem_nome_e_estrategia_com_criterio_no_empate():
    con = duckdb.connect()
    con.execute("CREATE TABLE fip (cnpj VARCHAR, gestor VARCHAR, cnpj_gestor VARCHAR, gestor_norm VARCHAR, tipo VARCHAR, ativo BOOLEAN, "
                "pl DOUBLE, pl_suspeito BOOLEAN, capital_suspeito BOOLEAN, capital_comprometido DOUBLE, capital_integralizado DOUBLE, "
                "capital_a_chamar DOUBLE, dt_registro DATE)")
    fundo = lambda cnpj, gestor, cg, tipo, pl, ativo=True: (cnpj, gestor, cg, gestor.upper(), tipo, ativo, pl, False, False, pl, pl, 0.0, D(2020, 1, 1))
    linhas = [
        # dois fundos de cada estratégia: ganha a de maior patrimônio
        fundo("01", "Gestora Um Ltda", "G1", "Infraestrutura", 100e6), fundo("02", "Gestora Um Ltda", "G1", "Infraestrutura", 50e6),
        fundo("03", "Gestora Um Ltda.", "G1", "Private equity", 300e6), fundo("04", "Gestora Um Ltda.", "G1", "Private equity", 10e6),
        # empate também no patrimônio: ordem alfabética
        fundo("05", "Gestora Dois", "G2", "Venture capital", 20e6), fundo("06", "Gestora Dois", "G2", "Imobiliário", 20e6),
        # fundo encerrado não conta para a estratégia
        fundo("07", "Gestora Três", None, "Private equity", 5e6), fundo("08", "Gestora Três", None, "Infraestrutura", 900e6, ativo=False),
    ]
    for ordem in (linhas, linhas[::-1]):
        con.execute("DELETE FROM fip")
        con.executemany("INSERT INTO fip VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", ordem)
        fundos.gestoras(con)
        got = {i: (n, t, f) for i, n, t, f in con.execute("SELECT id, nome, tipo_predominante, fundos FROM gestora").fetchall()}
        assert got == {"G1": ("Gestora Um Ltda", "Private equity", 4), "G2": ("Gestora Dois", "Imobiliário", 2),
                       "nome:GESTORA TRÊS": ("Gestora Três", "Private equity", 1)}
