"""Empresas fechadas: o universo de alvos e compradores fora da bolsa, a partir do cadastro da Receita.

Entram as sociedades com matriz ativa que passam em pelo menos um corte de porte (regime de lucro
real, capital social, rede de filiais) ou têm um vínculo que interessa a um mandato: fundo de
investimento no quadro societário, financiamento do BNDES, registro na CVM ou participação em ato
de concentração notificado ao CADE.

O capital social é declaratório e tem erros grosseiros no cadastro (há centenas de sociedades com
R$ 999.999.999.999,99). Por isso o corte por capital exige porte "demais" (nem micro nem pequena
empresa) e o capital acima de R$ 1 bilhão só é aceito com outra evidência de porte: registro na CVM,
controle estatal ou, até R$ 100 bilhões, lucro real, contrato com o BNDES ou ato de concentração no
CADE. Sem ela o capital fica vazio — a empresa continua no universo se outro critério a sustenta.
"""
from __future__ import annotations

import csv
from pathlib import Path

import duckdb

from . import config
from .util import chave_sql, log, shard

RFB = config.WAREHOUSE / "rfb"
REF = Path(__file__).parent / "ref"

# Naturezas jurídicas de sociedades; o cadastro tem ainda órgãos públicos, associações, condomínios,
# fundos, consórcios e sociedades em conta de participação, que não são alvo nem comprador.
SOCIEDADES = (2011, 2038, 2046, 2054, 2062, 2143, 2178, 2232, 2240, 2305, 2313)
ANONIMAS = (2046, 2054)
CORTES = {
    "capital_lucro_real": 1e6,  # no lucro real (obrigatório acima de R$ 78 milhões de receita)
    "filiais_lucro_real": 3,    # no lucro real, sem ser micro ou pequena, com rede de filiais
    "capital_sa": 5e6,          # sociedades anônimas
    "capital": 30e6,            # qualquer sociedade
    "filiais": 10,              # estabelecimentos ativos além da matriz
}
CAPITAL_CONFERIDO = 1e9     # acima disso o capital declarado precisa de outra evidência de porte
CAPITAL_MAXIMO = 100e9
ESTATAIS = (2011, 2038)     # empresa pública e sociedade de economia mista
PORTE_DEMAIS = 5
SOCIOS_POR_EMPRESA = 12
# Ordem do quadro societário: pessoas jurídicas, depois sócios estrangeiros, do mais antigo para o mais novo. O fim
# da lista só desempata, para a mesma base dar sempre o mesmo arquivo.
ORDEM_SOCIOS = ("(tipo = 1) DESC, (tipo = 3) DESC, dt_entrada, nome, qualificacao NULLS LAST, raiz_socio NULLS LAST, "
                "pais NULLS LAST, fundo NULLS LAST")
NOME_MINIMO = 6            # letras para aceitar o vínculo de uma parte do CADE citada sem a forma societária
CAPITAL_DOMINANTE = 50e6   # capital que desempata razões sociais repetidas (ver _partes_cade)
SHARDS = 128

# Qualificações do quadro societário que indicam sócio (e não só administrador) e sócio no exterior.
QUALIF_SOCIO = (22, 23, 24, 25, 28, 31, 37, 38, 47, 48, 49, 52, 53, 55, 56, 57, 65, 66, 74, 78, 79)
QUALIF_EXTERIOR = (37, 38, 55, 56, 57, 66, 70, 71, 72, 73, 74, 75, 79)

# Situações especiais do cadastro → rótulo curto.
ESPECIAL = {
    "RECUPERACAO JUDICIAL": "Recuperação judicial", "FALIDO": "Falida", "EM LIQUIDACAO": "Em liquidação",
    "LIQUIDACAO EXTRA-JUDICIAL": "Liquidação extrajudicial", "LIQUIDACAO JUDICIAL": "Liquidação judicial",
    "INTERVENCAO": "Sob intervenção",
}


def _in(values) -> str:
    return "(" + ", ".join(str(v) for v in values) + ")"


def _ready() -> bool:
    return all(any((RFB / name).glob("*.parquet")) for name in ("empresa", "estabelecimento", "socio"))


