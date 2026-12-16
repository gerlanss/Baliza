"""English screens and bilingual narration for the recorded Baliza Lab trial."""
import re

SCENES = [
    ("cold","Three bugs. Who caught them?",
     "Both apps passed the same 50 checks. Then we put 3 bugs into copies of each one. The tests on the left caught just 1. The ones on the right caught all 3. So, what changed?",
     "Os dois sistemas passaram nas mesmas 50 verificações. Aí, a gente introduziu 3 defeitos numa cópia de cada um. Os testes da esquerda pegaram só 1. Os da direita pegaram os 3. O que mudou?"),
    ("brief","One brief, two agents",
     "We asked two independent agents to build Pawline, a veterinary clinic app. Same model, same brief. Only the agent on the right had Baliza, a tool that reviews code as the agent works.",
     "Dois agentes criaram o Pawline, um sistema veterinário. Mesmo modelo, mesmo pedido. Só o da direita usou a Baliza, que revisa o código enquanto ele trabalha."),
    ("launch","The starting line",
     "We sent the requests less than a millisecond apart. Each agent decided how to organize the code, what to document, and which tests to write.",
     "Menos de um milissegundo separou os envios. Cada agente escolheu como organizar, documentar e testar o código."),
    ("build","Watch the files grow",
     "Watch the file trees. On the left, the server handles the business rules. On the right, the agent splits out a database module and a service layer.",
     "Olha os arquivos. À esquerda, as regras ficam no servidor. À direita, o agente separou os serviços e o banco de dados."),
    ("screens","A working clinic",
     "Here's what the clinic staff saw. Both apps could book appointments, sell products and track stock. But what happens when you sell the very last item?",
     "Os dois sistemas já agendavam consultas, registravam vendas e controlavam o estoque. E na venda do último item?"),
    ("alert","The nine seconds that mattered",
     "Just over 17 minutes in, Baliza flagged two missing cases. Adjusting stock to zero, and selling the last unit. Nine seconds later, the agent saved a test covering both.",
     "Aos 17 minutos, a Baliza apontou duas lacunas. Zerar o estoque e vender a última unidade. Nove segundos depois, o agente salvou um teste pros dois."),
    ("replay","Same code, different tests",
     "To check what that edit did, we held the app code fixed. We ran the tests from just before the alert, then the tests from just after it.",
     "Mantivemos o mesmo código. Rodamos os testes de antes do aviso e depois repetimos com o teste novo."),
    ("proof","The result on identical code",
     "We broke each rule separately. The old tests let both stock bugs through. The new test caught both. That gives us a concrete example of how one reminder helped.",
     "Simulamos uma falha de cada vez. As duas passaram pelos testes antigos. O teste novo pegou as duas. Foi aí que o aviso ajudou."),
    ("expand","More branches, more rules",
     "Next, the clinic opened more branches. Now a sale could combine cash and card, earn loyalty points and pay a commission. A single change reached several parts of each app.",
     "Depois vieram as filiais. Uma venda podia combinar dinheiro e cartão, gerar pontos e pagar comissão. Isso afetou várias partes de cada sistema."),
    ("rules","Would a refund still work?",
     "Then we added discounts. Refunds had to reverse exactly what the customer paid. Through all 3 releases, both apps passed every product and browser check.",
     "Com os descontos, o estorno tinha que devolver o valor exato pago. Nas 3 fases, ambos passaram em todos os testes de produto e de interface."),
    ("handoff","A new agent takes over",
     "For the last change, we started fresh conversations. The new agents inherited the files, without the original chat. Their job was to add low stock alerts.",
     "Na última fase, novos agentes receberam os arquivos sem o histórico da conversa. A tarefa era criar alertas de estoque baixo."),
    ("code","What the next agent sees",
     "Look at the first line on the right. It points straight to the database, the business rules, and the tests. Three files had notes like this.",
     "Olha a primeira linha à direita. Ela aponta pro banco, pras regras e pros testes. Três arquivos tinham notas assim."),
    ("read","Before the first save",
     "On the left, the agent listed the files and rewrote the app without reading the source first. On the right, the agent asked to read files 78 times, including repeats. Its first test run passed.",
     "À esquerda, o agente reescreveu tudo sem ler o código. À direita, pediu 78 leituras, com repetições, e passou de primeira nos testes."),
    ("migration","The returning customer",
     "Both apps passed on fresh installations. But when we brought back a customer account from the first release, the access check failed on the left. After a fix, both passed the upgrade and refund checks.",
     "Nos sistemas novos, tudo passou. Com uma conta da primeira versão, o acesso falhou à esquerda. Depois do ajuste, os dois passaram nos testes de atualização e estorno."),
    ("changes","How much changed?",
     "Count the lines added and removed. The rewrite touched 2,533 lines on the left, compared with 111 on the right. Delivery took 47 minutes versus just over 8, including the review and repair.",
     "O agente da esquerda alterou 2.533 linhas. O da direita, 111. Com revisão e ajustes, foram 47 minutos contra pouco mais de 8."),
    ("size","Where complexity landed",
     "The project on the right actually had more code. Yet its longest Python function was 125 lines. On the left, a single function reached 317.",
     "À direita, havia mais código. Ainda assim, a maior função em Python tinha 125 linhas. À esquerda, uma chegou a 317."),
    ("tests","Test count versus detection",
     "The left agent finished with more tests. We tried those same 3 defects again. The result held. One caught on the left, all 3 on the right.",
     "À esquerda, havia mais testes. Simulamos os mesmos 3 defeitos. De novo, a esquerda pegou um e a direita pegou os 3."),
    ("meter","What the API counted",
     "Across all four phases, the right side used 45% fewer text tokens. That includes planning, code, tests and repairs. We counted each input and output token once.",
     "À direita, 45% menos tokens de texto. A conta inclui planejamento, código, testes e correções. Cada token de entrada e saída conta uma só vez."),
    ("price","Isolating the image charge",
     "Both agents could generate images. Only the one on the right did. We can't tell whether Baliza influenced that choice. So we separated the image charge from development.",
     "Os dois podiam gerar imagens. Só o da direita gerou. Não sabemos se a Baliza influenciou a escolha. Separamos esse custo."),
    ("curve","Development cost by phase",
     "At first, the difference was less than a cent. Watch the gap widen at handoff. The estimated development cost came to $1.40 on the left and 79 cents on the right. That's 43.8% less in this run.",
     "No início, a diferença era de menos de um centavo. Na manutenção, cresceu. Um dólar e quarenta contra setenta e nove centavos. Nesta rodada, 43,8% a menos."),
    ("close","What this run shows",
     "One run can't tell us how much of that gap came from Baliza. But we can point to the moment a reminder became a test, and that test caught two real regressions in our experiment.",
     "Uma rodada só não diz quanto da diferença veio da Baliza. Mas vimos um aviso virar um teste. E esse teste pegou as duas falhas que simulamos."),
]

