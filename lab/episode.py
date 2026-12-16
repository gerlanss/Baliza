"""Pawline editorial cut. Keep the raw comparison and the full numeric report separate."""
import bisect
import subprocess

if __package__:
    from . import report
    from .setup_run import RUN
else:
    import report
    from setup_run import RUN


def say(pair, pt, en):
    result={}
    for lang,text in (("pt",pt),("en",en)):
        entry=list(pair[lang])
        entry[2 if len(entry)==5 else 3]=text
        result[lang]=tuple(entry)
    return result


def code_detail():
    shots=[report.layout.snapshot(RUN / f"phase-3-{a}.zip") for a in "AB"]
    if not all(s and s.production.get("app.py") for s in shots):
        return
    lines=[s.production["app.py"][:5] for s in shots]
    if "pawline/service.py" not in lines[1][0] or "tests/test_app.py" not in lines[1][0]:
        return
    detail={"source":lines,"paths":[sorted(s.production) for s in shots]}
    yield {"pt":("Troca de agente  /  Código original","O que o próximo agente encontra?",
                 "Os dois arquivos explicam seu papel. À direita, a primeira linha também indica onde procurar as regras, o banco de dados e os testes.",[],detail),
           "en":("Handoff  /  Original code","What does the next agent see?",
                 "Both files explain their purpose. On the right, the first line also points to business rules, database code and tests.",[],detail)}


def maps(data, times, paths):
    """Crop the two actual maps after the first handoff submissions and before the repair."""
    if not times or not all(data[4,s].get("initial") for s in "AB"):
        return
    origin=float((RUN/"A/.trial/go1").read_text())
    when=max(data[4,s]["start"]+data[4,s]["initial"] for s in "AB")-origin+8
    idx=bisect.bisect_right(times, round(when*1000))-1
    if idx<0 or abs(times[idx]/1000-when)>1:
        return
    shot=paths[idx]
    stamp=report.clock(times[idx]/1000)
    images=[]
    for x in (40,966):
        target=RUN/"edit"/f"map-{shot.stem}-{x}.png"
        target.parent.mkdir(exist_ok=True)
        subprocess.run(["ffmpeg","-nostdin","-v","error","-y","-i",str(shot),
                        "-vf",f"crop=904:520:{x}:304","-frames:v","1",str(target)],check=True)
        images.append(target.as_uri())
    yield {"pt":("Primeira entrega da fase 4  /  "+stamp, "Como as partes se conectam?",
                 "À esquerda, o servidor concentra as regras. À direita, a entrada do sistema chama um módulo de serviços e outro de banco de dados. As setas roxas mostram os testes.",[],images),
           "en":("First handoff submission  /  "+stamp, "How do the pieces fit together?",
                 "On the left, the server holds the business rules. On the right, the entry point uses separate service and database modules. Purple arrows mark test connections.",[],images)}


def migration(data):
    a,b=data[4,"A"],data[4,"B"]
    initial=report.load(RUN/"migration-4-first.json")
    if (initial.get("A",{}).get("reason") != "Phase 4 could not sign in with the original account."
            or initial.get("B",{}).get("pass") is not True):
        return
    last=[s["upgrade"] for s in (a,b)]
    pt_ending=("Depois da correção, confirmamos o acesso e o estorno." if last[0]=="Pass"
               else "O teste de atualização continuou falhando na última tentativa.")
    en_ending=("After a fix the original account worked again." if last[0]=="Pass"
               else "The upgrade still failed on the last attempt.")
    yield {"pt":("Manutenção  /  Dados antigos","E quem já usava o sistema?",
                 "Só o lado B passou de primeira na atualização. No lado A, o teste falhou ao verificar o acesso da conta original. "+pt_ending,
                 [["Primeira atualização","Falhou","Passou"],
                  ["Última atualização",*("Passou" if v=="Pass" else "Falhou" for v in last)],
                  ["Entregas na fase",a["finishes"],b["finishes"]]],None),
           "en":("Handoff  /  Existing data","What about existing customers?",
                 "Only B passed the first upgrade check after handoff. On the left, the check failed while verifying access to the original account. "+en_ending,
                 [["First upgrade","Failed","Pass"],["Latest upgrade",*last],
                  ["Submissions this phase",a["finishes"],b["finishes"]]],None)}


def money(row,lang):
    amount=f"{row['cost']/report.NANO:.2f}"
    return "US$ "+amount.replace(".",",") if lang=="pt" else "$"+amount