def build(con: duckdb.DuckDBPyConnection) -> None:
    from .export import has

    if not _ready():
        log("privadas: cadastro da Receita ainda não carregado (rode `load --only rfb`)")
        return
    emp, est, soc = (f"'{RFB}/{name}/*.parquet'" for name in ("empresa", "estabelecimento", "socio"))
    lr = (f"(SELECT cnpj_basico, ano FROM '{RFB}/lucro_real.parquet' "
          f"WHERE ano >= (SELECT max(ano) - 1 FROM '{RFB}/lucro_real.parquet'))"
          if (RFB / "lucro_real.parquet").exists() else "(SELECT NULL::VARCHAR AS cnpj_basico, NULL::INTEGER AS ano WHERE false)")
    raiz = "substr(regexp_replace(cnpj, '\\D', '', 'g'), 1, 8)"

    # Fundos de investimento: a natureza jurídica do cadastro e os FIPs registrados na CVM.
    fips = f"UNION SELECT {raiz} FROM fip WHERE cnpj IS NOT NULL" if has(con, "fip") else ""
    con.execute(f"CREATE OR REPLACE TEMP TABLE raiz_fundo AS SELECT cnpj_basico AS raiz FROM {emp} WHERE natureza = 2224 {fips}")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE com_fundo AS
        SELECT DISTINCT cnpj_basico AS raiz FROM {soc} WHERE tipo = 1 AND cnpj_socio IN (SELECT raiz FROM raiz_fundo)
    """)
    con.execute("CREATE OR REPLACE TEMP TABLE raiz_cvm AS " + (
        f"SELECT {raiz} AS raiz, min(cd_cvm) AS cd FROM empresa WHERE cnpj IS NOT NULL GROUP BY 1"
        if has(con, "empresa") else "SELECT NULL::VARCHAR AS raiz, NULL::INTEGER AS cd WHERE false"))
    con.execute("CREATE OR REPLACE TEMP TABLE raiz_bndes AS " + (
        "SELECT raiz, sum(valor ORDER BY valor) AS valor FROM bndes_operacao "
        "WHERE natureza NOT LIKE 'ADMINISTRAÇÃO PÚBLICA%' GROUP BY 1"
        if has(con, "bndes_operacao") else "SELECT NULL::VARCHAR AS raiz, NULL::DOUBLE AS valor WHERE false"))

    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE matriz AS
        SELECT cnpj_basico, cnpj_basico || cnpj_ordem || cnpj_dv AS cnpj, nullif(nome_fantasia, '') AS fantasia,
               dt_inicio, cnae, cnae_secundarios, uf, municipio, nullif(situacao_especial, '') AS situacao_especial
        FROM {est} WHERE matriz AND situacao = 2
        QUALIFY row_number() OVER (PARTITION BY cnpj_basico ORDER BY cnpj_ordem) = 1
    """)
    _partes_cade(con, emp)

    c = CORTES
    # Capital plausível: até R$ 1 bilhão vale o declarado; acima disso só com outra evidência de porte.
    capital = f"""CASE WHEN e.capital IS NULL OR e.capital <= 0 THEN NULL
                       WHEN e.capital <= {CAPITAL_CONFERIDO} THEN e.capital
                       WHEN v.cd IS NOT NULL OR e.natureza IN {_in(ESTATAIS)} THEN e.capital
                       WHEN e.capital <= {CAPITAL_MAXIMO} AND (lr.ano IS NOT NULL OR b.valor IS NOT NULL OR k.raiz IS NOT NULL) THEN e.capital
                  END"""
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE cand AS
        WITH rede AS (
            SELECT cnpj_basico, count(*) FILTER (WHERE NOT matriz) AS filiais, count(DISTINCT uf) AS ufs
            FROM {est} WHERE situacao = 2 GROUP BY 1
        ), base AS (
            SELECT e.cnpj_basico AS raiz, m.cnpj, e.razao_social AS razao, m.fantasia, e.natureza, {capital} AS capital,
                   e.porte, m.cnae, m.cnae_secundarios, m.uf, m.municipio, m.dt_inicio,
                   coalesce(r.filiais, 0) AS filiais, coalesce(r.ufs, 1) AS ufs, lr.ano AS lucro_real, m.situacao_especial,
                   (f.raiz IS NOT NULL) AS fundo_socio, v.cd AS cd_cvm, b.valor AS bndes, coalesce(k.atos, 0) AS cade
            FROM {emp} e
            JOIN matriz m USING (cnpj_basico)
            LEFT JOIN rede r USING (cnpj_basico)
            LEFT JOIN {lr} lr USING (cnpj_basico)
            LEFT JOIN com_fundo f ON f.raiz = e.cnpj_basico
            LEFT JOIN raiz_cvm v ON v.raiz = e.cnpj_basico
            LEFT JOIN raiz_bndes b ON b.raiz = e.cnpj_basico
            LEFT JOIN raiz_cade k ON k.raiz = e.cnpj_basico
            WHERE e.natureza IN {_in(SOCIEDADES)}
        )
        SELECT * FROM base
        WHERE (lucro_real IS NOT NULL AND capital >= {c['capital_lucro_real']})
           OR (lucro_real IS NOT NULL AND porte = {PORTE_DEMAIS} AND filiais >= {c['filiais_lucro_real']})
           OR (porte = {PORTE_DEMAIS} AND (capital >= {c['capital']} OR (natureza IN {_in(ANONIMAS)} AND capital >= {c['capital_sa']})))
           OR filiais >= {c['filiais']}
           OR fundo_socio OR cd_cvm IS NOT NULL OR bndes IS NOT NULL OR cade > 0
    """)
    # Controle: o que o quadro societário deixa ver. Numa S.A. ele costuma listar só administradores.
    con.execute(f"""
        CREATE OR REPLACE TABLE privada AS
        WITH s AS (
            SELECT s.cnpj_basico AS raiz, count(*) AS socios,
                   bool_or(s.tipo = 1 AND rf.raiz IS NULL) AS tem_pj,
                   bool_or(s.tipo = 3 OR s.qualificacao IN {_in(QUALIF_EXTERIOR)}) AS tem_exterior,
                   bool_or(s.qualificacao IN {_in(QUALIF_SOCIO)}) AS tem_socio
            FROM {soc} s LEFT JOIN raiz_fundo rf ON rf.raiz = s.cnpj_socio
            WHERE s.cnpj_basico IN (SELECT raiz FROM cand)
            GROUP BY 1
        )
        SELECT c.*, coalesce(s.socios, 0) AS socios,
               CASE WHEN c.fundo_socio THEN 'F'
                    WHEN c.natureza IN {_in(ESTATAIS)} THEN 'U'
                    WHEN s.tem_exterior OR c.natureza = 2178 THEN 'E'
                    WHEN s.tem_pj THEN 'G'
                    WHEN c.natureza = 2143 THEN 'C'
                    WHEN c.natureza IN {_in(ANONIMAS)} AND NOT coalesce(s.tem_socio, false) THEN 'A'
                    WHEN s.socios > 0 THEN 'P'
               END AS controle
        FROM cand c LEFT JOIN s USING (raiz)
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE privada_socio AS
        SELECT DISTINCT s.cnpj_basico AS raiz, s.nome, s.tipo, s.cnpj_socio AS raiz_socio, s.qualificacao,
               s.dt_entrada, nullif(s.pais, '') AS pais, (rf.raiz IS NOT NULL) AS fundo
        FROM {soc} s LEFT JOIN raiz_fundo rf ON rf.raiz = s.cnpj_socio
        WHERE s.cnpj_basico IN (SELECT raiz FROM privada) AND s.nome IS NOT NULL
    """)
    n, sa, lreal, fundo, cade, soc_n = con.execute(f"""
        SELECT count(*), count(*) FILTER (WHERE natureza IN {_in(ANONIMAS)}), count(*) FILTER (WHERE lucro_real IS NOT NULL),
               count(*) FILTER (WHERE fundo_socio), count(*) FILTER (WHERE cade > 0), (SELECT count(*) FROM privada_socio) FROM privada
    """).fetchone()
    log(f"privadas: {n:,} empresas ({sa:,} S.A., {lreal:,} no lucro real, {fundo:,} com fundo no quadro, "
        f"{cade:,} partes em atos de concentração) e {soc_n:,} sócios e administradores")


def _partes_cade(con: duckdb.DuckDBPyConnection, emp: str) -> None:
    """``parte_raiz``: o nome de cada parte de ato de concentração → raiz do CNPJ.

    O CADE publica só o nome. Ele encontra a empresa quando: (1) é a razão social de uma companhia registrada
    na CVM; (2) uma única sociedade com matriz ativa usa aquela razão social; ou (3) entre as homônimas há uma
    dominante — capital de pelo menos R$ 50 milhões e cem vezes o da segunda (a "JBS S/A" e a pequena "JBS
    Ltda."). Fora disso o nome fica sem vínculo: melhor nenhum que o errado.
    """
    from .export import has

    if not has(con, "deal_parte"):
        con.execute("CREATE OR REPLACE TABLE parte_raiz (nome VARCHAR, raiz VARCHAR)")
        con.execute("CREATE OR REPLACE TEMP TABLE raiz_cade AS SELECT NULL::VARCHAR AS raiz, 0 AS atos WHERE false")
        return
    limpo = "trim(regexp_replace(upper(strip_accents(nome)), '[^A-Z0-9]+', ' ', 'g'))"
    cvm = (f"""SELECT {chave_sql('razao_social')} AS chave,
                      arg_max(substr(regexp_replace(cnpj, '\\D', '', 'g'), 1, 8),
                              (coalesce(dt_registro, DATE '1900-01-01'), cd_cvm)) AS raiz
               FROM empresa WHERE cnpj IS NOT NULL AND razao_social IS NOT NULL GROUP BY 1"""
           if has(con, "empresa") else "SELECT NULL::VARCHAR AS chave, NULL::VARCHAR AS raiz WHERE false")
    con.execute(f"""
        CREATE OR REPLACE TABLE parte_raiz AS
        WITH nomes AS (
            -- nome completo (com forma societária) vale mesmo curto; uma sigla solta precisa de mais letras
            SELECT DISTINCT nome, {chave_sql('nome')} AS chave, {limpo} <> {chave_sql('nome')} AS com_forma FROM deal_parte
        ), ativas AS (
            SELECT e.cnpj_basico AS raiz, {chave_sql('e.razao_social')} AS chave, coalesce(e.capital, 0) AS capital
            FROM {emp} e JOIN matriz m USING (cnpj_basico) WHERE e.natureza IN {_in(SOCIEDADES)}
        ), por_chave AS (
            SELECT chave, count(*) AS n, arg_max(raiz, (capital, raiz)) AS raiz, max(capital) AS maior,
                   coalesce((list(capital ORDER BY capital DESC))[2], 0) AS segunda
            FROM ativas WHERE chave IN (SELECT chave FROM nomes) GROUP BY 1
        ), receita AS (
            SELECT chave, raiz FROM por_chave
            WHERE n = 1 OR (maior >= {CAPITAL_DOMINANTE} AND maior >= 100 * greatest(segunda, 1))
        ), cvm AS ({cvm})
        SELECT n.nome, coalesce(c.raiz, r.raiz) AS raiz
        FROM nomes n LEFT JOIN cvm c USING (chave) LEFT JOIN receita r USING (chave)
        WHERE coalesce(c.raiz, r.raiz) IN (SELECT cnpj_basico FROM matriz)
          AND (n.com_forma OR c.raiz IS NOT NULL OR length(n.chave) >= {NOME_MINIMO}) AND length(n.chave) >= 2
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE raiz_cade AS
        SELECT r.raiz, count(DISTINCT p.num) AS atos FROM deal_parte p JOIN parte_raiz r USING (nome) GROUP BY 1
    """)


def _lookup(con, name: str) -> dict:
    path = RFB / f"{name}.parquet"
    if not path.exists():
        return {}
    return {str(int(k)) if str(k).isdigit() else str(k): v for k, v in
            con.execute(f"SELECT codigo, descricao FROM '{path}' WHERE descricao IS NOT NULL "
                        "ORDER BY codigo, descricao").fetchall()}


def _cnae_ref() -> tuple[list, dict]:
    secoes: dict[str, list] = {}
    divisoes: dict[str, str] = {}
    with open(REF / "cnae_divisoes.csv", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh, delimiter=";"):
            secoes.setdefault(row["secao"], [row["secao"], row["secao_nome"], []])[2].append(row["divisao"])
            divisoes[row["divisao"]] = row["divisao_nome"]
    return list(secoes.values()), divisoes


def export(con: duckdb.DuckDBPyConnection) -> dict:
    from .export import dump, has, table

    if not has(con, "privada"):
        return {}
    municipios = _lookup(con, "municipios")
    nomes = sorted({v for v in municipios.values()})
    pos = {nome: i for i, nome in enumerate(nomes)}
    especial = "CASE " + " ".join(f"WHEN situacao_especial = '{k}' THEN '{v}'" for k, v in ESPECIAL.items()) + " ELSE '' END"
    # Vazios viram 0 ou "" (e não null) para o índice ficar menor; o terminal desfaz ao ler.
    idx = table(con, f"""
        SELECT raiz AS r, razao AS n, CASE WHEN fantasia IS NULL OR fantasia = razao THEN '' ELSE fantasia END AS f,
               natureza AS nj, coalesce(round(capital), 0) AS cap, coalesce(cnae, 0) AS cnae, coalesce(uf, '') AS uf,
               municipio AS m, coalesce(year(dt_inicio), 0) AS ano, filiais AS fil, ufs,
               CASE WHEN lucro_real IS NOT NULL THEN 1 ELSE 0 END AS lr, coalesce(controle, '') AS ct,
               coalesce(round(bndes), 0) AS bn, coalesce(cd_cvm, 0) AS cd, {especial} AS esp, socios AS ns, cade AS ac
        FROM privada ORDER BY capital DESC NULLS LAST, razao, raiz
    """)
    m_col = idx["cols"].index("m")
    for row in idx["rows"]:
        row[m_col] = pos.get(municipios.get(str(row[m_col])), -1) if row[m_col] is not None else -1
    snapshot = (RFB / "snapshot.txt").read_text(encoding="utf-8").strip() if (RFB / "snapshot.txt").exists() else None
    size = dump("privadas.json", {
        **idx, "municipios": nomes, "naturezas": _lookup(con, "naturezas"), "qualificacoes": _lookup(con, "qualificacoes"),
        "paises": _lookup(con, "paises"), "fatias": SHARDS, "snapshot": snapshot, "cortes": CORTES,
        "socios_por_empresa": SOCIOS_POR_EMPRESA,
    })

    # Detalhe por empresa (CNPJ da matriz, atividades secundárias, quadro societário), em fatias pela raiz.
    shards: list[dict] = [{} for _ in range(SHARDS)]
    for raiz, cnpj, secundarios in con.execute("SELECT raiz, cnpj, cnae_secundarios FROM privada ORDER BY raiz").fetchall():
        sec = [int(x) for x in (secundarios or "").split(",") if x.strip().isdigit()][:12]
        shards[shard(raiz, SHARDS)][raiz] = {"c": cnpj, "s": sec, "q": []}
    socios = con.execute(f"""
        SELECT raiz, nome, tipo, raiz_socio, qualificacao, strftime(dt_entrada, '%Y-%m'), pais, fundo
        FROM privada_socio
        QUALIFY row_number() OVER (PARTITION BY raiz ORDER BY {ORDEM_SOCIOS}) <= {SOCIOS_POR_EMPRESA}
        ORDER BY raiz, {ORDEM_SOCIOS}
    """).fetchall()
    for raiz, nome, tipo, raiz_socio, qualif, entrada, pais, fundo in socios:
        shards[shard(raiz, SHARDS)][raiz]["q"].append(
            [nome, tipo or 0, raiz_socio or 0, qualif or 0, entrada or 0, int(pais) if pais and pais.isdigit() else 0, 1 if fundo else 0])
    extra = sum(dump(f"privadas/s{i:03d}.json", part, by_key=True) for i, part in enumerate(shards))

    # Vínculo inverso: em que empresas do universo cada pessoa jurídica aparece como sócia.
    inv: dict[str, list] = {}
    for raiz_socio, nome, raizes in con.execute("""
        -- o nome da sócia é o mais frequente entre os registros; no empate, o primeiro em ordem alfabética
        WITH s AS (SELECT raiz_socio, nome, raiz FROM privada_socio WHERE tipo = 1 AND raiz_socio IS NOT NULL),
        nome AS (
            SELECT raiz_socio, nome FROM (SELECT raiz_socio, nome, count(*) AS n FROM s GROUP BY 1, 2)
            QUALIFY row_number() OVER (PARTITION BY raiz_socio ORDER BY n DESC, nome) = 1
        )
        SELECT s.raiz_socio, min(n.nome), list(DISTINCT s.raiz ORDER BY s.raiz)
        FROM s JOIN nome n USING (raiz_socio) GROUP BY 1 ORDER BY 1
    """).fetchall():
        inv[raiz_socio] = [nome, raizes]
    inv_size = dump("privadas/inv.json", inv, by_key=True)

    secoes, divisoes = _cnae_ref()
    usados = {str(code) for (code,) in con.execute("SELECT DISTINCT cnae FROM privada WHERE cnae IS NOT NULL").fetchall()}
    for shard_ in shards:
        for det in shard_.values():
            usados.update(str(code) for code in det["s"])
    classes = {k: v for k, v in _lookup(con, "cnaes").items() if k in usados}
    dump("cnae.json", {"secoes": secoes, "divisoes": divisoes, "classes": classes})
    log(f"export: privadas.json — {len(idx['rows']):,} empresas ({size / 1e6:.1f} MB), {len(socios):,} sócios em "
        f"{SHARDS} fatias ({extra / 1e6:.1f} MB), {len(inv):,} sócias pessoa jurídica ({inv_size / 1e6:.1f} MB)")
    return {"privadas": len(idx["rows"])}
