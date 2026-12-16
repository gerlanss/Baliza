---
name: baliza
description: Use a Baliza para integrar projetos com autorização, localizar código e testes, orientar manutenção e verificar organização em várias linguagens.
---

# Baliza

Use a CLI instalada `baliza` na raiz do projeto. Se ela não estiver no PATH do PowerShell no Windows, tente `& "$env:LOCALAPPDATA\Programs\Baliza\bin\baliza.cmd"`. Não procure o repositório-fonte da Baliza em outras pastas. Para uma instalação local do projeto, use a CLI em `.baliza/runtime` com a raiz correta.

## Escolha de integração

- Respeite uma instrução do usuário para trabalhar sem a Baliza. Se o plugin já tratou a escolha, não repita a pergunta.
- Caso precise da escolha, consulte uma vez `baliza preference`. Se o estado for `ask`, apresente a pergunta e aceite uma resposta livre. Aguarde a resposta do usuário. Para uma decisão inequívoca, registre o texto literal com `baliza preference --answer TEXTO --apply`, passando-o como argumento, sem executá-lo. Respostas condicionais ou ambíguas não devem ser registradas automaticamente.
- Se a resposta for `no`, `later` ou condicional, respeite-a e prossiga com a tarefa sem integrar. Não recrie arquivos da Baliza no projeto. Não interprete uma resposta ambígua como autorização.
- Com aceite inequívoco, a integração inicial pode criar o mapa. `baliza integrate --auto` fornece um plano. A aplicação de um plano e a execução de testes precisam estar autorizadas no escopo da tarefa. Siga os argumentos de `next` e verifique o resultado. Não sobrescreva documentos ou alterações existentes em conflito.

## Durante o trabalho

- Use a Baliza quando ajudar na tarefa, sem consultas repetitivas. `baliza scan` identifica tecnologias. `baliza impact ARQUIVO --symbol SIMBOLO` ajuda a encontrar relações e testes. `baliza review` examina organização. Escolha a consulta necessária e prossiga com a implementação.
- Respeite as exclusões do projeto. O inventário considera as regras do Git, mas isso não garante que um mapa seja adequado para compartilhar. Revise informações sensíveis e artefatos gerados por versões anteriores.
- Projetos de várias linguagens podem ser analisados sem manifesto Python. Quando precisar de `check` ou `health` sem `architecture.json`, use `baliza --portable`. A análise estática pode ser parcial e não comprova execução nem cobertura.
- Organize por responsabilidades, inclusive em pastas e subpastas quando fizer sentido para o projeto. `baliza organize` apresenta propostas. `organize --apply` pode mover grupos reconhecidos após verificações de imports e testes, com reversão quando a validação falhar. Revise o resultado e preserve alterações concorrentes. Não prometa que todos os frameworks ou vínculos dinâmicos serão reconhecidos.
- Documente decisões, regras e relações úteis à manutenção nos arquivos adequados. Atualize os comentários quando o código ou os caminhos mudarem. Evite comentários redundantes e referências que não tenham sido verificadas.
- Execute os testes adequados quando autorizado. Relate somente os testes executados e os resultados observados. Em projetos sem Git, não insista em opções `--changed` que exigem uma base Git. Em projetos Python com `architecture.json`, use também as verificações de contratos aplicáveis.
- Trate avisos como pistas, confira a evidência e corrija problemas reais. Não contorne contratos com imports privados ou atalhos. Preserve o silêncio quando não houver ação útil.
