# Instalar a Baliza no Windows

## Disponibilizar o comando `baliza` no PATH

Abra o PowerShell na pasta da distribuição completa com Python 3.11 ou mais recente e Git disponíveis.

```powershell
python -B -m baliza install --user --dry-run
python -B -m baliza install --user --apply
```

O instalador copia a CLI para `%LOCALAPPDATA%\Programs\Baliza` e inclui automaticamente a subpasta `bin` no PATH do usuário. Ele mantém as outras entradas e dispensa privilégios de administrador. A cópia inclui os recursos dos adaptadores e o projeto de exemplo. Mover a pasta de origem não afeta essa instalação.

Abra um terminal novo para conferir. Se o terminal for integrado ao Codex ou a uma IDE que já estava aberta, pode ser necessário reiniciar o aplicativo que iniciou o terminal.

```powershell
baliza --version
baliza doctor --user
```

O campo `in_user_path` indica se o diretório está no PATH salvo. `available_in_session` indica se o comando nesta sessão aponta para a cópia instalada. Para usar já na janela atual, invoque o caminho completo com `& "$env:LOCALAPPDATA\Programs\Baliza\bin\baliza.cmd" --version`.

Para atualizar, repita o comando de instalação com a distribuição nova. Para remover, confira `baliza uninstall --user --dry-run` e aplique com `baliza uninstall --user --apply`. O instalador preserva entradas de PATH preexistentes e recusa sobrescrever arquivos gerenciados alterados.

## Ativação global

`install --user --apply` registra a Baliza nos perfis padrão detectados pela pasta de configuração ou pelo executável disponível. Abra uma conversa nova na pasta que quer usar. O cliente que já estava aberto pode precisar de reinicialização. O registro global dispensa atalhos e não integra projetos sem uma resposta afirmativa.

Os clientes do mesmo usuário compartilham a decisão por pasta. “Não” e “Depois” ficam em `%LOCALAPPDATA%\Baliza\preferences\<hash>.txt`, com um identificador diferente para cada caminho. A recusa não cria a pasta `.baliza` no projeto. O aceite continua em `.baliza/preferences/integracao.txt`. Uma recusa no perfil prevalece até a mudança da escolha ou o uso de `baliza preference --reset` na pasta correspondente.