def spoken(i, language):
    value = SCENES[i][2 if language=="en" else 3]
    if i==0:
        return (value.replace('50','fifty').replace('3','three').replace('1','one').replace('So, what','So, what')
                if language=='en' else value.replace("50","cinquenta").replace("3","três").replace("1","um"))
    replacements = {
        "en":{"Pawline":"Paw Line","Baliza":"Bah lee zah","17":"seventeen","3":"three","78":"seventy eight",
              "2,533":"two thousand five hundred and thirty three","111":"one hundred and eleven",
              "47":"forty seven","8":"eight","125":"one hundred and twenty five",
              "317":"three hundred and seventeen","45%":"forty five percent","$1.40":"one dollar and forty cents",
              "79":"seventy nine","43.8%":"forty three point eight percent"},
        "pt":{"Pawline":"Pó Laine","17":"dezessete","3":"três","78":"setenta e oito",
              "2.533":"duas mil quinhentas e trinta e três","111":"cento e onze","47":"quarenta e sete",
              "8":"oito","125":"cento e vinte e cinco","317":"trezentas e dezessete","45%":"quarenta e cinco por cento",
              "43,8%":"quarenta e três vírgula oito por cento","Python":"Páiton","tokens":"tôquens","token":"tôquen","cache":"quéche"}
    }[language]
    for key in sorted(replacements,key=len,reverse=True):
        value=value.replace(key,replacements[key])
    assert not re.search(r"\d",value),value
    return value
