# Testar o piloto no Codex para Windows

## Projetos multilíngues

A partir da pasta da Baliza, confira `python -B -m baliza --version`. A versão esperada é `1.0.6`. A [integração conduzida pelo agente](README.md#protocolo-de-integração-para-agentes) começa em `preference` e funciona sem Git. A instalação dos ganchos do Codex exige um repositório Git independente com um commit inicial.

```powershell
$projeto = 'C:\caminho\do\projeto'
python -B -m baliza --root $projeto scan --limit 8
python -B -m baliza --root $projeto --portable install --dry-run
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

Confira a versão `1.0.6` em `doctor`. O procedimento reconhece instalações da 0.6.0, 0.7.0, das três prévias da 0.8.0, da 0.9.0, da 1.0.0, da 1.0.1, da 1.0.2, da 1.0.3, da 1.0.4 e da 1.0.5. A ativação e a confiança dos hooks continuam sob controle do cliente. Para o experimento de concentração em Python, defina `$env:BALIZA_CONCENTRATION='1'` na sessão que iniciar o cliente. A CLI oferece o aviso diretamente com `check --concentration`.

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
