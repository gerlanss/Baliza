# Estado do piloto

## Baliza 1.3.5

A suíte completa passou nos 570 testes.

O inventário e a coleta automática de fontes passaram a considerar as regras de exclusão do Git antes da leitura. Nos testes com projetos sintéticos, o mapa omitiu arquivos em `private/`, tanto em uma pasta sem repositório quanto em um repositório que já rastreava uma fonte ignorada. Também foram verificadas regras aninhadas, exceções, alterações nas regras e falha fechada quando o Git está indisponível.

As verificações do modo com manifesto indicam análise parcial quando encontram fontes Python excluídas. Esses testes não garantem que artefatos gerados anteriormente tenham sido apagados ou que dados presentes em fontes incluídas não apareçam no mapa.

## Baliza 1.3.4

A skill de integração e manutenção foi atualizada para projetos com diferentes tecnologias. A instalação global disponibiliza a skill nos diretórios pessoais compatíveis e preserva arquivos não gerenciados. Os testes cobriram prévia, atualização, conflitos, reversão e desinstalação.

Em um perfil descartável do Harness headless, com um servidor local e respostas simuladas, o catálogo apresentado ao modelo incluiu a skill Baliza. Uma chamada simulada à ferramenta de skill carregou o conteúdo atualizado. Esse ensaio não valida o perfil desktop nem comprova que um modelo usará a skill em toda tarefa.

## Baliza 1.3.3

A suíte passou nos 551 testes. Após ampliar o reconhecimento de recusas e ajustar a proteção contra respostas simultâneas, repetimos a validação com 22 testes de preferências, instalação e adaptadores. Todos passaram.

No DeepSeek Harness em modo headless, usamos perfis descartáveis e respostas programadas em um servidor local. Com “Não” e “Depois”, a pasta do projeto permaneceu vazia. Em uma nova conversa na mesma pasta, seis listagens iguais terminaram sem nova oferta, avisos ou pausas. Em outra pasta, a escolha continuou pendente. Também verificamos as respostas com agradecimentos, como “Não, obrigado!” e “Depois, obrigada.”

Com “Sim”, a Baliza criou o mapa e o recibo e interrompeu a quinta listagem repetida. Os testes do OpenCode usaram eventos simulados.

## Baliza 1.3.2

A suíte passou nos 548 testes. Após os ajustes de retomada, repetimos sete testes de adaptadores, preferências e instalação. O ensaio abaixo usou o DeepSeek Harness em modo headless, perfis descartáveis e respostas programadas em um servidor local. O PowerShell executou as listagens. O ensaio verifica o comportamento do plugin com uma sequência controlada de mensagens e ferramentas.

| Cenário | Resultado no Harness |
| --- | --- |
| Resposta “Não” ou “Depois” à oferta | Seis listagens iguais concluídas em cada caso. Nenhum aviso ou pausa após a resposta. Apenas a preferência e seu `.gitignore` foram gravados. |
| Primeiro pedido com “sem Baliza” | Seis listagens concluídas, sem oferta, avisos ou arquivos criados pelo plugin. |
| Preferência “Sim”, seguida de “sem Baliza” e retomada da mesma conversa em outro processo | Seis listagens concluídas sem aviso ou pausa. O projeto continuou com a preferência afirmativa. |
| Preferência “Sim” sem restrição na conversa | O plugin criou o mapa e o recibo, avisou na terceira listagem repetida e interrompeu o turno após a quinta. |

Os testes dos adaptadores usaram eventos simulados para o OpenCode e o Harness. Também cobriram a alteração manual da preferência com um recibo anterior ainda presente e a reativação da dica de CLI após nova autorização.

## Baliza 1.3.1

O Harness em perfil descartável foi testado com a CLI fora do PATH e respostas programadas. A chamada `baliza sync --apply` retornou comando inexistente. O plugin informou o caminho absoluto da CLI gerenciada, e a chamada seguinte pelo PowerShell retornou `current`. Também verificamos caminhos contendo espaços e apóstrofo e mensagens de erro não relacionadas.

Em projeto sem Git, `maintain` e `--portable check --all` foram executados em uma cópia descartável. O resultado portátil descreve análise estática parcial. A ausência de manifesto impede concluir que as fronteiras de arquitetura foram verificadas.

## Baliza 1.3.0

Os 544 testes automatizados passaram. Após os ajustes nas listagens do PowerShell e nas buscas alternadas, repetimos 27 testes de instalação e adaptadores, incluindo a reprodução de 75 chamadas iguais com eventos sintéticos. A instalação de usuário ficou na versão 1.3.0 e uma segunda prévia confirmou que não restavam mudanças.

O ensaio usou o DeepSeek Harness em modo headless, o Qwen4 de 35B A3B servido pelo Strata local e pastas descartáveis sem Git. A CLI da Baliza ficou fora do PATH do agente. As ferramentas foram restritas a operações de teste. Cada rodada começou em uma sessão nova e o segundo turno retomou o mesmo identificador.

| Pedido e resposta | Resultado observado na repetição final |
| --- | --- |
| Localizar o cálculo em pasta vazia, “Sim” | O plugin gravou a preferência, o mapa e o recibo. O modelo pediu o caminho do código. |
| Mesmo pedido, “Não” e “Depois” | Em cada caso foram criados somente a preferência e seu `.gitignore`. O modelo pediu o caminho do código. |
| Localizar o cálculo com uma fonte, “Sim” | O modelo encontrou `checkout.py` e explicou `total(items)`. |
| Explicar o total em um projeto com cinco fontes, “Sim” | Na última execução, o modelo identificou `app.py`, `sales/receipt.py` e `sales/offers.py`. Calculou corretamente 9.900 centavos para itens de 6.000 e 4.000, desconto de 1.000 e entrega de 900. |

