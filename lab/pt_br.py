"""Brazilian Portuguese copy for the comparison cards and footage narration."""
import re


CHAPTERS = {
    "Field test": "Teste prático",
    "Method": "Método",
    "Example": "Exemplo",
    "First requests": "Primeiros envios",
    "Limits": "Limitações",
    "Browser": "Navegador",
    "Checks": "Verificações",
    "Recorded change": "Alteração registrada",
    "Developer tests": "Testes dos agentes",
    "Test sensitivity": "Detecção de falhas",
    "Static analysis": "Análise estática",
    "Structure": "Estrutura",
    "First release": "Primeira versão",
    "Final release": "Versão final",
    "Documentation": "Documentação",
    "Handoff": "Troca de agente",
    "First actions": "Primeiros passos",
    "Reading": "Leitura",
    "Evidence": "Resultados",
    "Complexity": "Complexidade",
    "Interaction cost": "Interações",
    "Model API": "API do modelo",
    "Timing": "Tempo",
    "Recorded usage": "Consumo registrado",
    "Breakdown": "Detalhamento",
    "Pricing": "Custos",
    "Images": "Imagens",
    "Findings": "Resultados",
    "End": "Encerramento",
}


# The English title identifies a card. Its Portuguese caption is also the voiceover.
CARDS = {
    "Can Baliza help build a clinic?": (
        "A Baliza ajuda a criar um sistema veterinário?",
        "Dois agentes independentes criam o Pawline, um sistema para clínicas veterinárias e pet shops. "
        "Ambos usam o mesmo modelo e recebem o mesmo pedido. Só o agente da direita usa a Baliza.",
    ),
    "One clock. Two clean starts.": (
        "Dois agentes partem do zero",
        "Os dois usam o GPT-6.1 Terra pela API, com raciocínio extra alto. O relógio começa após a preparação. "
        "As cenas são aceleradas. Um traço indica que a medida está indisponível.",
    ),
    "Follow the work": (
        "Acompanhe o trabalho",
        "Os dois lados usam o mesmo relógio.",
    ),
    "Test discovery changed in release one": (
        "Mudança na busca por testes",
        "Na primeira fase, o executor ignorou os testes na raiz do projeto à esquerda. "
        "Corrigimos os dois executores. À direita, o agente também tentou comandos indisponíveis. "
        "Essas tentativas entram no tempo e no custo.",
    ),
    "One option was unavailable": (
        "Uma opção estava indisponível",
        "A Baliza sugeriu consultar a manutenção de um arquivo, mas o laboratório recusou o comando. "
        "O agente da direita seguiu sem a resposta. O tempo e os tokens entram na conta.",
    ),
    "What the brief left open": (
        "O que os agentes puderam decidir?",
        "Cada agente escolheu a estrutura, os comentários e os testes. Uma falha no executor atrasou "
        "a gravação de dois arquivos à direita. Restauramos os trechos originais. As pausas desiguais afetam o tempo.",
    ),
    "Open the clinic": (
        "Abrir a clínica",
        "A primeira versão precisa de login, separação entre clínicas, cadastro de animais, agenda, "
        "estoque, pagamentos e relatórios. Veja onde cada agente coloca as regras de negócio.",
    ),
    "Expand the business": (
        "Expandir o negócio",
        "Agora entram transferências entre filiais, pagamentos divididos, comissões, pontos de fidelidade "
        "e assinaturas. Os dois sistemas conseguem evoluir sem perder dados?",
    ),
    "Change the rules": (
        "Mudar as regras",
        "O desconto muda o cálculo do pagamento, dos pontos e da comissão. O estorno precisa reverter "
        "os valores originais. A clínica também quer exportar as vendas.",
    ),
    "Hand off the code": (
        "Passar o código a outro agente",
        "Um novo agente assume cada projeto sem o histórico da conversa. A tarefa é criar alertas "
        "de estoque baixo, inclusive no limite exato, e atualizá-los a cada movimentação.",
    ),
    "The first working dashboards": (
        "Os primeiros painéis em funcionamento",
        "Estes são os painéis após o login de demonstração. Cada sistema tem seus próprios dados fictícios. "
        "O laboratório verifica a navegação e as larguras de tela separadamente das regras de negócio.",
    ),
    "Two approaches to checkout": (
        "Duas formas de fechar a venda",
        "Os dois sistemas precisam conciliar duas formas de pagamento na mesma venda. "
        "O laboratório também testa uma soma incorreta e um estorno.",
    ),
    "Revenue after a rule change": (
        "Receita após a mudança de regra",
        "Os relatórios precisam mostrar o valor da venda com desconto. O estorno deve descontar a quantia "
        "correta da receita, mesmo que o estoque tenha mudado desde a venda.",
    ),
    "When does an alert appear?": (
        "Quando o alerta aparece?",
        "Ao atingir o limite exato, o estoque já deve gerar um alerta. Um estorno pode tirar o produto da lista. "
        "A regra também vale quando se filtra por filial.",
    ),
    "What passed on submission?": (
        "O que passou na entrega?",
        "Comparamos a primeira e a última tentativa registrada. Se houve só uma, ela aparece nas duas linhas. "
        "Os testes no navegador usam tamanhos de tela de computador e celular.",
    ),
    "One reminder, two stock defects": (
        "Um aviso, duas falhas no estoque",
        "A Baliza apontou dois casos sem teste. Rodamos os testes de antes e depois do aviso sobre o mesmo código. "
        "As duas falhas passaram despercebidas antes da mudança. O novo teste detectou ambas.",
    ),
    "A review and the next save": (
        "A revisão e a gravação seguinte",
        "À direita, compare a maior pontuação de complexidade em Python no primeiro pedido de revisão "
        "e na gravação seguinte. Os agentes estão em momentos diferentes do trabalho.",
    ),
    "Who checked this release?": (
        "Quem verificou esta versão?",
        "O laboratório avaliou os dois sistemas de forma independente. Nenhuma entrega continha funções "
        "de teste em Python. Por isso, não sabemos quais falhas os testes dos agentes detectariam.",
    ),
    "Which defects did the tests catch?": (
        "Quais falhas os testes detectaram?",
        "Cada fração mostra quantas falhas os testes dos agentes detectaram entre as que o laboratório confirmou. "
        "Só entram casos em que os testes passaram antes da alteração.",
    ),
    "Why did the stock reminder stay silent?": (
        "Por que o aviso de estoque não apareceu?",
        "As duas suítes deixaram passar as falhas de estoque. À direita, uma função auxiliar lançava o erro. "
        "A Baliza só reconhecia o lançamento direto. Em uma análise separada, essa forma direta fez o aviso aparecer.",
    ),
    "Where did the code go?": (
        "Como o código foi distribuído?",
        "A quantidade de arquivos conta só parte da história. Compare o tamanho do maior arquivo, "
        "a função mais longa em Python e a maior pontuação de complexidade.",
    ),
    "How concentrated is the code?": (
        "Quanto código está no maior arquivo?",
        "Medimos a participação do maior arquivo em bytes. A contagem de linhas ignora as vazias. "
        "Essas medidas de tamanho excluem testes e documentação.",
    ),
    "Where are the source files?": (
        "Onde estão os arquivos de código?",
        "Contamos também as pastas que contêm outras pastas. As subpastas começam no segundo nível. "
        "O relatório agrupa os arquivos por pasta para mostrar quais responsabilidades mudaram juntas.",
    ),
    "What did the agents explain?": (
        "O que os agentes explicaram?",
        "Um resumo ajuda a localizar um módulo. Perto de uma transação, um comentário pode explicar por que "
        "várias gravações precisam ocorrer juntas. A contagem exclui testes e documentos separados.",
    ),
    "What happened before the first save?": (
        "O que veio antes da primeira gravação?",
        "O tempo conta desde a chegada do pedido. As leituras podem se repetir. Cada agente escolheu quando "
        "editar e rodar testes locais. As verificações independentes vieram depois.",
    ),
    "How much text did the tools return?": (
        "Quanto texto as ferramentas retornaram?",
        "A contagem inclui leituras repetidas e mensagens das ferramentas antes do corte de respostas longas. "
        "Exclui o pedido e os registros de testes. A API mede os tokens separadamente.",
    ),
    "Inside the Python functions": (
        "Por dentro das funções em Python",
        "A pontuação de complexidade mede pontos de decisão. Um valor alto indica uma função que merece revisão. "
        "A análise de importações só identifica dependências locais que consegue resolver sem executar o código.",
    ),
    "What changed in the handoff?": (
        "O que mudou na troca de agente?",
        "A comparação das duas últimas versões inclui linhas adicionadas e removidas. O teste do banco de dados "
        "abre os registros da primeira versão a cada atualização e estorna uma venda.",
    ),
    "How often did Baliza speak?": (
        "Quantas vezes a Baliza se manifestou?",
        "O agente pode pedir uma revisão. Contamos as respostas automáticas à parte. "
        "Verificações silenciosas ficam fora da contagem de interrupções.",
    ),
    "How did retries affect the clock?": (
        "Quanto tempo as novas tentativas levaram?",
        "O relógio continuou rodando. Repetir a contagem dos tokens de entrada não gera outra resposta. "
        "Só o consumo confirmado entra na comparação de custos.",
    ),
    "How many tokens did the API report?": (
        "Quantos tokens a API registrou?",
        "Contamos as respostas com consumo confirmado. O total soma os tokens de entrada e de saída. "
        "Um traço indica que a medida está indisponível.",
    ),
    "What do the totals include?": (
        "O que os totais incluem?",
        "A entrada inclui leituras e gravações em cache. A saída inclui o raciocínio. "
        "Somar esses itens outra vez contaria os mesmos tokens em dobro.",
    ),
    "Estimated cost in US dollars": (
        "Custo estimado em dólares americanos",
        "O laboratório aplica as tarifas da rodada a cada resposta confirmada. O custo básico de entrada "
        "exclui o cache. As estimativas ao vivo ficam fora da conta. A fatura pode variar.",
    ),
    "How many images did each agent generate?": (
        "Quantas imagens cada agente gerou?",
        "Os dois agentes podiam pedir imagens. O consumo e o custo delas já entram nos totais.",
    ),
    "One run, two implementations": (
        "Uma rodada, duas implementações",
        "Compare os resultados dos testes do sistema com a maior pontuação de complexidade e a participação "
        "do maior arquivo. O relatório separa as primeiras entregas, as correções e os resultados finais.",
    ),
    "What this run can tell us": (
        "O que esta rodada mostra?",
        "Uma única comparação não comprova ganho de produtividade em geral. A gravação completa e a reprodução "
        "interativa permitem rever cada momento no seu ritmo. A narração e a dublagem usam vozes sintéticas.",
    ),
}


