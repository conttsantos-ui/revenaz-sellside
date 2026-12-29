"""Conferências automáticas dos números de cada companhia (etapa ``auditoria`` do build).

Número certo aqui quer dizer: veio da fonte oficial, bate com as outras contas da própria entrega e, quando duas
fontes dizem coisas diferentes, a página diz qual usou e por quê. Esta etapa faz as contas de conferência e grava
o resultado, companhia por companhia, na tabela ``auditoria`` (``cd_cvm, item, nivel, texto``):

- ``acoes``     quantidade de ações: formulário de referência contra balanço (``pipeline/acoes.py``)
- ``lpa``       lucro por ação do balanço × ações em circulação = lucro do período?
- ``lucro``     a entrega informa a parte do lucro que cabe aos controladores (base do P/L)?
- ``ebitda``    há depreciação e amortização para somar ao resultado operacional?
- ``escala``    entregas com a escala declarada errada, corrigidas (``pipeline/escala.py``), e saltos que sobraram
- ``balanco``   ativo = passivo + patrimônio líquido, e os grupos somam o total, em cada entrega
- ``resultado`` os subtotais da demonstração do resultado somam, do resultado bruto ao lucro líquido
- ``prazo``     até quando vão as demonstrações, contra o trimestre mais recente entregue à CVM
- ``cotacao``   de quando é a cotação e se ela está na mesma base da contagem de ações (só listadas)

``nivel`` é ``ok``, ``nota`` (diferença que os próprios dados explicam; nada a fazer) ou ``atencao`` (precisa de
conferência humana antes de usar o número). Nenhuma conferência muda número: as correções são feitas nas etapas
anteriores, e aqui elas só são contadas e mostradas.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

import duckdb

from . import acoes
from .util import log

YEARS = 6                 # janela das conferências de balanço e resultado: o que a ficha mostra
TOL = "greatest(2, 0.0005 * abs(base))"   # R$ 2 mil ou 0,05% da base: arredondamento das contas
JUMP = 200                # variação de um exercício para o outro que só erro de escala ou início de operação explica
SHELL = 5_000             # ativo de até R$ 5 milhões: companhia ainda sem operação
ITEMS = {"acoes": "Quantidade de ações", "lpa": "Lucro por ação", "lucro": "Lucro dos controladores",
         "ebitda": "EBITDA", "escala": "Escala e período das entregas", "balanco": "Balanço fecha",
         "resultado": "Resultado soma", "prazo": "Demonstrações em dia", "cotacao": "Cotação"}

# Subtotais da demonstração do resultado por modelo de contas: (total, parcelas). Só entram identidades que valem
# em todas as versões do plano de contas do modelo.
DRE = {
    "geral": [(3, (1, 2)), (5, (3, 4)), (7, (5, 6)), (9, (7, 8)), (11, (9, 10))],
    "banco": [(3, (1, 2)), (5, (3, 4)), (7, (5, 6))],
    "seguradora": [(3, (1, 2)), (7, (3, 4, 5, 6)), (9, (7, 8)), (11, (9, 10)), (13, (11, 12))],
}
MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")


def _mes(d: date) -> str:
    return f"{MESES[d.month - 1]}/{d.year}"


def _dia(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _pct(x: float) -> str:
    return f"{x * 100:.1f}".replace(".", ",") + "%"


def _brl(mil: float) -> str:
    """R$ mil → texto curto."""
    v = abs(mil) * 1e3
    for limit, unit in ((1e9, "bi"), (1e6, "mi"), (1e3, "mil")):
        if v >= limit:
            return f"R$ {v / limit:.1f} {unit}".replace(".", ",")
    return f"R$ {v:.0f}"


def _doc(doc: str, d: date) -> str:
    return f"DFP de {d.year}" if doc == "DFP" else f"ITR de {_mes(d)}"


def _list(parts: list[str], limit: int = 4) -> str:
    return ", ".join(parts[:limit]) + (f" e mais {len(parts) - limit}" if len(parts) > limit else "")


def price_bases(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    """
    Códigos cuja cotação ainda está na base anterior a um grupamento ou desdobramento: ``{código: 'antes'}``.
    Só entram companhias com evento (``acoes_fator``); as demais não têm o que conferir.
    """
    tables = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    if "preco_mensal" not in tables or "empresa" not in tables:
        return {}
    events = {cd: (t0, k) for cd, t0, k in con.execute(
        "SELECT cd_cvm, acoes_t0, acoes_fator FROM empresa WHERE acoes_fator IS NOT NULL").fetchall()}
    if not events:
        return {}
    series: dict[str, list] = defaultdict(list)
    owner: dict[str, int] = {}
    for cd, tk, d, px in con.execute("SELECT cd_cvm, ticker, dt, preco FROM preco_mensal ORDER BY ticker, dt").fetchall():
        if cd in events:
            series[tk].append((d, px))
            owner[tk] = cd
    out = {}
    for tk, pts in series.items():
        t0, k = events[owner[tk]]
        if acoes.price_basis(pts, t0, k) == "antes":
            out[tk] = "antes"
    return out


def _period_note(items: list | None) -> str:
    """Frase sobre exercícios cujo início veio declarado errado no DFP: [(fim do exercício, início declarado), ...]."""
    if not items:
        return ""
    years = _list([str(dt.year) for dt, _ in items])
    dt, declared = items[-1]
    return (f" Início do exercício corrigido no DFP de {years}: a entrega de {dt.year} declarava {_dia(declared)}, e o "
            "exercício começa no dia seguinte ao fim do anterior.")


def _qtd(x: float) -> str:
    return f"{round(x):,}".replace(",", ".")


def lpa_verdict(motivo: str | None, erro: float | None, margem: float | None, media: float | None,
                de: float | None, total: float | None) -> tuple[str, str] | None:
    """Conferência do lucro por ação: (nível, frase), ou None quando o balanço não traz lucro por ação utilizável."""
    if motivo is None:
        return None
    if motivo == "sem_controlador":
        return "nota", ("Sem conferência: a entrega não informa o lucro dos controladores, que é a base do lucro por ação.")
    if motivo == "confere":
        tail = "" if (margem or 0) <= acoes.EPS_GOOD else " O lucro por ação é pequeno e vem arredondado; a conferência é fraca."
        return "ok", f"Lucro por ação × ações em circulação reproduz o lucro do período (diferença de {_pct(erro)}).{tail}"
    if motivo == "depois":
        return "nota", ("O lucro por ação do balanço é anterior à mudança na quantidade de ações registrada acima; "
                        "por isso não reproduz o lucro com a quantidade atual.")
    if motivo == "media":
        return "nota", (f"A quantidade de ações mudou durante o período do lucro" + (f" (de {_qtd(de)} para {_qtd(total)})" if de and total else "")
                        + f"; o lucro por ação do balanço usa a média do período, sem as ações em tesouraria (cerca de "
                        f"{_qtd(media)}), e por isso não reproduz o lucro com a quantidade atual.")
    implies = f" Ele implica cerca de {_qtd(media)} ações, contra {_qtd(total)} usadas." if media and total else ""
    if motivo == "fator":
        return "atencao", ("O lucro por ação do balanço corresponde a um número inteiro de vezes a quantidade de ações usada: "
                           f"pode haver grupamento ou desdobramento ainda não refletido.{implies} Confira antes de usar "
                           "valor de mercado e múltiplos.")
    if motivo == "fontes":
        return "nota", ("O lucro por ação informado no balanço não reproduz o lucro do período com esta quantidade de ações."
                        f"{implies} Formulário de referência e balanço coincidem na quantidade; a diferença está no lucro "
                        "por ação que a companhia informou (média do período ou critério de cálculo).")
    return "atencao", ("O lucro por ação do balanço não reproduz o lucro do período com esta quantidade de ações."
                       f"{implies} Confira a quantidade de ações antes de usar valor de mercado e múltiplos.")


def build(con: duckdb.DuckDBPyConnection) -> None:
    rows: list[tuple[int, str, str, str]] = []
    last_q, last_filing = con.execute("SELECT (SELECT max(dt_fim) FROM fin_tri), (SELECT max(dt_refer) FROM fin_raw)").fetchone()
    since = date(last_filing.year - YEARS, last_filing.month, 1) if last_filing else date(2000, 1, 1)
    listed = {cd for (cd,) in con.execute("SELECT cd_cvm FROM empresa WHERE len(tickers) > 0").fetchall()}
    universe = {cd for (cd,) in con.execute("SELECT cd_cvm FROM empresa").fetchall()}

    # ------------------------------------------------------------------ ações e lucro por ação
    for (cd, estado, fonte, total, tes, dt, alt, alt_dt, fator, t0, motivo, erro, margem, media, de) in con.execute("""
        SELECT cd_cvm, acoes_estado, acoes_fonte, acoes_total, acoes_tesouraria, dt_acoes, acoes_alt, acoes_alt_dt,
               acoes_fator, acoes_t0, lpa_motivo, lpa_erro, lpa_margem, lpa_media, lpa_de FROM empresa
    """).fetchall():
        if estado is None:
            if cd in listed:
                rows.append((cd, "acoes", "atencao", "Quantidade de ações não informada no formulário de referência; "
                                                     "sem ela não há valor de mercado."))
            continue
        rows.append((cd, "acoes", *acoes.describe(estado, fonte, total, tes, dt, alt, alt_dt, fator, t0)))
        verdict = lpa_verdict(motivo, erro, margem, media, de, total)
        if verdict:
            rows.append((cd, "lpa", *verdict))

    # ------------------------------------------------------------------ lucro dos controladores e EBITDA
    for cd, fonte, mino, pl, tpl, ebit, da, fixo, ativo in con.execute("""
        SELECT cd_cvm, lucro_c_fonte, minoritarios, patrimonio_liquido, tpl, ebit, da,
               coalesce(l.imobilizado, 0) + coalesce(l.intangivel, 0), ativo_total
        FROM empresa LEFT JOIN (SELECT cd_cvm, imobilizado, intangivel FROM fin_ltm) l USING (cd_cvm)
    """).fetchall():
        if fonte == "informado":
            rows.append((cd, "lucro", "ok", "Lucro atribuível aos controladores informado na demonstração do resultado."))
        elif fonte == "total":
            rows.append((cd, "lucro", "ok", "Sem participação de não controladores: o lucro líquido é o lucro dos controladores."))
        elif fonte == "aprox":
            share = abs(mino) / abs(pl)
            rows.append((cd, "lucro", "ok" if share < 0.005 else "nota",
                         "A entrega à CVM não traz a parte do lucro que cabe aos controladores. Como os não controladores "
                         f"têm {'menos de 0,5%' if share < 0.005 else 'só ' + _pct(share)} do patrimônio, P/L e retorno sobre "
                         "o patrimônio usam o lucro líquido total, como aproximação."))
        elif fonte == "falta":
            share = f" ({_pct(abs(mino) / abs(pl))} do patrimônio)" if pl else ""
            rows.append((cd, "lucro", "nota",
                         "A entrega à CVM não traz a parte do lucro que cabe aos controladores, e os não controladores têm "
                         f"{_brl(mino)}{share}. P/L e retorno sobre o patrimônio ficam em branco para não usar um lucro "
                         "que inclui a parte deles."))
        if tpl == "geral" and ebit is not None:
            if da and da > 0:
                rows.append((cd, "ebitda", "ok", "EBITDA = resultado antes do financeiro e dos tributos + depreciação e "
                                                 "amortização informadas pela companhia; sem ajustes."))
            elif ativo and fixo > 0.05 * ativo:
                rows.append((cd, "ebitda", "atencao", "Depreciação e amortização não localizadas nas demonstrações, e a "
                                                      "companhia tem imobilizado e intangível relevantes: o EBITDA mostrado é "
                                                      "igual ao resultado operacional (EBIT) e está subestimado."))
            else:
                rows.append((cd, "ebitda", "nota", "Depreciação e amortização não localizadas nas demonstrações: o EBITDA "
                                                   "mostrado é igual ao resultado operacional (EBIT)."))

    # ------------------------------------------------------------------ escala
    fixed: dict[int, list] = defaultdict(list)
    for cd, doc, dt, unit, exp in con.execute(
            "SELECT cd_cvm, doc, dt_refer, unidade, expoente FROM fin_escala WHERE expoente <> 0 AND dt_refer >= ? "
            "ORDER BY cd_cvm, dt_refer", [since]).fetchall():
        fixed[cd].append((doc, dt, unit, exp))
    # exercícios com o início declarado errado no DFP (ver fin.build, fin_periodo)
    periods: dict[int, list] = defaultdict(list)
    if "fin_periodo" in {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}:
        for cd, dt, declared in con.execute(
                "SELECT cd_cvm, dt_refer, declarado FROM fin_periodo WHERE dt_refer >= ? ORDER BY 1, 2", [since]).fetchall():
            periods[cd].append((dt, declared))
    jumps: dict[int, tuple] = {}
    for cd, d0, d1, a0, a1, r0, r1 in con.execute(f"""
        WITH a AS (SELECT cd_cvm, dt_fim, receita, ativo_total, lag(receita) OVER w AS r0, lag(ativo_total) OVER w AS a0,
                          lag(dt_fim) OVER w AS d0
                   FROM fin_anual WINDOW w AS (PARTITION BY cd_cvm ORDER BY dt_fim))
        SELECT cd_cvm, d0, dt_fim, a0, ativo_total, r0, receita FROM a
        WHERE dt_fim >= ? AND ((a0 > 10 AND ativo_total > 10 AND (ativo_total / a0 > {JUMP} OR a0 / ativo_total > {JUMP}))
           OR (r0 > 10 AND receita > 10 AND greatest(receita, r0) > 1000 AND (receita / r0 > {JUMP} OR r0 / receita > {JUMP})))
        ORDER BY cd_cvm, dt_fim
    """, [since]).fetchall():
        jumps[cd] = (d0, d1, a0, a1, r0, r1)     # fica o salto mais recente
    for cd in universe:
        if cd in jumps:
            d0, d1, a0, a1, r0, r1 = jumps[cd]
            by_assets = a0 and a1 and (a1 / a0 > JUMP or a0 / a1 > JUMP)
            what, v0, v1 = ("Ativo total", a0, a1) if by_assets else ("Receita", r0, r1)
            startup = v1 > v0 and (a0 or 0) <= SHELL
            text = (f"{what} passou de {_brl(v0)} ({d0.year}) para {_brl(v1)} ({d1.year}): "
                    + ("companhia que começou a operar no período, ou erro de escala na entrega de " + str(d0.year) + "."
                       if startup else "variação que os dados não explicam; pode ser erro de escala em uma das entregas."))
            rows.append((cd, "escala", "nota" if startup else "atencao", text))
        elif cd in fixed:
            items = fixed[cd]
            up = [(_doc(doc, dt)) for doc, dt, _, exp in items if exp > 0]
            down = [(_doc(doc, dt)) for doc, dt, _, exp in items if exp < 0]
            parts = []
            if up:
                parts.append(f"{_list(up)} " + ("declarava" if len(up) == 1 else "declaravam")
                             + " valores em reais com números em milhares")
            if down:
                parts.append(f"{_list(down)} " + ("declarava" if len(down) == 1 else "declaravam")
                             + " milhares com números em reais")
            rows.append((cd, "escala", "nota", "Escala corrigida: " + "; ".join(parts)
                         + ". Conferido pelo comparativo do exercício anterior que cada entrega traz." + _period_note(periods.get(cd))))
        elif cd in periods:
            rows.append((cd, "escala", "nota", f"Escala declarada coerente entre as entregas desde {since.year}."
                         + _period_note(periods[cd])))
        else:
            rows.append((cd, "escala", "ok", f"Escala declarada coerente entre as entregas desde {since.year}."))

    # ------------------------------------------------------------------ balanço
    bal: dict[int, list] = defaultdict(list)
    for cd, doc, dt, bad in con.execute(f"""
        WITH b AS (
            SELECT cd_cvm, doc, dt_refer,
                   max(vl) FILTER (stmt = 'BPA' AND cd_conta = '1') AS ativo,
                   max(vl) FILTER (stmt = 'BPP' AND cd_conta = '2') AS passivo,
                   sum(vl) FILTER (stmt = 'BPA' AND length(cd_conta) = 4) AS ativo_grupos,
                   sum(vl) FILTER (stmt = 'BPP' AND length(cd_conta) = 4) AS passivo_grupos
            FROM fin_raw WHERE stmt IN ('BPA', 'BPP') AND length(cd_conta) IN (1, 4) AND dt_refer >= ?
            GROUP BY ALL)
        SELECT cd_cvm, doc, dt_refer,
               ativo IS NULL OR passivo IS NULL
               OR abs(ativo - passivo) > {TOL.replace('base', 'ativo')}
               OR (ativo_grupos IS NOT NULL AND abs(ativo - ativo_grupos) > {TOL.replace('base', 'ativo')})
               OR (passivo_grupos IS NOT NULL AND abs(passivo - passivo_grupos) > {TOL.replace('base', 'ativo')})
        FROM b ORDER BY cd_cvm, dt_refer
    """, [since]).fetchall():
        bal[cd].append((doc, dt, bool(bad)))

    # ------------------------------------------------------------------ resultado
    dre: dict[int, list] = defaultdict(list)
    cols = ", ".join(f"max(vl) FILTER (cd_conta = '3.{i:02d}') AS a{i:02d}" for i in range(1, 14))
    for tpl, idents in DRE.items():
        tests = " OR ".join(
            f"(a{t:02d} IS NOT NULL AND abs({' + '.join(f'coalesce(a{p:02d}, 0)' for p in parts)} - a{t:02d}) > "
            f"{TOL.replace('base', 'coalesce(a01, 0)')})" for t, parts in idents)
        for cd, doc, dt, bad in con.execute(f"""
            WITH d AS (SELECT cd_cvm, doc, dt_refer, dt_ini, {cols} FROM fin_raw
                       WHERE stmt = 'DRE' AND tpl = '{tpl}' AND length(cd_conta) = 4 AND dt_refer >= ? GROUP BY ALL)
            SELECT cd_cvm, doc, dt_refer, bool_or({tests}) FROM d GROUP BY ALL ORDER BY cd_cvm, dt_refer
        """, [since]).fetchall():
            dre[cd].append((doc, dt, bool(bad)))

    def closing(cd: int, checks: dict, item: str, ok_text: str, bad_text: str) -> None:
        items = sorted(checks.get(cd, []), key=lambda x: x[1])
        if not items:
            return
        bad = [(doc, dt) for doc, dt, failed in items if failed]
        if not bad:
            rows.append((cd, item, "ok", ok_text.format(n=len(items), ano=items[0][1].year)))
            return
        latest = items[-1][2]
        rows.append((cd, item, "atencao" if latest else "nota",
                     bad_text.format(k=len(bad), n=len(items), onde=_list([_doc(*b) for b in reversed(bad)]))
                     + (" A entrega mais recente está entre elas." if latest else " A entrega mais recente fecha.")))

    for cd in universe:
        closing(cd, bal, "balanco",
                "Balanço fecha nas {n} entregas desde {ano}: ativo igual a passivo mais patrimônio líquido, e os grupos somam o total.",
                "Em {k} de {n} entregas o balanço não fecha ou os grupos não somam o total ({onde}).")
        closing(cd, dre, "resultado",
                "Demonstração do resultado soma nas {n} entregas desde {ano}, do resultado bruto ao lucro líquido.",
                "Em {k} de {n} entregas os subtotais do resultado não somam ({onde}).")

    # ------------------------------------------------------------------ prazo
    latest = dict(con.execute("SELECT cd_cvm, max(dt_refer) FROM fin_raw GROUP BY 1").fetchall())
    first_itr = dict(con.execute("SELECT cd_cvm, min(dt_refer) FROM fin_raw WHERE doc = 'ITR' GROUP BY 1").fetchall())
    for cd, dt_base, sit, base, visoes, dt_canc in con.execute(
            "SELECT cd_cvm, dt_base, situacao, base, visoes, dt_cancelamento FROM empresa").fetchall():
        if dt_base is None:
            if cd in listed:
                rows.append((cd, "prazo", "atencao", "Sem demonstrações financeiras no formato atual da CVM."))
            continue
        lag = (last_q - dt_base).days if last_q else 0
        newer = latest.get(cd)
        if sit == "CANCELADA":
            if lag > 31:
                rows.append((cd, "prazo", "nota", "Registro cancelado na CVM" + (f" em {_dia(dt_canc)}" if dt_canc else "")
                             + f": as demonstrações vão até {_mes(dt_base)} e não serão atualizadas."))
            else:
                rows.append((cd, "prazo", "ok", f"Demonstrações até {_mes(dt_base)}, o trimestre mais recente entregue à CVM."))
        elif newer and (newer - dt_base).days > 31:
            uses = f"os doze meses até {_mes(dt_base)}" if base == "LTM" else f"o exercício de {dt_base.year}"
            if base != "LTM" and first_itr.get(cd) and first_itr[cd] > dt_base:
                # registro novo na CVM: há o exercício fechado e os trimestres seguintes, mas não os do ano anterior
                rows.append((cd, "prazo", "nota",
                             f"A companhia entrega informações trimestrais desde {_mes(first_itr[cd])}: faltam os trimestres de "
                             f"{dt_base.year} para fechar doze meses até {_mes(newer)}. A ficha usa {uses}; os trimestres "
                             "seguintes estão em Demonstrações."))
            else:
                rows.append((cd, "prazo", "atencao",
                             f"Há demonstrações até {_mes(newer)}, mas os últimos doze meses não fecham nessa data (falta um "
                             "trimestre na sequência, ou a companhia alternou entre demonstrações individuais e consolidadas). "
                             f"A ficha usa {uses}."))
        elif lag <= 31:
            mixed = (" Os últimos 12 meses somam trimestres individuais e consolidados: a companhia mudou de visão no "
                     "período, sem mudar de tamanho." if visoes and visoes > 1 else "")
            rows.append((cd, "prazo", "nota" if mixed else "ok",
                         f"Demonstrações até {_mes(dt_base)}, o trimestre mais recente entregue à CVM.{mixed}"))
        elif lag <= 125:
            rows.append((cd, "prazo", "nota", f"Última demonstração: {_mes(dt_base)}. O trimestre de {_mes(last_q)} ainda não consta."))
        elif sit == "ATIVO" or cd in listed:
            rows.append((cd, "prazo", "atencao", f"Demonstrações paradas em {_mes(dt_base)}: os números desta ficha estão defasados."))

    # ------------------------------------------------------------------ cotação
    old_basis = price_bases(con)
    quotes: dict[int, list] = defaultdict(list)
    last_px = None
    tables = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    if "cotacao" in tables:
        for cd, tk, dt, nf in con.execute("SELECT cd_cvm, ticker, dt, fundos FROM cotacao ORDER BY cd_cvm, fundos DESC").fetchall():
            quotes[cd].append((tk, dt, nf))
            last_px = dt if last_px is None or dt > last_px else last_px
    for cd in listed:
        q = quotes.get(cd)
        if not q:
            rows.append((cd, "cotacao", "nota", "Sem cotação recente nas carteiras de fundos (CVM): o valor de mercado só aparece "
                                                "com as cotações do dia ligadas ou com cotação digitada."))
            continue
        tk, dt, nf = q[0]
        if any(t in old_basis for t, _, _ in q):
            rows.append((cd, "cotacao", "nota", f"A cotação de {_dia(dt)} é anterior ao grupamento ou desdobramento: o valor de "
                                                "mercado usa a quantidade de ações de antes do evento, na mesma base da cotação."))
        elif dt < last_px:
            rows.append((cd, "cotacao", "nota", f"Cotação de {_dia(dt)}, anterior ao último fechamento disponível ({_dia(last_px)}): "
                                                "ação pouco negociada. Ligue as cotações do dia para o preço atual."))
        else:
            rows.append((cd, "cotacao", "ok", f"Cotação de fechamento de {_dia(dt)}, informada por {nf} fundos à CVM ({tk})."))

    rows = [r for r in rows if r[0] in universe]
    con.execute("CREATE OR REPLACE TABLE auditoria (cd_cvm INTEGER, item VARCHAR, nivel VARCHAR, texto VARCHAR)")
    con.executemany("INSERT INTO auditoria VALUES (?, ?, ?, ?)", rows)
    counts = con.execute("""
        SELECT nivel, count(*) FROM auditoria a JOIN empresa e USING (cd_cvm) WHERE len(e.tickers) > 0 GROUP BY 1
    """).fetchall()
    log("auditoria: " + f"{len(rows):,} conferências; nas listadas — " + ", ".join(f"{k} {v:,}" for k, v in sorted(counts)))


def export(con: duckdb.DuckDBPyConnection) -> dict:
    """``auditoria.json``: resumo por conferência (listadas e todas) e a lista do que não está ``ok``."""
    from . import export as E

    if not E.has(con, "auditoria"):
        return {}
    resumo = {}
    for item, nivel, n_listed, n_all in con.execute("""
        SELECT a.item, a.nivel, count(*) FILTER (len(e.tickers) > 0), count(*)
        FROM auditoria a JOIN empresa e USING (cd_cvm) GROUP BY 1, 2
    """).fetchall():
        resumo.setdefault(item, {"rotulo": ITEMS[item], "listadas": {}, "todas": {}})
        resumo[item]["listadas"][nivel] = n_listed
        resumo[item]["todas"][nivel] = n_all
    entregas = dict(zip(("total", "escala_corrigida", "em_reais"), con.execute(
        "SELECT count(*), count(*) FILTER (expoente <> 0), count(*) FILTER (unidade) FROM fin_escala").fetchone()))
    linhas = E.table(con, """
        SELECT a.cd_cvm AS cd, a.item, a.nivel, a.texto
        FROM auditoria a JOIN empresa e USING (cd_cvm)
        WHERE a.nivel <> 'ok' AND (len(e.tickers) > 0 OR a.nivel = 'atencao')
        ORDER BY CASE a.nivel WHEN 'atencao' THEN 0 ELSE 1 END, e.receita DESC NULLS LAST, a.cd_cvm, a.item
    """)
    out = {"itens": {k: resumo[k] for k in ITEMS if k in resumo}, "entregas": entregas,
           "companhias": dict(zip(("listadas", "todas"), con.execute(
               "SELECT count(*) FILTER (len(tickers) > 0), count(*) FROM empresa").fetchone())), **linhas}
    E.dump("auditoria.json", out)
    return {"auditoria": len(linhas["rows"])}
