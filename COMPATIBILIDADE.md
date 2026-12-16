# Compatibilidade da Baliza 1.3.1

## Integração conduzida pela IA

No Windows, [a instalação do usuário](WINDOWS.md#ativação-global) registra a oferta de integração nos clientes detectados, incluindo Cursor e VS Code com Copilot. O registro não exige um manifesto nem um commit inicial.

O [protocolo de integração](README.md#protocolo-de-integração-para-agentes) usa a mesma CLI nos clientes com acesso ao terminal. Com a integração do cliente carregada, Codex e Claude Code usam `SessionStart`, o Harness usa `agent/pre-step` e o OpenCode 1 usa os eventos experimentais de mensagens e sistema. A orientação pede à IA que ofereça a integração no primeiro pedido se a escolha ainda estiver pendente. A mesma preferência local é lida pelos clientes que usarem a mesma raiz. Em zCode, Kimi e clientes genéricos, o agente deve carregar `BALIZA.md` para receber a instrução inicial. O guia `consult.py` permite consultar a preferência e o plano. A CLI de origem registra a resposta e aplica as mudanças autorizadas.

| Operação | Alcance |
| --- | --- |
| Mapa e tamanho | Todas as fontes do índice portátil. Aviso desde 700 linhas e excesso acima de 1.000. `--portable check --all` verifica o conjunto. Na edição, dívida antiga sem crescimento fica silenciosa. |
| Comentários internos | Python, TypeScript, JavaScript, Go e Rust em arquivos compatíveis. O modo automático prioriza extensões de módulo e a seleção explícita admite outros formatos reconhecidos, como TSX. O resumo registra uma operação observada quando disponível, com definições ou exportações como alternativa. |
| Extração | `.py`, `.ts`, `.js` e `.mjs` com função simples e independente. Em Python, subpastas precisam ser pacotes. O atributo `__module__` muda. Em JS e TS, exige `export function` com retorno aritmético simples. As reexportações diretas geradas mantêm os vínculos das consultas. |
| Validação automática | `unittest` declarado ou detectado em `tests` ou `test`, `node:test` em JS e TS com carregador local quando necessário, além do compilador TypeScript local em configurações simples. Lotes Node acima de 128 testes ou 8 KiB de argumentos ficam fora da seleção. |

A seleção por tamanho tem orçamento de busca. Pode deixar um caso para o agente analisar com `impact`. O índice parcial impede extrações automáticas. O modo portátil usa referências estáticas e não comprova cobertura de uma função, resolução dinâmica de imports ou equivalência de comportamento.

A aplicação automática pode executar código do projeto, inclusive testes, com limite de 120 segundos por comando. A descoberta não executa scripts arbitrários do `package.json`. Falhas na escrita ou na validação iniciam a recuperação dos arquivos da Baliza. Efeitos externos do comando, como alterações em um banco, ficam fora dessa reversão. Em caso de conflito de escrita, preserve o registro e confira os arquivos informados no erro.

## Limites de estoque em Python

A versão 1.0.1 reconhece comparações estritas de saldo, quantidade e ajuste em condições com exceção, inclusive alguns predicados com `or`. Busca requisições com dados literais ou vínculos simples no mesmo método de teste. Dados dinâmicos podem ficar inconclusivos. `mutate` também associa comparações em despachantes Python `route` ou `handle_api` a solicitações literais de `unittest`. `http_route` identifica a rota e `http_suite` indica uma suíte candidata quando há apenas um despachante, uma suíte e duas rotas comuns. O vínculo não comprova cobertura de uma rota.

## Revisão estrutural

| Evidência | Alcance e limites |
| --- | --- |
| Responsabilidades por arquivo | Todas as linguagens indexadas, conforme as declarações e chamadas observáveis. Inclui evidências de consumidores, testes, rotas, contratos e módulos Python declarados quando disponíveis. |
| Listas e tipos duplicados | JS e TS com listas literais ordenadas, uniões e estruturas simples. Python com listas, tuplas e `TypedDict` simples no nível do módulo. |
| Tipos derivados e conversões repetidas | TS e JS com campos de retorno associados a uma chamada resolvida ou transformações equivalentes em `.map`. Duas conversões ficam na consulta. A partir de três, a sugestão pode aparecer na edição. |
| Preparo duplicado | Chamadas resolvidas em JS, TS e Python, inclusive entre arquivos. Compara o argumento e as etapas reconhecidas do preparo. Distingue conversões diferentes. Hipóteses indiretas ficam na consulta. |
| Origem para reuso | Em `impact` e `review --file`, pondera exportação, consumidores, testes e contratos. Descarta origens ambíguas ou com conflito detectável de ciclo ou de dependência entre cliente e servidor. |
| Complexidade e coesão | Estimativa por função via AST Python ou leitura lexical compatível. Marca complexidade a partir de 12, profundidade a partir de quatro, 12 dependências locais ou três grupos independentes. Detecta ciclos no grafo resolvido. Arquivos com linhas de código compactadas aparecem na consulta. Uma função Python com complexidade estimada a partir de 35 e extensão de pelo menos 61 linhas pode receber uma orientação de edição se o problema for novo ou piorar. |
| Extrações pequenas | Abaixo de 700 linhas, exige sinal de concentração e referência em teste à função candidata, além das restrições de linguagem e independência. A aplicação requer o fluxo de integração autorizado. |
| Separação de responsabilidades | Em JS e TS, comparação aritmética com limite literal repetida entre tela e função compartilhada ou gravação direta via Prisma em cliente. Em contratos Sema, concentração de três ou mais grupos de tarefas com símbolos distintos. |
| Mudança de LF e CRLF | Requer que o Git registre reescrita de pelo menos 90% das duas versões, com pelo menos 24 quebras por versão, 12 linhas de conteúdo distintas em comum e 70% de similaridade nas linhas significativas. |

`review` consulta a árvore atual. `review --changed` compara os grupos com a revisão Git escolhida e também verifica finais de linha. A comparação usa até 256 caminhos no diff de fontes e configurações relevantes, 2 MiB por arquivo histórico e 32 MiB por lote. Uma comparação incompleta retorna `partial`. O modo portátil oferece a revisão em `health` e inclui avisos fortes no `check` de edição. No modo de contratos Python os avisos extras durante a edição exigem integração aceita e ausência de outros achados. A verificação de encerramento conserva as regras de arquitetura e de evidência de testes.

Os detectores locais de duplicação e comparações em JS e TS usam arquivos de até 262.144 caracteres. A leitura de duplicações considera até 40 mil tokens por arquivo de script, 96 registros por categoria e oito referências relacionadas por grupo. Essas heurísticas deixam casos de fora mesmo com `partial: false`. A coincidência de nomes ou de expressões não prova equivalência funcional.

O Codex oferece atualização autorizada do mapa em `Stop`. A CLI `sync` permite a mesma inspeção nos demais clientes. A reversão reconhece os comentários da prévia 3. Instalações anteriores mantêm seu próprio runtime até a [atualização local](WINDOWS.md#atualizar-uma-instalação-local-anterior).

## Comparação com os projetos de referência

A seleção de linguagens e clientes usa o [Sema 5.0.2](https://github.com/gerlanss/Sema/tree/b7b98063416ff9967df55b0cb63143fe77f29193) e o [Retoma](https://github.com/gerlanss/Retoma/tree/2232e403f79abf9a91a46902fb729b056e5b2061) consultados no GitHub. A Baliza atua nas mesmas famílias de projetos. A profundidade depende da linguagem.

O Sema distingue [geração e importação](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/pacotes/cli/src/geracaoCore.ts#L83-L180), [análise de código existente](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/pacotes/cli/src/drift.part13.ts#L133-L166) e [verificação dos testes gerados](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/pacotes/cli/src/geracaoCore.ts#L736-L759). Java e Go ilustram a diferença entre o conjunto analisado e os onze alvos de geração. A Baliza não gera aplicações nem certifica conformidade com o DSL do Sema.

O Retoma acompanha [estado Git e comandos informados pelo operador](https://github.com/gerlanss/Retoma/blob/2232e403f79abf9a91a46902fb729b056e5b2061/retoma.py#L95-L124) independentemente da linguagem. O modo portátil da Baliza aceita um comando explícito em projetos com entradas reconhecidas. Ele mantém um registro próprio. A inspeção de snapshots, a retomada de tarefas e os detectores de repetição do Retoma ficam fora desta versão.

## Linguagens, formatos e tecnologias

| Família | O que consultar | Alcance nesta versão |
| --- | --- | --- |
| Python | `.py`, FastAPI e Flask | Árvore sintática, símbolos e padrões de rotas no modo portátil. Contratos, ciclos, proteções, consultas e lacunas de testes no modo Python com manifesto. |
| TypeScript e JavaScript | TS, TSX, MTS, CTS, JS, JSX, MJS e CJS | Declarações, funções, métodos, componentes, chamadas e imports locais simples. Aliases com prefixo em `paths` de um `tsconfig.json` ou `jsconfig.json` padrão na raiz. |
| Aplicações web | Next.js App e Pages Router, React, Vite, Angular, Vue, Nuxt, Svelte e SvelteKit | Detecção por configuração ou fonte e rotas reconhecíveis. Os parâmetros `[id]` aparecem como `{id}`. Server Actions aparecem como funções. |
| Servidores JS | Express, Fastify, Koa, NestJS e Firebase | Evidência de pacote ou import e padrões locais de rotas quando disponíveis. |
| Dart e Flutter | `.dart` e `pubspec.yaml` | Símbolos e referências, SDK e padrões de rotas. |
| C# e Java | `.cs`, `.csproj`, `.java`, Maven e Gradle | Símbolos e padrões ASP.NET Core, Spring Boot e Spring Web. |
| Go, Rust e PHP | `.go`, `.rs`, `.php` | Símbolos, indícios de bibliotecas e rotas locais, incluindo net/http, Gin, Axum e Laravel. |
| C++ e Lua | `.cpp`, `.cc`, `.cxx`, `.hpp`, `.h` e `.lua` | Declarações e referências. A análise não expande macros nem executa scripts. |
| HTML e CSS | `.html`, `.css`, marcação Vue e Svelte | IDs, seletores, componentes e blocos de script reconhecíveis. |
| Dados | `.prisma`, `.sql`, `.psql` e `.ddl` | Modelos, tabelas e provedor quando declarado. Nenhuma conexão com o banco. |

A detecção é local. `scan --json` mostra o arquivo, a linha e o motivo de cada tecnologia. A [matriz de testes de linguagem](tests/test_languages.py) e os [testes de frameworks e rotas](tests/test_frameworks.py) usam fontes pequenas e isoladas. No DeckFlow foram exercitados Next.js, React, TypeScript, Prisma, SQLite e Tailwind. Não foram compilados projetos completos de todas as outras tecnologias.

Fora do Python, a análise é lexical. A resolução de chamadas usa escopo e imports simples na família JS. Nas demais linguagens, uma referência a outro arquivo da mesma linguagem pode surgir por nome único. Sobrecarga, injeção de dependências, reexportações complexas, rotas montadas em outro arquivo, código dinâmico e projetos com vários arquivos de configuração podem causar omissões ou coincidências. Em arquivos `.sema`, a Baliza pode indicar a tarefa associada por um símbolo de implementação único. Cabe ao Sema validar o contrato.

## Clientes de IA

O Sema oferece [quatro integrações de execução](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/pacotes/cli/src/agentGuard/install.ts#L50-L53) e documenta [clientes que leem instruções em Markdown](https://github.com/gerlanss/Sema/blob/b7b98063416ff9967df55b0cb63143fe77f29193/README.md#L240-L251). O Retoma também inclui um [adaptador Harness](https://github.com/gerlanss/Retoma/tree/2232e403f79abf9a91a46902fb729b056e5b2061/integrations/harness).

| Cliente | Entrada local da Baliza | Validação realizada |
| --- | --- | --- |
| Codex | `--portable install --dry-run` e, após revisão, `--portable install --apply` | Instalação local reversível, eventos de sessão, edição e encerramento simulados. |
| Claude Code | `--portable bundle --agent claude --output PASTA_NOVA` | Configuração de exemplo com `SessionStart` e `PostToolUse` de `Edit` e `Write`. [Eventos de teste](tests/test_claude.py) seguem o [formato documentado](https://code.claude.com/docs/en/hooks#posttooluse-decision-control). |
| OpenCode 1 | `--portable bundle --agent opencode --output PASTA_NOVA` | Oferta e resposta por texto ou `question`, aviso de buscas repetidas, recusa de listagem repetida e revisão após edição ou terminal. A API de OpenCode 2 exige outra integração. |
| DeepSeek Harness | `--portable bundle --agent harness --output PASTA_NOVA` | Oferta, resposta direta mesmo com retomada da sessão, aviso de buscas repetidas, pausa do turno por listagem repetida e revisão no passo seguinte. |
| zCode, Kimi e outros clientes de terminal | `--portable bundle --agent zcode`, `kimi` ou `generic` com `--output PASTA_NOVA` | Guia `BALIZA.md` e lançador `consult.py` para consulta manual. Sem ativação automática. |

Os pacotes locais opcionais são gerados em uma pasta nova fora do projeto avaliado e referenciam sua raiz original. No Claude Code, revise o grupo de `settings.local.json` do pacote antes de mesclá-lo às configurações locais do cliente. Preserve o caminho do pacote. Nenhum desses comandos concede confiança ou altera perfis globais. A entrega da orientação inicial e do aviso de buscas repetidas foi verificada no OpenCode 1 e no DeepSeek Harness nativos com um provedor local simulado. O aviso depende de resultados de ferramentas e não detecta espera pelo modelo antes da primeira chamada.

## Consultas e evidência

```powershell
python -B -m baliza --root PROJETO scan --json
python -B -m baliza --root PROJETO explain src/lib/payment-settlement.ts --symbol settlePayments
python -B -m baliza --root PROJETO impact src/lib/payment-settlement.ts --symbol settlePayments --full
python -B -m baliza --root PROJETO --portable check --all --format text
python -B -m baliza --root PROJETO --portable health --changed
```

O modo padrão continua exigindo o manifesto para a checagem Python. `--portable` habilita a leitura transversal e pode ser usado também em projetos mistos. `check` compara com a base Git e pode apontar um import local sem destino. O resultado `sem_fronteiras` indica o limite da análise. `--require-boundaries` falha nesse modo. `--portable health --tests` mostra cenários estáticos. A comparação com operações semelhantes em `health --tests` continua no modo de contratos. Uma pasta sem Git permite `scan`, `scenarios`, consultas de código e `check --all`.

`scenarios` procura chamadas de funções com condições reconhecíveis em Python e JS/TS. Suporta casos simples de parâmetros, aliases e entradas tabeladas. Em JS/TS também busca somas de grupos complementares com arredondamento em centavos. Exemplos dinâmicos ou ambíguos podem ficar inconclusivos. Uma hipótese em duas funções conta duas vezes. Na finalização, apenas casos novos de confiança alta com testes aprovados podem produzir uma sugestão.

`mutate` usa uma base Git. Planeja trocas em comparações de funções alteradas em Python, JS ou TS. Com `--run`, usa testes associados por chamada direta ou por um chamador, com `unittest`, `pytest` ou `node:test` e `tsx` local quando necessário. O ensaio não instala pacotes e limita a cópia a 30 mil arquivos e 128 MiB. Links, dependências aninhadas, importações dinâmicas, plugins, configurações e dados externos podem impedir a execução. Só use com código confiável.

Em projeto confiável, o operador pode executar uma lista explícita de argumentos. O gancho nunca executa este comando por conta própria.

```powershell
python -B -m baliza --root PROJETO --portable test --run -- node --import tsx --test tests/payment-settlement.test.ts
python -B -m baliza --root PROJETO --portable check --all --test-status
```

`command` registra o processo, inclusive uma checagem de tipos. `tests` só registra execução comprovada a partir do comando e de um resumo reconhecido, com contagem e resultado compatíveis. A Baliza distingue `unittest`, pytest, `node:test`, tsx, Jest, Vitest, PHPUnit, Go, Cargo, .NET, Maven e Gradle. Versões, locais, formatos personalizados, lançadores indiretos ou resumos truncados podem deixar a execução sem comprovação. A descoberta automática em `integrate` tem o escopo menor descrito na primeira tabela.

`--reuse` exige aprovação atual e o mesmo comando. A evidência se vincula à raiz, plataforma, versão do Python e da Baliza, entradas inventariadas e variáveis selecionadas de execução. O registro mantém hashes, horário, duração, contagens e resultado. Dependências instaladas, outras variáveis de ambiente, conteúdo do banco e arquivos ignorados podem mudar sem invalidar a evidência. O recibo é local e não autentica o processo nem comprova a cobertura total.

O índice é descartável. Ignore `.baliza/index.sqlite*`, `.baliza/portable-command.json`, `.baliza/portable-command.lock` e `.baliza/dismissed.json` no Git do projeto. O scanner exclui links, arquivos de ambiente e diretórios conhecidos de ferramentas, dependências e saídas geradas. Ele admite até 30 mil entradas, 2 MiB por arquivo e 128 MiB no total. O campo `skipped` sinaliza fontes excedentes, não legíveis ou incompatíveis com UTF-8. Trate o índice como código privado.
