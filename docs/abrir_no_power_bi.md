# Abrir o modelo no Power BI Desktop

O modelo está no formato PBIP (projeto do Power BI), com as tabelas em TMDL.
Ele lê os arquivos Parquet da camada gold.

1. Gere a gold: `uv run python -m mis_credito executar` dentro da pasta do
   projeto. Os arquivos ficam em `data/gold/`.
2. No Power BI Desktop, ative em Opções > Recursos em versão prévia:
   "Salvar como projeto do Power BI (.pbip)" e "Armazenar modelo semântico
   usando o formato TMDL".
3. Crie um relatório novo e salve como `.pbip` dentro de `powerbi/`, com o
   nome `MIS-Recuperacao`. O Desktop cria a pasta `MIS-Recuperacao.Report`.
4. Feche o Desktop. Na pasta criada, o modelo que o relatório usa passa a ser
   o `MIS-Recuperacao.SemanticModel` versionado aqui.
5. Abra o `.pbip`. Em Transformar dados > Gerenciar parâmetros, ajuste
   `CaminhoGold` para a pasta `data/gold/` da sua máquina, terminando com a
   barra.
6. Atualize. Marque `dim_calendario` como tabela de datas, pela coluna
   `data`.
7. Monte as páginas seguindo [paginas_do_relatorio.md](paginas_do_relatorio.md).

Depois de mexer em medida pelo Desktop, rode os testes: eles conferem que o
DAX não cita coluna inexistente e que nenhum relacionamento virou
bidirecional.
