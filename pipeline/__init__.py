"""Pipeline de dados do Terminal Revenaz.

Baixa dados públicos brasileiros (CVM, CADE, Receita Federal, BNDES, IBGE),
padroniza em um warehouse DuckDB/Parquet e exporta os arquivos estáticos que o
terminal (pasta ``app/``) consome.
"""
