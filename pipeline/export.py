"""Etapa ``export``: grava em ``app/data`` os arquivos estáticos que o terminal lê.

Formato: JSON compacto. Tabelas grandes vão como ``{"cols": [...], "rows": [[...]]}``
(nomes de coluna uma única vez). Valores monetários em R$ mil, inteiros.

Arquivos
--------
``meta.json``            data de geração, cobertura e contagens de cada base
``empresas.json``        índice de companhias com o retrato financeiro (screener, busca, comps)
``empresa/pNN.json``     detalhe por companhia, agrupado em pacotes (``cd_cvm % nº de pacotes``)
``eventos.json``         fatos relevantes e comunicados de M&A, OPAs, laudos e acordos
``participacoes.json``   mudanças de participação relevante (art. 12)
``fundos.json``          FIPs e gestoras
``ofertas.json``         ofertas públicas e ranking de coordenadores
``deals.json``           atos de concentração do CADE (se carregados)
``privadas/*.json``      universo de empresas privadas da Receita (se carregado)
``macro.json``           séries macroeconômicas do IBGE e do Banco Central (se carregadas)
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import shutil
from collections import defaultdict
from pathlib import Path

import duckdb

from . import acoes, auditoria, config, fin, mercado
from .fundos import CAPITAL_SUSPEITO
from .util import log

OUT = config.APP_DATA
TARGET_PACK_BYTES = 420_000


def pack_count(total_bytes: int) -> int:
    """Número de pacotes de ``empresa/``: o primeiro primo que dá pacotes de até ``TARGET_PACK_BYTES`` em média.

    Primo de propósito: o código CVM termina em dígito verificador e anda em passos regulares, de modo que um divisor
    composto (81, por exemplo) deixa pacotes vazios e outros com o triplo do tamanho.
    """
    n = max(11, math.ceil(total_bytes / TARGET_PACK_BYTES))
    while any(n % k == 0 for k in range(2, math.isqrt(n) + 1)):
        n += 1
    return n
STATEMENT_YEARS = 6       # exercícios "como reportado" no detalhe da companhia
QUARTERS = 24             # trimestres padronizados no detalhe
EVENTS_PER_COMPANY = 80
# Documentos do mais recente para o mais antigo; no mesmo dia, pelo protocolo de entrega (o último primeiro).
RECENTE = "dt_entrega DESC, protocolo DESC NULLS LAST, link DESC"

_IPE_LINK = re.compile(r"numProtocolo=(\d+)&numSequencia=(\d+)&numVersao=(\d+)")


# --------------------------------------------------------------------------- utilitários


def _clean(value, digits: int | None = None):
    if value is None:
        return None
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        if digits is None:
            return int(round(value))
        value = round(value, digits)
        return int(value) if value == int(value) and digits == 0 else value
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()[:10]
    return value


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _encode(obj) -> str:
    """JSON compacto com um registro por linha nas tabelas (``rows``): dá para ler e comparar versões."""
    if isinstance(obj, dict):
        parts = []
        for key, value in obj.items():
            if key == "rows" and isinstance(value, list):
                parts.append('"rows":[\n' + ",\n".join(_json(r) for r in value) + "\n]")
            else:
                parts.append(_json(key) + ":" + _encode(value))
        return "{" + ",".join(parts) + "}"
    return _json(obj)


def dump(name: str, obj, *, by_key: bool = False) -> int:
    """Grava ``obj`` em ``app/data``. ``by_key`` põe cada chave do objeto de topo em sua própria linha."""
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if by_key:
        text = "{\n" + ",\n".join(_json(k) + ":" + _json(v) for k, v in obj.items()) + "\n}"
    else:
        text = _encode(obj)
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def table(con: duckdb.DuckDBPyConnection, sql: str, *, decimals: dict[str, int] | None = None) -> dict:
    """Roda ``sql`` e devolve ``{"cols": [...], "rows": [[...]]}``; floats viram inteiros
    salvo as colunas listadas em ``decimals`` (nome → casas)."""
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    dec = decimals or {}
    places = [dec.get(c) for c in cols]
    rows = [[_clean(v, p) if isinstance(v, float) else _clean(v) for v, p in zip(row, places)]
            for row in cur.fetchall()]
    return {"cols": cols, "rows": rows}


def has(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    return con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [name]
    ).fetchone()[0] > 0


def ipe_link(link: str | None):
    """Links do ENET têm sempre a mesma forma: guardar só os três números economiza ~130 bytes por linha."""
    if not link:
        return None
    m = _IPE_LINK.search(link)
    return [int(m.group(1)), int(m.group(2)), int(m.group(3))] if m else link


# --------------------------------------------------------------------------- companhias


def export_empresas(con) -> dict:
    data = table(con, """
        SELECT cd_cvm AS cd, nome, razao_social AS razao, nome_comercial AS ali, cnpj,
               coalesce(array_to_string(tickers, ' '), '') AS tk,
               setor, uf,
               CASE situacao WHEN 'ATIVO' THEN 'A' WHEN 'CANCELADA' THEN 'C' ELSE 'S' END AS sit,
               right(categoria, 1) AS cat, controle AS ctrl, holding AS hold, segmento AS seg,
               left(tpl, 1) AS tpl, CASE base WHEN 'LTM' THEN 'LTM' WHEN 'Exercício' THEN 'FY' END AS base,
               dt_base AS dt,
               receita AS rec, lucro_bruto AS lb, ebit, ebitda, lucro_liquido AS ll,
               lucro_controlador AS llc, fco, capex, dividendos_pagos AS div,
               ativo_total AS at, coalesce(caixa, 0) + coalesce(aplicacoes, 0) AS cx,
               divida_bruta AS db, divida_liquida AS dl, patrimonio_liquido AS pl, minoritarios AS mino,
               receita_0 AS rec0, receita_1 AS rec1, receita_3 AS rec3, ebitda_0 AS ebitda0, ebitda_1 AS ebitda1,
               receita_ltm_ant AS rec_ant, ebitda_ltm_ant AS ebitda_ant, lucro_ltm_ant AS ll_ant,
               empregados AS emp, free_float AS ff,
               acoes_total AS acoes, acoes_tesouraria AS tes, on_total AS q_on, pn_total AS q_pn,
               acoes_estado AS q_est, acoes_fonte AS q_fonte, acoes_alt AS q_alt, acoes_fator AS q_k, acoes_t0 AS q_t0,
               year(dt_ult_exercicio) AS fy, exercicios AS nfy,
               year(dt_registro) AS reg, year(dt_cancelamento) AS canc,
               {aud} AS aud
        FROM empresa
        ORDER BY receita DESC NULLS LAST, nome, cd_cvm
    """.format(aud="(SELECT count(*) FROM auditoria a WHERE a.cd_cvm = empresa.cd_cvm AND a.nivel = 'atencao')"
               if has(con, "auditoria") else "NULL"), decimals={"ff": 1, "q_k": 6})
    priced = _add_quotes(con, data)
    size = dump("empresas.json", data)
    log(f"export: empresas.json — {len(data['rows']):,} companhias ({priced:,} com valor de mercado), {size / 1e3:.0f} KB")
    return {"empresas": len(data["rows"]), "cotadas": priced}


def _add_quotes(con, data: dict) -> int:
    """Acrescenta a cada companhia as cotações (``cot``), a composição da unit (``un``) e a receita do valor de mercado.

    ``cot``  = [[código, classe, cotação, data, fundos, base, fonte, rara], ...]; ``base`` = 1 quando a cotação é
               anterior a um grupamento ou desdobramento que a contagem de ações já reflete (ver
               ``acoes.price_basis``); ``fonte`` = 'b3' (fechamento oficial do pregão) ou 'cvm' (fim de mês,
               carteiras de fundos); ``rara`` = 1 quando o papel não tem negociação regular (``mercado.rara``)
    ``b3``   = [[código, média de 90 dias, pregões na média, giro médio de 21 pregões, de 63 pregões, dias com
               negócio nos 63, pregões contados, máxima de 52 semanas, mínima, desde quando, data do evento que
               reinicia média e faixa, fechamento anterior, data dele, CODBDI, letras do evento, data da última
               variação extrema sem evento, variação], ...] — só com o arquivo da B3 (ver ``b3.resumo``)
    ``un``   = [ordinárias, preferenciais] de cada unit, quando a companhia tem unit
    ``capr`` = [[código, multiplicador], ...]: quantas ações de hoje cada cotação multiplica
    ``capx`` = 1 quando a receita é uma aproximação (ver ``mercado.cap_recipe``)

    Valor de mercado em reais = Σ cotação × multiplicador × (``q_k`` se a cotação é da base antiga, senão 1):
    cotação anterior ao evento multiplica a contagem anterior, nunca a nova. Quem aplica o fator é quem tem a
    cotação na mão (``store.valuation`` na página), porque cotação do dia e cotação digitada já vêm na base nova.
    """
    data["cols"] += ["cot", "un", "capr", "capx", "b3"]
    quotes: dict[int, list] = defaultdict(list)
    weigh: dict[str, tuple] = {}
    stats: dict[int, list] = defaultdict(list)
    units: dict[int, tuple[int, int]] = {}
    old_basis = auditoria.price_bases(con)
    last = None
    if has(con, "cotacao"):
        cols = auditoria._columns(con, "cotacao")
        sourced = "fonte" in cols
        rara = "rara" if "rara" in cols else "false"
        for cd, tk, cl, px, d, nf, fonte, giro, thin in con.execute(
                f"SELECT cd_cvm, ticker, classe, preco, dt, fundos, fonte, giro, {rara} FROM cotacao "
                "ORDER BY cd_cvm, fonte = 'b3' DESC, giro DESC NULLS LAST, fundos DESC, ticker" if sourced else
                "SELECT cd_cvm, ticker, classe, preco, dt, fundos, 'cvm', NULL, false FROM cotacao ORDER BY cd_cvm, fundos DESC, ticker").fetchall():
            quotes[cd].append([tk, cl, round(px, 4), d.isoformat(), nf, 1 if tk in old_basis else 0, fonte, 1 if thin else 0])
            weigh[tk] = (mercado.peso(fonte, nf, giro), d)
            last = d if last is None or d > last else last
        units = {cd: (a, b) for cd, a, b in con.execute("SELECT cd_cvm, n_on, n_pn FROM unit").fetchall()}
        if sourced and has(con, "b3_resumo"):
            extra = "evento, salto, salto_var" if "salto" in auditoria._columns(con, "b3_resumo") else "NULL, NULL, NULL"
            for r in con.execute(f"""
                SELECT cd_cvm, ticker, media90, dias90, giro21, giro63, dias63, pregoes63, max52, min52, desde, quebra, px_ant, dt_ant, bdi,
                       {extra}
                FROM b3_resumo ORDER BY cd_cvm, coalesce(giro63, giro21) DESC NULLS LAST, ticker
            """).fetchall():
                stats[r[0]].append([r[1], _clean(r[2], 4), r[3], _clean(r[4], 0), _clean(r[5], 0), r[6], r[7], _clean(r[8], 4),
                                    _clean(r[9], 4), _clean(r[10]), _clean(r[11]), _clean(r[12], 4), _clean(r[13]), r[14],
                                    r[15], _clean(r[16]), _clean(r[17], 4)])
    col = {c: i for i, c in enumerate(data["cols"])}
    priced = 0
    for row in data["rows"]:
        cd = row[col["cd"]]
        q = quotes.get(cd)
        recipe = None
        if q:
            recipe = mercado.cap_recipe(row[col["q_on"]], row[col["q_pn"]], row[col["acoes"]], row[col["tes"]],
                                        {t[0]: (t[1], weigh[t[0]][0], mercado.recente(weigh[t[0]][1], last), bool(t[7])) for t in q},
                                        units.get(cd))
        priced += recipe is not None
        row += [q, list(units[cd]) if cd in units else None,
                [[t, round(m)] for t, m in recipe[0]] if recipe else None,
                (1 if recipe[1] else 0) if recipe else None,
                stats.get(cd)]
    return priced


def _series(rows, period_cols: int, metrics: list[str]) -> dict:
    """Linhas (período..., métricas...) de uma companhia → colunas paralelas."""
    out = {"p": [_clean(r[0]) for r in rows]}
    if period_cols == 2:
        out["m"] = [r[1] for r in rows]
    out["v"] = {m: [_clean(r[period_cols + i]) for r in rows] for i, m in enumerate(metrics)}
    # métricas sem nenhum valor (ex.: EBITDA de banco) não precisam viajar
    out["v"] = {k: v for k, v in out["v"].items() if any(x is not None for x in v)}
    return out


def export_packs(con) -> dict:
    metrics = fin.FLOW + fin.STOCK + ["ebitda", "divida_bruta", "divida_liquida"]
    mcols = ", ".join(metrics)

    anual = defaultdict(list)
    for row in con.execute(f"SELECT cd_cvm, dt_fim, meses, {mcols} FROM fin_anual ORDER BY cd_cvm, dt_fim").fetchall():
        anual[row[0]].append(row[1:])
    tri = defaultdict(list)
    for row in con.execute(f"""
        SELECT cd_cvm, dt_fim, {mcols} FROM (
            SELECT *, row_number() OVER (PARTITION BY cd_cvm ORDER BY dt_fim DESC) AS rn FROM fin_tri
        ) WHERE rn <= {QUARTERS} ORDER BY cd_cvm, dt_fim
    """).fetchall():
        tri[row[0]].append(row[1:])

    # Demonstrações como reportadas: últimos exercícios, contas até o 4º nível com algum valor.
    rep: dict[int, dict] = defaultdict(lambda: {"p": [], "rows": defaultdict(dict), "ds": {}})
    cur = con.execute(f"""
        WITH docs AS (
            SELECT cd_cvm, dt_fim, row_number() OVER (PARTITION BY cd_cvm ORDER BY dt_fim DESC) AS rn
            FROM fin_anual
        )
        -- código usado em duas linhas da mesma demonstração (raro): as duas somam, com as duas descrições
        SELECT f.cd_cvm, f.stmt, f.cd_conta, string_agg(DISTINCT f.ds_conta, ' + ' ORDER BY f.ds_conta) AS ds_conta,
               f.dt_refer, sum(f.vl ORDER BY f.vl) AS vl
        FROM fin_raw f JOIN docs d ON d.cd_cvm = f.cd_cvm AND d.dt_fim = f.dt_refer
        WHERE f.doc = 'DFP' AND d.rn <= {STATEMENT_YEARS} AND f.stmt IN ('DRE', 'BPA', 'BPP', 'DFC')
          AND f.dt_fim = f.dt_refer
        GROUP BY f.cd_cvm, f.stmt, f.cd_conta, f.dt_refer
        ORDER BY f.cd_cvm, f.dt_refer, f.stmt, f.cd_conta
    """)
    while batch := cur.fetchmany(200_000):
        for cd, stmt, conta, ds, ref, vl in batch:
            r = rep[cd]
            period = ref.isoformat()
            if not r["p"] or r["p"][-1] != period:
                if period not in r["p"]:
                    r["p"].append(period)
            key = (stmt, conta)
            r["rows"][key][period] = vl
            r["ds"][key] = ds  # fica a descrição do exercício mais recente

    acionistas = defaultdict(list)
    for row in con.execute("""
        SELECT cd_cvm, id, id_pai, nome, tipo_pessoa, cnpj, pct_on, pct_pn, pct_total, controlador, acordo,
               nacionalidade, dt_alteracao
        FROM empresa_acionista
        ORDER BY cd_cvm, id_pai NULLS FIRST, pct_total DESC NULLS LAST, id
    """).fetchall():
        cd, id_, pai, nome, tp, cnpj, on, pn, tot, ctrl, acordo, nac, alt = row
        acionistas[cd].append([id_, pai, nome, tp, cnpj, _clean(on, 2), _clean(pn, 2), _clean(tot, 2),
                               1 if ctrl else 0, 1 if acordo else 0, nac, _clean(alt)])
    admins = defaultdict(list)
    for row in con.execute("""
        SELECT cd_cvm, nome, orgao, cargo, coalesce(outro_cargo, complemento), dt_eleicao, mandato
        FROM empresa_admin
        ORDER BY cd_cvm, CASE WHEN orgao ILIKE '%Diretoria%' THEN 0 WHEN orgao ILIKE '%Conselho de Adm%' THEN 1 ELSE 2 END,
                 cargo, nome, orgao, dt_eleicao DESC NULLS LAST, mandato, coalesce(outro_cargo, complemento)
    """).fetchall():
        admins[row[0]].append([row[1], row[2], row[3], row[4], _clean(row[5]), row[6]])
    part = defaultdict(list)
    for row in con.execute("""
        SELECT cd_cvm, nome, cnpj, pct, tipo, uf, pais, valor_contabil, cd_cvm_investida, atividade
        FROM empresa_participacao
        ORDER BY cd_cvm, pct DESC NULLS LAST, nome, cnpj, tipo, uf, pais, valor_contabil, cd_cvm_investida, atividade
    """).fetchall():
        part[row[0]].append([row[1], row[2], _clean(row[3], 2), row[4], row[5], row[6], _clean(row[7]), row[8],
                             (row[9] or "")[:160] or None])
    eventos = defaultdict(list)
    for row in con.execute(f"""
        SELECT cd_cvm, dt_entrega, classe, assunto, tags, link FROM (
            SELECT *, row_number() OVER (PARTITION BY cd_cvm ORDER BY {RECENTE}) AS rn FROM evento
            WHERE classe <> 'PART'
        ) WHERE rn <= {EVENTS_PER_COMPANY} ORDER BY cd_cvm, rn
    """).fetchall():
        eventos[row[0]].append([_clean(row[1]), row[2], (row[3] or "")[:220], row[4], ipe_link(row[5])])
    tickers = defaultdict(list)
    for cd, t, cl, merc, seg in con.execute(
            "SELECT cd_cvm, ticker, classe, mercado, segmento FROM empresa_ticker ORDER BY cd_cvm, fundos DESC, ticker").fetchall():
        tickers[cd].append([t, cl, merc, seg])
    precos, detentores = _market_details(con)
    diarios = _daily_prices(con)
    docs = defaultdict(dict)
    for cd, doc, ref, link in con.execute(f"""
        SELECT cd_cvm, doc, dt_refer, link FROM read_parquet('{config.WAREHOUSE}/cvm/fin/idx_*.parquet')
        -- duas entregas com a mesma versão (acontece): vale a recebida por último
        QUALIFY row_number() OVER (PARTITION BY cd_cvm, doc ORDER BY dt_refer DESC, versao DESC,
                                                                     dt_receb DESC NULLS LAST, id_doc DESC) = 1
    """).fetchall():
        docs[cd][doc.lower()] = [_clean(ref), link]

    cad_cols = ["razao_social", "nome", "cnpj", "situacao", "categoria", "setor", "setor_cvm", "holding", "controle",
                "municipio", "uf", "pais", "dt_registro", "dt_constituicao", "dt_cancelamento",
                "motivo_cancelamento", "situacao_emissor", "auditor", "atividade", "site", "mes_exercicio",
                "dri_nome", "dri_email", "segmento", "empregados", "free_float", "acionistas_pf", "acionistas_pj",
                "acionistas_inst", "dt_acoes", "on_total", "pn_total", "acoes_total", "acoes_tesouraria",
                "acoes_fonte", "acoes_estado", "acoes_alt", "acoes_alt_dt", "acoes_eps", "acoes_fator", "acoes_t0",
                "base", "dt_base", "consol", "tpl", "fre_dt", "fre_link"]
    checks: dict[int, list] = defaultdict(list)
    if has(con, "auditoria"):
        order = {k: i for i, k in enumerate(auditoria.ITEMS)}
        for cd, item, nivel, texto in con.execute(
                "SELECT cd_cvm, item, nivel, texto FROM auditoria ORDER BY cd_cvm, item, nivel, texto").fetchall():
            checks[cd].append([item, nivel, texto])
        for items in checks.values():
            items.sort(key=lambda x: order.get(x[0], 99))
    details: dict[int, dict] = {}
    for row in con.execute(f"SELECT cd_cvm, {', '.join(cad_cols)} FROM empresa").fetchall():
        cd = row[0]
        places = {"free_float": 1, "acoes_fator": 6}
        cad = {c: _clean(v, places[c]) if c in places else _clean(v) for c, v in zip(cad_cols, row[1:]) if v is not None}
        cad["tickers"] = tickers.get(cd, [])
        cad["docs"] = docs.get(cd, {})
        if cd in checks:
            cad["aud"] = checks[cd]
        d = {"cd": cd, "cad": cad}
        if cd in anual:
            d["anual"] = _series(anual[cd], 2, metrics)
        if cd in tri:
            d["tri"] = _series(tri[cd], 1, metrics)
        if cd in rep:
            r = rep[cd]
            periods = sorted(r["p"])
            stmts: dict[str, list] = {"DRE": [], "BPA": [], "BPP": [], "DFC": []}
            for (stmt, conta) in sorted(r["rows"]):
                vals = [_clean(r["rows"][(stmt, conta)].get(p)) for p in periods]
                if not any(vals):
                    continue  # conta do plano fixo sem valor em nenhum exercício
                stmts[stmt].append([conta, r["ds"][(stmt, conta)], vals])
            d["rep"] = {"p": periods, **{k.lower(): v for k, v in stmts.items() if v}}
        for key, src in (("acionistas", acionistas), ("admins", admins), ("part", part), ("eventos", eventos),
                         ("px", precos), ("pxd", diarios), ("hold", detentores)):
            if cd in src:
                d[key] = src[cd]
        details[cd] = d

    total = sum(len(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode()) for d in details.values())
    n_packs = pack_count(total)
    packs: dict[int, dict] = defaultdict(dict)
    for cd, d in sorted(details.items()):      # ordem fixa dentro do pacote: mesma base, mesmo arquivo
        packs[cd % n_packs][str(cd)] = d
    folder = OUT / "empresa"
    if folder.exists():
        shutil.rmtree(folder)
    biggest = 0
    for i in range(n_packs):
        biggest = max(biggest, dump(f"empresa/p{i:03d}.json", packs.get(i, {}), by_key=True))
    log(f"export: empresa/ — {len(details):,} companhias em {n_packs} pacotes "
        f"({total / 1e6:.1f} MB no total, maior pacote {biggest / 1e3:.0f} KB)")
    return {"pacotes": n_packs}


def _daily_prices(con) -> dict[int, list]:
    """Fechamentos diários da B3 de cada companhia, sem ajuste por proventos nem por grupamento ou desdobramento.

    ``pxd`` = [[código, primeira data, [dias corridos desde a primeira data, ...], [fechamento, ...]], ...], na
    ordem das cotações em uso. Só existe quando o arquivo da B3 foi carregado.
    """
    out: dict[int, list] = defaultdict(list)
    if not has(con, "b3_fechamento") or not has(con, "b3_resumo"):
        return out
    series: dict[tuple[int, str], list] = defaultdict(list)
    for cd, tk, d, px in con.execute("SELECT cd_cvm, ticker, dt, preco FROM b3_fechamento ORDER BY cd_cvm, ticker, dt").fetchall():
        series[(cd, tk)].append((d, px))
    for cd, tk in con.execute(
            "SELECT cd_cvm, ticker FROM b3_resumo ORDER BY cd_cvm, coalesce(giro63, giro21) DESC NULLS LAST, ticker").fetchall():
        pts = series.get((cd, tk))
        if pts:
            d0 = pts[0][0]
            out[cd].append([tk, d0.isoformat(), [(d - d0).days for d, _ in pts], [round(px, 2) for _, px in pts]])
    return out


def _market_details(con) -> tuple[dict, dict]:
    """Série mensal de cotações e fundos detentores de cada companhia.

    ``px``   = [[código, [["AAAA-MM", cotação], ...]], ...] — só classes ainda negociadas; quando o código
               muda (ELET3 → AXIA3) a série continua sob o código atual.
    ``hold`` = {dt, n, vl, pct, g: [[gestora, fundos, valor, %], ...], f: [[fundo, gestora, código, valor, %], ...]}
               com valores em reais e % sobre o total de ações da companhia. Quando a B3 marcou grupamento,
               bonificação ou desdobramento depois da data das carteiras, o total é o do balanço mais próximo dessa
               data (``acoes.count_on``) e vai em ``base`` = [data do balanço, ações]; ``base`` = 0 quando nenhum
               balanço serve, e aí as participações ficam em branco. ``over`` = 1 quando a soma das posições
               passa do total de ações: sinal de contagem errada, e as participações também ficam em branco.
    """
    precos: dict[int, list] = {}
    detentores: dict[int, dict] = {}
    if not has(con, "preco_mensal"):
        return precos, detentores
    last = con.execute("SELECT max(dt) FROM preco_mensal").fetchone()[0]
    series: dict[tuple[int, str], list] = defaultdict(list)
    for cd, suffix, d, px, tk, nf in con.execute("""
        -- dois códigos da mesma classe no mês (troca de código): vale o que mais fundos carregam; no empate, o último em ordem alfabética
        SELECT cd_cvm, substr(ticker, 5), dt, arg_max(preco, (fundos, ticker)), arg_max(ticker, (fundos, ticker)), max(fundos)
        FROM preco_mensal GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
    """).fetchall():
        series[(cd, suffix)].append((d, px, tk, nf))
    by_company: dict[int, list] = defaultdict(list)
    for (cd, _), pts in series.items():
        if last is None or (last - pts[-1][0]).days > 100:
            continue  # classe que deixou de ser negociada
        by_company[cd].append((pts[-1][3], pts[-1][2], [[p[0].isoformat()[:7], round(p[1], 2)] for p in pts]))
    for cd, items in by_company.items():
        precos[cd] = [[tk, pts] for _, tk, pts in sorted(items, key=lambda x: (-x[0], x[1]))]

    units = {cd: a + b for cd, a, b in con.execute("SELECT cd_cvm, n_on, n_pn FROM unit").fetchall()}
    shares = dict(con.execute("SELECT cd_cvm, acoes_total FROM empresa WHERE acoes_total > 0").fetchall())
    # Carteira anterior a um grupamento ou desdobramento: a participação se mede sobre a contagem da mesma base.
    old_basis = auditoria.price_bases(con, fonte="cvm")
    if old_basis:
        quoted: dict[int, list] = defaultdict(list)
        for cd, tk in con.execute(
                f"SELECT cd_cvm, ticker FROM {'cotacao_cvm' if has(con, 'cotacao_cvm') else 'cotacao'}").fetchall():
            quoted[cd].append(tk)
        for cd, k in con.execute(
                "SELECT cd_cvm, acoes_fator FROM empresa WHERE acoes_fator IS NOT NULL AND acoes_total > 0").fetchall():
            if quoted[cd] and all(t in old_basis for t in quoted[cd]):
                shares[cd] *= k
    rows = defaultdict(list)
    for row in con.execute("""
        SELECT cd_cvm, ticker, cnpj, fundo, coalesce(gestor, 'Gestor não informado'), coalesce(cnpj_gestor, gestor, ''), qt, vl, dt
        FROM detentor ORDER BY cd_cvm, vl DESC, cnpj, ticker
    """).fetchall():
        rows[row[0]].append(row[1:])
    # Evento marcado pela B3 depois da data das carteiras: a participação se mede sobre a contagem daquela data.
    marcados: dict[int, list] = defaultdict(list)
    balancos: dict[int, list] = defaultdict(list)
    if has(con, "b3_evento") and has(con, "acoes_balanco"):
        for cd, d, k in con.execute(
                "SELECT cd_cvm, dt, exp(avg(ln(razao) ORDER BY razao)) FROM b3_evento WHERE razao > 0 "
                "GROUP BY 1, 2 ORDER BY 1, 2").fetchall():
            marcados[cd].append((d, k))
        for cd, d, x in con.execute("SELECT cd_cvm, dt, total FROM acoes_balanco ORDER BY 1, 2").fetchall():
            balancos[cd].append((d, x))
    now = dict(con.execute("SELECT cd_cvm, acoes_total FROM empresa WHERE acoes_total > 0").fetchall())
    for cd, items in rows.items():
        total_shares = shares.get(cd)
        base = None
        if any(d > items[0][7] for d, _ in marcados.get(cd, ())):
            found = acoes.count_on(items[0][7], marcados[cd], now.get(cd), balancos.get(cd, []))
            total_shares, base = (found[1], [found[0].isoformat(), round(found[1])]) if found else (None, 0)

        def pct(ticker: str, qt: float):
            per = units.get(cd) if ticker.endswith("11") else 1
            return qt * per / total_shares * 100 if per and total_shares else None

        gest: dict[str, list] = {}
        tot_vl, tot_pct, known = 0.0, 0.0, True
        for tk, cnpj, fundo, gestor, gid, qt, vl, d in items:
            share = pct(tk, qt)
            g = gest.setdefault(gid or gestor, [gestor, set(), 0.0, 0.0, True])
            g[1].add(cnpj)
            g[2] += vl
            if share is None:
                g[4] = known = False
            else:
                g[3] += share
                tot_pct += share
            tot_vl += vl
        top_g = sorted(gest.values(), key=lambda g: -g[2])[:15]
        over = bool(total_shares) and tot_pct > 100.5     # fundos com mais ações do que a companhia tem: contagem errada
        if over:
            total_shares = None
        detentores[cd] = {
            "dt": items[0][7].isoformat(),
            "n": len({i[1] for i in items}),
            "vl": round(tot_vl),
            "pct": round(tot_pct, 2) if known and total_shares else None,
            "g": [[g[0], len(g[1]), round(g[2]), round(g[3], 2) if g[4] and total_shares else None] for g in top_g],
            "f": [[fundo, gestor, tk, round(vl), (lambda s: round(s, 2) if s is not None else None)(pct(tk, qt))]
                  for tk, cnpj, fundo, gestor, gid, qt, vl, d in items[:15]],
        }
        if base is not None:
            detentores[cd]["base"] = base
        if over:
            detentores[cd]["over"] = 1
    return precos, detentores


# --------------------------------------------------------------------------- eventos


def export_eventos(con) -> dict:
    rows = con.execute(f"""
        SELECT e.dt_entrega, e.cd_cvm, e.classe, e.assunto, e.tags, e.link
        FROM evento e
        WHERE e.ma OR e.classe IN ('ACORDO')
        ORDER BY e.dt_entrega DESC, e.cd_cvm, {RECENTE}
    """).fetchall()
    data = {"cols": ["dt", "cd", "classe", "assunto", "tags", "link"],
            "rows": [[_clean(r[0]), r[1], r[2], (r[3] or "")[:240], r[4], ipe_link(r[5])] for r in rows]}
    # Emissores estrangeiros (BDR) e registros antigos têm documentos mas não entram no índice de companhias:
    # o nome vai junto para a página não mostrar só o código CVM.
    data["nomes"] = {str(cd): nome for cd, nome in con.execute("""
        SELECT cd_cvm, max({'dt': dt_entrega, 'protocolo': coalesce(protocolo, 0), 'nome': companhia}).nome FROM evento
        WHERE cd_cvm NOT IN (SELECT cd_cvm FROM empresa) AND (ma OR classe IN ('ACORDO', 'PART')) AND companhia IS NOT NULL
        GROUP BY 1 ORDER BY 1
    """).fetchall()}
    size = dump("eventos.json", data)
    log(f"export: eventos.json — {len(rows):,} eventos, {size / 1e6:.1f} MB")

    # Cinco anos até o último documento da base (e não até o dia em que o pipeline roda).
    part = con.execute(f"""
        SELECT dt_entrega, cd_cvm, CASE WHEN list_contains(tags, 'compra_participacao') THEN 'C'
                                        WHEN list_contains(tags, 'venda_participacao') THEN 'V' END, assunto, link
        FROM evento WHERE classe = 'PART' AND dt_entrega >= (SELECT max(dt_entrega) FROM evento) - INTERVAL 5 YEAR
        ORDER BY dt_entrega DESC, cd_cvm, {RECENTE}
    """).fetchall()
    data = {"cols": ["dt", "cd", "sentido", "assunto", "link"],
            "rows": [[_clean(r[0]), r[1], r[2], (r[3] or "")[:200], ipe_link(r[4])] for r in part]}
    size = dump("participacoes.json", data)
    log(f"export: participacoes.json — {len(part):,} declarações, {size / 1e6:.1f} MB")
    return {"eventos": len(rows), "participacoes": len(part)}


# --------------------------------------------------------------------------- fundos e ofertas


def export_fundos(con) -> dict:
    if not has(con, "fip"):
        return {}
    fips = table(con, """
        SELECT cnpj, nome, tipo, gestor, coalesce(cnpj_gestor, 'nome:' || gestor_norm) AS gid, admin,
               dt, pl, capital_comprometido AS comp, capital_integralizado AS integ, capital_a_chamar AS chamar,
               cotistas, year(dt_registro) AS desde, ativo, (pl_suspeito OR capital_suspeito) AS suspeito,
               pct_pf, pct_pj_nao_financ AS pct_pj, coalesce(pct_banco, 0) + coalesce(pct_pj_financ, 0) AS pct_fin,
               pct_invnr AS pct_ext, coalesce(pct_efpc, 0) + coalesce(pct_eapc, 0) + coalesce(pct_rpps, 0) AS pct_prev,
               coalesce(pct_fi, 0) + coalesce(pct_fii, 0) AS pct_fundos
        FROM fip
        WHERE ativo OR dt >= (SELECT max(dt) FROM fip) - INTERVAL 3 YEAR
        ORDER BY pl DESC NULLS LAST, cnpj
    """, decimals={c: 1 for c in ("pct_pf", "pct_pj", "pct_fin", "pct_ext", "pct_prev", "pct_fundos")})
    gestoras = table(con, """
        SELECT id, nome, cnpj, fundos, fundos_historico AS fundos_hist, pl, capital_comprometido AS comp,
               capital_integralizado AS integ, capital_a_chamar AS chamar, year(desde) AS desde,
               tipo_predominante AS tipo
        FROM gestora WHERE fundos > 0 ORDER BY pl DESC NULLS LAST, id
    """)
    hist = table(con, """
        SELECT h.ano, f.tipo, count(*) AS fundos, sum(h.pl ORDER BY h.pl) AS pl,
               sum(h.capital_comprometido ORDER BY h.capital_comprometido) FILTER (NOT ({suspeito})) AS comp,
               sum(h.capital_integralizado ORDER BY h.capital_integralizado) AS integ
        FROM fip_historico h JOIN fip f USING (cnpj)
        WHERE NOT f.pl_suspeito AND h.pl < 150e9
        GROUP BY 1, 2 ORDER BY 1, 2
    """.format(suspeito=CAPITAL_SUSPEITO.format(a="h.")))
    size = dump("fundos.json", {"fips": fips, "gestoras": gestoras, "historico": hist})
    log(f"export: fundos.json — {len(fips['rows']):,} FIPs, {len(gestoras['rows']):,} gestoras, {size / 1e6:.1f} MB")
    return {"fips": len(fips["rows"]), "gestoras": len(gestoras["rows"])}


def export_ofertas(con) -> dict:
    if not has(con, "oferta"):
        return {}
    # Emissões corporativas desde 2019 e toda a história de ofertas de ações (IPOs e follow-ons).
    ofertas = table(con, """
        SELECT dt, classe, ativo, tipo_oferta AS tipo, emissor, cnpj_emissor AS cnpj, lider, valor,
               inicial, rito, status, e.cd_cvm AS cd
        FROM oferta o
        LEFT JOIN (SELECT cd_cvm, regexp_replace(cnpj, '\\D', '', 'g') AS c FROM empresa) e ON e.c = o.cnpj_emissor
        WHERE (classe = 'Ações' AND dt >= DATE '2004-01-01')
           OR (classe IN ('Debêntures', 'Notas comerciais') AND dt >= DATE '2019-01-01' AND valor >= 50e6)
        -- do mesmo dia, a maior primeiro; o resto da ordem só desempata (séries iguais da mesma emissão existem)
        ORDER BY dt DESC, valor DESC NULLS LAST, emissor, cnpj_emissor, classe, ativo, tipo_oferta, lider, inicial,
                 rito, status, o.processo, e.cd_cvm
    """)
    ranking = table(con, """
        SELECT * FROM (
            SELECT year(dt) AS ano, classe, lider, count(*) AS ofertas, sum(valor ORDER BY valor) AS valor
            FROM oferta
            WHERE dt >= DATE '2019-01-01' AND lider IS NOT NULL AND valor IS NOT NULL AND classe <> 'Outros fundos'
              AND coalesce(status, '') NOT IN ('Registro Caducado', 'Oferta Revogada', 'Requerimento Expirado')
            GROUP BY 1, 2, 3
        )
        QUALIFY row_number() OVER (PARTITION BY ano, classe ORDER BY valor DESC, lider) <= 25
        ORDER BY ano DESC, classe, valor DESC, lider
    """)
    # Cotas de fundos abertos (registro automático da ICVM 555) não são emissões de mercado de capitais e
    # trazem valores de preenchimento (R$ 99.999.999.999.999,99): ficam fora do volume e do ranking.
    volume = table(con, """
        SELECT year(dt) AS ano, classe, count(*) AS ofertas, sum(valor ORDER BY valor) AS valor
        FROM oferta
        WHERE dt >= DATE '2010-01-01' AND classe <> 'Outros fundos'
          AND coalesce(status, '') NOT IN ('Registro Caducado', 'Oferta Revogada', 'Requerimento Expirado')
        GROUP BY 1, 2 ORDER BY 1, 2
    """)
    size = dump("ofertas.json", {"ofertas": ofertas, "ranking": ranking, "volume": volume})
    log(f"export: ofertas.json — {len(ofertas['rows']):,} ofertas, {size / 1e6:.1f} MB")
    return {"ofertas": len(ofertas["rows"])}


# --------------------------------------------------------------------------- orquestração


SECTIONS = {"empresas": export_empresas, "pacotes": export_packs, "eventos": export_eventos,
            "fundos": export_fundos, "ofertas": export_ofertas}
OPTIONAL = ("deals", "privadas", "bndes", "macro", "entidades", "auditoria")


def run(con: duckdb.DuckDBPyConnection, only: list[str] | None = None) -> None:
    """Grava ``app/data``. Com ``only`` regrava só as seções pedidas e mantém as contagens das demais."""
    import importlib

    OUT.mkdir(parents=True, exist_ok=True)
    # Toda lista sai com a ordem escrita até o fim (o último critério só desempata) e toda soma de valores com as
    # parcelas em ordem fixa: a mesma base dá os mesmos arquivos, venham as linhas na ordem que vierem. A linha de
    # execução única é só uma segunda trava; quem confere é ``pipeline.reproduz``.
    con.execute("SET threads = 1")
    only = [name for name in (only or []) if name in SECTIONS or name in OPTIONAL] or None
    counts: dict = {}
    if only and (OUT / "meta.json").exists():
        counts = json.loads((OUT / "meta.json").read_text(encoding="utf-8")).get("contagens", {})
    for name, fn in SECTIONS.items():
        if not only or name in only:
            counts.update(fn(con))
    # Exportadores das fontes opcionais vivem nos módulos de cada fonte.
    for name in OPTIONAL:
        if only and name not in only:
            continue
        try:
            mod = importlib.import_module(f".{name}", __package__)
        except ModuleNotFoundError as err:
            if err.name != f"{__package__}.{name}":
                raise
            continue
        if hasattr(mod, "export"):
            counts.update(mod.export(con) or {})

    cobertura = con.execute("""
        SELECT (SELECT max(dt_fim) FROM fin_tri), (SELECT max(dt_fim) FROM fin_anual),
               (SELECT min(dt_fim) FROM fin_anual), (SELECT max(dt_entrega) FROM evento)
    """).fetchone()
    mercado_dt = (con.execute("SELECT (SELECT max(dt) FROM cotacao), (SELECT max(dt) FROM detentor)").fetchone()
                  if has(con, "cotacao") else (None, None))
    # Com o arquivo da B3 a cotação em uso é o fechamento do último pregão; a de fim de mês da CVM fica como conferência.
    b3_dt = (con.execute("SELECT max(dt), count(*) FROM cotacao WHERE fonte = 'b3'").fetchone()
             if has(con, "cotacao") and "fonte" in auditoria._columns(con, "cotacao") else (None, 0))
    cvm_dt = con.execute("SELECT max(dt) FROM cotacao_cvm").fetchone()[0] if has(con, "cotacao_cvm") else mercado_dt[0]
    # Bases opcionais: até quando cada uma vai (mês do cadastro da Receita, última notificação ao CADE, último contrato do BNDES).
    rfb_mes = config.WAREHOUSE / "rfb" / "snapshot.txt"
    extras = {
        "rfb": rfb_mes.read_text(encoding="utf-8").strip() if has(con, "privada") and rfb_mes.exists() else None,
        "cade": _clean(con.execute("SELECT max(dt) FROM deal").fetchone()[0]) if has(con, "deal") else None,
        "bndes": _clean(con.execute("SELECT max(dt) FROM bndes_operacao").fetchone()[0]) if has(con, "bndes_operacao") else None,
        # dia da última PTAX carregada: é até onde vão os valores do dia da aba Macro
        "cambio": (_clean(con.execute("SELECT max(dt) FROM macro_ultimo WHERE id = 'dolar'").fetchone()[0])
                   if has(con, "macro_ultimo") else None),
        "cotacao_b3": _clean(b3_dt[0]),
        "cotacao_cvm": _clean(cvm_dt),
    }
    # A lista de fontes só cita o Banco Central e a BrasilAPI quando esta base usa dados deles.
    usadas = {
        "bcb": has(con, "macro_ultimo") and con.execute("SELECT count(*) FROM macro_ultimo").fetchone()[0] > 0,
        "brasilapi": has(con, "macro_taxa") and con.execute("SELECT count(*) FROM macro_taxa").fetchone()[0] > 0,
        "b3": bool(b3_dt[1]),
    }
    meta = {
        "gerado_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "contagens": counts,
        "cobertura": {
            "ultimo_trimestre": _clean(cobertura[0]),
            "ultimo_exercicio": _clean(cobertura[1]),
            "primeiro_exercicio": _clean(cobertura[2]),
            "ultimo_evento": _clean(cobertura[3]),
            "cotacao": _clean(mercado_dt[0]),
            "detentores": _clean(mercado_dt[1]),
            **{k: v for k, v in extras.items() if v},
        },
        "fontes": [f for f in FONTES if usadas.get(f["id"], True)],
    }
    dump("meta.json", meta)
    total = sum(p.stat().st_size for p in OUT.rglob("*.json"))
    log(f"export: {total / 1e6:.1f} MB em {sum(1 for _ in OUT.rglob('*.json'))} arquivos")


FONTES = [
    {"id": "cvm", "nome": "CVM — Dados Abertos",
     "url": "https://dados.cvm.gov.br/",
     "uso": "Cadastro das companhias abertas, demonstrações (DFP e ITR), formulário de referência (acionistas, "
            "administradores, participações), fatos relevantes e comunicados, fundos de participações, ofertas "
            "públicas e as carteiras mensais dos fundos, de onde saem as cotações de fim de mês e os fundos detentores."},
    {"id": "b3", "nome": "B3 — cotações históricas",
     "url": "https://www.b3.com.br/pt_br/market-data-e-indices/servicos-de-dados/market-data/historico/mercado-a-vista/cotacoes-historicas/",
     "uso": "Fechamento oficial de cada pregão do mercado à vista, com volume, máxima e mínima: é a cotação em uso no "
            "valor de mercado e a base da média de 90 dias, do giro médio e da faixa de 52 semanas."},
    {"id": "cade", "nome": "CADE — atos de concentração",
     "url": "https://www.gov.br/cade/pt-br",
     "uso": "Operações de fusão e aquisição notificadas desde 2015: requerentes, grupo econômico, papel de cada "
            "parte, setor, rito e decisão. Vêm dos dados abertos do CADE e dos editais e despachos publicados no SEI."},
    {"id": "rfb", "nome": "Receita Federal — cadastro do CNPJ",
     "url": "https://www.gov.br/receitafederal/pt-br/assuntos/orientacao-tributaria/cadastros/consultas/dados-publicos-cnpj",
     "uso": "Universo de empresas fechadas: razão social, atividade (CNAE), capital social, filiais, quadro de "
            "sócios e administradores, e a relação de empresas tributadas pelo lucro real."},
    {"id": "bndes", "nome": "BNDES — Dados Abertos",
     "url": "https://dadosabertos.bndes.gov.br/",
     "uso": "Financiamentos contratados por empresa (operações diretas e indiretas não automáticas) e a carteira "
            "de participações da BNDESPar."},
    {"id": "ibge", "nome": "IBGE — SIDRA",
     "url": "https://sidra.ibge.gov.br/",
     "uso": "Inflação, PIB, produção industrial, comércio, serviços e desemprego, em séries."},
    {"id": "bcb", "nome": "Banco Central — séries temporais (SGS)",
     "url": "https://dadosabertos.bcb.gov.br/",
     "uso": "Meta da Selic, CDI, dólar e euro (PTAX de venda), juros e inadimplência do crédito e investimento "
            "direto no país: séries mensais desde 2010 e, nas diárias, o valor do último dia."},
    {"id": "brasilapi", "nome": "BrasilAPI — taxas",
     "url": "https://brasilapi.com.br/docs",
     "uso": "Selic e CDI correntes, lidos uma vez por atualização da base quando o Banco Central não responde."},
]
