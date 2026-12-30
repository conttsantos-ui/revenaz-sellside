"""Conferências automáticas dos números de cada companhia (etapa ``auditoria`` do build).

Número certo aqui quer dizer: veio da fonte oficial, bate com as outras contas da própria entrega e, quando duas
fontes dizem coisas diferentes, a página diz qual usou e por quê. Esta etapa faz as contas de conferência e grava
o resultado, companhia por companhia, na tabela ``auditoria`` (``cd_cvm, item, nivel, texto``):

- ``acoes``     quantidade de ações: formulário de referência contra balanço (``pipeline/acoes.py``)
- ``lpa``       lucro por ação do balanço × ações em circulação = lucro do período?
- ``lucro``     a entrega informa a parte do lucro que cabe aos controladores (base do P/L)?
- ``ebitda``    há depreciação e amortização para somar ao resultado operacional?
- ``escala``    entregas com a escala declarada errada, corrigidas (``pipeline/escala.py``), e saltos que sobraram
- ``copias``    entregas que a base da CVM traz em mais de uma cópia, e as contas em que as cópias divergem
                (``pipeline/copias.py``)
- ``formulario`` seções do formulário de referência que a base traz gravadas mais de uma vez no mesmo documento
  (vale a última gravação, ``pipeline/fre.py``) e a soma dos acionistas diretos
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

from . import acoes, copias, fre
from .util import log

YEARS = 6                 # janela das conferências de balanço e resultado: o que a ficha mostra
TOL = "greatest(2, 0.0005 * abs(base))"   # R$ 2 mil ou 0,05% da base: arredondamento das contas
JUMP = 200                # variação de um exercício para o outro que só erro de escala ou início de operação explica
SHELL = 5_000             # ativo de até R$ 5 milhões: companhia ainda sem operação
SOMA_ACIONISTAS = (99.5, 100.5)   # os acionistas diretos somam 100% do capital; fora da faixa, sobra ou falta linha
ITEMS = {"acoes": "Quantidade de ações", "lpa": "Lucro por ação", "lucro": "Lucro dos controladores",
         "ebitda": "EBITDA", "escala": "Escala e período das entregas", "copias": "Cópias da entrega",
         "formulario": "Formulário de referência", "balanco": "Balanço fecha",
         "resultado": "Resultado soma", "prazo": "Demonstrações em dia", "cotacao": "Cotação"}

# Subtotais da demonstração do resultado por modelo de contas: (total, parcelas). Só entram identidades que valem
# em todas as versões do plano de contas do modelo.
DRE = copias.DRE          # subtotais do resultado por modelo: os mesmos que decidem entre cópias de uma entrega
MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")


def _mes(d: date) -> str:
    return f"{MESES[d.month - 1]}/{d.year}"


def _dia(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _pct(x: float) -> str:
    return f"{x * 100:.1f}".replace(".", ",") + "%"


def _num(x: float, casas: int = 2) -> str:
    """Número com vírgula decimal e ponto de milhar."""
    return f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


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


def _valor(x: float | None) -> str:
    """Valor de uma conta como veio (R$ mil, ou reais por ação), ou a falta dela numa cópia."""
    if x is None:
        return "ausente"
    return _num(x, 0 if float(x).is_integer() else 2)


def copias_verdict(entregas: list[tuple], contas: list[tuple], desde: int) -> tuple[str, str]:
    """Nível e frase da conferência de cópias.

    ``entregas``: ``(doc, dt_refer, cópias)`` das entregas que vieram repetidas, da mais recente para trás;
    ``contas``: ``(doc, dt_refer, código, descrição, como, valor que ficou, candidatos)`` das contas em que as
    cópias divergem. Decidida com evidência é nota; aposta (maioria, cópia preenchida) ou sem critério, atenção,
    a não ser que a diferença entre as cópias caiba no arredondamento (até R$ 1,5 mil; o lucro por ação, que é em
    reais por ação, nunca cabe).
    """
    if not entregas:
        return "ok", f"Cada conta aparece uma só vez nas demonstrações entregues desde {desde}."
    onde = _list([_doc(doc, dt) for doc, dt, _ in entregas])
    n = max(k for _, _, k in entregas)
    base = f"A base da CVM traz {onde} em até {n} cópias da mesma demonstração"
    if not contas:
        return "ok", base + ", todas iguais: cada conta entra uma vez."
    por: dict[str, int] = defaultdict(int)
    for c in contas:
        por[c[4]] += 1
    frase = base + f", e as cópias divergem em {len(contas)} " + ("conta" if len(contas) == 1 else "contas") + "."
    firmes = [f"{por[k]} {copias.COMO[k]}" for k in ("soma", "comparativo", "outra") if por[k]]
    if firmes:
        frase += " Decididas com evidência: " + "; ".join(firmes) + "."
    soltas = [c for k in ("indefinida", "maioria", "preenchida") for c in contas if c[4] == k]
    if not soltas:
        return "nota", frase
    apostas = "; ".join(f"{por[k]} {copias.COMO[k]}" for k in ("maioria", "preenchida", "indefinida") if por[k])
    grandes = [c for c in soltas
               if c[2].startswith("3.99") or max(v or 0.0 for v in c[6]) - min(v or 0.0 for v in c[6]) > copias.TOL]
    if not grandes:
        return "nota", frase + f" Sem confirmação: {apostas}; a diferença entre as cópias não passa de R$ 1,5 mil."
    exemplos = "; ".join(f"{conta} {ds} no {_doc(doc, dt)}: {' ou '.join(_valor(v) for v in cand)}, ficou {_valor(valor)}"
                         for doc, dt, conta, ds, _, valor, cand in grandes[:3])
    resto = f"; e mais {len(grandes) - 3}" if len(grandes) > 3 else ""
    return "atencao", (frase + f" Sem confirmação: {apostas} ({exemplos}{resto}). Confira no documento original antes de "
                               "usar esses números.")


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> set[str]:
    return {r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]).fetchall()}


def price_bases(con: duckdb.DuckDBPyConnection, fonte: str | None = None) -> dict[str, str]:
    """
    Códigos cuja cotação ainda está na base anterior a um grupamento ou desdobramento: ``{código: 'antes'}``.
    Só entram companhias com evento (``acoes_fator``); as demais não têm o que conferir.

    Julga a cotação em uso: a série diária da B3 quando é dela o fechamento (emendada na mensal das carteiras de
    fundos, que vai mais longe no tempo), senão a mensal. Com ``fonte='cvm'`` julga sempre a mensal: é a base das
    carteiras de fundos, que têm a data delas e não a do último pregão.

    Quando a B3 marcou o grupamento ou desdobramento no papel (``b3_evento``), a data da marca decide: cotação
    de pregão igual ou posterior já é da base nova. Só na falta da marca procura-se o salto na série de preços.
    """
    tables = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    if "preco_mensal" not in tables or "empresa" not in tables:
        return {}
    dated = "acoes_fonte, acoes_alt_dt" if {"acoes_fonte", "acoes_alt_dt"} <= _columns(con, "empresa") else "NULL, NULL"
    events = {cd: (t0, k, acoes.mark_window(src, t0, alt_dt)) for cd, t0, k, src, alt_dt in con.execute(
        f"SELECT cd_cvm, acoes_t0, acoes_fator, {dated} FROM empresa WHERE acoes_fator IS NOT NULL").fetchall()}
    if not events:
        return {}
    marks: dict[str, list] = defaultdict(list)
    if "b3_evento" in tables:
        for tk, d, letras, razao in con.execute("SELECT ticker, dt, evento, razao FROM b3_evento ORDER BY ticker, dt").fetchall():
            marks[tk].append((d, letras, razao))
    series: dict[str, list] = defaultdict(list)
    owner: dict[str, int] = {}
    for cd, tk, d, px in con.execute("SELECT cd_cvm, ticker, dt, preco FROM preco_mensal ORDER BY ticker, dt").fetchall():
        if cd in events:
            series[tk].append((d, px))
            owner[tk] = cd
    if fonte != "cvm" and "b3_fechamento" in tables and "cotacao" in tables and "fonte" in _columns(con, "cotacao"):
        daily: dict[str, list] = defaultdict(list)
        for cd, tk, d, px in con.execute("""
            SELECT f.cd_cvm, f.ticker, f.dt, f.preco
            FROM b3_fechamento f JOIN cotacao c ON c.cd_cvm = f.cd_cvm AND c.ticker = f.ticker AND c.fonte = 'b3'
            ORDER BY f.ticker, f.dt
        """).fetchall():
            if cd in events:
                daily[tk].append((d, px))
                owner[tk] = cd
        for tk, pts in daily.items():
            series[tk] = [pt for pt in series.get(tk, []) if pt[0] < pts[0][0]] + pts
    out = {}
    for tk, pts in series.items():
        t0, k, since = events[owner[tk]]
        if (acoes.marked_basis(marks.get(tk, []), k, since, pts[-1][0]) or acoes.price_basis(pts, t0, k)) == "antes":
            out[tk] = "antes"
    return out


CONFERE_TOL = 0.015     # fechamento da B3 e preço informado pelos fundos no mesmo fim de mês: diferença aceita
B3_PARADA = 7           # dias sem negócio, contados do último pregão, a partir dos quais a ação é "pouco negociada"


def b3_verdict(tk: str, dt: date, fundos: int, ultimo: date | None, confere: tuple | None,
               quebra: date | None = None, bdi: str | None = None, evento: str | None = None,
               salto: date | None = None, salto_var: float | None = None) -> tuple[str, str]:
    """
    Veredito da cotação quando ela é o fechamento oficial da B3: ``(nível, frase)``.

    ``confere`` = (data da CVM, preço dos fundos, data do negócio na B3, fechamento da B3, diferença): o fechamento
    do fim do mês contra o preço que os fundos informaram à CVM para a mesma data. São duas fontes independentes;
    quando não batem, alguma coisa mudou no papel (provento, grupamento, troca de código) ou há erro numa delas.

    ``quebra`` e ``evento``: dia e tipo do evento que a B3 marcou e que reinicia média e faixa. ``salto`` e
    ``salto_var``: variação extrema entre dois fechamentos sem evento marcado (ver ``b3.resumo``); vira nota quando
    cai dentro da janela da média de 90 dias, porque a média junta dois patamares de preço.
    """
    from . import b3

    texto = f"Fechamento de {_dia(dt)} na B3 ({tk})."
    nivel = "ok"
    if ultimo and (ultimo - dt).days > B3_PARADA:
        nivel = "nota"
        texto = (f"Último negócio na B3 em {_dia(dt)} ({tk}); o pregão mais recente é o de {_dia(ultimo)}. Papel pouco "
                 "negociado ou parado: o preço pode não refletir o valor de hoje.")
    if confere:
        dt_cvm, px_cvm, dt_b3, px_b3, dif = confere
        if abs(dif) <= CONFERE_TOL:
            texto += (f" Confere com as carteiras de fundos: em {_mes(dt_cvm)} a B3 fechou a R$ {_num(px_b3, 2)} e "
                      f"{fundos} fundos informaram R$ {_num(px_cvm, 2)} à CVM.")
        else:
            nivel = "atencao"
            texto += (f" Não confere com as carteiras de fundos: em {_mes(dt_cvm)} a B3 fechou a R$ {_num(px_b3, 2)} e "
                      f"{fundos} fundos informaram R$ {_num(px_cvm, 2)} à CVM ({_pct(abs(dif))} de diferença). Veja se houve "
                      "provento, grupamento ou troca de código no período.")
    else:
        texto += " Sem preço de fundos na CVM para conferir: menos de três fundos informam o papel."
    if quebra:
        texto += (f" A B3 marcou {b3.EVENTO_NOME.get(evento or '', 'evento societário')} em {_dia(quebra)}: a média de 90 dias "
                  "e a faixa de 52 semanas contam só os pregões a partir dessa data.")
    if salto and salto_var is not None:
        mexeu = f"{'subiu' if salto_var > 0 else 'caiu'} {_pct(abs(salto_var))}"
        if ultimo and (ultimo - salto).days < b3.DIAS_MEDIA:
            nivel = "nota" if nivel == "ok" else nivel
            texto += (f" Em {_dia(salto)} o fechamento {mexeu} de um pregão para o outro, sem evento societário marcado pela "
                      "B3: a média de 90 dias junta preços de antes e de depois desse movimento.")
        else:
            texto += (f" Em {_dia(salto)} o fechamento {mexeu} de um pregão para o outro, sem evento societário marcado "
                      "pela B3 (movimento de mercado, mantido na faixa de 52 semanas).")
    if bdi and bdi not in b3.BDI_NORMAL and bdi in b3.BDI:
        texto += f" A B3 negocia o papel na categoria de companhia {b3.BDI[bdi]}."
    return nivel, texto


def cap_note(used: list[str], quotes: dict[str, dict], ultimo: date | None) -> str:
    """
    Por que o valor de mercado é uma aproximação: a frase que segue a conferência da cotação.

    ``used`` são os códigos da receita (``mercado.cap_recipe``) e ``quotes`` é ``{código: {dt, fonte, rara, px,
    presenca}}`` com todas as cotações da companhia; ``presenca`` = (pregões com negócio, pregões contados) do
    arquivo da B3. Três motivos, nesta ordem: papel sem negociação regular (usado por falta de outro, ou deixado
    fora porque outra classe tem preço de mercado), cotação antiga e classe sem cotação própria.
    """
    from . import mercado

    def pouco(t: str) -> str:
        q = quotes[t]
        if q["fonte"] != "b3" or not q.get("presenca"):
            return f"{t} não tem negócio na B3 há mais de cem dias (o preço de {_dia(q['dt'])} é o que os fundos informaram à CVM)"
        dias, pregoes = q["presenca"]
        ultimo_negocio = f"o último em {_dia(q['dt'])}, a R$ {_num(q['px'], 2)}"
        if not dias:
            return f"{t} não teve negócio nos últimos {pregoes} pregões ({ultimo_negocio})"
        return f"{t} teve negócio em {dias} dos últimos {pregoes} pregões ({ultimo_negocio})"

    kinds = {mercado.classe(t) for t in used}
    raras = [t for t in used if quotes[t]["rara"]]
    if raras:
        return (" " + _list([pouco(t) for t in raras]) + ": é papel sem negociação regular e, na falta de outra cotação, "
                "o valor de mercado usa essa e é uma aproximação.")
    fora = [t for t, q in quotes.items() if q["rara"] and t not in used and mercado.classe(t) in ("ON", "PN", "UNT")
            and mercado.classe(t) not in kinds] if len(used) == 1 else []
    antes = " " + _list([pouco(t) for t in fora]) + ": preço de papel sem negociação regular fica fora do valor de mercado." if fora else ""
    old = [t for t in used if not mercado.recente(quotes[t]["dt"], ultimo)]
    if fora and any(mercado.classe(t) == "UNT" for t in used):
        return antes + (f" O valor de mercado avalia todas as ações pela unit ({used[0]}), dividida pela sua composição, "
                        "e é uma aproximação.")
    if fora:
        desde = f", que não tem preço desde {_dia(quotes[used[0]]['dt'])}," if old else ""
        return antes + f" O valor de mercado aplica a cotação de {used[0]}{desde} a todas as ações e é uma aproximação."
    if old:
        return (" " + _list([f"{t} não tem preço desde {_dia(quotes[t]['dt'])}" for t in old])
                + ": o valor de mercado usa essa cotação antiga e é uma aproximação.")
    if any(mercado.classe(t) == "UNT" for t in used):
        return (f" Falta preço recente de uma das classes de ação: o valor de mercado avalia todas pela unit ({used[0]}), "
                "dividida pela sua composição, e é uma aproximação.")
    return (f" Falta preço recente de uma das classes de ação: o valor de mercado aplica a cotação de {used[0]} a todas "
            "as ações e é uma aproximação.")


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
    # Razão de preços dos eventos que a B3 marcou, para a frase da contagem que ficou para trás (estado 'defasada').
    saltos: dict[tuple, float] = {}
    if con.execute("SELECT count(*) FROM information_schema.tables WHERE table_name = 'b3_evento'").fetchone()[0]:
        saltos = {(cd, d): k for cd, d, k in con.execute(
            "SELECT cd_cvm, dt, exp(avg(ln(razao) ORDER BY razao)) FROM b3_evento WHERE razao > 0 GROUP BY cd_cvm, dt").fetchall()}
    for (cd, estado, fonte, total, tes, dt, alt, alt_dt, fator, t0, motivo, erro, margem, media, de) in con.execute("""
        SELECT cd_cvm, acoes_estado, acoes_fonte, acoes_total, acoes_tesouraria, dt_acoes, acoes_alt, acoes_alt_dt,
               acoes_fator, acoes_t0, lpa_motivo, lpa_erro, lpa_margem, lpa_media, lpa_de FROM empresa
    """).fetchall():
        if estado is None:
            if cd in listed:
                rows.append((cd, "acoes", "atencao", "Quantidade de ações não informada no formulário de referência; "
                                                     "sem ela não há valor de mercado."))
            continue
        if estado == "defasada":
            rows.append((cd, "acoes", *acoes.describe_stale(alt, alt_dt, t0, saltos.get((cd, t0)))))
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

    # ------------------------------------------------------------------ cópias da entrega
    # Só a visão que o terminal usa de cada entrega (consolidado ou individual): é dela que saem os números.
    repetidas: dict[int, list] = defaultdict(list)
    divergem: dict[int, list] = defaultdict(list)
    if "fin_copias" in {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}:
        usada = "(SELECT DISTINCT cd_cvm, doc, dt_refer, consol FROM fin_raw) u USING (cd_cvm, doc, dt_refer, consol)"
        for cd, doc, dt, k in con.execute(f"""
            SELECT cd_cvm, doc, dt_refer, copias FROM fin_copias JOIN {usada} WHERE dt_refer >= ?
            ORDER BY cd_cvm, dt_refer DESC, doc
        """, [since]).fetchall():
            repetidas[cd].append((doc, dt, k))
        for cd, doc, dt, conta, ds, como, vl, cand in con.execute(f"""
            SELECT cd_cvm, doc, dt_refer, cd_conta, ds_conta, como, vl, candidatos FROM fin_copia JOIN {usada}
            WHERE dt_refer >= ? ORDER BY cd_cvm, dt_refer DESC, doc, stmt, cd_conta, dt_ini NULLS FIRST, dt_fim
        """, [since]).fetchall():
            divergem[cd].append((doc, dt, conta, ds, como, vl, cand))
    for cd in universe:
        rows.append((cd, "copias", *copias_verdict(repetidas.get(cd, []), divergem.get(cd, []), since.year)))

    # ------------------------------------------------------------------ formulário de referência
    # Seções que a base traz gravadas mais de uma vez no mesmo documento, e a soma dos acionistas diretos: acima de
    # 100% do capital, a lista tem linha a mais.
    tabelas = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    if "fre_dt" in _columns(con, "empresa"):
        gravadas: dict[int, list] = defaultdict(list)
        if "fre_gravacao" in tabelas:
            for cd, *resto in con.execute("""SELECT cd_cvm, secao, gravacoes, linhas, usadas, seguro FROM fre_gravacao
                                             ORDER BY cd_cvm, secao""").fetchall():
                gravadas[cd].append(tuple(resto))
        diretos: dict[int, float] = {}
        if "empresa_acionista" in tabelas:
            diretos = dict(con.execute("""SELECT cd_cvm, sum(pct_total ORDER BY pct_total) FROM empresa_acionista
                                          WHERE id_pai IS NULL GROUP BY cd_cvm""").fetchall())
        for (cd,) in con.execute("SELECT cd_cvm FROM empresa WHERE fre_dt IS NOT NULL").fetchall():
            nivel, texto = fre.descreve(gravadas.get(cd, []))
            soma = diretos.get(cd)
            if soma is not None and not SOMA_ACIONISTAS[0] <= soma <= SOMA_ACIONISTAS[1]:
                nivel = "atencao"
                texto += f" Os acionistas diretos listados somam {_num(soma, 1)}% do capital, e deveriam somar 100%."
            rows.append((cd, "formulario", nivel, texto))

    # ------------------------------------------------------------------ balanço
    bal: dict[int, list] = defaultdict(list)
    for cd, doc, dt, bad in con.execute(f"""
        WITH b AS (
            SELECT cd_cvm, doc, dt_refer,
                   max(vl) FILTER (stmt = 'BPA' AND cd_conta = '1') AS ativo,
                   max(vl) FILTER (stmt = 'BPP' AND cd_conta = '2') AS passivo,
                   sum(vl ORDER BY vl) FILTER (stmt = 'BPA' AND length(cd_conta) = 4) AS ativo_grupos,
                   sum(vl ORDER BY vl) FILTER (stmt = 'BPP' AND length(cd_conta) = 4) AS passivo_grupos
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
    last_px = last_b3 = None
    b3_extra: dict[str, tuple] = {}
    presenca: dict[str, tuple] = {}
    confere: dict[str, tuple] = {}
    parado: dict[str, tuple] = {}
    primeiro_b3 = None
    tables = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    if "cotacao" in tables:
        sourced = "fonte" in _columns(con, "cotacao")
        # A primeira cotação de cada companhia é a da classe mais negociada; no empate, a mais recente e depois o código
        # (sem isso a ordem muda de uma rodada para outra e a frase troca de companhia).
        rara = "rara" if "rara" in _columns(con, "cotacao") else "false"
        for cd, tk, dt, nf, fonte, giro, thin, px in con.execute(
                f"SELECT cd_cvm, ticker, dt, fundos, fonte, giro, {rara}, preco FROM cotacao "
                "ORDER BY cd_cvm, fonte = 'b3' DESC, giro DESC NULLS LAST, fundos DESC, dt DESC, ticker"
                if sourced else "SELECT cd_cvm, ticker, dt, fundos, 'cvm', NULL, false, preco FROM cotacao "
                                "ORDER BY cd_cvm, fundos DESC, dt DESC, ticker").fetchall():
            quotes[cd].append((tk, dt, nf, fonte, giro, bool(thin), px))
            last_px = dt if last_px is None or dt > last_px else last_px
            if fonte == "b3":
                last_b3 = dt if last_b3 is None or dt > last_b3 else last_b3
        if sourced and "b3_resumo" in tables:
            cols = _columns(con, "b3_resumo")
            b3_extra = {r[0]: r[1:] for r in con.execute(
                "SELECT ticker, quebra, bdi, evento, salto, salto_var FROM b3_resumo" if "salto" in cols else
                "SELECT ticker, quebra, bdi, NULL, NULL, NULL FROM b3_resumo").fetchall()}
            presenca = {tk: (d, n) for tk, d, n in con.execute("SELECT ticker, dias63, pregoes63 FROM b3_resumo").fetchall()}
        if sourced and "b3_parado" in tables:
            parado = {tk: (d, px) for tk, d, px in con.execute("SELECT ticker, dt, preco FROM b3_parado").fetchall()}
            primeiro_b3 = con.execute("SELECT min(dt) FROM b3_fechamento").fetchone()[0] if "b3_fechamento" in tables else None
        if sourced and "b3_confere" in tables:
            confere = {r[0]: r[1:] for r in con.execute("SELECT ticker, dt_cvm, px_cvm, dt_b3, px_b3, dif FROM b3_confere").fetchall()}
    # Falta de cotação recente de uma classe: o valor de mercado sai por aproximação, e a frase diz qual.
    classes: dict[int, tuple] = {}
    units: dict[int, tuple] = {}
    if {"on_total", "pn_total", "acoes_total", "acoes_tesouraria"} <= _columns(con, "empresa"):
        classes = {r[0]: r[1:] for r in con.execute(
            "SELECT cd_cvm, on_total, pn_total, acoes_total, acoes_tesouraria FROM empresa").fetchall()}
    if "unit" in tables:
        units = {cd: (a, b) for cd, a, b in con.execute("SELECT cd_cvm, n_on, n_pn FROM unit").fetchall()}

    def aproximacao(cd: int, q: list) -> str:
        from . import mercado

        if cd not in classes or not last_px:
            return ""
        on, pn, total, tes = classes[cd]
        recipe = mercado.cap_recipe(on, pn, total, tes, {t: (mercado.classe(t), mercado.peso(f, nf, g), mercado.recente(d, last_px), thin)
                                                         for t, d, nf, f, g, thin, _ in q}, units.get(cd))
        if not recipe or not recipe[1]:
            return ""
        return cap_note([t for t, _ in recipe[0]], {t: {"dt": d, "fonte": f, "rara": thin, "px": px, "presenca": presenca.get(t)}
                                                    for t, d, _, f, _, thin, px in q}, last_px)

    for cd in listed:
        q = quotes.get(cd)
        if not q:
            rows.append((cd, "cotacao", "nota", ("Sem negócio na B3 nos últimos cem dias e sem preço nas carteiras de fundos (CVM)"
                                                 if last_b3 else "Sem cotação recente nas carteiras de fundos (CVM)")
                         + ": o valor de mercado só aparece com as cotações do dia ligadas ou com cotação digitada."))
            continue
        tk, dt, nf, fonte, *_ = q[0]
        if any(t in old_basis for t, *_ in q):
            rows.append((cd, "cotacao", "nota", f"A cotação de {_dia(dt)} é anterior ao grupamento ou desdobramento: o valor de "
                                                "mercado usa a quantidade de ações de antes do evento, na mesma base da cotação."))
        elif fonte == "b3":
            nivel, texto = b3_verdict(tk, dt, nf, last_b3, confere.get(tk), *b3_extra.get(tk, ()))
            extra = aproximacao(cd, q)
            rows.append((cd, "cotacao", "nota" if extra and nivel == "ok" else nivel, texto + extra))
        elif last_b3:
            if tk in parado:
                onde = f"O último negócio na B3 foi em {_dia(parado[tk][0])}, a R$ {_num(parado[tk][1], 2)}"
            elif primeiro_b3:
                onde = f"A B3 não registra negócio com esse código desde {_dia(primeiro_b3)}, pelo menos"
            else:
                onde = "Sem negócio na B3 nos últimos cem dias"
            rows.append((cd, "cotacao", "nota", f"{onde}: a cotação de {_dia(dt)} é o preço que {nf} fundos informaram à CVM "
                                                f"({tk}), sem negócio recente que o confirme."))
        elif dt < last_px:
            rows.append((cd, "cotacao", "nota", f"Cotação de {_dia(dt)}, anterior ao último fechamento disponível ({_dia(last_px)}): "
                                                "ação pouco negociada. Ligue as cotações do dia para o preço atual."))
        else:
            extra = aproximacao(cd, q)
            rows.append((cd, "cotacao", "nota" if extra else "ok",
                         f"Cotação de fechamento de {_dia(dt)}, informada por {nf} fundos à CVM ({tk})." + extra))

    rows = [r for r in rows if r[0] in universe]
    con.execute("CREATE OR REPLACE TABLE auditoria (cd_cvm INTEGER, item VARCHAR, nivel VARCHAR, texto VARCHAR)")
    con.executemany("INSERT INTO auditoria VALUES (?, ?, ?, ?)", rows)
    counts = con.execute("""
        SELECT nivel, count(*) FROM auditoria a JOIN empresa e USING (cd_cvm) WHERE len(e.tickers) > 0 GROUP BY 1
    """).fetchall()
    log("auditoria: " + f"{len(rows):,} conferências; nas listadas — " + ", ".join(f"{k} {v:,}" for k, v in sorted(counts)))


def copias_resumo(con: duckdb.DuckDBPyConnection) -> dict | None:
    """Quantas entregas a base da CVM trouxe em cópias, e como ficaram as contas em que as cópias divergem."""
    tabelas = {r[0] for r in con.execute("SELECT table_name FROM information_schema.tables").fetchall()}
    if not {"fin_copias", "fin_copia"} <= tabelas:
        return None
    confirmada = ", ".join(f"'{k}'" for k in copias.CONFIRMADA)
    entregas = con.execute("SELECT count(*) FROM (SELECT DISTINCT cd_cvm, doc, dt_refer FROM fin_copias)").fetchone()[0]
    contas, evidencia = con.execute(f"SELECT count(*), count(*) FILTER (como IN ({confirmada})) FROM fin_copia").fetchone()
    return {"entregas": entregas, "contas": contas, "com_evidencia": evidencia, "sem_confirmacao": contas - evidencia}


def export(con: duckdb.DuckDBPyConnection) -> dict:
    """``auditoria.json``: resumo por conferência (listadas e todas) e a lista do que não está ``ok``."""
    from . import export as E

    if not E.has(con, "auditoria"):
        return {}
    resumo = {}
    for item, nivel, n_listed, n_all in con.execute("""
        SELECT a.item, a.nivel, count(*) FILTER (len(e.tickers) > 0), count(*)
        FROM auditoria a JOIN empresa e USING (cd_cvm) GROUP BY 1, 2 ORDER BY 1, 2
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
    em_copias = copias_resumo(con)
    out = {"itens": {k: resumo[k] for k in ITEMS if k in resumo}, "entregas": entregas,
           **({"copias": em_copias} if em_copias else {}),
           "companhias": dict(zip(("listadas", "todas"), con.execute(
               "SELECT count(*) FILTER (len(tickers) > 0), count(*) FROM empresa").fetchone())), **linhas}
    E.dump("auditoria.json", out)
    return {"auditoria": len(linhas["rows"])}