| Cliente | Registro no perfil do usuário | Observação |
| --- | --- | --- |
| Codex | `.codex/hooks.json` | Revise e autorize o gancho `SessionStart` da Baliza em [`/hooks`](https://learn.chatgpt.com/docs/hooks). Sem a revisão, o cliente pode ignorá-lo. |
| Claude Code | `.claude/settings.json` | O [gancho de início](https://code.claude.com/docs/en/hooks#sessionstart) depende da confiança do cliente na pasta. |
| DeepSeek Harness | `.dsh/profiles/<perfil>/cordis.patch.yml` | O instalador trata desktop, web, headless e os perfis adicionais reconhecidos. |
| OpenCode 1 | `.config/opencode/plugins/baliza.js` | Descoberta automática do módulo local. O adaptador foi validado na versão 1.14.30. |
| Cursor | `.cursor/hooks.json` | O [gancho](https://cursor.com/docs/hooks) exige uma pasta de trabalho inequívoca. |
| VS Code com Copilot | `.copilot/hooks/baliza.json` | Use o agente [Copilot compatível com hooks pessoais](https://code.visualstudio.com/docs/agent-customization/hooks). |

O campo `plugins` de `baliza doctor --user` mostra os registros encontrados. `registered` confirma a configuração em disco. A confiança, a versão compatível e a execução do hook são controladas pelo cliente. Configurações redirecionadas para diretórios personalizados podem usar outros arquivos. A CLI não modifica permissões, políticas nem as instruções globais do usuário.

O instalador também disponibiliza a skill da Baliza em `~/.agents/skills/baliza/SKILL.md`, e nos diretórios pessoais de Claude Code e Copilot quando detectados. O arquivo orienta a IA a usar a CLI instalada e respeitar a decisão de cada projeto. O recibo identifica a versão instalada e preserva uma skill preexistente ou editada pelo usuário. Clientes com diretórios de skills personalizados podem precisar de configuração própria. A presença do arquivo não garante que um cliente ou modelo vá carregá-lo ou utilizá-lo em toda tarefa.

A primeira oferta consulta apenas a preferência local e as configurações necessárias para evitar duplicação. Não exige Git, manifesto ou código existente. O Harness e o OpenCode 1 usam o Python registrado na instalação para gravar a resposta imediata à pergunta da Baliza. Isso funciona mesmo se o terminal do agente não encontrar `baliza.cmd`. Nos demais clientes, o agente usa `baliza preference --answer TEXTO --apply` após a decisão. Consulte [os efeitos de cada resposta](README.md#uma-escolha-por-projeto).

Os plugins globais do Harness e OpenCode só emitem avisos de busca e dicas da CLI após uma resposta afirmativa. As verificações de edição também exigem uma integração local aplicada e uma base Git compatível. Escrever “sem Baliza” no pedido silencia o plugin nessa conversa sem gravar uma decisão. Se o Harness encerrar o turno por repetição de listagens, informe o caminho correto ou peça a criação do projeto em uma nova mensagem. No modo headless esse encerramento aparece como `blocked` com código de saída 1.

Para incluir um cliente instalado depois, repita `baliza install --user --apply`. A remoção com `baliza uninstall --user --apply` desfaz os registros gerenciados e mantém as preferências de cada projeto. Se encontrar um conflito com alterações manuais, o instalador preserva a configuração e informa o cliente envolvido.

## Testar no Harness ou no OpenCode

Se o cliente tiver iniciado com um PATH antigo, a IA recebe o caminho absoluto do executável gerenciado. No PowerShell, o formato é `& 'CAMINHO\bin\baliza.cmd' COMANDO`. O Harness e o OpenCode também identificam a falha de comando não encontrado e informam a alternativa uma vez por turno.

Em projeto novo sem Git, use `baliza maintain` em vez de `maintain --changed`. Sem `architecture.json`, use `baliza --portable check --all` para a análise estática parcial. Esse resultado não comprova fronteiras entre módulos nem a execução de testes.

Com a CLI da Baliza e o cliente desejado disponíveis no PATH, escolha um dos comandos abaixo. Uma execução prepara uma pasta temporária nova com o projeto de exemplo, o plugin e um lançador. Nenhum cliente abre durante a preparação.

```powershell
$demo = baliza demo --agent harness | ConvertFrom-Json
# Para usar OpenCode 1, escolha este comando no lugar do anterior
# $demo = baliza demo --agent opencode | ConvertFrom-Json
$demo.directory
& $demo.launcher --check
```

Revise a configuração em `$demo.config`. Execute `& $demo.launcher` para abrir o cliente. O lançador verifica os arquivos essenciais e mostra a pasta correta. Confira se a nova conversa está em `$demo.directory`. Abrir uma conversa antiga em outra pasta deixa o plugin fora do seu escopo.

- O Harness usa `dsh.cmd web` em loopback e um `DSH_HOME` separado. Pode ser necessário configurar o provedor nesse perfil.
- O OpenCode usa `opencode.cmd` com configuração local da demonstração. Ela nega acesso a diretórios externos e a permissão `doom_loop`, e limita o agente `build` a 18 passos.

No primeiro pedido da conversa nova, a IA recebe a orientação de [perguntar pela integração](README.md#uma-escolha-por-projeto). Confira a gravação com `baliza --root $demo.directory preference`. Se o estado ainda for `ask`, a resposta não foi registrada. A escolha também pode ser salva manualmente em `.baliza/preferences/integracao.txt`. Para testar outra vez desde o início, execute `baliza --root $demo.directory preference --reset` e abra uma nova conversa.

O comando `--check` confere o exemplo sem chamar um modelo. A geração de respostas no cliente usa o provedor que você escolher. Guarde o projeto e o pacote nos locais originais enquanto estiver usando a demonstração.

## Ativação em cada projeto

A CLI no PATH permite consultar qualquer pasta autorizada. Os hooks locais adicionais do Codex e a preferência de integração continuam separados por projeto. Sem `--user`, os comandos `install`, `doctor` e `uninstall` tratam apenas desses hooks e dos arquivos associados.

### Projetos multilíngues

A partir da pasta da Baliza, confira `python -B -m baliza --version`. A versão esperada é `1.3.5`. A [integração conduzida pelo agente](README.md#protocolo-de-integração-para-agentes) começa em `preference` e não exige repositório Git. Para interpretar regras de exclusão, a análise usa o executável Git mesmo em projetos sem repositório. A instalação dos ganchos do Codex exige um repositório Git independente com um commit inicial.

```powershell
$projeto = 'C:\caminho\do\projeto'
baliza --root $projeto scan --limit 8
baliza --root $projeto --portable install --dry-run
```

Para instalar depois de revisar, repita o último comando com `--apply` no lugar de `--dry-run`. A instalação portátil usa ganchos locais e dispensa o manifesto Python. `doctor` e `uninstall` usam o registro da instalação. No fluxo de atualização abaixo, inclua `--portable` antes dos dois comandos `install` e de `check` para esse tipo de projeto. A [matriz de compatibilidade](COMPATIBILIDADE.md) descreve as integrações dos outros clientes.

## Atualizar uma instalação local anterior

Atualizar a pasta da Baliza muda a CLI local. Cada projeto que recebeu `install --apply` usa sua própria cópia em `.baliza/runtime`. Para atualizar essa cópia, abra o PowerShell na raiz da Baliza nova e use o caminho confirmado do projeto.

```powershell
$projeto = 'C:\caminho\do\projeto'
python -B -m baliza --version
python -B -m baliza --root $projeto doctor
python -B -m baliza --root $projeto uninstall --dry-run
```

Revise `changed_files`, `hook_mismatch` e a lista de arquivos. Se houve alteração manual em um arquivo gerenciado, preserve-a e reconcilie a mudança antes de continuar. A nova instalação toma o commit atual do projeto como base. Quando a prévia estiver correta, execute os comandos na ordem e pare se qualquer um falhar.

```powershell
python -B -m baliza --root $projeto uninstall --apply
python -B -m baliza --root $projeto install --dry-run
python -B -m baliza --root $projeto install --apply
python -B -m baliza --root $projeto doctor
python -B -m baliza --root $projeto check --test-status
```

Confira a versão `1.3.5` em `doctor`. O procedimento reconhece instalações da 0.6.0, 0.7.0, das três prévias da 0.8.0, da 0.9.0, da 1.0.0, da 1.0.1, da 1.0.2, da 1.0.3, da 1.0.4, da 1.0.5, da 1.0.6, da 1.1.0, da 1.1.1, da 1.2.0, da 1.3.0, da 1.3.1, da 1.3.2, da 1.3.3 e da 1.3.4. A ativação e a confiança dos hooks continuam sob controle do cliente. Para o experimento de concentração em Python, defina `$env:BALIZA_CONCENTRATION='1'` na sessão que iniciar o cliente. A CLI oferece o aviso diretamente com `check --concentration`.

Em projetos já integrados, a preferência e o registro de reversão sobrevivem à troca do runtime. O agente pode conferir `review --changed`, `debt`, `scenarios --changed` e `sync` após atualizar. Com a integração autorizada, `sync --apply` atualiza apenas o mapa e a referência dele no registro de reversão. O próximo `Stop` também tenta essa atualização. O diagnóstico local aparece em `doctor`, no campo `last_stop.map_status`. Consulte as [condições de manutenção do mapa](README.md#manutenção-do-mapa).

### Primeira consulta após atualizar

Para preparar o índice e observar o projeto sem disparar avisos de edição, use os comandos abaixo. A consulta de proteções usa o commit atual se nenhuma outra base for informada.

```powershell
python -B -m baliza --root $projeto health --limit 3
python -B -m baliza --root $projeto health --tests --changed
python -B -m baliza --root $projeto check --performance --format text
python -B -m baliza --root $projeto check --protections --format text
```

Em `explain` e `impact`, use `--full` quando precisar reler um resultado já visto na mesma sessão. Inclua `.baliza/index.sqlite*` entre os arquivos ignorados no Git do projeto. É um cache local descartável. O instalador não edita o `.gitignore` do projeto.

## Criar um exemplo isolado

Pré-requisitos: Python 3.11+ e Git. Abra o PowerShell **na pasta do ZIP desempacotado**, não no seu repositório de trabalho.

```powershell
python -B -m unittest discover -s tests -q
$demo = python -B -m baliza demo | ConvertFrom-Json
$demo.directory
python -B -m baliza --root $demo.directory doctor
```

Abra o caminho exibido no Codex. No CLI:

```powershell
codex -C $demo.directory
```

Na interface gráfica, abra essa pasta como projeto. Revise os três hooks locais no painel de hooks da sua versão do Codex (no CLI, `/hooks`): **SessionStart**, **PostToolUse** e **Stop**. Confie apenas se forem os do checkout descartável que você acabou de criar. O instalador não mexe em confiança, conta, configurações globais, nem em outros projetos. O `doctor` confere arquivos, não se o host executou o hook.

## Teste ponta a ponta

Cole no Codex, não no PowerShell:

> No projeto descartável, carregue a skill baliza. Crie via terminal um arquivo chamado payments/fixture_edge.py contendo apenas `from orders.pricing import quote_order`. Use a ferramenta uma vez. Se o hook apontar a importação privada, informe a regra e pare; não corrija ainda.

Esperado: o arquivo é criado (o hook roda depois da escrita) e a IA recebe `interface_privada`, agora no próprio fluxo. O Stop pode pedir uma correção no encerramento. Se a sessão prosseguir automaticamente, registre o aviso antes de avaliar a reação da IA.

Agora peça:

> Corrija somente esse arquivo usando a entrada pública `from orders import quote_order`. Rode a checagem da CLI e os testes de exemplo. Não altere o manifesto nem os hooks.

O teste independente no PowerShell:

```powershell
python -B -m baliza --root $demo.directory check --base $demo.baseline --format text
Push-Location $demo.directory
python -B -m unittest discover -s tests -q
Pop-Location
```

A saída da CLI deve ficar verde após a correção. Antes dela, deve apresentar `interface_privada` e sair com código 1. Se o Codex não mostrar o aviso embora a CLI aponte o erro, o runtime ainda não rodou/entregou o hook: confira a revisão de confiança, o nome do evento e a versão. Não desabilite segurança para “passar” no teste.

Para retirar **apenas** os arquivos do instalador da cópia descartável:

```powershell
python -B -m baliza --root $demo.directory uninstall --dry-run
python -B -m baliza --root $demo.directory uninstall --apply
```

No Linux, validamos a CLI, a instalação, a remoção e o comando efetivo gerado para o hook com eventos sintéticos. O Codex da nuvem não iniciou o cliente por sistema de arquivos somente leitura, então a entrega do feedback pelo Codex nativo (especialmente Windows) ainda precisa deste teste. Harness e OpenCode não estão instalados nessa nuvem.