CLIPS = {
    "The file tree shows a snapshot of each project.":
        "A árvore de arquivos mostra o estado de cada projeto.",
    "The file tree tracks saved files. The arrows show imports, files loaded by a page, HTTP calls, tests and packages. Browser views come from disposable copies of each app.":
        "A árvore acompanha os arquivos salvos. As setas mostram importações, arquivos carregados pela página, "
        "chamadas HTTP, testes e pacotes. As telas vêm de cópias temporárias de cada sistema.",
    "Look for the number of places touched by a new rule. A payment affects more than just a screen. It also feeds customer rewards, refunds and reporting.":
        "Observe quantos pontos do código mudam com uma nova regra. Além da tela, o pagamento afeta "
        "os pontos de fidelidade, os estornos e os relatórios.",
    "One challenge here is historical data. Older sales must remain valid after a discount field appears. The upgrade check starts with a real database from the first release.":
        "Um desafio é preservar o histórico. As vendas antigas precisam continuar válidas depois da inclusão "
        "do campo de desconto. O teste de atualização usa um banco criado na primeira versão.",
    "The new agents receive the existing project files and written requirements. Their work gives us one example of what happens after a handoff.":
        "Os novos agentes recebem os arquivos do projeto e os requisitos por escrito. O trabalho deles "
        "mostra um exemplo de como o desenvolvimento continua após a troca de agente.",
}


