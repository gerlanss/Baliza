# Avaliação da Baliza

Os experimentos usam dados fictícios. Ficam fora do runtime instalado nos projetos. Execute a partir da raiz do código-fonte da Baliza.

## Medir o índice local

```powershell
python -B -m experiments.scale
python -B -m experiments.scale --hooks
python -B -m experiments.scale --repeat 3
```

O ensaio cria projetos descartáveis em `build` com 1 mil, 10 mil, 50 mil e 150 mil linhas Python. Para cada tamanho, mede uma primeira edição sem banco, a edição seguinte do mesmo arquivo e uma checagem independente. Valida a quantidade de arquivos reaproveitados e falha se houver achados inesperados. Cada fase inclui um processo Python novo, Git e análise. A geração das fontes fica fora do cronômetro.

Na 0.7.0 as três fases usam `-I -B -S`, como o verificador dos ganchos. As duas fases com índice carregam os detalhes sob demanda. Os tempos incluem o ganho de inicialização por dispensar os pacotes do ambiente. Para comparar versões, leve em conta essa diferença.

Com `--hooks`, cada projeto recebe quatro edições consecutivas pela entrada padrão do `PostToolUse`. A saída separa a primeira edição, as três seguintes e a mediana dessas três. A medição inclui os dois processos Python. Ao fim de cada evento, fora do cronômetro, o ensaio exige saída vazia de orientações e confirma o hash do arquivo editado no índice.

O JSON informa tempos em milissegundos e compara cada fase ao limite anterior de 8 segundos. A versão corrente do limite está em `hook_timeout_ms`. Os números não incluem a integração completa com o cliente, testes funcionais ou uma IA.

## Comparar as duas versões

```powershell
python -B -m experiments.pilot --baseline CAMINHO_DO_ZIP_0.4.2 --feature explain
python -B -m experiments.pilot --baseline CAMINHO_DO_ZIP_0.4.2 --feature concentration
```

Cada comando emite um relatório JSON de 12 tentativas. O piloto exige o ZIP original com o SHA-256 `591eb96c376d044b4299a6780a1cb5bce0ea4b921b51d71f43b8860ce652da7c` para executar a versão de controle. A versão em avaliação vem desta árvore. O piloto cria um repositório descartável, parte da mesma cópia por tentativa e alterna a ordem das versões na segunda repetição. Cada comando de análise usa um processo novo.

| Tarefa | O que se verifica fora da solução |
| --- | --- |
| Cancelar internação | Preservar dose consumida e cobrança, corrigir uma vez o lançamento indevido e conferir saldo e histórico. |
| Adicionar venda | Verificar permissão, filial, débito de estoque, saldo, auditoria e reversão integral em caso de falha. |
| Mudar texto | Alterar só a mensagem, preservando regras, testes e manifesto. |

Em `explain`, o piloto compara o mapa da 0.4.2 com a consulta por linha antes de editar. Em `concentration`, compara o `check` após editar com o alerta habilitado apenas para a versão nova. A saída inclui verificações de aceitação, falhas no comportamento de controle, duração dos comandos e da aplicação do patch, comandos além do roteiro, achados duplicados na resposta e arquivos alterados fora do escopo. O teste de cinco edições repetidas fica em `tests/test_hook_feedback.py`.

As alterações são fixas. O piloto mede o que as duas CLIs devolvem para o mesmo código. Por construção, não mede produtividade de agentes, custo de raciocínio nem decisões tomadas após um aviso. O validador em `cases.py` só aceita as variantes conhecidas. Use os testes externos como especificação em ambiente isolado para avaliar soluções arbitrárias.

### Ensaio com agentes

Para medir o efeito sobre desenvolvimento, use as tarefas de `cases.TASKS` e a ordem de `pilot.schedule()`. Separe o controle, a consulta direcionada e o alerta. Mantenha o mesmo modelo, ferramentas, instrução, limite de tempo e número de rodadas. Abra uma sessão vazia por tentativa e não entregue as soluções ou os testes externos ao agente.

O avaliador deve receber identificadores aleatórios, sem versão nem condição. Registre o tempo até o aceite, comandos adicionais e mensagens repetidas fora da sessão. Revise quais avisos mudaram decisões úteis e conte alterações cosméticas em separado. Repita o ensaio em um segundo projeto antes de promover o aviso. Um caso isolado não determina um limite universal.

## Relações SQLite

```powershell
python -B -m experiments.sqlite_relations experiments/clinic.sql
```

O arquivo de exemplo demonstra uma referência sem chave estrangeira e outra que permite associar empresas diferentes. O ensaio só aceita um arquivo SQL relativo ao diretório atual com declarações simples de `CREATE TABLE`. Ele monta as tabelas em memória. Não abra o banco de produção nem passe uma migração completa. Os limites são 512 KiB e 2.048 separadores.

O relatório identifica candidatos por nome, afinidade da coluna e destino único, além de chaves que deixam de relacionar os dois `company_id`. Não avalia todas as formas de plural, triggers ou validações da aplicação. Confirme em dados descartáveis com uma referência inexistente e outra de empresa diferente. Os testes em `tests/test_sqlite_relations.py` demonstram as duas rejeições com uma chave composta.

## Descoberta de testes

```powershell
python -B -m experiments.pytest_trial
```

O ensaio opcional compara o `unittest` com o `pytest` disponível no interpretador isolado, com plugins externos desativados. Exercita uma suíte correta, uma regressão de isolamento e uma suíte vazia. Se o pytest estiver ausente, informa `indisponivel`. Não instala pacotes nem grava evidência nos projetos. O formato de `test_command` permanece o da 0.4.2.
