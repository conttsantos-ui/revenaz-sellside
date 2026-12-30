"""Eventos societários: fatos relevantes, comunicados, laudos, OPAs e acordos.

Entrada: ``warehouse/cvm/ipe.parquet`` (índice de documentos eventuais da CVM).
Saída: tabela ``evento`` — um documento por linha, com marcadores de tema extraídos
do campo "assunto" preenchido pela própria companhia.

Os marcadores são heurísticos (expressões regulares sobre o assunto). Servem para
filtrar o fluxo de notícias; não substituem a leitura do documento, cujo link
original acompanha cada linha.

Cada entrega tem um protocolo próprio, e o índice traz uma linha por protocolo (às vezes repetida). Uma
reapresentação é outra entrega, com versão maior. Sai da tabela só o que é repetição: a linha repetida do
mesmo protocolo e a versão anterior de um documento reapresentado no mesmo dia, com o mesmo assunto. Dois
documentos diferentes entregues no mesmo dia com o mesmo assunto (duas declarações de participação, o acordo
e o seu aditivo, o comunicado em português e em inglês) ficam os dois.
"""
from __future__ import annotations

import duckdb

from . import config
from .util import log

W = config.WAREHOUSE / "cvm"

# marcador → expressão sobre o texto normalizado (minúsculas, sem acento)
TAGS: dict[str, str] = {
    "aquisicao": r"aquisic|adquir|compra de (participac|ativos?|empresa|controle|acoes d[ae]|quotas|imovel|usina|fazenda)|"
                 r"celebracao de contrato de compra|contrato de compra e venda",
    "alienacao": r"alienac|desinvestiment|venda d[aeo]s? (participac|ativos?|control|subsidi|empresa|unidade|negocio|"
                 r"operac|acoes d[ae]|totalidade|fatia|usina|fazenda|imovel)",
    "fusao": r"\bincorporacao (de|da|do|das|dos|pela|por)\b|incorporacao, cisao|\bfusao\b|\bcisao\b|"
             r"combinacao de negocios|reorganizacao societaria|reestruturacao societaria",
    "controle": r"(mudanca|alteracao|transferencia|troca|alienacao|aquisicao|mudança) d[eo] controle|novo controlador|"
                r"bloco de controle",
    "opa": r"oferta publica de aquisicao|\bopa\b|tag along|oferta publica para aquisicao",
    "fechamento": r"cancelamento d[eo] registro|fechamento de capital|saida do novo mercado|deslistagem|"
                  r"conversao de categoria|migracao .* categoria",
    "parceria": r"joint venture|parceria|memorando de entendimento|acordo de investimento|acordo de associacao|"
                r"aporte de capital|investimento estrategico|consorcio",
    "participacao": r"participacao acionaria relevante|art\.? ?12|participacao relevante",
    "reestruturacao": r"recuperacao judicial|recuperacao extrajudicial|falencia|reperfilamento|reestruturacao d[ae] divida|"
                      r"standstill|renegociacao d[ae]s? divida",
    "capital": r"aumento de capital|oferta publica de distribuicao|follow.?on|oferta (primaria|secundaria|restrita|subsequente)|"
               r"\bipo\b|oferta publica inicial|emissao de (debentures|acoes|notas)|subscricao",
    "recompra": r"recompra|aquisicao de acoes de emissao da propria",
    "proventos": r"dividendo|juros sobre (o )?capital|provento",
    "projecoes": r"projec|guidance|estimativa",
    "cade": r"\bcade\b|conselho administrativo de defesa economica|ato de concentracao",
}
# Exclusões: texto que casa com o marcador mas trata de outro assunto.
NOT_TAGS: dict[str, str] = {
    # recompra de ações próprias não é aquisição de empresa
    "aquisicao": r"recompra|propria companhia|proprias acoes|acoes de (sua )?propria emissao|tesouraria|"
                 r"participacao acionaria relevante",
    "fusao": r"incorporacao imobiliaria",
    # venda de ações em tesouraria dentro de um programa de recompra
    "alienacao": r"recompra|tesouraria|participacao acionaria relevante",
}
# Temas que caracterizam um evento de M&A (o resto é contexto corporativo).
MA_TAGS = ("aquisicao", "alienacao", "fusao", "controle", "opa", "fechamento", "parceria", "cade")


# O assunto chega com entidades HTML sem o ponto e vírgula ("S&ampP", "D&ampaposOeste") e espaços repetidos.
ASSUNTO = ("nullif(trim(regexp_replace(regexp_replace(regexp_replace(regexp_replace(assunto, '&amp;?quot;?', '\"', 'g'), "
           "'&amp;?apos;?', chr(39), 'g'), '&amp;?', '&', 'g'), '\\s+', ' ', 'g')), '')")