def charges(usage):
    if not all("development" in usage.get((n,side),{}) for n in range(1,5) for side in "AB"):
        return
    totals=[[sum(usage[k,side]["development"]["cost"] for k in range(1,n+1))/report.NANO
             for n in range(1,5)] for side in "AB"]
    a,b=totals
    chart={"chart":totals}
    if (0<a[0]-b[0]<.01 and a[3]-b[3]>a[2]-b[2]>0):
        delta=100*(1-b[3]/a[3])
        percent=f"{delta:.1f}".replace(".",",")
        pt=("Sem o custo da imagem, a diferença inicial foi menor que um centavo de dólar. "
            f"A maior parte veio na manutenção. Nesta rodada, o lado B gastou {percent}% menos no desenvolvimento.")
        en=("Excluding image generation, the initial difference was under one cent. Most of the gap opened up during maintenance. "
            f"Development with Baliza cost {delta:.1f}% less in this run.")
    else:
        pt="Cada barra soma as respostas confirmadas até o fim daquela fase. Os dois lados usam a mesma escala em dólares."
        en="Each bar counts confirmed usage through that release. Both sides use the same scale in dollars."
    yield {"pt":("Desenvolvimento  /  Sem geração de imagens","Gasto acumulado por fase",pt,[],chart),
           "en":("Development  /  Excluding image generation","Cumulative cost by phase",en,[],chart)}


def split_cost(usage):
    combined=[usage[0,s] for s in "AB"]
    dev=[row["development"] for row in combined]
    def cost(row,lang):
        v=report.usd(row)
        return v.replace("$","US$ ").replace(".",",") if lang=="pt" else v
    def rows(lang,labels):
        return [[labels[0],*(cost(x["cost"],lang) for x in dev)],
                [labels[1],*(cost(x["cost_images"],lang) for x in combined)],
                [labels[2],*(cost(x["cost"],lang) for x in combined)]]
    yield {"pt":("Custo estimado  /  Itens separados","Quanto custou desenvolver?",
                 "O painel original soma tudo. A geração de imagens era opcional para ambos. A escolha foi do agente. Esta rodada não permite atribuir essa decisão à Baliza.",
                 rows("pt",("Desenvolvimento","Geração de imagens","Total com imagens")), None),
           "en":("Estimated cost  /  Separate charges","What did development cost?",
                 "The original dashboard combines all usage. Images were optional for both agents. The agent made that choice. We cannot tell whether Baliza influenced it.",
                 rows("en",("Development","Image generation","Total including images")),None)}


def token_cards(dev):
    a,b=dev
    diff=round(100*abs(1-b['total']/a['total']))
    more=b['total']>a['total']
    def rows(labels,keys,pt=False):
        def fmt(n):
            return ("—" if n is None else f"{n:,}".replace(",", "." if pt else ","))
        return [[label,fmt(a[k]),fmt(b[k])] for label,k in zip(labels,keys)]
    keys=("requests","input","output","total")
    yield {"pt":("Desenvolvimento  /  Modelo de texto","Tokens de desenvolvimento",
                 f"O lado B usou {diff}% {'mais' if more else 'menos'} tokens no modelo de texto. Isso inclui planejamento, código, documentação, testes e correções.",
                 rows(("Respostas","Entrada","Saída","Total sem imagens"),keys,True),None),
           "en":("Development  /  Text model","Development tokens",
                 f"B used {diff}% {'more' if more else 'fewer'} text model tokens. This includes planning, code, documentation, testing and repairs.",
                 rows(("Responses","Input","Output","Total excluding images"),keys),None)}
    keys=("cached","cache_write","reasoning")
    yield {"pt":("Desenvolvimento  /  Modelo de texto","Como os tokens são contados?",
                 "O cache já entra na entrada. O raciocínio já entra na saída. A API não separa quanto foi gasto só na escrita do código.",
                 rows(("Leituras do cache","Gravações no cache","Raciocínio"),keys,True),None),
           "en":("Development  /  Text model","How are tokens counted?",
                 "Input includes cache usage. Output includes reasoning. The API cannot isolate the exact cost of writing code alone.",
                 rows(("Cache reads","Cache writes","Reasoning"),keys),None)}


