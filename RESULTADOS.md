# Estado do piloto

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
