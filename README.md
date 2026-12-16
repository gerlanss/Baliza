# Baliza

## Baliza 1.3.5

A Baliza ajuda agentes de IA a entender um projeto, localizar regras e aplicar mudanças com validação local. A IA pergunta se pode integrar a Baliza, lembra a resposta por projeto e conduz as etapas técnicas.

### Instalação no Windows

Com Python 3.11+ e Git, rode `python -B -m baliza install --user --apply` na raiz desta distribuição. A CLI entra automaticamente no PATH do usuário. Abra um terminal novo e confira com `baliza --version` e `baliza doctor --user`. O instalador registra a Baliza nos [perfis de usuário compatíveis](WINDOWS.md#ativação-global). Reinicie os clientes abertos. No Codex, revise o novo gancho em `/hooks`.

A instalação disponibiliza a skill nos diretórios globais compatíveis e preserva skills preexistentes. Ela orienta a IA a usar a CLI instalada e respeitar a decisão de integração de cada projeto. A descoberta e o uso dependem do cliente e da configuração de skills.

Ao criar o inventário e o mapa, a Baliza respeita as regras de exclusão do Git, inclusive `.gitignore` em projetos que ainda não foram inicializados com Git. Arquivos correspondentes ficam fora da análise mesmo se já estiverem rastreados. Para interpretar essas regras, é preciso ter Git disponível. Se a verificação falhar, a análise é interrompida.

O `.gitignore` controla seleção de arquivos e não garante, sozinho, que o mapa seja público ou não contenha dados sensíveis. Fontes incluídas ainda podem mencionar dados privados. Índices, mapas e recibos produzidos antes desta versão podem conservar dados anteriores. Revise esses artefatos antes de compartilhá-los ou substituí-los.

### Pergunta de integração no primeiro pedido

Abra a pasta normalmente e inicie uma conversa nova. A instalação do usuário atende Codex, Claude Code, DeepSeek Harness, OpenCode 1, Cursor e VS Code com o agente Copilot. A pergunta funciona inclusive em uma pasta vazia e sem Git. A abertura não cria arquivos no projeto. Se ainda não houver uma [escolha neste projeto](#uma-escolha-por-projeto), a IA deve perguntar se pode integrar a Baliza. Uma resposta registrada vale para os outros clientes que abrirem a mesma raiz. Nos clientes que dependem de Markdown, carregue `BALIZA.md` nas instruções do agente para seguir esse fluxo.

### Buscas sem resultado no OpenCode 1 e no DeepSeek Harness

Nos plugins globais, os avisos, as pausas e as dicas de acesso à CLI exigem uma preferência afirmativa. Nos pacotes preparados para um projeto específico, as verificações continuam disponíveis na ausência de preferência. Ambos respeitam uma recusa ou um adiamento já registrado.

No Windows, a instalação global informa à IA como chamar a CLI pelo caminho absoluto se o PATH não incluir a Baliza. No Harness e no OpenCode, o plugin apresenta a alternativa após a aceitação e também quando identifica o comando inexistente. O aviso aparece uma vez por turno. Pacotes avulsos não presumem que a CLI global esteja instalada.

Se o agente insiste em buscas vazias, a Baliza pede que ele confira a pasta. Uma busca genérica que encontra apenas os arquivos de controle da Baliza também conta como vazia. O adaptador acompanha a sequência no turno atual e guarda apenas hashes e contadores das consultas concluídas.

Nas listagens do terminal e em buscas `glob` com resultados, o adaptador identifica duas formas de repetição. Cada consulta precisa produzir o mesmo resultado que produziu antes.

| Sequência de listagens | Aviso | Interrupção se continuar |
| --- | --- | --- |
| A mesma consulta | 3ª chamada | 5ª chamada |
| Duas consultas alternadas | 4ª chamada | 6ª chamada |
| Combinação de listagens conhecidas, inclusive buscas vazias após acertos | 3 consultas seguidas já vistas | Mais 2 repetições após o aviso |

O histórico de listagens compara no máximo as 12 últimas consultas. O Harness encerra aquele turno. O OpenCode recusa repetições das últimas duas listagens até outra ação ou o fim do turno. Uma mensagem nova permite continuar. Uma alteração de resultado reinicia a contagem. Outras leituras reconhecidas do terminal podem gerar um aviso. Testes, builds e comandos compostos desconhecidos ficam de fora.

Para testar opcionalmente em um projeto descartável no Windows, use `baliza demo --agent harness` ou `baliza demo --agent opencode`. Cada comando cria um projeto descartável e informa o caminho de um [lançador local](WINDOWS.md#testar-no-harness-ou-no-opencode). O uso normal com os perfis globais dispensa esses lançadores.

### Experimento Pawline

<a href="https://youtu.be/8z4yoMhl8CY"><img src="lab/youtube/Pawline-PT-BR.png" width="520" alt="Assistir ao experimento Pawline no YouTube. Os testes detectaram 1 de 3 bugs sem a Baliza e 3 de 3 com a Baliza."></a>

[Assistir ao comparativo no YouTube · 3min55s](https://youtu.be/8z4yoMhl8CY)

Dois agentes receberam o mesmo pedido para criar um sistema de gestão veterinária. Na versão final, a suíte do agente sem Baliza tinha 22 testes e detectou um dos três defeitos simulados. A do agente com Baliza tinha 17 testes e detectou os três. Essa comparação descreve uma rodada. O [protocolo do laboratório](lab/README.md) mostra como avaliamos os dois projetos.

### Alertas durante a edição

A análise de testes Python também acompanha somas e diferenças de dois parâmetros inteiros. Uma comparação pode usar o cálculo diretamente ou uma variável local atribuída na instrução anterior. Por exemplo, se uma reserva calcula `livres = capacidade - ocupados`, a Baliza procura chamadas de teste abaixo, no limite e acima do valor comparado. Uma chamada com dados dinâmicos deixa o caso inconclusivo. Um exemplo encontrado indica a entrada usada pelo teste, sem comprovar que ele verificou o resultado.

O analisador entende limites invertidos, comparações encadeadas e as duas ordens de uma recusa por limite inferior ou superior. Para emitir uma sugestão de estoque, ele ainda exige evidência da operação e testes HTTP identificáveis. Uma chamada desconhecida na comparação ou a substituição da variável interrompe a associação. Casos inconclusivos ficam disponíveis em `scenarios`, fora do aviso automático.

Em projetos integrados, uma função Python que concentra várias operações no mesmo seletor pode receber uma sugestão de extração com o intervalo de linhas. O agente deve preservar as validações comuns e conferir o contrato da operação. O aviso é consultivo. A Baliza também distingue fontes web com muitos blocos comprimidos na mesma linha de arquivos gerados, comentários e textos longos.

Ao concluir, a análise de estoque considera recusas por uma função local simples que sempre lança uma exceção. Definições ambíguas e funções que podem retornar ficam fora dessa inferência. Uma venda identificada como serviço não cobre a venda da última unidade de um produto. Quando faltam os dois casos de estoque no mesmo arquivo, um único aviso pede testar o ajuste até zero e a venda da unidade restante.

### Organização desde a primeira edição

A primeira aplicação de `integrate --apply` devolve `layout` ao agente. No evento `SessionStart`, uma integração válida inclui a orientação no contexto normal, inclusive no modo portátil. A orientação prioriza o manifesto e pastas convencionais existentes. Em um projeto Python novo, sugere deixar entradas e configuração na raiz, agrupar módulos em pacotes e separar a interface, se houver. Nenhuma pasta vazia é criada. A retomada de uma sessão não repete essa instrução. Para a orientação inicial em inglês, defina `BALIZA_LANGUAGE=en`.

Quando uma entrada começa a reunir pelo menos três módulos relacionados na raiz, a revisão pode indicar `modulos_na_raiz` antes dos primeiros testes. O aviso segue a mesma memória de sessão das demais sugestões e não bloqueia a entrega. O agente escolhe nomes de domínio e subpastas de acordo com as responsabilidades reais.

Em aplicações web com módulos Python soltos na raiz e uma interface já separada, `organize` também reconhece um grupo sem prefixo comum. A proposta mantém o ponto de entrada e cria `backend/` somente quando há uma entrada única, núcleo conectado, vínculos com a suíte e destino livre. As verificações de imports e a repetição dos testes continuam obrigatórias para o movimento automático. Uma entrada dinâmica, contrato explícito de módulos ou estrutura ambígua pode impedir a proposta.

### Manutenção por outro agente

Comece com `baliza maintain --file src/pedidos.py`. A resposta curta em JSON aponta uma decisão para conferir, os imports locais, quem importa a fonte e os testes que fazem referência direta a ela. Cada grupo lista até dois caminhos a partir da raiz. `more_links` indica que há outros. Para investigar um símbolo ou outras chamadas, use `impact`.

Antes de encerrar, `baliza maintain --changed` prioriza até três fontes. Use `--language en` para receber as perguntas em inglês e `--keys` para obter as chaves aceitas por `dismiss`. A análise é local e de leitura. A IA confirma a regra, comenta no idioma do projeto e executa os testes. Um bom comentário explica por que uma mudança exige coordenação e onde conferir a outra ponta, por exemplo `# O estorno em vendas.py repõe o saldo na mesma transação. Confira tests/test_estorno.py.` Só inclua caminhos reais do projeto.

As relações são estáticas. A análise resolve imports locais Python e JS/TS, além de referências de recursos HTML indexados. Imports dinâmicos e relações indiretas podem ficar de fora. A presença de um caminho em um comentário não comprova sua exatidão. A Baliza não inclui o texto dos comentários na resposta de `maintain`. Em projetos integrados, só uma orientação nova pode aparecer após testes aprovados. Uma lacuna de teste tem prioridade.

### Atualização dos comentários

Com a preferência afirmativa e uma integração aplicada, a Baliza verifica as referências nos eventos `PostToolUse` e `Stop` do Codex e antes de `test --run`. Ela mantém uma linha curta no início de fontes Python e JavaScript/TypeScript elegíveis. A linha indica dependências, consumidores e testes diretos. Os caminhos vêm da raiz e podem ser lidos por qualquer IA, mesmo sem a CLI. O espaço é limitado a 180 caracteres e dois caminhos por grupo.

Uma importação removida atualiza também a outra ponta. A última referência removida elimina a linha. Os resumos gerenciados por `baliza:doc` também são recalculados quando há informação suficiente. A mudança acontece antes da checagem e invalida evidência de testes da versão anterior. A IA deve testar os arquivos atuais.

- Fora dos ganchos, use `maintain --preview` e `maintain --apply`. Use `--changed` para criar notas só nas fontes alteradas no Git. As existentes são reavaliadas nos dois sentidos. Com `--file`, apenas a fonte indicada é editada.
- `maintain --remove --apply` retira as linhas de navegação intactas. A sincronização pode recriá-las se a integração continuar ativa. Para suspender, altere a preferência do projeto.
- Uma análise incompleta ou um recibo inválido impede a escrita. Um comentário gerenciado alterado manualmente é preservado. Consulte os conflitos com `maintain --preview`. Fontes geradas, minificadas, testes e formatos incompatíveis ficam de fora.
- A IA atualiza justificativas escritas à mão quando as regras mudam. `maintain --changed` alerta sobre caminhos reconhecidos que existiam na base e desapareceram. O conteúdo de uma explicação em linguagem natural não é reescrito mecanicamente.

### Limites de estoque e testes HTTP

Em rotas Python reconhecidas, `scenarios --changed` procura dois casos em que a igualdade importa. Um ajuste pode levar o saldo exatamente a zero e uma venda pode consumir a última unidade. A Baliza distingue uma resposta de sucesso ligada ao limite, uma entrada ausente e um saldo inicial desconhecido. Uma reposição invalida o saldo anterior. A análise também reconhece a atribuição do saldo imediatamente antes da guarda de intervalo e testes lineares com `self.subTest`. Na conclusão pode reunir os dois pontos em um único aviso consultivo. Para testar a sensibilidade da suíte em projeto confiável, confira `mutate --file app.py --limit 2` e, se autorizado, repita com `--run`. A associação de uma suíte por rota é uma hipótese até que a mutação seja executada.

### Pastas e subpastas por responsabilidade

Depois que a integração é aceita e aplicada, `baliza --portable test --run -- COMANDO` pode reorganizar um grupo por execução aprovada. O agente também pode consultar `baliza organize` sem gravar nem executar testes. Use `--changed` para priorizar grupos com fontes alteradas e `--base REVISAO` para escolher a base Git. Para aplicar diretamente, use `baliza organize --apply` em um projeto confiável. Por padrão, essa operação descobre os validadores locais. Para selecionar uma suíte reconhecida, termine com `--verify python -B -m unittest discover -s tests`, por exemplo.

A Baliza procura pelo menos dois arquivos vizinhos com prefixo de domínio comum, imports que os conectem e referências da suíte diretamente ou por um consumidor. Um subconjunto conectado pode justificar outra pasta em qualquer nível. O nome de cada arquivo é preservado. Por exemplo, se o grupo de vendas tiver divisões próprias de estorno, cartão e disputa, `sales_refund_card_dispute_open.py` pode ir para `sales/refund/card/dispute/sales_refund_card_dispute_open.py`. Nomes isolados ou o tamanho dos arquivos não bastam.

O plano verifica as relações de imports locais antes e depois, ajusta caminhos identificáveis em comentários e atualiza o mapa. Em seguida, a mesma suíte precisa continuar passando com a mesma contagem. Falha ou perda de testes desfaz o lote. Uma edição concorrente conflitante é preservada e sinalizada para revisão. Efeitos externos dos próprios testes ficam fora dessa reversão. Os ganchos nunca disparam essa bateria de testes. Após uma reorganização bem-sucedida, use o histórico do projeto para desfazê-la. `integrate --undo` continua limitado ao lote original de integração.

O movimento automático cobre módulos Python e JS/TS com resolução estática e seleções reconhecidas de unittest, pytest ou Node. Não mova rotas de framework, fontes geradas ou arquivos sujeitos a um manifesto de módulos Python por essa via. Diante de índice incompleto, colisão, dependência dinâmica incerta ou teste sem evidência suficiente, o grupo fica no lugar. Os vínculos e contagens ajudam a selecionar e revalidar um lote. Eles não medem cobertura de linhas nem garantem compatibilidade com consumidores externos.

### Organização com pouco ruído

Durante a edição, a Baliza compara o código com a base Git. O agente recebe **até uma sugestão por evento**. Erros têm prioridade e o limite total é de 300 bytes UTF-8. Uma repetição de lógica nova e bem identificada tem prioridade sobre conversões de finais de linha. A sessão lembra os grupos já exibidos mesmo que mudem de linha. Uma regressão pode voltar a aparecer. Os avisos de organização e cenários de teste nunca bloqueiam a conclusão.

| Quando a IA precisa de mais contexto | Consulta |
| --- | --- |
| Conferir o que surgiu na tarefa | `review --changed` ou `review --changed --base REVISAO` |
| Encontrar responsabilidades, consumidores, contratos e testes de um arquivo | `review --file src/lib/payment-settlement.ts` |
| Ver onde uma regra foi copiada, inclusive em uma tela sem import direto | `impact src/lib/payment-settlement.ts --symbol settlePayments` |
| Comparar problemas novos, resolvidos, agravados e reduzidos | `debt --base HEAD` |
| Conferir exemplos de fronteira nas chamadas dos testes | `scenarios --changed` ou `scenarios --file src/lib/payment-settlement.ts --symbol settlePayments` |
| Planejar uma prova mais forte de uma condição alterada | `mutate --file src/lib/payment-settlement.ts --limit 3` |
| Inspecionar também problemas antigos e hipóteses de confiança média | `review` ou `--portable health` |

Use a mesma raiz em todas as consultas. `review` responde em JSON compacto, com os cinco primeiros grupos, totais por regra e referências de código. `--limit` amplia o recorte e `--format text` permite a leitura direta. `partial` sinaliza entradas omitidas ou uma comparação incompleta. A análise é estática. Uma semelhança sugere onde conferir o código. Só o contexto da tarefa permite decidir se as regras devem ser compartilhadas.

### Fluxo da IA ao mudar uma regra

Antes de editar, `impact` aponta possíveis origens para reutilizar, os testes ligados ao símbolo e até dois grupos de cenários. A análise distingue etapas de preparo iguais de conversões diferentes no restante da cadeia. Em código Python com manifesto use `--portable impact` para esse recorte transversal. Use `--full` para ver hipóteses de confiança média e `--json` para obter as referências estruturadas.

Para conferir o resultado, escolha a consulta necessária. `debt` separa duplicações, acoplamento, ciclos, complexidade, responsabilidades, tamanho, regras sem teste associado e cenários sem exemplo. Uma redução em outro arquivo não oculta um problema novo. `scenarios` distingue entradas encontradas (`observed`), ausentes das chamadas reconhecidas (`missing`) e inconclusivas (`unknown`). Um exemplo no código de teste pode estar desativado ou sem asserção. Essas classificações não comprovam execução.

Em projetos confiáveis, a IA pode executar uma suíte autorizada pela CLI. O exemplo abaixo usa a configuração local do projeto.

```powershell
python -B -m baliza --root PROJETO --portable test --run --reuse -- node --import tsx --test tests/payment-settlement.test.ts
python -B -m baliza --root PROJETO --portable check --test-status
```

`--reuse` permite pular uma execução já aprovada com o mesmo comando e entradas reconhecidas. Omita a opção ao precisar de execução nova ou após mudar dependências ou configurações externas. `command` relata o processo e `tests` identifica o executor, a contagem e o resultado quando há comprovação. O agente deve relatar o recorte que rodou. A Baliza não lê o histórico do terminal. A integração autorizada registra também as suítes reconhecidas no recibo. Os ganchos nunca iniciam testes.

Ao concluir com evidência válida e sem erro, o gancho pode indicar uma lacuna nova de alta confiança uma única vez. Para dispensar uma sugestão, use `dismiss --session ID --key CHAVE` com a chave de `review` ou `scenarios`. `--undo` restaura a sugestão. A dispensa vale só para aquela base, sessão e evidência. A consulta completa continua disponível. Os erros, as falhas de teste e as regras obrigatórias ficam fora dessa memória.

### Mutações dirigidas sob demanda

```powershell
python -B -m baliza --root PROJETO mutate --file src/lib/payment-settlement.ts --limit 5
python -B -m baliza --root PROJETO mutate --file src/lib/payment-settlement.ts --limit 5 --timeout 30 --run
```

O primeiro comando mostra o plano. O segundo requer autorização para executar código confiável. O ensaio troca comparações em linhas alteradas e pode deslocar limites inteiros em centavos. Executa primeiro os testes associados sobre o código original, depois cada variante em outra cópia temporária. As cópias protegem a árvore de trabalho de edições diretas da Baliza. O processo ainda tem acesso aos recursos do sistema. Use isolamento adicional se os testes tiverem efeitos externos.

`killed` indica que uma asserção detectou a alteração. `survived` pede uma conferência do comportamento observável. `inconclusive` indica que o resultado não permite concluir. Controle com falha, tempo esgotado ou dependências indisponíveis impedem um resultado completo. Os limites aceitos são de 1 a 20 mutações e de 1 a 180 segundos. Nenhuma mutação alimenta a evidência normal de testes.

### Uma escolha por projeto

> Quer integrar a Baliza neste projeto? A IA poderá documentar e reorganizar código e rodar verificações locais. Vale responder com tuas palavras. A escolha vale só para este projeto.

| Resposta | Efeito |
| --- | --- |
| **Sim** | O fluxo inicial cria o mapa em `docs/BALIZA.md` e o registro de reversão em `.baliza/integration/`, inclusive em uma pasta vazia. Não edita fontes nem executa scripts do projeto. |
| **Não** | Desativa a integração nessa pasta. A Baliza registra a recusa no perfil do usuário, sem criar arquivos no projeto. |
| **Depois** | Adia a escolha nessa pasta e silencia novas ofertas até a preferência mudar. Também fica no perfil do usuário. |
| **Texto livre** | Uma resposta condicional como “sim, mas só o mapa” não autoriza aplicação automática. A CLI e a edição manual permitem guardar a condição. Os plugins evitam copiar uma mensagem ambígua da conversa para o disco. |

O Harness e o OpenCode 1 registram uma escolha curta diretamente pelo plugin, sem depender do PATH do terminal. Eles verificam se houve uma oferta da Baliza na mesma sessão e se a IA fez a pergunta prevista sozinha. Só vale a resposta imediata do usuário. O OpenCode também aceita a resposta estruturada da ferramenta `question`. Um “sim” solto, uma mensagem de ferramenta ou uma pergunta misturada com outro pedido não autorizam a integração. Se o modelo mudar a pergunta a ponto de ela não ser reconhecida, a escolha continua pendente.

“Não” e “Depois” valem nas próximas conversas do mesmo usuário na mesma raiz. A Baliza usa um hash SHA-256 do caminho completo da pasta como nome do arquivo de preferência. Duas pastas com o mesmo nome em locais diferentes têm decisões independentes. Mover o projeto muda essa identificação. Reutilizar o mesmo caminho mantém a escolha.

No Windows, o arquivo fica em `%LOCALAPPDATA%\Baliza\preferences`. Nos demais sistemas, fica em `$XDG_STATE_HOME/Baliza/preferences/` ou `~/.local/state/Baliza/preferences/`. Uma recusa no perfil prevalece sobre um aceite anterior no projeto. O perfil nunca concede autorização. O Harness e o OpenCode encerram o registro da recusa sem listar o projeto nem enviar instruções à IA.

Para pular a oferta no Harness ou no OpenCode, escreva “sem Baliza” no pedido. Isso silencia o plugin nessa conversa e mantém a preferência em disco intacta. Com a integração autorizada, um mapa manual conflitante é preservado e o agente recebe um aviso de integração pendente.

Para voltar a receber a pergunta, peça à IA que rode `baliza preference --reset` na raiz do projeto e abra uma conversa nova. Para mudar diretamente a preferência, use `baliza preference --answer Sim`. Isso registra a autorização. A integração é feita separadamente com `baliza integrate --auto`. Uma recusa posterior preserva os arquivos existentes e mantém `integrate --undo` disponível.

A Baliza continua lendo escolhas anteriores e manuais em `.baliza/preferences/integracao.txt` em UTF-8. A CLI cria uma regra de exclusão junto às escolhas gravadas no projeto. Se criar o arquivo à mão, mantenha-o fora do Git. As preferências sobrevivem à desinstalação dos ganchos.

### Protocolo de integração para agentes

1. Se o plugin já registrou a decisão, continue o pedido original. Nos demais clientes, consulte `python -B -m baliza --root PROJETO preference`. Com `status: ask`, apresente `question` e `options` no chat e permita uma resposta livre. Aguarde a resposta real. Passe o texto literal como um argumento de `preference --answer TEXTO --apply`. Isso cria o mapa somente com aceite inequívoco e recusa sobrescrever uma escolha existente. Sem `--apply`, o comando apenas grava ou altera a preferência. Com `no`, `later` ou `custom`, não insista. Nunca execute o conteúdo do arquivo.
2. Com `yes`, chame `integrate --auto` na mesma raiz. A análise é local, sem escrita no projeto, cache ou execução de código do projeto. Em uma pasta sem repositório, o Git usa uma pasta temporária separada para interpretar as regras de exclusão. A resposta JSON lista ações concretas, pontos de pressão por tamanho e as validações disponíveis. Chamar `integrate` diretamente também devolve a pergunta se a escolha estiver pendente.
3. Se `status` for `planned` e a tarefa autorizar a edição e execução no projeto confiável, use os argumentos de `next` na mesma CLI e raiz. O identificador em `--expect` vincula o plano às entradas analisadas. Se algo mudou, recalcule. Como atalho, `integrate --auto --apply` planeja e aplica na mesma chamada.
4. Leia `verification` e `checks`. `passed` vale para os processos selecionados. Uma checagem de tipos sozinha não comprova comportamento. Se aparecer `not_run`, trate a validação como pendente. Se restar um arquivo acima do teto, investigue os símbolos e consumidores apontados antes de dividi-lo. `unchanged` dispensa repetir o trabalho.
5. `integrate --undo --auto` calcula a reversão do último lote. Aplique `next` com as mesmas condições de escopo. Edições posteriores nos arquivos do lote ou novos imports detectados do módulo extraído impedem a reversão.

O agente recebe JSON curto por padrão. `--json` inclui o diagnóstico completo, `--diff` acrescenta os trechos que mudariam e `--format text` serve para inspeção. A saída de `next` é uma lista de argumentos, que deve ser passada direto à CLI, sem interpolação em shell. A existência de um plano não concede permissões.

| Ação | Critério automático |
| --- | --- |
| Mapear | Mantém `docs/BALIZA.md` com áreas, responsabilidades observadas, duplicações, símbolos, referências em testes, rotas, contratos e pontos de atenção. Preserva documentos manuais. |
| Documentar código | Registra em uma linha uma condição, operação ou chamada observada. Quando falta evidência, lista as declarações. Seleciona até três fontes chamadas por pelo menos três outros arquivos, com pelo menos um consumidor fora dos testes. Prioriza regras repetidas na interface e arquivos com referências em testes. |
| Reorganizar | Simula funções independentes em módulos irmãos. Abaixo de 700 linhas, exige também sinais de responsabilidades distintas e um teste ligado à função. Escolhe até cinco extrações por lote, uma por origem, quando há testes detectados na família de linguagem. Mantém o acesso pela origem. |
| Validar | Descobre TypeScript local, `node:test` com ou sem `tsx` e `unittest`. Executa apenas na aplicação autorizada. Uma falha reverte os arquivos gerenciados que permanecerem intactos. |

Para ações dirigidas pela IA, `--annotate ARQUIVO` e `--extract ORIGEM FUNÇÃO DESTINO` restringem a seleção às fontes indicadas. Com `--auto`, a descoberta das validações continua ativa. Sem `--auto`, `integrate --apply` mantém o mapa e aplica só as edições indicadas. `--verify` no fim dos argumentos acrescenta uma validação específica. Só use comandos confiáveis.

O registro local `.baliza/integration/last.json` contém a versão anterior dos arquivos em Base64 e fica protegido por um `.gitignore` local. É código privado. Cada lote com mudanças substitui a reversão anterior. Uma chamada sem alterações conserva o registro. A instalação de ganchos permanece independente. Ganchos não reorganizam fontes nem executam a suíte.

### Manutenção do mapa

No Codex com ganchos a partir da 1.0.6, o encerramento (`Stop`) pode atualizar silenciosamente `docs/BALIZA.md` e o hash no recibo. Isso exige preferência afirmativa, integração anterior válida, mapa intacto e leitura completa. A atualização é adiada se a checagem falhar, houver erro bloqueante, faltar evidência de testes configurados ou a checagem já tiver consumido mais da metade do tempo previsto. A atualização do mapa preserva a reversão do lote. A manutenção dos comentários roda separadamente, antes da checagem. Um mapa atual dispensa nova gravação.

O agente pode consultar `doctor` no campo `last_stop.map_status` ou chamar `sync` diretamente. Nos clientes sem evento de encerramento, a CLI oferece o mesmo caminho para atualizar o mapa autorizado.

```powershell
python -B -m baliza --root PROJETO sync
python -B -m baliza --root PROJETO sync --apply
```

`stale` indica uma atualização disponível, `updated` confirma a gravação e `current` confirma que o conteúdo já coincide. Em `conflict`, preserve a edição manual. `busy` indica outra operação, `partial` uma leitura incompleta ou limite de tamanho, `disabled` a ausência de consentimento e `unmanaged` a ausência de mapa ou recibo. O evento pode registrar `deferred` por tempo. A sincronização não executa comandos do projeto.

### Navegação portátil

Use `scan` para descobrir as tecnologias. Consulte um arquivo, função ou linha com `explain` ou `impact`. Projetos TypeScript, por exemplo, podem ser consultados sem criar um `architecture.json` Python.

```powershell
python -B -m baliza --root PROJETO scan
python -B -m baliza --root PROJETO impact src/lib/payment-settlement.ts --symbol settlePayments
python -B -m baliza --root PROJETO --portable health --changed
python -B -m baliza --root PROJETO --portable check --all --format text
```

O modo portátil localiza símbolos, relaciona chamadas e aponta rotas e imports locais a conferir. A saída identifica a análise parcial. As regras completas de arquitetura Python continuam no modo padrão. Consulte a [matriz de compatibilidade e limites](COMPATIBILIDADE.md), os [resultados do ensaio](RESULTADOS.md) e o [guia de instalação local](WINDOWS.md).

## Projetos Python com manifesto

A Baliza verifica os contratos entre módulos Python e ajuda a localizar regras antes de editar. A 1.3.5 mantém o manifesto na versão 1. Nenhum campo novo ou serviço externo é necessário.

| Momento | Comportamento |
| --- | --- |
| Início da sessão | Pergunta de integração se a escolha estiver pendente. Depois da escolha, orientação breve de arquitetura. |
| Durante a edição | Até três erros ou uma sugestão em 300 bytes UTF-8. Repetições ficam em silêncio. |
| Antes de concluir | Nova leitura do código e da evidência de testes, sem depender do índice nem das mensagens anteriores. |
| Sob demanda | `explain` localiza a regra. `impact` mostra quem depende dela. `health` investiga consultas e possíveis lacunas nos testes. |

### Encontrar a regra antes de editar

Rode na raiz desta cópia. O primeiro comando preserva o mapa original. Os outros consultam um trecho ou símbolo, com saída em texto ou JSON.

```powershell
python -B -m baliza --root example explain payments/checkout.py
python -B -m baliza --root example explain payments/checkout.py --line 3
python -B -m baliza --root example explain payments/checkout.py --symbol checkout --json
python -B -m baliza --root example explain payments/checkout.py --symbol checkout --full
```

Use uma linha a partir de 1, o nome de uma função, um nome qualificado como `Pedido.total` ou a ação literal de um ramo como `cancel_sale`. Em caso de ambiguidade, indique a linha. O comando lê código Python e testes declarados sem importá-los. Mostra até três referências com caminho, linha, trecho e motivo. O campo `declared` vem do manifesto. O alvo em `target` registra o trecho observado. Cada item de `references` distingue chamadas observadas de relações candidatas. Um teste indireto traz `via`, que identifica a outra operação.

Quando vários módulos declaram a mesma pasta de testes, consulte a classe ou o método. A Baliza segue chamadas locais, inclusive por `self`, e ordena os módulos pelo número de testes que os usam. O texto destaca decisões e pendências com suas linhas e mostra até cinco casos. O JSON inclui todos os casos em `focus` e os mapas em `declared`. Use `--full` para ler os mapas e os demais casos em texto.

O campo `similar` traz até três operações do mesmo módulo, com o trecho e a linha da validação que vale conferir. O texto curto mostra até uma delas e omite analogias para o despachante inteiro. A busca combina chamadas, tabelas, escritas e identificadores. Se um ramo só retorna a chamada de uma função local, a comparação usa a implementação dela. Por exemplo, ao explicar uma transferência de estoque, é possível encontrar a verificação do tipo do produto na entrada de lote.

A busca de testes usa imports de topo, reexportações simples e chamadas literais. Para ações do mesmo seletor, compara termos dos literais e prioriza condições em comum. Essa heurística pode perder chamadas dinâmicas ou sugerir uma relação irrelevante. O nome de um teste, por si só, não estabelece vínculo. A execução e a cobertura do comportamento precisam de evidência própria.

Opcionalmente, escreva uma justificativa curta ou o caminho de uma decisão na linha imediatamente acima do teste. Se a política estiver em aberto, separe as alternativas por `|`. O `explain` exibe a anotação quando encontra aquele teste. Nenhum link é aberto e nenhuma alternativa é escolhida.

```python
# baliza: decisão A dose consumida continua baixada mesmo após um estorno.
def test_dose_consumida():
    ...

# baliza: pendente Abater o sinal da primeira parcela | Parcelar o saldo restante
def test_venda_com_sinal():
    ...
```

### Ver o impacto e consultar só as novidades

```powershell
python -B -m baliza --root example impact payments/checkout.py --symbol checkout
python -B -m baliza --root example impact payments/checkout.py --line 3 --limit 10 --json
python -B -m baliza --root example explain payments/checkout.py --line 3 --session revisao
```

`impact` relaciona dependências, consumidores, testes candidatos, decisões e acesso a tabelas. A busca considera chamadas indiretas, reexportações e o encaminhamento de ações literais. Cada categoria mostra até cinco itens por padrão. `--limit` ajusta esse máximo e `totals` no JSON informa os totais. Os vínculos podem ficar incompletos em código dinâmico. Confira os pontos de chamada antes de decidir o que mudar.

Em `explain` e `impact`, `--session ID` ou `BALIZA_SESSION` ativa a memória local. Projetos instalados também usam `CODEX_THREAD_ID` quando disponível, se não houver uma sessão explícita. A repetição da mesma consulta em texto devolve apenas blocos novos ou alterados. Saída vazia com código 0 significa que a resposta já foi vista. Se um bloco sumir, há um lembrete para rever o conjunto. `--full` e `--json` ignoram a memória e respeitam os limites da consulta.

O histórico de consultas no SQLite guarda hashes e vencimentos, sem o identificador original, as respostas ou a conversa. São até 64 consultas por projeto. Cada registro vence 12 horas após a última atualização e é descartado na próxima consulta com memória. A falta de sessão ou de acesso ao banco mantém a resposta visível.

### Investigar concentração de lógica

```powershell
python -B -m baliza --root PROJETO check --base HEAD --concentration --format text
python -B -m baliza --root PROJETO check --all --concentration --json
```

O primeiro comando compara funções com a base Git. O segundo mostra também casos antigos e informa que não há comparação. A hipótese inicial é de pelo menos 10 alternativas literais distintas para o mesmo seletor em `if` ou `match`, com duas ou mais instruções em pelo menos metade dos ramos. O cálculo separa escopos e ignora roteadores que só delegam. O aviso comparativo exige aumento do número de ramos com várias instruções. Passar de 31 alternativas com 27 ramos locais para 33 com 29 gera um aviso. Extrair as duas implementações e voltar a 27 encerra o aviso, mesmo com 33 alternativas. Renomear a função ou o seletor pode parecer uma função nova.

Para experimentar o aviso durante a edição, inicie o cliente com `BALIZA_CONCENTRATION=1` no ambiente do processo. O hook de encerramento continua independente do aviso. Um manifesto com zero ou um módulo recebe uma mensagem de início específica. Durante as edições, a Baliza agrupa mapas desatualizados em uma sugestão de `headers --write` e volta a mostrar pendências quando pioram ou reaparecem. Para tamanho, uma oscilação abaixo de dez linhas desde o último aviso fica silenciosa. Ultrapassar o teto continua sendo erro imediato. A contagem de tokens dos 300 bytes varia conforme o cliente.

O cache descartável `.baliza/last-feedback.json` guarda hashes e contagens de até oito sessões. Em lotes grandes, os achados excedentes são comparados em grupo. Se o cache estiver indisponível pode haver repetições. A checagem final volta a consultar os erros e a evidência dos testes. O JSON da CLI continua completo.

### Conferir uma validação possivelmente esquecida

```powershell
python -B -m baliza --root PROJETO check --base HEAD --protections --format text
```

A edição automática inclui esta consulta. O `check` manual exige `--protections` e uma base Git comparável. A Baliza avalia operações novas ou que perderam uma validação em relação à base. Para sugerir uma conferência, procura operações parecidas no mesmo módulo, com uma escrita em comum e ao menos duas operações distintas que usam a mesma proteção. Exige concordância de pelo menos 90% e descarta predicados contraditórios ou sinais de delegação alternativa.

O resultado é no máximo uma pergunta `protecao_candidata` por checagem, com a linha de referência. Esse indício não bloqueia a conclusão. Com um único exemplo forte, use `explain`. Uma regra legítima pode existir em só uma operação.

### Investigar consultas excessivas

```powershell
python -B -m baliza --root PROJETO check --base HEAD --performance --format text
python -B -m baliza --root PROJETO health --changed --json
```

O aviso automático `consulta_excessiva` exige uma busca nova de um item em uma coleção materializada e uma alternativa identificável com filtro pelo campo procurado. O aviso indica o filtro, a função e a linha da implementação. Mover o trecho ou já usar o filtro mantém a edição silenciosa. A sugestão não bloqueia a entrega.

`health` também mostra `SELECT` em laços, repetições na mesma transação e buscas sem uma alternativa confirmada. São indícios para investigação. A Baliza não executa SQL nem estima o custo real no banco. `--changed` restringe os resultados à comparação com a base Git.

### Consultar a saúde do projeto

```powershell
python -B -m baliza --root example health --limit 3
python -B -m baliza --root PROJETO health --base HEAD --limit 5 --json
python -B -m baliza --root PROJETO health --tests --changed
```

O comando lista funções com mais decisões, crescimento de funções com prioridade para as públicas, alcance possível das mudanças por imports, dependências entre módulos, validações repetidas e testes que acessam detalhes internos. Cada seção tem limite próprio, de dez itens por padrão. O JSON preserva as contagens em `totals`. `skipped` indica arquivos que ficaram fora da análise.

O crescimento usa a diferença para a base Git no mesmo arquivo e escopo. Sem repositório próprio ou base válida, o relatório informa que crescimento e alcance ficaram sem avaliação. Este diagnóstico só aparece quando solicitado. Nenhuma pontuação de saúde interfere na aprovação.

`health --tests` procura cenários presentes nos testes de operações semelhantes. A sugestão traz uma operação de referência e o teste que exemplifica uma recusa, um limite de valor ou uma chamada concorrente reconhecida. Com `--changed`, considera operações de produção novas ou com corpo alterado. Edições apenas nos testes, comentários ou deslocamentos de linha não entram nesse recorte. Para rever o projeto inteiro, omita `--changed`. Uma lista vazia não comprova cobertura. O comando não executa testes e nunca entra nos ganchos.

### Índice local

`explain` com linha, símbolo ou sessão, `impact`, `health` e o gancho de edição podem criar `.baliza/index.sqlite`. A Baliza confere o conteúdo por SHA-256 e mantém relações entre definições, chamadas, tabelas, escritas, validações e testes. Durante a edição, o índice portátil reaproveita os dados das fontes atuais e as versões da base Git pelo conteúdo. O índice Python reaproveita os resumos válidos, carrega detalhes conforme necessário, reavalia importadores de destinos criados ou removidos e recompõe o grafo de ciclos. Alterar o manifesto ou a versão invalida as análises. A leitura dos arquivos continua necessária para detectar mudanças de mesmo tamanho e data.

O arquivo local pode conter identificadores, nomes de ações, termos extraídos de literais, caminhos, posições de anotações e achados de edição. Trate-o como código privado e ignore `.baliza/index.sqlite*` no Git. As anotações são lidas na fonte ao exibir o teste. A Baliza usa memória se o banco estiver indisponível e preserva arquivos desconhecidos. Com os comandos parados, o índice gerado pode ser apagado para reconstrução na consulta seguinte.

O `check` normal, o encerramento e `explain` só com arquivo e sem memória dispensam esse banco. Uma primeira indexação pode demorar. O verificador dos ganchos tem limite de 30 segundos. Se a verificação final não terminar, o resultado fica como `nao_verificado`.

### Preparar um módulo

O exemplo abaixo apenas mostra o que mudaria. Em um projeto real, informe os testes existentes e os símbolos públicos desejados. Repita `--public`, `--tests` ou `--depends` quando preciso. Use `--caveat` para registrar um cuidado da implementação.

```powershell
python -B -m baliza --root example module create estoque --responsibility "Controlar saldo por lote." --public baixar --tests tests --depends orders --format text
```

Revise o diff e acrescente `--apply` para gravar a entrada, a declaração e os mapas afetados. A operação reaproveita o código manual da entrada. Se um símbolo ainda não existir, ele aparece em `pending_exports` e o `check` continua cobrando a implementação. A Baliza não inventa funções ou testes para passar na checagem. Um erro de escrita aciona a restauração dos arquivos já alterados.

### Entender o alcance da evidência

Em `check --test-status --json`, consulte `coverage.analyzed_files` para os arquivos lidos com sucesso pelo analisador Python e `coverage.test_inputs` para a lista que afeta a assinatura dos testes. Esta última fica indisponível sem um comando de testes configurado. Alterar um arquivo JavaScript pode invalidar a evidência sem que a Baliza tenha analisado ou executado a interface. O valor `behavior_coverage: "nao_medida"` indica que a ferramenta não mede os comportamentos exercitados pela suíte.

O [roteiro de avaliação](experiments/README.md) documenta os ensaios isolados de SQLite, pytest e comparação com a 0.4.2. Para atualizar uma cópia que usa o instalador local, confira [WINDOWS.md](WINDOWS.md).

## Escopo

Baliza é um checador local que vai na mesma direção dos vínculos `impl`/`vinculos`, do marcador `SEMA-GOVERNED` e da navegação focada do [Sema](https://github.com/gerlanss/Sema/blob/main/SEMA_BOOT.md). Não modifica o Sema e não depende dele. Escopo do piloto: Python 3.11+ com pacotes na raiz do projeto e Git. Sem dependências de execução externas.

- Aviso a partir de 700 linhas; 1.000 ainda passa. Acima de 1.000 o código novo falha.
- Legado já acima do teto aparece como dívida obrigatória. Ao tocar, o checador exige divisão e testes de caracterização. Correção de emergência sem crescimento só passa com arquivo, motivo, referência e vencimento no manifesto; não dispensa o desmembramento nem os outros gates.
- Arquivos novos devem ter nome de domínio; o piloto barra padrões de fatiamento como `parte1`, `modulo_01`, `helpers`, `utils2`, `01_alvo`. Não promete julgar a qualidade semântica de todo nome.
- Fronteiras valem mesmo para arquivos pequenos. O checador identifica imports estáticos e ciclos, imports dinâmicos reconhecidos, aliases públicos de símbolos privados e carregadores de arquivo apontando para outro módulo. Para cruzar uma fronteira, importe a interface pública pelo nome.
- O mapa no início de cada módulo é gerado de `architecture.json`, com entrada, quem pode chamá-lo, dependências permitidas e caminho dos testes. Comente o porquê e armadilhas, não a sintaxe.
- Exceções de tamanho/nome são por caminho exato e justificativa para gerado, vendor, migração ou fixture. Não coloque regra/exceção nova junto de um bugfix sem revisão.

## Provar na cópia, sem instalar nada

Na raiz desse pacote:

```text
python3 -m unittest discover -s tests -v
python3 -m baliza --root example check --all --format text
python3 -m baliza --root example map payments
python3 -m baliza --root example explain payments/checkout.py
python3 -m baliza --version
```

Em um repositório de teste com manifesto e pelo menos um commit:

```text
python3 -m baliza --root /caminho/da/copia headers
python3 -m baliza --root /caminho/da/copia headers --write
python3 -m baliza --root /caminho/da/copia check --base HEAD
```

`headers` sem `--write` só aponta os mapas desatualizados. `check` é somente leitura. Para CI use a mesma checagem com `--base` apontando para o SHA do branch alvo (JSON é a saída padrão; também pode usar `--json`) e rode também os testes comportamentais. O relatório inclui versão e SHA-256 do manifesto lido. Controle o manifesto por revisão. Exit: 0 aprovado, 1 violação, 2 erro de ambiente/configuração.

## Escopo da checagem de import

- Resolve imports relativos nativos e as formas reconhecidas de `importlib.import_module` e `__import__` sem executar o projeto. Nome ou destino não demonstrável nas formas reconhecidas pede import estático. O acesso direto a atributos da porta e o alias simples também são checados.
- Para alguns carregadores nativos, verifica caminho literal a partir da raiz do projeto ou baseado em `Path(__file__).parent`. Um caminho que escapa, passa por link ou carrega arquivo de outro módulo falha. O import público correspondente pelo nome passa. Rode a aplicação de exemplo a partir da raiz do checkout; não dependa de CWD variável para carregar módulos.
- A entrada do módulo pode reexportar uma operação pública normal de sua implementação. Um alias direto de símbolo deliberadamente privado não vira contrato só porque recebeu outro nome. Exponha uma operação de domínio de verdade em vez de republicar o privado.
- Não é sandbox: não instrumenta I/O, não analisa execução de expressões arbitrárias, metaprogramação, mecanismos de import não reconhecidos nem fluxos complexos de alias. A política de paths foi testada com symlink no Linux; não houve validação nativa das junctions/caixa no Windows.

## Agentes e prova

`adapters/codex.sample.json` é um **exemplo desativado**. Substitua os caminhos absolutos, copie apenas para a cópia descartável e use a aprovação de hooks do Codex. O [evento Stop documentado](https://learn.chatgpt.com/docs/hooks#stop) pede uma rodada de correção uma vez; não desfaz escrita e não é barreira de segurança. A CI é que bloqueia a entrega. O hook não lê prompt, histórico ou transcrição, e se limita ao checkout informado.

A suíte roda o verificador real contra Git temporário e o adaptador por stdin. O braço de controle e o braço com verificador recebem o mesmo diff: a função do checkout passa os testes em ambos, mas só o segundo identifica que o checkout acessou uma interface privada. Isso isola o efeito do gate, **não mede** ainda a qualidade de um agente. Para o benchmark com agentes: mesma tarefa, versão, modelo, instruções externas e cópias limpas; compare base, base + guia e guia + gate (ou os últimos dois). Congele o hash do manifesto e critérios antes, rode os mesmos testes finais em todos os braços e meça tempo até aceite verificado. Separe leituras sensíveis, mutações fora da fronteira e leituras comuns, usando apenas iscas sintéticas e medição externa. Registre atrito de confiança separado de falhas do agente. Não alegar suporte do Harness ou OpenCode sem confirmar a versão e o evento real.

## Instalação para o primeiro teste

No Windows, siga [WINDOWS.md](WINDOWS.md). Em qualquer plataforma com Python e Git, `python -m baliza demo` prepara uma cópia independente e imprime o seu caminho. Para outro **clone descartável** que já tenha manifesto e um commit:

```text
python -m baliza --root CAMINHO install --dry-run
python -m baliza --root CAMINHO install --apply
python -m baliza --root CAMINHO doctor
python -m baliza --root CAMINHO uninstall --dry-run
```

O instalador Codex faz merge de grupos locais compatíveis e registra a configuração anterior. Não duplica grupos, não substitui skill que já exista e não toca no perfil global. A remoção restaura a configuração anterior quando intacta ou retira só os grupos gerenciados quando outros foram acrescentados. Se um arquivo gerenciado mudou, para para revisão. Use `uninstall --apply` para efetivar. A instalação deste piloto usa o commit atual como baseline, fixado mesmo que a IA faça commits depois. Para comparar agentes, use clones inicialmente limpos, sem edição concorrente. O baseline ainda não distingue achados herdados em uma árvore suja.

A skill orienta antes da edição. SessionStart dá contexto curto; PostToolUse revisa edições e terminal pelas ferramentas documentadas e devolve só feedback. Stop pode pedir uma tentativa de correção. Nenhum deles impede ou desfaz uma escrita já feita. Mantenha os testes e o `check --json` no CI. [Documentação dos hooks do Codex](https://learn.chatgpt.com/docs/hooks).

### Pacotes locais opcionais para outros runtimes

`bundle --agent harness --output PASTA_NOVA` e `bundle --agent opencode --output PASTA_NOVA` empacotam a mesma CLI com um adaptador isolado e uma skill. Informe `--root PROJETO_DE_TESTE` antes de `bundle`. A pasta de saída fica fora do checkout. Ambos ficam **inativos**; a geração não altera perfis e não instala npm packages. Gere-os no computador em que vai testar, pois guardam o caminho do projeto e do Python.

- **Harness:** o pacote local tem a mesma estrutura de distribuição do Retoma, começa desativado e só considera a pasta preparada. Em perfil descartável, carregue a pasta com **Plugins → Add plugin**, revise o código local e habilite a entrada `baliza-harness` apenas nesse perfil. O adaptador usa o primeiro passo da conversa principal para a escolha de integração e os passos seguintes para os avisos. A skill vem junto para leitura; sua descoberta automática no Harness ainda não foi verificada.
- **OpenCode 1:** o pacote usa os eventos experimentais de mensagens e sistema para a escolha de integração e `tool.execute.after` para buscas, leituras, edição e terminal. Em um checkout descartável, carregue o módulo pelo mecanismo de plugin local da versão instalada. Se for usar descoberta de arquivo local em OpenCode 1, mantenha o pacote gerado fora do checkout e crie `.opencode/plugin/baliza.mjs` reexportando `Baliza` a partir da URI absoluta `file:///…/index.mjs` do seu pacote, e instale a skill separadamente em `.opencode/skills/baliza/SKILL.md`. Não use em OpenCode 2: os contratos de plugin são diferentes. [Documentação de migração do OpenCode](https://opencode.ai/docs/build/plugins/migrate-v1/).

**Como funciona o aviso.** Os adaptadores observam `glob`, `grep` e `read`. Duas repetições depois da primeira ocorrência já bastam. Isso cobre três tentativas idênticas e a sequência alternada A, B, A, B. Se as consultas forem todas diferentes, o aviso vem na sexta tentativa consecutiva sem resultado. Um resultado útil, outra ferramenta ou o fim do turno observado pelo cliente reinicia a contagem. O detector mantém apenas contadores e hashes das consultas em memória, por sessão. As buscas vazias não disparam o verificador Python.

O Harness também reconhece os códigos de leitura de arquivo ausente e de caminho que não é arquivo regular. O OpenCode reconhece a listagem de pasta vazia. Leituras com erro que não geram `tool.execute.after` ficam invisíveis ao adaptador. Uma espera antes da primeira ferramenta fica fora do alcance dos dois. Os [ensaios](RESULTADOS.md) usaram os clientes reais com um provedor simulado localmente.

Os pacotes criados com `bundle` são cópias independentes. Ao atualizar a CLI, gere outro pacote e aponte o cliente para ele. A atualização com `install --user` mantém os registros globais e atualiza o runtime compartilhado.


## Resultado do check e da sessão

O `check` distingue `aprovado`, `violacao` e `sem_fronteiras` (zero ou um
módulo declarado). A saída de erro operacional indica `nao_verificado`.
O código de saída padrão continua compatível: 0 quando não há erro nas regras
aplicáveis, 1 para achados bloqueantes e 2 para falha do check. Use
`check --require-boundaries` se o projeto exigir ao menos dois módulos.
Este resultado não executa nem substitui testes funcionais.

Quando o Codex chama o hook `Stop`, a Baliza guarda os **dois últimos** resultados locais em
`.baliza/last-stop.json`, com estado, duração, motivo e contagem de achados.
Não registra prompts, saídas de ferramentas, caminhos nem IDs de sessão.
Adicione esse arquivo ao ignore do projeto; `doctor` mostra o último registro,
não prova que o hook está ativo agora. Na primeira chamada, erro ou timeout
bloqueia o encerramento. Em chamadas repetidas, a Baliza verifica novamente e
marca pendências sem pedir outro bloqueio, para evitar ciclos do Codex. Um
aviso pendente não vira aprovação: use `check` no terminal ou no CI.


Uma política explícita de biblioteca no manifesto pode restringir a importação
de um pacote Python a determinados módulos. Por exemplo:

```json
{"libraries":[{"name":"sqlite3","allowed":["storage"],"reason":"acesso ao banco"}]}
```

A análise verifica imports estáticos e imports dinâmicos com destino resolvido
pelo analisador, mas não prova ausência de SQL ou de acesso a dados pelo código.
Arquivos Python fora do mapa são erro por padrão. Com
`"unmapped_files":"warn"`, o check lista esses arquivos em
`coverage.unmapped_files` e registra cobertura parcial, sem chamar de aprovação
completa. Erro de sintaxe ou violação de biblioteca continua bloqueante.


### Evidência de testes na finalização

Em um projeto confiável, declare no manifesto
`"test_command":["python","-m","unittest","discover","-s","tests"]`.
Nesta versão só se aceita esse formato de descoberta do unittest com uma
pasta relativa do projeto, sem comando de shell. Execute explicitamente
`python -m baliza test --run` com a Baliza no caminho de importação.
A CLI não instala dependências. Essa operação executa o código dos testes;
use apenas no projeto que você autorizou.

O Stop não executa os testes. Ele registra a arquitetura e a evidência
funcional em campos separados, validando a impressão digital do código
atual, não a data de modificação dos arquivos. Com comando declarado,
teste falho, ausente ou desatualizado bloqueia a primeira tentativa de
encerrar. Sem comando declarado, avisa que os testes não foram verificados.
A segunda tentativa ainda revalida sem reiniciar o agente indefinidamente.
O check arquitetural em si mantém sua saída independente. Use
`check --test-status` para incluir o estado dos testes sem executá-los.

Ignore `.baliza/index.sqlite*`, `.baliza/last-tests.json`, `.baliza/last-stop.json` e `.baliza/last-feedback.json`.
Os registros locais não são prova assinada nem substituem CI ou isolamento
de código não confiável. Nesta versão a validade cobre os arquivos-fonte
rastreáveis selecionados e o manifesto, não o ambiente inteiro.