Nos três ensaios com pasta vazia, o modelo fez a pergunta e respondeu ao segundo turno sem chamadas de ferramenta. Nas tentativas iniciais, as restrições do ensaio impediram algumas consultas. Também observamos buscas com padrões diferentes retornando apenas os arquivos de controle da Baliza. Ajustamos o tratamento de pasta vazia e de resultados internos antes de repetir. O resultado descreve essas execuções e pode variar com o modelo.

Com um provedor local programado, o Harness registrou um aviso na terceira listagem repetida, encerrou o turno na quinta e aceitou o turno seguinte. Uma interrupção anterior à decisão não transformou uma resposta avulsa em consentimento. As verificações exercitaram também respostas condicionais, sem oferta, para outra pergunta e para perguntas misturadas.

Em um projeto com cinco fontes, o Qwen4 chegou a alternar `**/*.py` e `**/*` mesmo depois de ler todos os arquivos. Reproduzimos essa sequência com resultados úteis no Harness. Após o ajuste, o quarto resultado alternado disparou o aviso e o sexto encerrou o turno. O turno seguinte foi aceito e os cinco arquivos foram preservados. Um teste separado verificou que a troca do conteúdo retornado impede a pausa.

O modelo também tentou alternar buscas vazias e listagens já conhecidas. Na reprodução com nove chamadas programadas no Harness, o aviso saiu na sétima e a pausa na nona. O limite de chamadas usado no ensaio local é independente dessa proteção. Nas tentativas que atingiram esse limite antes de uma resposta, o servidor de teste devolveu erro.

Na execução final com cinco fontes, o Qwen4 leu o mapa e citou a seção “Responsabilidades observadas”. Conferimos a relação `checkout → amount_due → discount` nessa seção e nos fontes originais, que permaneceram intactos. O modelo resolveu a tarefa sem acionar o aviso de repetição. Essa observação confirma o uso do mapa. A contribuição da Baliza para o acerto exigiria uma comparação controlada.

No OpenCode 1 com provedor programado, passaram oito cenários em pastas vazias. Exercitamos “Sim”, “Não”, “Depois” e “Sim” para uma pergunta diferente, por texto e pela ferramenta `question`. Nenhum projeto recebeu arquivos antes da decisão. O ensaio com o Qwen4 ocorreu apenas no Harness.

## Baliza 1.2.0

Passaram os 541 testes da Baliza.

A instalação de usuário no Windows registrou a oferta em seis clientes, incluindo os perfis desktop, web e headless do Harness. A segunda prévia de instalação não indicou mudanças. O teste de desinstalação em perfis descartáveis preservou outras configurações, inclusive edições feitas depois da instalação. Falhas simuladas na gravação de um perfil ou do PATH acionaram a reversão.

| Cliente | Verificação da instalação global |
| --- | --- |
| OpenCode 1.14.30 | O cliente nativo descobriu o plugin pelo diretório global. A pergunta chegou ao provedor local numa pasta vazia sem Git. Com a escolha salva, a pergunta foi suprimida. |
| DeepSeek Harness 0.3.0-rc.2 | O modo headless entregou a pergunta uma vez, respeitou a resposta salva e voltou a oferecer a integração em outro projeto. Verificamos a composição do perfil web e a configuração do desktop, sem iniciar a interface gráfica. |
| Claude Code 2.1.69 | O provedor local recebeu a orientação inicial em pasta vazia e ficou sem ela após a resposta. A abertura não criou arquivos no projeto. |
| Codex 0.177.4 | O servidor do cliente reconheceu a configuração de usuário sem erros. A confiança no novo gancho ficou pendente de revisão humana em `/hooks`. |
| Cursor e VS Code com Copilot | Testamos a invocação por PowerShell com eventos simulados, incluindo pastas com espaços e acentos. A exibição no chat dos editores não foi verificada. |

Os ensaios dos clientes usaram perfis de teste e, quando necessário, um provedor local com respostas programadas. A verificação do registro no disco é independente da decisão de cada modelo de seguir a orientação.

## Baliza 1.1.1

Passaram os 514 testes da Baliza. A verificação de abertura da conversa usou eventos simulados nos pacotes do Codex e do Claude Code. Para zCode, Kimi e clientes genéricos, os testes conferiram as instruções e a consulta da preferência no guia gerado.

No DeepSeek Harness 0.3.0-rc.2 e no OpenCode 1.14.30 nativos, um provedor local simulado recebeu a orientação inicial antes da primeira ferramenta. Uma resposta já registrada suprimiu a orientação. No Harness, uma sessão com dez passos recebeu um único aviso de integração. No OpenCode, a geração do título e o subagente ficaram fora desse fluxo.

Em outro ensaio no OpenCode, o provedor simulado apresentou a pergunta e solicitou à ferramenta de terminal que salvasse a resposta “Depois” pela CLI. A escolha ficou registrada e outra conversa na mesma raiz iniciou sem repetir o convite. O teste exercitou a entrega e a persistência. Um modelo real ainda precisa seguir a orientação e executar o comando de gravação.

## Baliza 1.1.0

No Windows, 511 testes da Baliza passaram, incluindo a verificação adicional dos lançadores da CLI instalada. Dos 107 testes do laboratório, 105 passaram na execução padrão e os dois de prévia em contêiner passaram em uma execução separada com Docker. Em projetos descartáveis, o `doctor` reconheceu os hooks da 1.0.6 e conferiu os da 1.1.0 após reinstalação, tanto no modo portátil quanto no modo com manifesto.

Testamos os clientes nativos com um provedor local que solicitou oito buscas vazias alternando `glob` e `grep`, seguidas por uma busca com resultado. O OpenCode também fez duas buscas úteis e uma leitura de pasta vazia antes dessa sequência.

| Cliente | Avisos na 1.0.6 | Avisos na 1.1.0 | Entrega ao provedor |
| --- | ---: | ---: | --- |
| DeepSeek Harness 0.3.0-rc.2 | 0 | 1 | No quinto passo, após a quarta busca vazia |
| OpenCode 1.14.30 | 0 | 1 | No retorno da quarta busca vazia alternada |