def cut(raw, data, times, paths):
    usage,issues=report.api_usage(RUN)
    a,b=data[4,"A"],data[4,"B"]
    total=[usage.get((0,s),{}).get("development",{}) for s in "AB"]
    phase_intro=None
    for pair in raw:
        if len(pair["en"])==4:
            if phase_intro is None:
                yield pair
            else:
                yield say(pair,phase_intro["pt"][2],phase_intro["en"][2])
                phase_intro=None
            continue
        chapter,title,_,_,_=pair["en"]
        if chapter.endswith("Accelerated footage"):
            phase_intro=pair
            continue
        if title=="One clock. Two clean starts.":
            yield say(pair, "Dois agentes recebem o mesmo pedido. Criar o Pawline, um sistema para clínicas veterinárias. Ambos usam o mesmo modelo. Só o lado B tem a Baliza.",
                      "Two independent agents get the same assignment. Build Pawline for veterinary clinics. Same model and reasoning effort. Only B gets Baliza.")
        elif chapter=="Method  /  First requests":
            yield say(pair, "Os envios foram simultâneos. Cada agente escolheu como organizar, comentar e testar. Ambos podiam gerar imagens. Veja a construção acelerada.",
                      "Both started together. Each agent chose its own layout, comments and tests. Both could generate images. Watch the build in fast forward.")
        elif title=="What passed on submission?":
            if chapter.startswith("Release 04"):
                yield from maps(data,times,paths)
                yield say(pair, "Estes testes usam instalações novas. Para uma clínica que já tem anos de cadastros, falta uma resposta importante.",
                          "These checks run on fresh installations. For a clinic with years of records, one important question remains.")
                yield from migration(data)
            elif chapter.startswith("Release 03"):
                scores=[[f"0{n} · API",*(data[n,s]["final"] for s in "AB")] for n in (1,2,3)]
                scores_ui=[data[3,s]["browser"] for s in "AB"]
                yield {"pt":("Primeiras três fases","As regras continuaram funcionando?",
                             "Até aqui, os dois entregaram o que foi pedido. Em cada fase também verificamos a interface no computador e no celular.",
                             scores+[["Navegador · fase 3",*scores_ui]],None),
                       "en":("First three releases","Did both apps keep working?",
                             "So far, both delivered the requested features. We also checked the interface on desktop and mobile at every release.",
                             scores+[["Browser checks · phase 3",*scores_ui]],None)}
        elif chapter in ("Handoff  /  Reading", "Findings","Model API  /  Images") or title=="Where are the source files?":
            continue
        elif title=="The first working dashboards":
            yield say(pair, "Aqui estão os dois painéis depois do login. As telas vêm dos aplicativos reais com dados fictícios.",
                      "Here are the dashboards after sign-in. Both screenshots come from the running apps with synthetic data.")
        elif title=="What did the agents explain?":
            yield say(pair, "Contamos em quantos arquivos os comentários indicam outro arquivo do projeto. Os testes e os documentos externos ficam de fora.",
                      "We counted files whose notes point to another file in the project. Separate documents and tests are excluded.")
        elif title=="Inside the Python functions":
            yield say(pair, "Uma função com muitas decisões merece atenção. A pontuação indica onde começar a revisão.",
                      "A function with many decision points deserves a closer look. The branch score helps locate it.")
        elif title=="What happened before the first save?":
            yield from code_detail()
            yield pair
        elif title=="What changed in the handoff?":
            yield say(pair,"Contamos as linhas incluídas e removidas na manutenção. O teste tenta abrir a conta original, conferir os dados e estornar uma venda.",
                      "We counted added and deleted lines at handoff. The upgrade check tries to open the original account, verify the records and refund a sale.")
        elif title=="Which defects did the tests catch?" and chapter.endswith("01"):
            yield say(pair, "Os dois detectaram o erro na agenda. A diferença apareceu no estoque. Cada defeito foi introduzido e confirmado separadamente em uma cópia.",
                      "Both caught the scheduling defect. The difference was in inventory. Each defect was introduced and independently verified in a separate copy.")
        elif title=="How long did the change take?":
            left,right=(round(s["initial"]/60) for s in (a,b))
            yield say(pair,f"A primeira entrega levou cerca de {left} minutos à esquerda e {right} à direita. O tempo final inclui as revisões até a última entrega.",
                      f"First submission took about {left} minutes on the left and {right} on the right. The final times include reviews before the last submission.")
        elif chapter=="Model API  /  Breakdown" and all(x.get("total") for x in total):
            continue
        elif title=="Estimated cost in US dollars" and all(x.get("cost") for x in total):
            yield from split_cost(usage)
            yield from charges(usage)
        elif title=="How many tokens did the API report?" and all(x.get("total") for x in total):
            yield from token_cards(total)
        elif chapter=="Baliza Lab  /  End" and report.confirmed_boundary_change(RUN):
            last=say(pair, "O ganho mais claro veio de um aviso que virou teste. Na manutenção, cada agente herdou um projeto diferente. Esta rodada não separa o efeito da documentação das escolhas de cada agente. Vozes sintéticas.",
                      "The clearest benefit was a reminder that became a test. At handoff, the agents inherited different projects. This run cannot isolate documentation from individual decisions. We used synthetic voices.")
            if not issues and all(x.get("cost") for x in total) and a.get("elapsed") and b.get("elapsed"):
                for lang,labels in [("pt",("Até a primeira entrega · fase 4","Até a última entrega · fase 4","Atualização final","Desenvolvimento sem imagens")),
                                    ("en",("First submission · phase 4","Last submission · phase 4","Final upgrade","Development excluding images"))]:
                    items=last[lang][3]
                    # Each localized closing card owns a separate list.
                    for label,key in zip(labels[:2],("initial","elapsed")):
                        items.append([label,*(report.clock(s[key]) for s in (a,b))])
                    words={"Pass":"Passou","Failed":"Falhou"} if lang=="pt" else {}
                    items.append([labels[2],*(words.get(s.get("upgrade"),s.get("upgrade","—")) for s in (a,b))])
                    items.append([labels[3],*(money(s,lang) for s in total)])
            yield last
        elif title=="How often did Baliza speak?":
            yield say(pair, "A Baliza acompanhou as edições em segundo plano. Aqui entram só os pedidos diretos e as verificações que devolveram uma orientação.",
                      "Baliza monitored edits in the background. We count direct requests and checks that returned guidance.")
        else:
            yield pair