# O link de cada documento leva o número do protocolo de entrega e a versão.
PROTOCOLO = "TRY_CAST(regexp_extract(link, 'numProtocolo=([0-9]+)', 1) AS BIGINT)"
VERSAO = "coalesce(TRY_CAST(regexp_extract(link, 'numVersao=([0-9]+)', 1) AS INTEGER), TRY_CAST(versao AS INTEGER), 0)"
# Mesmo documento, para efeito de reapresentação: companhia, classe, dia da entrega, assunto e espécie.
MESMO = "cd_cvm, classe, dt_entrega, assunto, coalesce(especie, '')"


def build(con: duckdb.DuckDBPyConnection) -> None:
    def case(tag: str, rx: str) -> str:
        neg = f" AND NOT regexp_matches(txt, '{NOT_TAGS[tag]}')" if tag in NOT_TAGS else ""
        return f"CASE WHEN regexp_matches(txt, '{rx}'){neg} THEN '{tag}' END"

    tag_cases = ", ".join(case(tag, rx) for tag, rx in TAGS.items())
    ma_list = ", ".join(f"'{t}'" for t in MA_TAGS)
    con.execute(f"""
        CREATE OR REPLACE TABLE evento AS
        WITH base AS (
            SELECT cd_cvm, companhia, dt_entrega, dt_referencia, categoria, tipo, especie, {ASSUNTO} AS assunto, link,
                   {PROTOCOLO} AS protocolo, {VERSAO} AS versao,
                   CASE
                       WHEN categoria = 'Fato Relevante' THEN 'FR'
                       WHEN tipo LIKE 'Aquisição/Alienação de Participação Acionária%' THEN 'PART'
                       WHEN categoria = 'Comunicado ao Mercado' THEN 'CM'
                       WHEN tipo = 'Laudo de Avaliação' THEN 'LAUDO'
                       WHEN categoria = 'Acordo de Acionistas' THEN 'ACORDO'
                       WHEN categoria LIKE 'OPA%' THEN 'OPA'
                   END AS classe,
                   lower(strip_accents(coalesce({ASSUNTO}, '') || ' ' || coalesce(especie, ''))) AS txt
            FROM '{W}/ipe.parquet'
            WHERE dt_entrega IS NOT NULL
        ),
        tagged AS (
            SELECT * EXCLUDE (txt),
                   list_filter([{tag_cases}], lambda x: x IS NOT NULL) AS tags_txt
            FROM base WHERE classe IS NOT NULL
        ),
        unico AS (
            -- a mesma entrega repetida no índice: uma linha por documento
            SELECT * FROM tagged
            QUALIFY row_number() OVER (PARTITION BY link ORDER BY classe, categoria, tipo, especie, assunto,
                                                               dt_entrega, dt_referencia, cd_cvm, companhia) = 1
        ),
        versoes AS (
            SELECT *, max(versao) OVER (PARTITION BY {MESMO}) AS versao_topo,
                   row_number() OVER (PARTITION BY {MESMO}, versao ORDER BY protocolo, link) AS ordem_na_versao
            FROM unico
        ),
        marcado AS (
            SELECT *, max(ordem_na_versao) OVER (PARTITION BY {MESMO}) AS repetidas FROM versoes
        )
        SELECT cd_cvm, companhia, dt_entrega, dt_referencia, classe, categoria, tipo, especie, assunto, link, protocolo,
               -- a classe do documento também diz o tema
               list_distinct(tags_txt
                   || CASE classe WHEN 'OPA' THEN ['opa'] WHEN 'PART' THEN ['participacao'] ELSE [] END
                   || CASE WHEN classe = 'PART' AND especie ILIKE '%Aquisição%' THEN ['compra_participacao']
                           WHEN classe = 'PART' AND especie ILIKE '%Alienação%' THEN ['venda_participacao']
                           ELSE [] END) AS tags
        FROM marcado
        -- Reapresentação no mesmo dia: fica a última versão. Vale quando o grupo é uma fila de versões (uma de
        -- cada); com duas entregas na mesma versão há mais de um documento, e ficam todos.
        WHERE repetidas > 1 OR versao = versao_topo
    """)
    con.execute(f"""
        ALTER TABLE evento ADD COLUMN ma BOOLEAN;
        UPDATE evento SET ma = classe IN ('OPA', 'LAUDO')
            OR (classe IN ('FR', 'CM') AND list_has_any(tags, [{ma_list}]));
    """)
    total, ma, laudos = con.execute(
        "SELECT count(*), count(*) FILTER (ma), count(*) FILTER (classe = 'LAUDO') FROM evento"
    ).fetchone()
    log(f"documentos: {total:,} eventos ({ma:,} de M&A, {laudos:,} laudos de avaliação)")
