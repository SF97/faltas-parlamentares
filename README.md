# faltas-parlamentares

Site público, em português europeu, que acompanha as ausências dos deputados da Assembleia da República na XVII Legislatura (em curso).

🔗 **[faltasparlamentares.sergioferreira.net](https://faltasparlamentares.sergioferreira.net)**

[![Quem falta mais ao plenário?](site/public/og.png)](https://faltasparlamentares.sergioferreira.net)

As presenças e os motivos das faltas vêm dos [dados abertos do Parlamento](https://www.parlamento.pt/Cidadania/Paginas/DAComposicaoOrgaos.aspx), no ficheiro JSON de composição dos órgãos da XVII Legislatura.

## Estrutura

- `ingest/` — pipeline em Python (3.15, [pnpm](https://pnpm.io), httpx) que descarrega o ficheiro de composição dos órgãos e escreve JSON para `site/src/data/`.
- `site/` — site estático em [Astro](https://astro.build), gerado a partir dos JSON do `ingest/`.
- `.github/workflows/update.yml` — cron diário (06:00 UTC) que corre o `ingest` e faz commit e push dos dados se mudaram. O push desencadeia o build e a publicação no Cloudflare Pages através da integração com o GitHub.

## Desenvolvimento

Instalar o [pnpm](https://pnpm.io/installation). O `package.json` define a versão do pnpm e o intervalo de versões do Node.js. O pnpm descarrega as versões necessárias de acordo com a política de idade mínima e gere o ambiente Python do ingest. Para usar também o comando `node` diretamente na shell, pode instalar o binário global com `pnpm runtime set node 26.15.1 --global`.

A partir da raiz do repositório, preparar o workspace e executar os comandos necessários.

```bash
pnpm install --frozen-lockfile # instala as dependências Python e JavaScript
pnpm lint                     # instala as dependências de desenvolvimento e corre todos os linters
pnpm lint:actions             # verifica GitHub Actions e os scripts shell
pnpm ingest                   # corre o ingest com a cache HTTP local
pnpm ingest:refresh           # corre o ingest sem a cache HTTP
pnpm ingest:sync              # instala as dependências do ingest, incluindo o Ruff
pnpm ingest:test              # testa o ingest sem consultar a rede
pnpm ingest:lint              # verifica e valida a formatação do Python
pnpm ingest:lint:fix          # corrige e formata o Python
pnpm ingest:format            # formata o Python
pnpm dev                      # inicia o site em http://localhost:4321
pnpm build                    # gera site/dist
pnpm preview                  # pré-visualiza o site gerado
```

Para trabalhar apenas no site, usar `pnpm install --filter @faltas-parlamentares/site --frozen-lockfile`. Os comandos `pnpm --dir site lint` e `pnpm --dir site lint:fix` executam o Oxlint no site.

Os comandos `pnpm ingest` e `pnpm ingest:refresh` incluem uma instalação limitada às dependências Python de execução. No GitHub Actions, a instalação automática antes dos scripts fica desativada para respeitar esse filtro. Para voltar a usar os comandos individuais do Ruff depois de correr o ingest, executar `pnpm ingest:sync`. O lint agregado instala as ferramentas de desenvolvimento e usa o perfil `correctness` do arbitre com o ShellCheck para validar os blocos `run:` dos workflows.

Para validar os workflows localmente com Docker e `act` num Mac ARM64, instalar primeiro as dependências do workspace.

```bash
pnpm exec act push --no-cache-server -W .github/workflows/lint.yml -P ubuntu-26.04=catthehacker/ubuntu:act-24.04 --container-architecture linux/arm64
pnpm exec act workflow_dispatch --no-cache-server -W .github/workflows/ingest.yml -P ubuntu-26.04=catthehacker/ubuntu:act-24.04 --container-architecture linux/arm64
```

O runner local usa Ubuntu 24.04 e o GitHub Actions usa Ubuntu 26.04 por predefinição. O workflow de atualização só faz commit e push em execuções no GitHub na branch `main`. Num host x64, usar `linux/amd64`.

Os JSON gerados pelo `ingest` são commitados para o repositório — o site não corre o ingest no build.

Para publicar a partir da raiz, usar `pnpm build` como comando de build e `site/dist` como diretório de saída.

No Cloudflare Pages, deixar `NODE_VERSION` por definir em produção e nas pré-visualizações. O Cloudflare Pages usa a versão predefinida do Node.js para iniciar o ambiente de build. Para executar `pnpm build`, o pnpm usa a versão do Node.js registada em `pnpm-lock.yaml`, dentro do intervalo definido em `devEngines.runtime` no `package.json` da raiz.

Para atualizar o Node.js do projeto, ajustar o intervalo de versões no `package.json` se necessário e regenerar o lockfile com `pnpm install --no-frozen-lockfile`. Para confirmar a versão usada pelo projeto, executar `pnpm exec node --version` após a instalação.

A versão do pnpm está em `package.json` e o lockfile em `pnpm-lock.yaml`, ambos na raiz. O workspace inclui `site/` e `ingest/`; o pnpm lê o projeto Python a partir de `ingest/pyproject.toml`, sem precisar de `ingest/package.json`. Uma instalação na raiz prepara ambos os projetos; o Python mantém o seu `ingest/pylock.toml` e a sua `ingest/.venv`. O pnpm seleciona o interpretador a partir de `ingest/.python-version`; `supportedArchitectures` define as plataformas do lockfile. O `ingest/pylock.toml` inclui Python 3.15 em macOS ARM64, Linux x64 (CI) e Linux ARM64 (act local). Após alterar dependências, executar `pnpm install --no-frozen-lockfile` na raiz e incluir os lockfiles no commit. Numa migração de uv, mover primeiro a antiga `.venv`: o pnpm não substitui ambientes criados por outras ferramentas. O Dependabot acompanha o `pyproject.toml` através do ecossistema `pip`; o lockfile deve ser regenerado nessas atualizações.

O site apresenta um aviso se a última verificação tiver ocorrido há pelo menos 48 horas ou se a data for desconhecida. O navegador calcula este intervalo ao abrir a página, mesmo que não haja uma nova publicação.

O `meta.json` guarda `checked_at` após cada execução bem-sucedida do ingest e `updated_at` quando o conteúdo dos dados muda. Uma execução sem alterações mantém `updated_at`, mas atualiza `checked_at`, originando um commit e uma publicação para mostrar a verificação mais recente. O rodapé apresenta estas datas no fuso horário de Lisboa; datas ainda não registadas aparecem como «não registada». Para verificar os dados diretamente na fonte, sem reutilizar a cache HTTP, usar `pnpm ingest:refresh`, como no workflow diário.

O workflow **Update Python lockfile** corre automaticamente nos PRs do Dependabot que alteram `ingest/pyproject.toml`. Regenera o lockfile Python e faz commit apenas de `ingest/pylock.toml` no ramo do PR, usando o token automático do GitHub; não exige secrets adicionais. Após o commit, se os checks aguardarem aprovação, selecionar **Approve workflows to run** no PR. Para repetir manualmente, abrir **Actions → Update Python lockfile → Run workflow** e indicar o número do PR. A opção manual fica disponível depois de o workflow ser integrado no ramo predefinido.

## Classificação das ausências

O site agrupa os códigos de presença do Parlamento em sete categorias.

| Código | Significado |
|--------|-------------|
| **P** | Presença |
| **FJ** | Falta Justificada |
| **FI** | Falta Injustificada |
| **AMP** | Ausência em Missão Parlamentar |
| **FQV** | Falta ao Quórum de Votação |
| **PNO** | Presença Noutro Órgão |
| **F** | Falta (não classificada — provisória, geralmente reclassificada como FJ nas semanas seguintes) |

Ver [`/metodologia`](https://faltasparlamentares.sergioferreira.net/metodologia) no site para detalhes, incluindo o tratamento de substituições temporárias entre efetivos e suplentes.

## Limitações

- Apenas reuniões plenárias. Presenças em comissões parlamentares não estão refletidas.
- Registos de efetivos e respetivos suplentes são contados separadamente.
- Os dados são tão fiáveis quanto a publicação oficial. Correções posteriores pelo Parlamento aparecem aqui no ciclo de ingestão seguinte.

## Licença

[MIT](LICENSE). Os dados são públicos e da responsabilidade do Parlamento.

### Recuperação após uma recusa de acesso

Se o Parlamento devolver HTTP 403, o ingest termina sem repetir o pedido nem publicar dados parciais. Para verificar a fonte num ambiente com acesso, executar `pnpm ingest:refresh`, rever `git diff --stat -- site/src/data` e executar `pnpm build`. Uma redução no número de reuniões de um deputado pode corresponder a uma correção da fonte e exige revisão.

Se o endereço do ficheiro mudar, consultar o catálogo acima e atualizar `DATA_URL` em `ingest/ingest/fetch.py`. Confirmar a legislatura e comparar o resultado com os dados anteriores.

### Substituições

O histórico de 96 substituições em `ingest/ingest/historico.json` é independente dos ficheiros gerados. Após 26 de novembro de 2026, o ingest cruza as transições de mandato por data, círculo, grupo e motivo. O campo `origem` distingue os registos do Parlamento (`parlamento`) dos pares deduzidos (`inferida`).

Quando faltam elementos ou há vários candidatos, o workflow emite um aviso e guarda os grupos em `site/src/data/substituicoes-pendentes.json`. Conferir os nomes e as datas no Diário da Assembleia da República antes de publicar uma relação. Não editar diretamente os ficheiros gerados.