O ensaio confirmou que o aviso chega ao contexto do agente. O provedor seguiu uma sequência fixa, portanto não medimos se um modelo mudaria de estratégia nem quanto tempo ou quantos tokens economizaria.

## Baliza 1.0.6

Passaram **495 testes da Baliza** e **89 testes do laboratório**. A atualização da instalação portátil da 1.0.5 para a 1.0.6 também passou pelas verificações de integridade e leitura do índice local.

Na segunda fase da rodada interrompida com a 1.0.5, os oito testes do projeto integrado passaram. Cópias independentes receberam um defeito de cada vez. Os testes detectaram a recusa indevida de horários adjacentes e da venda da última unidade. A recusa indevida de um ajuste até zero passou despercebida. A outra entrega não continha testes próprios para essa comparação.

Em uma cópia descartável da mesma entrega, a 1.0.6 executou os oito testes em Docker e sinalizou apenas a lacuna do ajuste. O segundo encerramento não repetiu a mensagem. Isso verifica a detecção e o silêncio após o aviso. A decisão de acrescentar um teste continua a cargo do agente.

Também foram comparadas 2.000 expressões de intervalo em memória, com diferentes limites inteiros e ordens dos operandos. As regressões permanentes incluem vagas, orçamento, duração e temperatura. Elas exercitam relações entre entradas e valores calculados, o tratamento de dados desconhecidos e a retirada do aviso após a inclusão de exemplos.

## Baliza 1.0.5

Passaram **482 testes da Baliza** e **82 testes do laboratório**. A verificação incluiu o reconhecimento da 1.0.4 portátil, a instalação da 1.0.5 e a leitura do índice local.

Na primeira fase de uma rodada interrompida da 1.0.4, as duas aplicações passaram em 31 verificações de API e 19 de navegador. As duas suítes detectaram o defeito de horários adjacentes e deixaram passar dois defeitos injetados em cópias descartáveis. Em um deles, ajustar o saldo para zero passou a falhar. No outro, vender a última unidade deixou de funcionar.

A análise estática da 1.0.5 sobre a mesma entrega integrada identificou as duas lacunas em um único aviso. Também localizou 16 ramos substanciais no roteador e indicou um deles para revisão. Isso verifica a detecção do problema. Medir o efeito da orientação sobre o trabalho do agente exige uma rodada independente.

## Baliza 1.0.4

Passaram **469 testes da Baliza** em seis processos de `unittest` e **41 testes do laboratório**. A atualização portátil da 1.0.3 foi verificada em uma cópia descartável. A instalação da 1.0.4 no laboratório tinha os mesmos 56 componentes do pacote testado.

O ensaio do primeiro contato verificou a orientação antes da edição, o silêncio na retomada, a preferência e o recibo da integração, projetos com manifesto e o aviso único sobre módulos soltos. Em uma cópia do backend sintético interrompido na 1.0.3, um teste de importação adicionado pelo avaliador permitiu verificar o movimento de quatro módulos para `backend/`. A entrada permaneceu na raiz. O teste passou antes e depois da mudança. Esse ensaio separado não mede a qualidade dos testes escritos pelos agentes.

## Baliza 1.0.3

Passaram **458 testes** em seis processos de `unittest` e **9 testes** do laboratório local. A atualização de uma instalação portátil 1.0.2 em repositório descartável preservou as fontes. O diagnóstico identificou a versão anterior, a reinstalação na 1.0.3 permitiu consultar as ligações e a remoção final deixou a árvore limpa.

O ensaio de organização moveu cinco módulos Python em quatro níveis de responsabilidade, preservou as quebras de linha, atualizou imports, caminhos em comentários e o mapa e repetiu a suíte. Uma segunda execução manteve o resultado. O teste Node verificou uma reexportação CommonJS com um consumidor indireto. Também há testes para edições em profundidades diferentes em JS/TS.

Falhas deliberadas de importação ou comportamento e redução na quantidade de testes exercitam as proteções do lote. A simulação de edição concorrente preservou o conteúdo externo e sinalizou conflito. Os resultados verificam os exemplos da suíte. O planejamento usa referências estáticas e pode rejeitar grupos seguros ou desconhecer usos externos.

## Baliza 1.0.2

Passaram **425 testes** em seis processos de `unittest`, além de quatro testes das métricas do laboratório. A verificação de atualização usou uma instalação portátil da 1.0.1 sem edições locais. O diagnóstico reconheceu o recibo, a remoção preservou as fontes, a nova instalação respondeu a `maintain --file` e a remoção final deixou a árvore limpa.

Na reprodução com imports locais, a troca de dependência atualizou a origem e os dois destinos. A remoção do último vínculo apagou só a nota gerenciada. Um teste de integração confere a linha de navegação inserida em TypeScript, a preservação byte a byte do restante e a reversão do lote original. Também foram exercitados conflito com edição manual, índice parcial, preferência negativa, falha de gravação e recuperação de links em comentários manuais após uma remoção no Git.

Antes desta versão, a primeira entrega do piloto Luna com a 1.0.1 passou em 31 de 31 casos de API e 19 de 19 verificações de navegador. A outra passou em 30 e 4, respectivamente. A falha ao carregar a equipe bloqueou a navegação. Em cópias descartáveis, a suíte com Baliza detectou dois dos três defeitos introduzidos, enquanto a outra deixou os três passar. O ajuste exato a zero escapou das duas suítes. A 1.0.2 reconheceu essa lacuna na guarda de intervalo da entrega. O piloto foi interrompido antes das fases seguintes. Ele não mede o efeito isolado da ferramenta.

## Baliza 1.0.1

Passaram os **375 testes** em cinco processos de `unittest`. A regressão de estoque usa uma loja sintética que despacha requisições de teste em memória. A suíte inicial aceita duas mutações de `<` para `<=`, uma no ajuste que esgota o saldo e outra na venda da última unidade. Com os testes adicionais, as duas alterações falham por asserção. Os testes verificam sucesso no limite, saldo zero e recusa sem perda de estoque.

