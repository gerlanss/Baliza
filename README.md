# Baliza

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

### Pacotes preliminares para outros runtimes

`bundle --agent harness --output PASTA_NOVA` e `bundle --agent opencode --output PASTA_NOVA` empacotam a mesma CLI com um adaptador isolado e uma skill. Informe `--root PROJETO_DE_TESTE` antes de `bundle`. A pasta de saída fica fora do checkout. Ambos ficam **inativos**; a geração não altera perfis e não instala npm packages. Gere-os no computador em que vai testar, pois guardam o caminho do projeto e do Python.

- **Harness:** o pacote local tem a mesma estrutura de distribuição do Retoma, começa desativado e só considera a pasta preparada. Em perfil descartável, carregue a pasta com **Plugins → Add plugin**, revise o código local e habilite a entrada `baliza-harness` apenas nesse perfil. O adaptador adiciona aviso ao passo seguinte quando o host oferece esse evento. A skill vem junto para leitura; sua descoberta automática no Harness ainda não foi verificada.
- **OpenCode 1:** o pacote contém uma extensão `tool.execute.after` para edição/terminal. Em um checkout descartável, carregue o módulo pelo mecanismo de plugin local da versão instalada. Se for usar descoberta de arquivo local em OpenCode 1, mantenha o pacote gerado fora do checkout e crie `.opencode/plugin/baliza.mjs` reexportando `Baliza` a partir da URI absoluta `file:///…/index.mjs` do seu pacote, e instale a skill separadamente em `.opencode/skills/baliza/SKILL.md`. Não use em OpenCode 2: os contratos de plugin são diferentes. [Documentação de migração do OpenCode](https://opencode.ai/docs/build/plugins/migrate-v1/).

Ambos foram exercitados com eventos simulados de host e a CLI real. Não alegamos ativação ou entrega real dentro desses clientes. A interface pronta para o primeiro teste guiado é a do Codex.
