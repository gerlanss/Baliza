---
name: baliza
description: Consulte fronteiras, contratos e testes de um projeto Python com architecture.json antes de editar módulos, reorganizar legado ou corrigir um achado Baliza.
---

# Trabalhar com a arquitetura declarada

1. Antes de editar, identifique o módulo e a sua entrada pública com `explain <arquivo>`. Para um módulo novo, leia o manifesto e defina responsabilidade, entrada, dependências e testes antes de criar a implementação.
2. Use o contrato público para cruzar fronteiras. Não contorne um achado com carregamento por caminho, alias privado ou exceção ad hoc. Se a dependência nova for necessária, explique por que e atualize contrato e teste juntos.
3. Ao tocar legado acima do teto, primeiro caracterize o comportamento. Divida por responsabilidade, não em arquivos numerados. Use `headers --write` só quando a mudança de manifesto for intencional.
4. Rode `check --json` com a base da tarefa e os testes comportamentais. Saída 1 significa achados bloqueantes; saída 2 significa que a verificação não terminou corretamente. Um import indeterminado não prova uma violação: prefira uma forma explícita que o checador possa resolver. Nunca chame um teste não executado de aprovado. Se o projeto confiável já usa unittest, declare o comando em test_command e, quando a execução estiver autorizada, use baliza test --run para registrar a evidência do código atual. O Stop nunca executa testes por conta própria.

No projeto com instalação local, execute a CLI copiada em `.baliza/runtime` com a raiz do projeto em `--root`. O hook não executa o comando sugerido nem desfaz mudanças; corrija no código e verifique de novo.