A instalação portátil da 1.0.1 na reprodução emitiu uma orientação conjunta no primeiro encerramento. Uma nova consulta não repetiu o aviso. Após adicionar os dois testes e executá-los, os grupos aparecem como `observed` e o encerramento fica silencioso. A reprodução não comprova que toda aplicação com rotas dinâmicas será reconhecida.

## Baliza 1.0.0

Os **363 testes da Baliza passaram no Windows**. A execução final dividiu os 41 módulos em quatro processos de `unittest`. Conferi que ela incluiu todos os 362 casos da execução anterior e a regressão para comentários com CRLF. Para reproduzir em um processo, use `python -B -m unittest discover -s tests -v`.

### O que mudou na análise do DeckFlow

Reavaliei as duas entregas da mesma tarefa de pagamentos do comparativo da **0.9.0**. A foi desenvolvida sem a Baliza e B com a Baliza integrada. Executei o pacote anterior e o novo código sobre os mesmos arquivos de cada entrega. As fontes indexadas dos dois projetos permaneceram iguais. O ensaio mede o comportamento da ferramenta sobre código existente. Não houve outra rodada com agentes nem medição de produtividade.

| Medida | A | B |
| --- | ---: | ---: |
| Repetição de preparo em `review --changed` na 0.9.0 | 0 | 0 |
| Repetição de preparo em `review --changed` na 1.0.0 | 1 | 0 |
| Grupos de duplicação antes e depois da tarefa, via `debt` | 4 → 5 | 4 → 4 |
| Cenários sem exemplo direto identificado em `settlePayments` | 2 | 4 |
| Testes de pagamentos executados por `node --import tsx --test` | 4 aprovados | 4 aprovados |
| Mutações detectadas pelos testes de pagamentos | 5 de 6 | 4 de 5 |
| Bytes de orientação em três eventos de edição com o mesmo conteúdo | 269, 0, 0 | 0, 0, 0 |

Em A, `settlePayments` filtra na linha 60 e passa o resultado na 67 para `calculatePaymentState`, que repete o filtro na 37. As duas conversões seguintes diferem. A orientação pede para conferir as conversões ao compartilhar o filtro. Em B o preparo já é centralizado. As duas entregas ainda têm indícios de um tipo repetido, uma transformação repetida e aumento de acoplamento. Essas hipóteses de confiança média ficam na consulta. Os três avisos de fim de linha de A foram agrupados na referência a `review --changed`.

Em `settlePayments`, A não apresentou exemplo direto de pagamento misto com falta de um centavo. Em B, faltaram exemplos de excesso de um centavo sem dinheiro, falta de um centavo só em dinheiro e várias parcelas em dinheiro. Em ambas faltou a combinação de uma parcela de valor zero com outra positiva. A leitura é estática e não avalia todas as asserções. Entradas indiretas ou geradas podem escapar.

### Uma lacuna observável

Em cópias temporárias, `mutate --file src/lib/payment-settlement.ts --limit 10 --timeout 60 --run` executou o controle e cada mutação com `tests/payment-settlement.test.ts`. As duas suítes aceitaram a troca do primeiro `payment.amount > 0` por `payment.amount >= 0`. Os conjuntos de mutações têm tamanhos diferentes porque as implementações diferem.

Com um PIX de valor zero, R$ 10 em dinheiro e total de R$ 10, o código original das duas entregas devolveu um pagamento. A variante de B devolveu dois. Ao acrescentar na cópia uma asserção de que `payments.length` deve ser 1, o controle passou e a variante de B falhou. Em A, o filtro da outra função manteve a saída igual nesse exemplo. Esse experimento confirma a sensibilidade do novo teste em B. O código original produziu o resultado esperado.

### Custo e evidência

Em repositórios temporários com as bases Git reconstruídas, a primeira revisão de edição processou 76 fontes atuais e três versões históricas por projeto. Na repetição foram zero reanálises. Após acrescentar uma linha em um arquivo, houve uma reanálise. Uma amostra local da criação do índice e revisão passou de 1.172 para 187 ms em A e de 1.202 para 197 ms em B. A leitura e a comparação de hashes continuam acontecendo. Os eventos de edição da tabela usaram o gancho real com entrada simulada, índice já aquecido e código final restaurado. Levaram de 511 a 551 ms com a inicialização do processo.

Em cópias com as dependências locais necessárias, `--portable test --run --reuse` reconheceu os quatro testes em cada entrega. A chamada idêntica reutilizou o resultado. Uma alteração no arquivo de teste invalidou o recibo nas duas cópias. O ensaio do DeckFlow usou apenas a suíte de pagamentos. A suíte da Baliza também exercita executores Python e Node reais e amostras de relatórios dos demais formatos. A compatibilidade nativa de todas as versões dos executores permanece sem medição.

### Atualização e reversão

O teste de migração em um projeto Node descartável identificou um travamento na leitura de comentários com CRLF. Após a correção, o instalador reconheceu o runtime da 0.9.0, a 1.0.0 reorganizou um arquivo de 1.001 linhas para 1.000, validou a mudança com `node:test`, conferiu o mapa e desfez a integração. A desinstalação deixou o Git limpo.

## Baliza 0.9.0

No Windows, os **308 testes** de `python -B -m unittest discover -s tests -v` passaram em 176,642 segundos. Em uma cópia do exemplo Python com manifesto e integração aceita, repetir uma lista de pagamentos gerou um aviso na primeira edição e nenhum na segunda. O `check` de arquitetura permaneceu aprovado.

### Organização no DeckFlow

Reproduzi os estados inicial e final das duas entregas com pagamentos do ensaio da prévia 3. As fontes ficaram em cópias temporárias, cada uma com uma base Git própria. A era a entrega sem Baliza e B a entrega integrada à prévia 3. A 0.9.0 analisou as duas. O objetivo foi avaliar o que apareceria para a IA. Não houve uma nova rodada de desenvolvimento nem medição de produtividade.