LABELS = {
    "Model API": "Modelo via API",
    "Reasoning effort": "Esforço de raciocínio",
    "Local storage": "Armazenamento local",
    "Folder layout": "Organização das pastas",
    "Unit suite": "Testes unitários",
    "Image tool": "Geração de imagens",
    "Startup guidance": "Orientação inicial",
    "Required folder layout": "Estrutura de pastas exigida",
    "Required unit suite": "Suíte de testes exigida",
    "Restored writes": "Gravações restauradas",
    "Relay pause": "Pausa do executor",
    "First app API run": "API do sistema · início",
    "Final app API run": "API do sistema · fim",
    "First browser run": "Navegador · início",
    "Final browser run": "Navegador · fim",
    "Cases detected before": "Falhas detectadas antes",
    "Cases detected after": "Falhas detectadas depois",
    "Files changed": "Arquivos alterados",
    "Developer test functions": "Funções de teste dos agentes",
    "Independent API checks": "Testes externos da API",
    "Independent browser checks": "Testes externos no navegador",
    "Original suite": "Suíte original",
    "Adjacent bookings": "Consultas consecutivas",
    "Adjustment to zero": "Ajuste para zero",
    "Stock adjustment to zero": "Ajuste do estoque para zero",
    "Sale of final unit": "Venda da última unidade",
    "Source files": "Arquivos de código",
    "Source lines": "Linhas de código",
    "Largest file · lines": "Maior arquivo · linhas",
    "Longest function · lines": "Maior função · linhas",
    "Peak Python branch score": "Complexidade máxima em Python",
    "Largest file · share": "Participação do maior arquivo",
    "Files at project root": "Arquivos na raiz",
    "Source folders": "Pastas de código",
    "Of those, subfolders": "Dessas, subpastas",
    "Maximum depth": "Profundidade máxima",
    "Files naming a peer": "Arquivos que citam outro",
    "Module docstrings": "Docstrings de módulos",
    "Python comments": "Comentários em Python",
    "Web comment starts": "Inícios de comentário na web",
    "To first save · min:sec": "Até a primeira gravação · min:s",
    "Read commands before save": "Leituras antes de salvar",
    "First local test run": "Primeiro teste local",
    "Last local test run": "Último teste local",
    "Recorded calls": "Chamadas registradas",
    "Lines returned": "Linhas retornadas",
    "Characters returned": "Caracteres retornados",
    "Longest line · characters": "Maior linha · caracteres",
    "Local import cycles": "Ciclos de importação local",
    "Source files touched": "Arquivos de código alterados",
    "Lines added or removed": "Linhas incluídas ou removidas",
    "Upgrade and refund": "Atualização e estorno",
    "Final API run": "API do sistema · resultado final",
    "Agent requests": "Pedidos do agente",
    "Checks with feedback": "Verificações com retorno",
    "Scheduled retries": "Novas tentativas previstas",
    "Input count retries": "Recontagens da entrada",
    "Scheduled wait · seconds": "Espera prevista · segundos",
    "Unconfirmed attempts": "Tentativas sem confirmação",
    "Responses": "Respostas",
    "Input tokens": "Tokens de entrada",
    "Output tokens": "Tokens de saída",
    "Total tokens": "Total de tokens",
    "Cache reads": "Leituras do cache",
    "Cache writes": "Gravações no cache",
    "Reasoning tokens": "Tokens de raciocínio",
    "Generated images": "Imagens geradas",
    "Base input": "Entrada sem cache",
    "Output with reasoning": "Saída com raciocínio",
    "Total estimated cost": "Total estimado",
    "Image cost": "Custo das imagens",
    "Browser checks": "Testes no navegador",
}

