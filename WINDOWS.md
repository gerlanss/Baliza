# Testar o piloto no Codex para Windows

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