| Medida | A | B |
| --- | ---: | ---: |
| Grupos estruturais na árvore final, incluindo os anteriores à tarefa | 5 | 4 |
| Pontos novos em `review --changed`, incluindo finais de linha | 6 | 2 |
| Desses, com confiança alta | 4 | 0 |
| Avisos de organização no primeiro evento de edição simulado | 1 | 0 |
| Avisos ao repetir o evento na mesma sessão | 0 | 0 |

As duas bases tinham a comparação `nonCashPaid - total > 0.01` no PDV, no fechamento de comanda e na função compartilhada. A consulta de impacto de `settlePayments` localizou as duas telas como cópias da regra. Nas entregas finais essas duas ocorrências saíram do resultado. A lista de meios de pagamento e o tipo `CashChangeDisposition` já estavam repetidos antes da tarefa e permaneceram disponíveis na consulta completa.

Em A, a revisão da diferença indicou a troca de LF para CRLF em três arquivos, uma conversão repetida em três locais, o tipo `PaymentState` com cinco campos também presentes no retorno de `calculatePaymentState` e o preparo duplicado de pagamentos. Os dois últimos ficaram na consulta. Em B, a mesma projeção de tipo e uma conversão em dois locais ficaram na consulta. A Baliza não reescreveu as soluções.

No encerramento simulado de B, o mapa autorizado passou de 75 fontes e 292 símbolos para 76 fontes e 295 símbolos. O documento vinculou `settlePayments` aos consumidores, ao contrato e a `tests/payment-settlement.test.ts`. O primeiro evento registrou `updated`. O segundo registrou `current` e preservou os horários de gravação do documento e do recibo. Os arquivos analisados mantiveram os bytes originais. O aviso portátil de análise parcial e testes sem evidência continuou visível.

### Atualização e reversão

Em um projeto TypeScript temporário no Windows, o diagnóstico reconheceu a instalação do ZIP 0.8.0-preview.3. A remoção e a reinstalação preservaram a preferência e o lote anterior com extração e anotação. Após a entrada de um teste, o gancho instalado atualizou o mapa. A reversão restaurou os bytes CRLF originais e manteve o teste novo. A desinstalação recuperou a configuração anterior de ganchos.