VALUES = {
    "Extra high": "Extra alto",
    "Off": "Desativada",
    "Open": "Livre",
    "Optional": "Opcionais",
    "Available": "Disponível",
    "None": "Nenhuma",
    "Pass": "Passou",
    "Failed": "Falhou",
    "Unverified": "Sem verificação",
    "Missed": "Não detectada",
    "Caught": "Detectada",
    "1 test file": "1 arquivo de teste",
}


def _chapter(part):
    if match := re.fullmatch(r"(?:Release|Phase) (\d+)", part):
        return "Fase " + match[1]
    if match := re.fullmatch(r"(\d+×) footage", part):
        return "Vídeo a " + match[1]
    return CHAPTERS.get(part, part)


def _label(label):
    for source, target in (("At the request · ", "No pedido · "), ("Next B save · ", "B salvou · ")):
        if label.startswith(source):
            return target + label[len(source):]
    return LABELS.get(label, label)


def _cell(value):
    """Localize numeric displays without rounding, parsing versions or changing timestamps."""
    if not isinstance(value, str):
        return value
    if value in VALUES:
        return VALUES[value]
    if match := re.fullmatch(r"([\d,]+) · (pass|fail|failed)", value):
        return _cell(match[1]) + (" · passou" if match[2] == "pass" else " · falhou")
    if match := re.fullmatch(r"([\d,]+) / ([\d,]+)", value):
        return _cell(match[1]) + " / " + _cell(match[2])
    match = re.fullmatch(r"(\$?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(%| ms| s)?", value)
    if not match:
        return value
    currency, integer, decimal, suffix = match.groups("")
    whole = f"{int(integer.replace(',', '')):,}".replace(",", ".")
    return ("US$ " if currency else "") + whole + decimal.replace(".", ",") + suffix


def translate(item):
    """Translate a director card or clip. Keep timestamps, speed and image references intact."""
    if len(item) == 4:
        start, end, speed, caption = item
        return start, end, speed, CLIPS.get(caption, caption)
    chapter, title, caption, rows, images = item
    chapter = "  /  ".join(_chapter(part) for part in chapter.split("  /  "))
    if match := re.fullmatch(r"Largest start gap · ([\d.]+ ms)", title):
        title = "Maior diferença na largada · " + _cell(match[1])
        caption = ("O laboratório esperou as duas conexões ficarem prontas antes dos primeiros envios. "
                   "O tempo foi medido na saída local. Os atrasos da rede e do servidor podem variar.")
    else:
        title, caption = CARDS.get(title, (title, caption))
    translated = [[_label(label), *(_cell(value) for value in values)] for label, *values in rows]
    return chapter, title, caption, translated, images