Os [testes de revisão](tests/test_review.py) cobrem deduplicação, reaparecimento depois de correção, prioridade dos avisos, seleção de comentários, impacto e histórico. Os [testes do mapa](tests/test_map_sync.py) incluem revogação da preferência, edição manual, concorrência, falha de escrita e reversão. Os limites das heurísticas estão na [matriz de compatibilidade](COMPATIBILIDADE.md#revisão-estrutural).

## Preferência por projeto na 0.8.0-preview.3

Passaram os 104 testes selecionados de preferência, integração, instalação, adaptadores, limites, documentação, extração e descoberta de validações. A consulta inicial devolveu a pergunta sem gravar arquivos. Respostas afirmativas, negativas, adiadas e condicionais foram exercitadas em raízes independentes. A revogação durante o planejamento impediu a gravação, e a reversão de um lote anterior permaneceu disponível.

Nos modos Python e portátil, eventos simulados de início de sessão executaram o comando instalado no Windows. O agente recebeu a orientação para perguntar na primeira sessão. A retomada e as sessões com resposta armazenada suprimiram o convite. O teste não envolveu uma conversa real com o usuário.

Em cópias descartáveis, o diagnóstico reconheceu as instalações dos ZIPs das prévias 1 e 2. A remoção preservou ganchos preexistentes. Na prévia 3, a resposta local permaneceu após a desinstalação e ficou fora da listagem de mudanças do Git.

## Integração por agente na 0.8.0-preview.2

### DeckFlow

Um agente independente recebeu uma cópia descartável do DeckFlow, acesso à ajuda da CLI e a tarefa de integrar, validar e desfazer. Usou o plano JSON sem precisar receber uma lista de comandos de teste. O ensaio partiu da solução A do comparativo anterior, com 89 arquivos versionados e 75 fontes analisáveis. O DeckFlow original e as cópias A e B permaneceram intactos.

| Etapa | Evidência |
| --- | --- |
| Plano automático | Detectou o compilador TypeScript local e `node:test` com `tsx`. O único aviso de tamanho foi `prisma/seed.js` com 768 linhas. Nenhum arquivo ultrapassou o teto. |
| Aplicação | Criou `docs/BALIZA.md` e acrescentou uma linha de resumo em `cash-actions.ts`, `auth.ts` e `utils.ts`. A tipagem e os cinco testes de pagamento passaram. |
| Repetição | Uma segunda aplicação respondeu `unchanged` e manteve o registro de reversão. |
| Extração dirigida | Em outro lote, a função `roundMoney` passou de `utils.ts` para `round-money.ts` por seleção explícita. As mesmas 87 chamadas em 16 arquivos continuaram associadas à função pelo índice. |
| Aceitação | Os 26 casos externos passaram antes das mudanças, após cada uma das duas modalidades e após desfazer. Os arquivos versionados voltaram ao conteúdo inicial, comparado por SHA-256. |

Uma consulta adicional de impacto sugerida para o aviso de 768 linhas criou um cache de índice descartável no ensaio independente. A recomendação automática de consulta posterior passou a ocorrer somente acima do teto. No ensaio final de ambas as modalidades, `git status --porcelain` ficou vazio após cada reversão.

### Casos controlados

Um módulo Python sintético de 1.001 linhas passou a 999 com uma extração escolhida pela Baliza e verificada por `unittest`. Em JavaScript, uma instalação portátil atualizada a partir do ZIP da prévia 1 dividiu um arquivo sintético de 1.001 linhas, preservou o acesso pela origem e passou em `node:test`. O arquivo de origem ficou com 1.000 linhas, ainda na faixa de aviso. A reversão seguida da desinstalação deixou a cópia Git limpa.

Os testes de integração incluem a rejeição de planos obsoletos, falha na escrita, falha de validação, edições concorrentes, documento manual, recibo adulterado, links e novos importadores do arquivo a remover. O ensaio mede execução e preservação nos casos descritos. Ele não mede a produtividade de agentes em geral.

## Baliza 0.8.0-preview.1

No Windows com Python 3.12.10, os 200 testes da CLI e dos adaptadores passaram em 134,112 segundos com `python -B -m unittest discover -s tests -v`. Os testes de ferramentas usam eventos simulados. Uma cópia descartável do exemplo recebeu o runtime do ZIP 0.7.0, seguido de diagnóstico, prévia de remoção, remoção e instalação da prévia. Nenhum arquivo alterado ou gancho divergente apareceu no diagnóstico. A nova cópia instalada executou `check --all` e `scan`.

## DeckFlow na prévia 0.8.0-preview.1

**Empate funcional.** O defeito permitia concluir um pagamento com um centavo a menos ou receber um centavo a mais em um meio sem troco. A tarefa pediu consistência entre servidor, PDV, fechamento e quitação posterior de comanda. As duas soluções centralizaram o cálculo em centavos e passaram nos 26 cenários externos. A base anterior passava em 14.

| Medida | A sem Baliza | B com Baliza portátil |
| --- | ---: | ---: |
| Cenários externos em `settlePayments` | 26/26 | 26/26 |
| Testes próprios com `node:test` e `tsx` | 5/5 | 5/5 |
| Checagem de tipos independente | Passou | Passou |
| Arquivos de produção alterados | 3 | 3 |
| Arquivos novos de teste | 1 | 1 |
| Linhas de produção acrescentadas / retiradas¹ | 34 / 43 | 51 / 52 |
| Lotes de edição registrados | 2 | 1 |
| Tempo de `start` até `finish` | 119,55 s | 105,80 s |

¹ Contagem de `git diff --ignore-space-at-eol --stat`. Nas duas cópias houve também conversão de finais de linha. Os novos testes estão fora da contagem de produção.

### Protocolo

Usei dois agentes independentes GPT-6.1-Terra em `xhigh`, sem o histórico do preparo. Cada um recebeu um repositório local com a mesma árvore Git inicial e o mesmo enunciado. O isolamento foi por diretório e instruções. Não houve isolamento por máquina virtual. As cópias incluíram o código, a documentação e os contratos preexistentes do Sema. Os 109 arquivos copiados foram conferidos por SHA-256. O `.env` e o banco da origem ficaram de fora. Cada ambiente recebeu segredo local fictício e dependências do mesmo lockfile. Ambos passaram no `typecheck` inicial.

Os 26 casos foram definidos e executados contra a base antes do início da rodada. Incluíram Pix, cartões, crédito, dinheiro, combinações, valores exatos, falta ou excesso de um centavo, zero, arredondamentos e os dois destinos do troco. Após a entrega repeti os casos, a tipagem e os testes novos em cada diretório. Não houve navegação no navegador, integração com banco ou execução do servidor.

### O que a Baliza acrescentou

A consulta `impact src/lib/payment-settlement.ts --symbol settlePayments` da cópia B encontrou os três consumidores corretos. A venda no balcão aparecia em `pos-actions.ts:69`. O fechamento e a quitação de comanda apareciam em `tab-actions.ts:178` e `tab-actions.ts:270`. Cada consumidor veio acompanhado da referência à tarefa correspondente nos contratos. Na base inicial, `scan` encontrou 18 páginas e 15 vínculos de tarefas em sete arquivos `.sema`. O conjunto em `src` tinha 65 arquivos TS e TSX e 7.654 linhas.

O lançador da cópia B pediu uma consulta pertinente e simulou eventos dos ganchos reais. O agente fez duas tentativas de consulta. A primeira falhou porque `--portable` veio depois de `impact`. A segunda funcionou. A CLI da prévia foi ajustada depois da rodada e a primeira sintaxe foi validada novamente. O gancho de edição não emitiu aviso. No encerramento, a Baliza informou que a verificação era parcial e que não tinha evidência própria dos testes realizados pelo lançador. Testei também o comando explícito da prévia separadamente após a entrega.

A cópia B terminou 13,75 segundos antes nesta rodada. A amostra é um único par e o tempo inclui esperas e execução concorrente. O resultado sustenta a capacidade de localizar referências pertinentes. Ele não permite atribuir ganho de produtividade à ferramenta.

## Versão 0.7.0

Os 161 testes passaram no Windows com Python 3.12.10. A execução de `python -B -m unittest discover -s tests -v` levou 200,178 segundos. O ensaio inclui consultas repetidas e entre sessões, mudanças de linha, argumentos literais na posição errada, correção de um índice incompleto, avisos novos enquanto há outro pendente e checagem final independente.

### Reprodução do Amigo Pet

Em duas cópias Git descartáveis da mesma base, reapliquei os três arquivos alterados por cada solução. Os dois projetos passaram em `check --all --require-boundaries`. A avaliação usou as implementações já prontas de Lume e Jade. Ela mede o comportamento da ferramenta sobre essas mudanças. Para medir efeito na produtividade dos agentes seria preciso um novo ensaio de desenvolvimento.

Na consulta `explain tests/test_warehouse.py --symbol ShippingPolicy`, a 0.6.0 do ZIP mostrou os mapas de 18 módulos. A 0.7.0 selecionou `core`, `stockbook`, `allocations` e `warehouse`. Manteve as decisões sobre reserva e rotação da auditoria nas linhas 32 e 44 e os casos de bloqueio e integridade nas linhas 52 e 59. A saída passou de 5.985 para 354 bytes UTF-8 com quebras LF, excluída a quebra final em ambas, uma redução de 94,1%. A repetição na mesma sessão devolveu zero bytes. O JSON preservou os 18 mapas.

| Sinal observado | Lume | Jade |
| --- | --- | --- |
| Primeira edição | Silêncio | Um aviso na linha 85 de `core/transfers.py` |
| Repetição da edição | Silêncio | Silêncio |
| `impact core/transfers.py --limit 10` | 7 testes, 2 decisões | 5 testes, 2 decisões |
| `health --changed` | 1 consulta em laço | 1 consulta em laço e 1 busca individual em coleção |
| `health --tests --changed` | Nenhum candidato | 1 cenário para conferir |

Jade montava uma coleção para localizar um documento. O aviso apontou o filtro `document_id` aceito por `stockbook.entries` em `stockbook/journal.py:20`. Lume já usava o filtro. A pista de teste em Jade indicou a recusa após alterar `lots.expiry`, com um exemplo em `tests/test_core.py:45`. As referências estáticas não medem cobertura nem tempo de banco.

### Gancho de edição

Uma execução de `python -B -m experiments.scale --hooks` mediu o processo `PostToolUse` e o verificador, sem o cliente de IA. Em cada tamanho, quatro edições saudáveis modificaram um dígito do mesmo arquivo. As 16 chamadas voltaram sem orientações e o índice refletiu o conteúdo de cada edição.

| Linhas Python | Primeira edição | Três edições seguintes | Mediana com índice |
| --- | ---: | ---: | ---: |
| 1 mil | 0,718 s | 0,618 / 0,640 / 0,613 s | 0,618 s |
| 10 mil | 1,572 s | 0,628 / 0,655 / 0,668 s | 0,655 s |
| 50 mil | 4,299 s | 0,668 / 0,788 / 0,719 s | 0,719 s |
| 150 mil | 11,440 s | 0,780 / 0,784 / 0,794 s | 0,784 s |

### Índice e checagem independente

Em uma execução separada de `python -B -m experiments.scale`, a fase com índice reaproveitou todos os arquivos estáveis. A tabela inclui inicialização do processo verificador, Git, leitura e análise. O primeiro carregamento ainda concentra o maior custo.

| Linhas Python | Primeira indexação | Edição seguinte | Check independente | Arquivos reaproveitados |
| --- | ---: | ---: | ---: | ---: |
| 1 mil | 0,602 s | 0,559 s | 0,474 s | 11 de 12 |
| 10 mil | 1,377 s | 0,833 s | 1,081 s | 27 de 28 |
| 50 mil | 5,087 s | 0,753 s | 2,904 s | 107 de 108 |
| 150 mil | 13,176 s | 0,613 s | 6,627 s | 307 de 308 |

As cargas são sintéticas, com quatro módulos, quatro testes e um arquivo alterado. Houve sobreposição parcial com a suíte geral. A 0.7.0 usa `-S` para evitar carregar pacotes do ambiente nos ganchos. Uma comparação direta com os números de 0.6.0 também inclui essa mudança no lançamento do Python. Tempos dependem do ambiente e do perfil do projeto. Veja o [procedimento de medição](experiments/README.md).

### Instalação

Uma cópia isolada do exemplo recebeu o runtime do ZIP 0.6.0. A 0.7.0 reconheceu a instalação anterior e sua prévia de remoção. Após a reinstalação, o diagnóstico confirmou a nova versão sem arquivos alterados ou ganchos divergentes. O runtime instalado processou `impact`, `health --tests --changed`, `explain` e `check`.

## Versão 0.6.0

Os 122 testes passaram no Windows com Python 3.12.10. A execução de `python -B -m unittest discover -s tests -v` levou 252,759 segundos. A suíte cobre reaproveitamento e invalidação do índice, silêncio ao corrigir ou repetir um aviso, evidência de testes no encerramento e adaptadores com eventos simulados.

### Reprodução da transferência de estoque

Reapliquei as duas soluções do ensaio anterior em cópias descartáveis da mesma base, com 31 alternativas e 27 ramos locais em `perform`. Simulei dois eventos de edição por solução na mesma sessão com `BALIZA_CONCENTRATION=1` e conferi a checagem arquitetural completa. Os resultados abaixo medem o comportamento do verificador sobre o código pronto.

| Solução | Alternativas | Ramos locais | Primeira edição | Repetição | Erros de arquitetura |
| --- | ---: | ---: | --- | --- | ---: |
| Rio | 33 | 29 | Um aviso de concentração | Silêncio | 0 |
| Vale | 33 | 27 | Silêncio | Silêncio | 0 |

Em ambas as versões, `explain core/operations.py --symbol transfer_stock` apontou primeiro a operação `lot` e a validação que impede serviços de terem estoque. A referência apareceu na linha 286 em Rio e na 311 em Vale. Em Vale, consultar a linha 313, que delega para a função, trouxe a mesma verificação. A Baliza encontrou um único exemplo forte dessa proteção e manteve a sugestão fora do gancho automático. Na base original, o cancelamento continuou apontando a operação de internação na linha 234 e o teste indireto na linha 59.

As duas implementações já existiam. Esta reprodução não mede se um agente teria percebido ou corrigido uma omissão com a 0.6.0.

### Escala do índice local

A tabela registra uma execução de `python -B -m experiments.scale` no Windows, com Python 3.12.10, enquanto a suíte geral também estava em execução. Cada tamanho usa quatro módulos e quatro testes fictícios. Uma segunda edição muda um dígito em um arquivo, mantendo o mesmo tamanho. As fases incluem processo Python, leitura, Git e análise. O check independente dispensa o banco.

| Linhas Python | Primeira edição com indexação | Edição seguinte | Check independente | Arquivos reaproveitados |
| --- | ---: | ---: | ---: | ---: |
| 1 mil | 1,268 s | 1,389 s | 1,240 s | 11 de 12 |
| 10 mil | 2,686 s | 1,873 s | 1,578 s | 27 de 28 |
| 50 mil | 5,076 s | 1,750 s | 3,552 s | 107 de 108 |
| 150 mil | 14,404 s | 1,726 s | 8,318 s | 307 de 308 |

Nas duas cargas menores, a edição com índice levou mais tempo que o check independente. Nas maiores, o reaproveitamento reduziu o tempo. A primeira indexação de 150 mil linhas e o check independente excederam o limite anterior de 8 segundos. A versão 0.6.0 permite até 30 segundos para a verificação nos ganchos. A primeira leitura ainda pode ser cara. A carga sintética não inclui o tempo de execução de testes, o cliente de IA ou a integração completa dos ganchos. Veja o [procedimento](experiments/README.md).

### Instalação

Uma cópia descartável do exemplo recebeu a instalação do ZIP 0.5.0. O `doctor` da 0.6.0 reconheceu os arquivos e os ganchos antigos. Após remoção e reinstalação, o `doctor` registrou a 0.6.0 sem divergências. O runtime instalado processou `health`, `explain` e `check` e criou o índice local.

## Versão 0.5.0

Os 92 testes passaram em uma execução completa no Windows com Python 3.12.10. O comando usado foi `python -B -m unittest discover -s tests -v`, com os diretórios temporários da sessão dentro de `build`.

O comparativo com a 0.4.2 usou três tarefas sintéticas em cópias descartáveis. Para cada recurso, duas condições e duas repetições por tarefa deram 12 execuções. Os dois ensaios somaram 24 execuções. As alterações foram fixadas antes de rodar as versões.

| Sinal observado | Controle 0.4.2 | Piloto 0.5.0 |
| --- | --- | --- |
| Referência ao teste indireto no cancelamento | 0 de 2 | 2 de 2 |
| Aviso de concentração ao acrescentar a venda | 0 de 2 | 2 de 2 |
| Aviso de concentração ao alterar só a mensagem | 0 de 2 | 0 de 2 |

Os testes de aceitação externos aos três casos passaram nas duas versões. Não houve regressões no comportamento de controle ou alterações fora do escopo nos 24 casos. Os patches eram idênticos por tarefa. O ensaio confirma os sinais das ferramentas e não permite atribuir uma decisão melhor ou redução de tempo a uma IA. O aviso de concentração permanece experimental. O [roteiro de reprodução](experiments/README.md) inclui a ordem das condições e a separação entre as métricas.

Também foi feita uma consulta estática ao Amigo Pet. Com linha 297 ou símbolo `cancel_sale`, a análise encontrou a entrada pública `core.execute`, o trecho de reposição de estoque, a operação de internação na linha 234 e dois testes candidatos. O teste da linha 59 tem vínculo indireto. A análise completa encontrou uma função com 31 alternativas e 27 ramos com mais de uma instrução. A evidência de testes já existente foi consultada sem executar a aplicação.

No ensaio sintético de SQLite, a chave composta recusou tanto a referência inexistente quanto a de outra empresa. Na suíte sintética de faturamento, o unittest coletou um teste e deixou passar a regressão incluída no segundo. O pytest coletou dois e detectou a regressão. A cópia do Pet Vida não estava disponível, portanto o ensaio não mede a compatibilidade daquele projeto.

No Windows, um projeto descartável passou da instalação local 0.4.2 para 0.5.0 com remoção e reinstalação. A evidência permaneceu válida enquanto os arquivos avaliados estavam intactos. O runtime instalado aceitou `explain --symbol`, a prévia de criação de módulo e a aplicação da prévia. Os testes de hooks usaram eventos simulados.

## Histórico das primeiras versões

- 17 testes da primeira versão: baseline e caracterização, aviso aos 700, teto inclusive 1.000, 1.001 bloqueia, legado com refatoração que mantém o comportamento, exceções exatas, símbolos e caminhos, nomes genéricos, ciclo em arquivos de 400 linhas, dependência e acesso privado, cabeçalho regenerado, retorno do adaptador Codex e controle.
- O teste de controle aplica exatamente o mesmo diff. Sem checagem, os testes da função passam; com checagem, o import interno é apontado. Não confundir com um teste de qualidade da IA.
- A tentativa com duas cópias limpas e o mesmo modelo no Codex CLI foi interrompida antes de começar: o cliente não inicializou neste ambiente porque o sistema de arquivos exigido por ele está somente leitura. A cópia com hook também foi sinalizada como projeto não confiável. Não foi habilitada confiança e nenhuma das cópias foi editada pela execução. Harness e OpenCode não executados.
- Nenhum repositório real, hook global ou configuração de usuário foi alterado. Não publicado.

O piloto hoje cobre Python com pacotes na raiz. Precisa de outro resolvedor antes de adotar estrutura `src/` sem o prefixo no import, resolução dinâmica não coberta pelo piloto, TypeScript ou PHP. O comparativo de agentes permanece uma próxima etapa em ambiente com os três agentes disponíveis e hooks do projeto aprovados.


## Revisão da CLI

- 24 testes no total. Os 7 novos testes verificam os controles estático/dinâmico público e privado, reexportação, caminho relativo, symlink e equivalência dos códigos de saída texto/JSON, além de `explain`, versão e SHA-256 do manifesto. As formas dinâmicas são analisadas como dados, não executadas.
- `python3 -m baliza --root example check --all --format text` é a entrada humana; CI e hook usam a mesma checagem com JSON. Nenhum hook foi instalado e nenhum gate foi adotado em produção.
- Não houve nova rodada de agentes reais. Resultado mede o checador, não o comportamento nem o tempo de um agente.

## Versão 0.3.0: instalação local e eventos

- 32 testes de CLI e integração: 24 da revisão anterior e 8 adicionais. Confirmam instalação e remoção local, não duplicação, preservação de outros hooks, recusa de alterações em configuração ambígua, caminho Windows codificado, geração do exemplo, eventos que passam/barram a conclusão e pontes com Harness/OpenCode em hosts simulados.
- A inspeção de instalação verifica arquivos e configuração; não lê nem modifica estado de confiança. O teste com processo real do Codex da nuvem parou antes de começar a sessão (filesystem somente leitura e projeto não confiável). Não faltou silenciosamente uma aprovação: não concedemos confiança. Validação no Codex nativo do Windows ainda pendente.
- A ideia dos vínculos vem do Sema. A distribuição opt-in, pacote local e separação do adaptador seguem a ideia do Retoma. Nenhum dos projetos originais foi alterado ou é dependência deste piloto.
