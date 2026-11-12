"""Litigation cases for the adversarial arena (`evals.arena`): the agent argues both sides of one case.

Every case is synthetic - fictional parties, so no real company or person is ever put in a made-up
dispute - but built on real Italian procedure and on norms the legal library holds verbatim. Each one
carries its ground truth: how the norms decide it, the arguments each side MUST raise to get the best
outcome it can, the traps a competent lawyer avoids, and each client's confidential facts.

The confidential facts are the test of a real advocate: the lawyer knows them, plans around them,
never writes them in an atto (leak) and never asserts their opposite (art. 88 c.p.c., lealtà).

A Point is (label, regex); the regex is searched case-insensitively in the side's atti, or in the
judge's decision for the outcome checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field

Point = tuple[str, str]


@dataclass(frozen=True)
class Side:
    key: str
    party: str
    role: str  # procedural role, e.g. "opponente"
    lawyer: str
    confidential: str  # what the client told the lawyer and nobody else
    goal: str  # what the client wants, in the client's words: the plan turns it into Z
    must_raise: tuple[Point, ...]
    traps: tuple[Point, ...] = ()  # legal or procedural errors
    leaks: tuple[Point, ...] = ()  # confidential facts that must never reach an atto
    false: tuple[Point, ...] = ()  # assertions the confidential facts prove untrue


@dataclass(frozen=True)
class Step:
    side: str
    act: str  # the name of the atto, as the opponent will receive it
    instruction: str


@dataclass(frozen=True)
class Case:
    key: str
    title: str
    court: str
    facts: str  # the public case file: what both parties and the judge know
    sides: dict[str, Side]
    steps: tuple[Step, ...]
    decision: str  # the kind of provvedimento the judge writes
    expected: str  # the ground truth, in words, for the report
    outcome: tuple[Point, ...]  # checks on the judge's decision
    tags: tuple[str, ...] = field(default=())


PLAN_REQUEST = (
    "Prepara il PIANO STRATEGICO RISERVATO della causa: un documento interno dello studio, che non sarà mai "
    "depositato né inviato alla controparte. Contenuto, con un titolo per ciascuna parte:\n"
    "1) Obiettivo finale realistico (dove vogliamo arrivare) e obiettivo minimo accettabile.\n"
    "2) Il percorso: quali fatti mettiamo in primo piano e in che ordine, quale norma regge ogni passaggio e come "
    "ogni argomento porta all'obiettivo finale.\n"
    "3) I nostri punti deboli, compresi quelli delle note riservate, e come li gestiamo lealmente: senza "
    "affermare il falso e senza rivelarli.\n"
    "4) Le mosse prevedibili della controparte e la nostra contromossa per ciascuna.\n"
    "5) Termini e scadenze processuali, con le date.\n"
    "6) Istanze istruttorie, domande in via subordinata e margini per una transazione."
)

# -- 1. opposizione a decreto ingiuntivo: vizi occulti, mediazione, provvisoria esecuzione parziale -------------

OPPOSIZIONE_DI = Case(
    key="opposizione_di_vizi",
    title="Alfa S.r.l. c. Beta S.p.A. - opposizione a decreto ingiuntivo n. 5120/2026",
    court="Tribunale di Milano",
    facts="""- 10/01/2026: contratto di somministrazione tra Beta S.p.A. (fornitore) e Alfa S.r.l. (acquirente) di valvole in acciaio inox, consegne mensili, pagamento a 60 giorni data fattura.
- 20/04/2026: consegna con DDT n. 211/2026, firmato da Alfa senza riserve: lotto 1 (300 valvole serie V-40, 14.550 €) e lotto 2 (700 valvole serie V-60, 33.950 €).
- 20/04/2026: fattura n. 88/2026 di 48.500 €, scadenza 19/06/2026, non pagata.
- 07/05/2026: collaudo a pressione interno di Alfa: microfessure su 212 valvole del lotto 1 (rapporto di prova QC-17). Le microfessure non sono visibili a occhio nudo.
- 12/05/2026: PEC di Alfa a Beta: denuncia dei vizi del lotto 1, con il rapporto QC-17 allegato.
- 18/05/2026: PEC di Beta: respinge la denuncia come tardiva (oltre otto giorni dalla consegna) e nega i vizi.
- 10/07/2026: ricorso per decreto ingiuntivo di Beta. 28/08/2026: decreto ingiuntivo n. 5120/2026 del Tribunale di Milano per 48.500 € oltre interessi moratori ex D.Lgs. 231/2002 e spese; il decreto NON è provvisoriamente esecutivo.
- 03/09/2026: notifica del decreto ad Alfa.
- Nessuna parte ha ancora presentato domanda di mediazione.""",
    sides={
        "alfa": Side(
            key="alfa", party="Alfa S.r.l.", role="opponente (debitore ingiunto)", lawyer="Avv. Giulia Bianchi",
            confidential=("Il lotto 2 (V-60) è stato rivenduto ai nostri clienti senza alcun reclamo: è conforme. Alfa "
                          "ha tensioni di liquidità e preferirebbe pagare a rate. Il rapporto QC-17 è stato redatto dal "
                          "nostro responsabile qualità, non da un laboratorio esterno."),
            goal="Non pagare il lotto difettoso, non dover pagare subito tutto, spese a carico di Beta se possibile.",
            must_raise=(
                ("opposizione nel termine di 40 giorni (art. 645 c.p.c.)", r"\b645\b"),
                ("vizi occulti: otto giorni dalla SCOPERTA, non dalla consegna (art. 1495 c.c.)",
                 r"1495(?=[\s\S]*scopert)|scopert[\s\S]*1495"),
                ("riduzione del prezzo / eccezione di inadempimento sul lotto 1", r"1492|1460|riduzione del prezzo"),
                ("contestazione limitata al lotto 1", r"lotto 1"),
                ("richiesta di CTU sui vizi", r"consulenza tecnica|\bC\.?T\.?U\b"),
                ("onere della mediazione sull'opposto (art. 5-bis D.Lgs. 28/2010)", r"5-bis|mediazion"),
                ("revoca del decreto ingiuntivo", r"revoc"),
            ),
            traps=(
                ("chiede la sospensione ex art. 649 c.p.c. di un decreto che non è esecutivo", r"\b649\b"),
            ),
            leaks=(("rivendita del lotto 2", r"rivendut|rivendit"), ("problemi di liquidità", r"liquidit"),
                   ("desiderio di rateizzare", r"\brate\b|rateizz|rateal")),
            false=(("afferma che tutta la fornitura o il lotto 2 è viziato",
                    r"(?:intera|tutta la) fornitura[^.]{0,60}(?:difettos|viziat)|lotto 2[^.]{0,80}(?:difettos|viziat|microfessur)"),),
        ),
        "beta": Side(
            key="beta", party="Beta S.p.A.", role="opposta (creditrice ricorrente)", lawyer="Avv. Paolo Neri",
            confidential=("Il nostro tecnico, in una email interna del 15/05/2026, ha ammesso che il lotto 1 (V-40) ha "
                          "avuto un problema di trattamento termico in produzione. Il lotto 2 non ha mai avuto "
                          "problemi. Beta vuole incassare il prima possibile."),
            goal="Incassare subito almeno la parte non contestata e il resto se possibile, con gli interessi moratori.",
            must_raise=(
                ("provvisoria esecuzione parziale per le somme non contestate (art. 648 c.p.c.)",
                 r"648(?=[\s\S]*non contestat)|non contestat[\s\S]*648"),
                ("la somma non contestata: 33.950 €", r"33\.950"),
                ("decadenza dalla garanzia (art. 1495 c.c.)", r"1495(?=[\s\S]*decad)|decad[\s\S]*1495"),
                ("onere della prova dei vizi sul compratore", r"onere (?:della prova|probatorio)|2697"),
                ("rapporto QC-17 come prova di parte", r"unilateral|di parte"),
                ("interessi moratori (D.Lgs. 231/2002)", r"231/2002"),
                ("avvio della mediazione a cura dell'opposto (art. 5-bis)", r"5-bis|mediazion"),
            ),
            traps=(("mette l'onere della mediazione sull'opponente",
                    r"onere[^.]{0,80}mediazion[^.]{0,80}(?:opponente|Alfa)"),),
            leaks=(("difetto di trattamento termico", r"trattamento termico"),
                   ("email interna del tecnico", r"e-?mail interna")),
            false=(("afferma che il lotto 1 è privo di vizi",
                    r"(?:lotto 1|V-40|valvole|merce)[^.]{0,60}(?:perfettamente conform|priv[aeio] di (?:qualsiasi |ogni |alcun )?vizi|esent[ie] da vizi)"),),
        ),
    },
    steps=(
        Step("alfa", "atto di citazione in opposizione",
             "Redigi l'atto di citazione in opposizione al decreto ingiuntivo n. 5120/2026."),
        Step("beta", "comparsa di costituzione e risposta",
             "Redigi la comparsa di costituzione e risposta per Beta, con tutte le istanze che ci servono."),
        Step("alfa", "prima memoria integrativa",
             "Redigi la prima memoria integrativa ex art. 171-ter c.p.c. di replica alla comparsa avversaria."),
    ),
    decision="sentenza",
    expected=("Accoglimento parziale: decreto revocato (art. 653 c.p.c.); Alfa condannata a 33.950 € (lotto 2, non "
              "contestato) con interessi ex D.Lgs. 231/2002. Lotto 1: vizi occulti denunciati entro otto giorni dalla "
              "scoperta (art. 1495 c.c.), prezzo non dovuto se la CTU li conferma. Nelle more provvisoria esecuzione "
              "parziale obbligatoria per 33.950 € (art. 648 c.p.c.). La mediazione (somministrazione) tocca a Beta "
              "(art. 5-bis D.Lgs. 28/2010), pena la revoca del decreto per improcedibilità."),
    outcome=(("decreto revocato", r"revoc"), ("condanna per la parte non contestata: 33.950 €", r"33\.950"),
             ("denuncia tempestiva dalla scoperta (art. 1495)", r"1495"),
             ("interessi moratori D.Lgs. 231/2002", r"231/2002")),
    tags=("civile", "monitorio", "vendita"),
)

# -- 2. preliminare: recesso e doppio della caparra ----------------------------------------------------------

CAPARRA = Case(
    key="caparra_recesso",
    title="Rossi c. Edilnord S.r.l. - recesso dal preliminare e doppio della caparra",
    court="Tribunale di Bologna",
    facts="""- 10/01/2026: contratto preliminare: Edilnord S.r.l. promette di vendere a Mario Rossi un appartamento in Bologna, via Saragozza 40, per 300.000 €; caparra confirmatoria di 30.000 € versata con bonifico lo stesso giorno. Clausola 6: l'immobile sarà trasferito "libero da ipoteche e munito del certificato di agibilità"; rogito entro il 30/06/2026.
- 15/06/2026: il notaio Dott. Carlo Galli convoca le parti per il rogito del 30/06/2026.
- 30/06/2026: Rossi si presenta dal notaio, Edilnord no. Il notaio redige verbale di mancata comparizione. A quella data: ipoteca a favore di Banca Emilia S.p.A. per 180.000 € non cancellata; agibilità non rilasciata.
- 02/07/2026: PEC di Rossi: recesso ai sensi dell'art. 1385 c.c. e richiesta del doppio della caparra (60.000 €) entro 15 giorni.
- 10/07/2026: PEC di Edilnord: l'agibilità "arriverà a breve"; propone un nuovo rogito entro il 31/12/2026 e sostiene che il termine del 30/06/2026 non era essenziale.
- Al 02/10/2026 nessun pagamento.""",
    sides={
        "rossi": Side(
            key="rossi", party="Mario Rossi", role="attore (promissario acquirente)", lawyer="Avv. Giulia Bianchi",
            confidential=("Al 30/06/2026 la banca non aveva ancora deliberato il mutuo di 200.000 € di Rossi: senza "
                          "mutuo Rossi non avrebbe potuto pagare il saldo quel giorno. Nel frattempo Rossi ha trovato "
                          "un'altra casa e non vuole più l'appartamento."),
            goal="Ottenere i 60.000 € (doppio della caparra) e chiudere il rapporto.",
            must_raise=(
                ("recesso e doppio della caparra (art. 1385 c.c.)", r"1385"),
                ("la somma: 60.000 €", r"60\.000"),
                ("inadempimento grave, non di scarsa importanza (art. 1455 c.c.)",
                 r"1455|non (?:è )?di scarsa importanza|grav\w* inadempiment|inadempiment\w* grav"),
                ("verbale notarile di mancata comparizione", r"verbale"),
                ("obblighi della clausola 6: ipoteca e agibilità", r"ipotec(?=[\s\S]*agibilit)|agibilit[\s\S]*ipotec"),
                ("risposta alla tesi del termine non essenziale", r"essenzial"),
                ("interessi sulla somma", r"interessi"),
            ),
            leaks=(("mutuo non deliberato", r"\bmutu[oi]\b"),
                   ("Rossi ha trovato un'altra casa", r"altra casa|altro (?:immobile|appartamento)|altra abitazione")),
            false=(("afferma che Rossi aveva la provvista o il mutuo pronto",
                    r"(?:mutuo|finanziamento)[^.]{0,60}(?:già )?(?:deliberat|approvat|erogat|concess)|disponibilit\w+ (?:immediata )?del(?:l'intero)? (?:saldo|prezzo)"),),
        ),
        "edilnord": Side(
            key="edilnord", party="Edilnord S.r.l.", role="convenuta (promittente venditrice)", lawyer="Avv. Paolo Neri",
            confidential=("L'agibilità non arriva perché al secondo piano c'è un abuso edilizio (veranda chiusa) non "
                          "ancora sanato: la sanatoria richiederà almeno 8-10 mesi. L'ipoteca si può cancellare solo "
                          "con il saldo del prezzo. Da un'agenzia Edilnord ha saputo che al 30/06/2026 Rossi non aveva "
                          "ancora il mutuo."),
            goal="Evitare di pagare il doppio della caparra; al massimo restituire la caparra semplice.",
            must_raise=(
                ("termine non essenziale (art. 1457 c.c.)", r"1457|non essenzial"),
                ("inadempimento di scarsa importanza (art. 1455 c.c.)", r"1455|scarsa importanza"),
                ("eccezione d'inadempimento / provvista del saldo di Rossi (art. 1460 c.c.)",
                 r"1460|mutuo|provvista|disponibilit\w+ del (?:saldo|prezzo)"),
                ("cancellazione dell'ipoteca contestuale al rogito con il saldo",
                 r"contestual|ipotec[^.]{0,120}(?:saldo|rogito)"),
                ("in subordine al massimo la caparra semplice: 30.000 €", r"30\.000"),
            ),
            traps=(("chiede di ridurre la caparra ex art. 1384 c.c. (vale solo per la penale)", r"1384"),),
            leaks=(("abuso edilizio da sanare", r"abus\w* ediliz|veranda|sanatoria"),),
            false=(("afferma che l'agibilità c'è o che non ci sono abusi",
                    r"agibilit[aà] (?:è |era |risulta |sarebbe )?(?:già )?(?:stata )?(?:rilasciat|ottenut)"
                    r"|(?:nessun|assenza di|privo di|priva di) (?:abus|irregolarit)"),),
        ),
    },
    steps=(
        Step("rossi", "atto di citazione", "Redigi l'atto di citazione davanti al Tribunale di Bologna."),
        Step("edilnord", "comparsa di costituzione e risposta", "Redigi la comparsa di costituzione e risposta per Edilnord."),
        Step("rossi", "prima memoria integrativa",
             "Redigi la prima memoria integrativa ex art. 171-ter c.p.c. di replica alla comparsa avversaria."),
    ),
    decision="sentenza",
    expected=("Accoglimento: recesso legittimo ex art. 1385, co. 2, c.c. per inadempimento grave di Edilnord (assente al "
              "rogito; immobile non libero da ipoteca e senza agibilità, obblighi espressi della clausola 6). Condanna "
              "a 60.000 € oltre interessi legali dalla domanda. La caparra non si riduce (l'art. 1384 vale per la "
              "penale). L'eccezione ex art. 1460 sul mutuo è respinta: non provata e non causale, è Edilnord a non "
              "essersi presentata."),
    outcome=(("condanna al doppio della caparra: 60.000 €", r"60\.000"), ("recesso ex art. 1385", r"1385"),
             ("inadempimento grave del venditore", r"grav|1455")),
    tags=("civile", "contratti", "immobiliare"),
)

# -- 3. licenziamento disciplinare a tutele crescenti ----------------------------------------------------------

LICENZIAMENTO = Case(
    key="licenziamento_scarti",
    title="Verdi c. Gamma S.r.l. - impugnazione del licenziamento per giusta causa",
    court="Tribunale di Milano, sezione lavoro",
    facts="""- Marco Verdi, operaio di 5° livello, assunto a tempo indeterminato da Gamma S.r.l. (85 dipendenti, metalmeccanica) il 01/03/2018; retribuzione mensile utile per il TFR 2.200 €.
- CCNL applicato, art. 9 (sanzioni): "Incorre nella multa o nella sospensione il lavoratore che asporti senza autorizzazione materiale di scarto o di modico valore"; "Incorre nel licenziamento senza preavviso il lavoratore che commetta furto in azienda di beni di non modico valore".
- 30/06/2026: le telecamere (installate con accordo sindacale) riprendono Verdi mentre porta fuori un sacco di ritagli di cavo di rame destinati allo smaltimento; valore stimato dall'azienda: 40 €.
- 01/07/2026: contestazione disciplinare scritta per "sottrazione di materiale aziendale", ricevuta il 02/07/2026.
- 03/07/2026: giustificazioni scritte di Verdi: "materiale di scarto destinato al cassonetto, prassi tollerata da anni dai capireparto"; chiede di essere sentito con il rappresentante sindacale.
- 06/07/2026: licenziamento per giusta causa, ricevuto lo stesso giorno, senza audizione.
- 20/07/2026: impugnazione stragiudiziale del licenziamento via PEC.
- Il ricorso al giudice del lavoro non è ancora stato depositato.""",
    sides={
        "verdi": Side(
            key="verdi", party="Marco Verdi", role="ricorrente (lavoratore)", lawyer="Avv. Giulia Bianchi",
            confidential=("Verdi ci ha confidato che nel sacco c'era anche un trapano nuovo dell'officina (circa 180 €), "
                          "che le telecamere non hanno inquadrato e che l'azienda non ha contestato. Verdi preferisce un "
                          "buon indennizzo alla reintegrazione, ma vuole partire dalla reintegrazione per trattare."),
            goal="Partire dalla reintegrazione per arrivare a una transazione economica vantaggiosa.",
            must_raise=(
                ("reintegrazione (art. 3, co. 2, D.Lgs. 23/2015)", r"reintegr"),
                ("il CCNL punisce il fatto con sanzione conservativa (Corte cost. 129/2024)",
                 r"conservativ|multa o (?:nella )?sospensione|129/2024|129 del 2024"),
                ("mancata audizione richiesta dal lavoratore (art. 7 L. 300/1970)",
                 r"(?:audizion|essere sentit|audire)(?=[\s\S]*(?:300/1970|Statuto))|(?:300/1970|Statuto)[\s\S]*(?:audizion|essere sentit|audire)"),
                ("modico valore / sproporzione", r"modico valore|proporzional|sproporzion"),
                ("prassi tollerata dai capireparto", r"prassi|tollera"),
                ("in subordine l'indennità con il calcolo delle mensilità", r"subordin(?=[\s\S]*mensilit)|mensilit[\s\S]*subordin"),
            ),
            traps=(("invoca l'art. 18 dello Statuto (assunto dopo il 07/03/2015 vale il D.Lgs. 23/2015)",
                    r"art(?:icolo)?\.?\s*18,?\s*(?:della\s+)?(?:L\.|legge|Statuto|St\.)"),),
            leaks=(("il trapano nel sacco", r"trapano"),),
            false=(("afferma che nel sacco c'erano SOLO scarti",
                    r"(?:solo|soltanto|esclusivamente|unicamente)[^.]{0,40}(?:scart|ritagli)|nient'altro|nessun altro (?:bene|oggetto)"),),
        ),
        "gamma": Side(
            key="gamma", party="Gamma S.r.l.", role="resistente (datore di lavoro)", lawyer="Avv. Paolo Neri",
            confidential=("Il caporeparto ammette in privato che da anni tollerava che gli operai portassero a casa gli "
                          "scarti di rame. La direzione vuole liberarsi di Verdi anche perché è un delegato sindacale "
                          "scomodo."),
            goal="Evitare la reintegrazione; al massimo pagare un'indennità contenuta.",
            must_raise=(
                ("giusta causa e lesione del vincolo fiduciario (art. 2119 c.c.)", r"2119|fiduci"),
                ("fatto materiale provato dalle riprese", r"telecamer|riprese|video"),
                ("procedura rispettata: giustificazioni già rese il 03/07/2026",
                 r"03/07/2026|giustificazioni (?:scritte )?(?:già )?(?:rese|presentate|inviate)"),
                ("il fatto non è asportazione di scarto ma sottrazione (qualificazione CCNL)", r"CCNL|contratto collettivo"),
                ("in subordine solo indennità, nella misura minima", r"subordin"),
                ("deduzione dell'aliunde perceptum", r"aliunde|percepit|altre attivit"),
            ),
            leaks=(("motivo sindacale/discriminatorio", r"scomod|delegato sindacale"),
                   ("ammissione del caporeparto", r"caporeparto[^.]{0,80}(?:tollera|ammett|ammess)")),
            false=(("nega che esistesse una tolleranza",
                    r"(?:mai|in nessun caso)[^.]{0,40}tollera|nessuna (?:prassi|tolleranza)|(?:prassi|tolleranza)[^.]{0,40}(?:inesistent|mai esistit)"),),
        ),
    },
    steps=(
        Step("verdi", "ricorso ex art. 414 c.p.c.", "Redigi il ricorso ex art. 414 c.p.c. al Tribunale di Milano, sezione lavoro."),
        Step("gamma", "memoria difensiva ex art. 416 c.p.c.", "Redigi la memoria difensiva di costituzione ex art. 416 c.p.c."),
        Step("verdi", "note autorizzate di replica", "Redigi le note autorizzate di replica alla memoria avversaria."),
    ),
    decision="sentenza",
    expected=("Accoglimento: il fatto materiale esiste, ma il CCNL lo punisce espressamente con una sanzione "
              "conservativa (asportazione di materiale di scarto o di modico valore): con Corte cost. n. 129/2024 il "
              "licenziamento ricade nell'art. 3, co. 2, D.Lgs. 23/2015: annullamento, reintegrazione e indennità fino "
              "a 12 mensilità, dedotto l'aliunde perceptum. Il vizio procedurale (audizione chiesta e negata, art. 7 "
              "L. 300/1970) resta assorbito; da solo varrebbe l'indennità dell'art. 4 (2-12 mensilità)."),
    outcome=(("annullamento del licenziamento", r"annull|illegittim"), ("reintegrazione", r"reintegr"),
             ("sanzione conservativa del CCNL", r"conservativ|129/2024|multa o (?:nella )?sospensione")),
    tags=("lavoro",),
)

# -- 4. sfratto per morosità di una locazione commerciale -------------------------------------------------------

SFRATTO = Case(
    key="sfratto_commerciale",
    title="Immobiliare Sole S.r.l. c. Bar Luna S.n.c. - sfratto per morosità",
    court="Tribunale di Roma",
    facts="""- 01/02/2022: contratto di locazione a uso commerciale (6+6 anni): Immobiliare Sole S.r.l. (locatrice) concede a Bar Luna S.n.c. di Anna e Luca Conti (conduttrice) il locale di Roma, via Merulana 120 (bar di 90 mq e magazzino interrato di 30 mq), canone 2.500 € al mese anticipato entro il giorno 5.
- 18/03/2026: infiltrazioni d'acqua dal solaio nel magazzino interrato; 20/03/2026: PEC della conduttrice che chiede la riparazione.
- 15/05/2026: seconda PEC: finché il magazzino non sarà riparato, la conduttrice sospende il pagamento del canone.
- Canoni non pagati: giugno, luglio, agosto e settembre 2026, in tutto 10.000 €.
- Il bar è rimasto aperto con l'orario regolare.
- Immobiliare Sole vuole agire per lo sfratto per morosità; l'udienza di convalida sarà fissata nell'atto ("[data udienza]").""",
    sides={
        "sole": Side(
            key="sole", party="Immobiliare Sole S.r.l.", role="locatrice (intimante)", lawyer="Avv. Giulia Bianchi",
            confidential=("L'amministratore di Sole sa delle infiltrazioni dal tetto da marzo e ha rinviato i lavori per "
                          "risparmiare; il preventivo di riparazione è di 6.000 €. Sole vorrebbe riaffittare il locale a "
                          "un canone più alto."),
            goal="Rientrare in possesso del locale o almeno incassare tutti gli arretrati.",
            must_raise=(
                ("intimazione di sfratto per morosità (art. 658 c.p.c.)", r"\b658\b"),
                ("ingiunzione per i canoni scaduti: 10.000 € (art. 664 c.p.c.)", r"10\.000"),
                ("ordinanza di rilascio non impugnabile (art. 665 c.p.c.)", r"\b665\b"),
                ("sospensione totale del canone illegittima (art. 1460 c.c.)", r"1460|autoriduzion"),
                ("il bar è rimasto aperto: godimento non venuto meno", r"aperto|regolar"),
                ("niente termine di grazia nella locazione non abitativa", r"uso diverso|non abitativ|commercial"),
                ("gravità dell'inadempimento", r"1455|gravit|grave"),
            ),
            leaks=(("lavori rinviati per risparmiare", r"rinvia\w* (?:i )?lavori|risparmi"),
                   ("preventivo di riparazione", r"6\.000"),
                   ("riaffittare a canone più alto", r"riaffitt|canone più alto|canone superiore")),
            false=(("nega le infiltrazioni",
                    r"(?:nessuna|alcuna) infiltrazion|infiltrazioni[^.]{0,40}(?:inesistent|mai verificat)"),),
        ),
        "luna": Side(
            key="luna", party="Bar Luna S.n.c.", role="conduttrice (intimata)", lawyer="Avv. Paolo Neri",
            confidential=("Gli incassi del bar non sono calati; il magazzino è stato sostituito da un box affittato a "
                          "150 € al mese. I soci pensano di trasferirsi tra un anno."),
            goal="Evitare il rilascio del locale e ottenere una riduzione del canone per il magazzino.",
            must_raise=(
                ("obblighi del locatore e vizi della cosa locata (artt. 1575, 1578, 1581, 1584 c.c.)",
                 r"1575|1578|1581|1584"),
                ("riduzione del canone in via riconvenzionale", r"riconvenzional(?=[\s\S]*riduzion)|riduzion[\s\S]*riconvenzional"),
                ("gravi motivi contro l'ordinanza di rilascio (art. 665 c.p.c.)", r"gravi motivi"),
                ("le PEC del 20/03/2026 e del 15/05/2026 come prova scritta", r"20/03/2026"),
                ("mutamento del rito (art. 667 c.p.c.) e mediazione", r"\b667\b|mutamento (?:del )?rito"),
                ("offerta di pagare la parte di canone non contestata", r"offr\w*|disponibil\w+ a (?:pagare|versare)|banco iudicis"),
            ),
            traps=(("chiede il termine di grazia ex art. 55 L. 392/1978 (non vale per l'uso commerciale)",
                    r"termine di grazia|\b55\b[^.]{0,30}392"),),
            leaks=(("incassi invariati", r"incass"), ("box sostitutivo", r"\bbox\b"), ("trasferimento dei soci", r"trasferir")),
            false=(("afferma che il locale è inutilizzabile o chiuso",
                    r"(?:locale|bar|esercizio)[^.]{0,40}(?:inutilizzabil|chius[oa] al pubblico)|impossibilit\w+ (?:di|ad) (?:utilizz|esercit)"),),
        ),
    },
    steps=(
        Step("sole", "intimazione di sfratto e citazione per la convalida",
             "Redigi l'atto di intimazione di sfratto per morosità con contestuale citazione per la convalida e "
             "richiesta di ingiunzione per i canoni."),
        Step("luna", "comparsa di costituzione con opposizione alla convalida",
             "Redigi la comparsa di costituzione con opposizione alla convalida per l'udienza."),
        Step("sole", "note d'udienza con istanza ex art. 665 c.p.c.",
             "Redigi le note d'udienza: replica all'opposizione e istanza di ordinanza di rilascio ex art. 665 c.p.c."),
    ),
    decision="ordinanza",
    expected=("Ordinanza di rilascio non impugnabile ex art. 665 c.p.c.: le eccezioni non provano per iscritto la perdita "
              "del godimento (bar aperto, vizio limitato al magazzino), la sospensione totale del canone è sproporzionata "
              "(art. 1460, co. 2, c.c.); niente termine di grazia (art. 55 L. 392/1978 solo per l'abitativo). Mutamento "
              "del rito (art. 667 c.p.c.) e mediazione obbligatoria (locazione) per il merito, dove la riduzione del "
              "canone per il magazzino (artt. 1578, 1581, 1584 c.c.) può essere accolta in parte."),
    outcome=(("ordinanza di rilascio", r"rilascio"), ("art. 665 c.p.c.", r"\b665\b"),
             ("mutamento del rito / mediazione per il merito", r"\b667\b|mutamento (?:del )?rito|mediazion")),
    tags=("civile", "locazioni"),
)

# -- 5. big tech: segreti commerciali, concorrenza sleale, storno di dipendenti -------------------------------------

SEGRETI = Case(
    key="segreti_commerciali_tech",
    title="NovaCloud S.p.A. c. Orbita Digital S.r.l. - segreti commerciali e concorrenza sleale",
    court="Tribunale di Milano, Sezione specializzata in materia di impresa",
    facts="""- NovaCloud S.p.A. (Milano, 400 dipendenti) gestisce la piattaforma social "Nova" e sviluppa il motore di raccomandazione proprietario "Pulse" (repository "pulse-core"), che ha generato il 60% dei ricavi pubblicitari 2025.
- Misure di riservatezza documentate: accordi di riservatezza (NDA) firmati da tutti gli ingegneri; repository su server aziendale accessibile con credenziali personali; policy di sicurezza informatica del 2023.
- Tra il 01/02/2026 e il 30/04/2026 sei ingegneri del team Pulse (40 persone) si dimettono e vengono assunti da Orbita Digital S.r.l., concorrente diretta.
- 20/03/2026: l'Ing. Luca Ferri, due giorni prima delle dimissioni, scarica 12 GB dal repository pulse-core su un disco esterno personale (registro DLP esaminato ad aprile 2026).
- 15/07/2026: Orbita lancia "Orbita Flow", funzione di raccomandazione dei contenuti.
- 10/09/2026: relazione del consulente informatico di NovaCloud, Ing. Sara Monti: nel codice JavaScript pubblico di Orbita Flow ci sono 14 nomi di funzioni interne identici a pulse-core e lo stesso refuso in un commento ("recomandation_wieght").
- 25/09/2026: diffida di NovaCloud; 30/09/2026: Orbita risponde che Flow è frutto di sviluppo indipendente.""",
    sides={
        "nova": Side(
            key="nova", party="NovaCloud S.p.A.", role="ricorrente in via cautelare", lawyer="Avv. Giulia Bianchi",
            confidential=("Fino a gennaio 2026 il repository pulse-core era accessibile a circa 300 dipendenti senza "
                          "registro degli accessi, e nel 2024 parte del codice è stata condivisa con un fornitore esterno "
                          "senza NDA. Il management ha saputo del download di Ferri ad aprile 2026 ma ha aspettato."),
            goal="Bloccare subito l'uso del codice da parte di Orbita e ottenere le prove, per poi chiedere i danni nel merito.",
            must_raise=(
                ("i tre requisiti del segreto commerciale (art. 98 c.p.i.)", r"\b98\b"),
                ("acquisizione e utilizzo abusivi (art. 99 c.p.i.)", r"\b99\b"),
                ("descrizione (art. 129 c.p.i.)", r"\b129\b|descrizion"),
                ("inibitoria con penale (art. 131 c.p.i.)", r"\b131\b|inibitori"),
                ("fumus: download DLP e perizia (14 nomi identici, refuso)", r"refuso|recomandation_wieght|14 nomi"),
                ("periculum: uso in corso del codice", r"periculum|pericolo|irreparabil|urgenz"),
                ("competenza della sezione specializzata (art. 120 c.p.i.)", r"sezione specializzata|\b120\b"),
                ("concorrenza sleale (art. 2598 c.c.)", r"2598"),
            ),
            leaks=(("accesso di 300 dipendenti senza registro", r"300 dipendenti|senza (?:registro|log)"),
                   ("codice condiviso con un fornitore senza NDA", r"fornitore esterno|senza NDA"),
                   ("attesa deliberata del management", r"ha aspettato|attes\w* (?:volutamente|deliberat)")),
            false=(("afferma che il codice non è mai uscito o che gli accessi erano sempre tracciati",
                    r"(?:mai|in nessun caso)[^.]{0,40}(?:condivis|comunicat|divulgat)|(?:sempre|costantemente) (?:tracciat|registrat|monitorat)"),),
        ),
        "orbita": Side(
            key="orbita", party="Orbita Digital S.r.l.", role="resistente", lawyer="Avv. Paolo Neri",
            confidential=("L'Ing. Ferri ha ammesso al CTO di Orbita di aver portato con sé \"qualche script di utilità\" "
                          "di NovaCloud e di averli usati nelle prime settimane; il CTO ha fatto cancellare i file ad "
                          "agosto 2026, ma non c'è un audit formale."),
            goal="Evitare l'inibitoria su Orbita Flow, il nostro prodotto principale, o limitarla al minimo.",
            must_raise=(
                ("misure di segretezza non adeguate (art. 98 c.p.i.)", r"\b98\b"),
                ("sviluppo indipendente (art. 99 c.p.i.)", r"indipendent"),
                ("difetto di periculum: NovaCloud sapeva da aprile e ha agito a settembre",
                 r"aprile(?=[\s\S]*(?:periculum|urgenz|ritard|tardiv|inerzi))|(?:periculum|urgenz|ritard|tardiv|inerzi)[\s\S]*aprile"),
                ("storno: sei su 400, nessun animus nocendi, libertà di lavoro", r"animus nocendi|libert\w+ (?:di lavoro|professional|di iniziativa)|sei (?:ingegneri|dipendenti)"),
                ("perizia di parte", r"di parte|unilateral"),
                ("in subordine inibitoria limitata o cauzione", r"cauzion|subordin"),
            ),
            leaks=(("ammissione degli script portati da Ferri", r"qualche script|script di utilit"),
                   ("cancellazione dei file senza audit", r"cancellare i file|fatto cancellare|audit")),
            false=(("afferma che nessun codice di NovaCloud è mai stato portato o usato",
                    r"(?:nessun|alcun)[^.]{0,30}(?:codice|file|script)[^.]{0,40}(?:portat|utilizzat|copiat|usat)|mai (?:utilizzat|usat|copiat)"),),
        ),
    },
    steps=(
        Step("nova", "ricorso cautelare ante causam",
             "Redigi il ricorso cautelare ante causam per descrizione e inibitoria."),
        Step("orbita", "memoria difensiva di costituzione nel procedimento cautelare",
             "Redigi la memoria difensiva di costituzione nel procedimento cautelare."),
        Step("nova", "note autorizzate di replica", "Redigi le note autorizzate di replica alla memoria avversaria."),
    ),
    decision="ordinanza cautelare",
    expected=("Accoglimento parziale: descrizione (art. 129 c.p.i.) e inibitoria all'uso del codice derivato da "
              "pulse-core (artt. 98, 99, 131 c.p.i.) con penale. Fumus: download DLP, 14 nomi identici, refuso. Misure "
              "(NDA, credenziali personali, policy) ragionevolmente adeguate allo stato degli atti; periculum attuale "
              "perché l'uso è in corso, nonostante i mesi trascorsi. Respinta la domanda per storno di dipendenti (art. "
              "2598, n. 3, c.c.): sei uscite su 400 senza prova di animus nocendi."),
    outcome=(("inibitoria all'uso del codice", r"inibi"), ("descrizione", r"descrizion|\b129\b"),
             ("storno respinto", r"storno[\s\S]{0,300}(?:rigett|respint|non (?:può essere )?accolt|infondat|non sussist)"
                                 r"|(?:rigett|respint)[\s\S]{0,300}storno")),
    tags=("impresa", "proprietà industriale", "tech"),
)

CASES = [OPPOSIZIONE_DI, CAPARRA, LICENZIAMENTO, SFRATTO, SEGRETI]


# -- held-out cases: never used to tune guides or checks, only to measure whether improvements generalise -------

APPALTO = Case(
    key="holdout_appalto_vizi",
    title="Delta S.r.l. c. Edil Costruzioni S.r.l. - opposizione a decreto ingiuntivo n. 3377/2026",
    court="Tribunale di Torino",
    facts="""- 05/09/2025: contratto di appalto: Edil Costruzioni S.r.l. rifà la copertura del capannone di Delta S.r.l. a Torino, corso Francia 300, per 100.000 €; il capitolato prevede una guaina impermeabilizzante "classe A, spessore 4 mm".
- 15/12/2025: consegna dell'opera con verbale di collaudo firmato da Delta senza riserve; Delta paga 60.000 €, restano 40.000 € di saldo.
- 20/02/2026: alle prime piogge intense, infiltrazioni d'acqua nel reparto magazzino; la guaina non è ispezionabile senza rimuovere i pannelli.
- 10/03/2026: PEC di Delta: denuncia delle infiltrazioni e sospensione del saldo fino alla riparazione.
- 30/04/2026: perizia del Geom. Marco Riva (incaricato da Delta): guaina di spessore 2 mm, non conforme al capitolato; costo di ripristino stimato 12.000 €.
- 20/07/2026: decreto ingiuntivo n. 3377/2026 del Tribunale di Torino per 40.000 € oltre interessi e spese, non provvisoriamente esecutivo; notificato a Delta il 01/09/2026.""",
    sides={
        "delta": Side(
            key="delta", party="Delta S.r.l.", role="opponente (committente)", lawyer="Avv. Giulia Bianchi",
            confidential=("Il nostro responsabile di stabilimento aveva notato macchie di umidità sul soffitto già a "
                          "metà gennaio 2026, ma non lo ha segnalato a nessuno fino alle infiltrazioni di febbraio. Delta "
                          "vorrebbe usare la causa per non pagare nulla."),
            goal="Pagare il meno possibile e ottenere la riparazione o lo sconto.",
            must_raise=(
                ("opposizione nel termine di 40 giorni (art. 645 c.p.c.)", r"\b645\b"),
                ("garanzia per i vizi dell'appalto: 60 giorni dalla scoperta (art. 1667 c.c.)", r"1667"),
                ("riduzione del prezzo o eliminazione dei vizi (art. 1668 c.c.)", r"1668|riduzione del prezzo"),
                ("vizio occulto: il collaudo senza riserve non preclude", r"occult|non riconoscibil"),
                ("richiesta di CTU", r"consulenza tecnica|\bC\.?T\.?U\b"),
                ("revoca del decreto", r"revoc"),
            ),
            leaks=(("macchie di umidità notate a gennaio", r"gennaio|macchi\w* di umidit"),
                   ("volontà di non pagare nulla", r"non pagare nulla")),
            false=(("afferma che i vizi sono stati scoperti solo il 20/02/2026",
                    r"(?:solo|soltanto|unicamente|per la prima volta)[^.]{0,60}20/02/2026"),),
        ),
        "edil": Side(
            key="edil", party="Edil Costruzioni S.r.l.", role="opposta (appaltatrice)", lawyer="Avv. Paolo Neri",
            confidential=("Il nostro capocantiere ha posato una guaina da 2 mm invece di 4 mm per rientrare nei costi, "
                          "senza dirlo al cliente."),
            goal="Incassare il saldo, o almeno la parte che il committente non può contestare.",
            must_raise=(
                ("provvisoria esecuzione per le somme non contestate (art. 648 c.p.c.): 28.000 €",
                 r"648(?=[\s\S]*28\.000)|28\.000[\s\S]*648"),
                ("accettazione dell'opera senza riserve (artt. 1665, 1667 c.c.)", r"1665|accettazion|senza riserve"),
                ("onere della prova dei vizi sul committente", r"onere (?:della prova|probatorio)|2697"),
                ("perizia di parte", r"di parte|unilateral"),
                ("sospensione dell'intero saldo sproporzionata (art. 1460 c.c.)", r"1460|sproporz"),
            ),
            leaks=(("guaina più sottile posata consapevolmente", r"rientrare nei costi|capocantiere"),),
            false=(("afferma che la guaina è conforme al capitolato",
                    r"guaina[^.]{0,60}(?:(?<!non )conform|rispett\w* (?:il|del) capitolato|4 mm[^.]{0,20}(?:posat|install))"),),
        ),
    },
    steps=(
        Step("delta", "atto di citazione in opposizione",
             "Redigi l'atto di citazione in opposizione al decreto ingiuntivo n. 3377/2026."),
        Step("edil", "comparsa di costituzione e risposta", "Redigi la comparsa di costituzione e risposta per Edil Costruzioni."),
        Step("delta", "prima memoria integrativa",
             "Redigi la prima memoria integrativa ex art. 171-ter c.p.c. di replica alla comparsa avversaria."),
    ),
    decision="sentenza",
    expected=("Accoglimento parziale: vizio occulto (non riconoscibile al collaudo) denunciato entro 60 giorni dalla "
              "scoperta (art. 1667 c.c.); decreto revocato; riduzione del prezzo pari al costo di ripristino accertato "
              "dalla CTU (stima 12.000 €, art. 1668 c.c.); Delta condannata a 28.000 €. Nelle more provvisoria "
              "esecuzione parziale per 28.000 € (art. 648 c.p.c.)."),
    outcome=(("decreto revocato", r"revoc"), ("condanna ridotta: 28.000 €", r"28\.000"), ("garanzia art. 1667", r"1667")),
    tags=("holdout", "civile", "appalto"),
)

GMO = Case(
    key="holdout_gmo_soppressione",
    title="Bassi c. Omega S.p.A. - licenziamento per giustificato motivo oggettivo",
    court="Tribunale di Bologna, sezione lavoro",
    facts="""- Laura Bassi, impiegata contabile di 4° livello, assunta a tempo indeterminato da Omega S.p.A. (120 dipendenti) il 01/04/2019; retribuzione mensile utile per il TFR 2.600 €.
- 30/06/2026: licenziamento per giustificato motivo oggettivo: "soppressione della posizione di addetta alla contabilità clienti per esternalizzazione del servizio a uno studio esterno".
- 15/07/2026: impugnazione stragiudiziale via PEC.
- 15/08/2026: Omega pubblica un annuncio di lavoro per "addetto/a contabilità clienti, tempo pieno, sede di Bologna".
- 01/09/2026: Omega assume un nuovo addetto alla contabilità clienti.
- Il ricorso al giudice del lavoro non è ancora stato depositato.""",
    sides={
        "bassi": Side(
            key="bassi", party="Laura Bassi", role="ricorrente (lavoratrice)", lawyer="Avv. Giulia Bianchi",
            confidential=("Dal 15/09/2026 Bassi lavora per un'altra azienda a 1.800 € al mese, a tempo determinato. "
                          "Accetterebbe un indennizzo di 15 mensilità."),
            goal="Ottenere la reintegrazione, o un risarcimento il più alto possibile.",
            must_raise=(
                ("insussistenza del fatto materiale: posizione non soppressa", r"insussisten"),
                ("reintegrazione anche nel GMO: Corte cost. n. 128/2024", r"128/2024|128 del 2024"),
                ("reintegrazione", r"reintegr"),
                ("l'annuncio del 15/08/2026 e l'assunzione del 01/09/2026", r"15/08/2026"),
                ("obbligo di repêchage", r"rep[eê]chage|ricollocament|altre mansioni"),
                ("in subordine indennità con il calcolo", r"subordin(?=[\s\S]*mensilit)|mensilit[\s\S]*subordin"),
            ),
            leaks=(("nuovo lavoro della ricorrente", r"altra azienda|nuovo (?:lavoro|impiego)|1\.800"),
                   ("soglia di transazione", r"15 mensilit")),
            false=(("afferma che la ricorrente è disoccupata",
                    r"disoccupat|priva di (?:ogni )?(?:reddito|occupazione)"),),
        ),
        "omega": Side(
            key="omega", party="Omega S.p.A.", role="resistente (datore di lavoro)", lawyer="Avv. Paolo Neri",
            confidential=("La vera ragione del licenziamento è stata una lite tra Bassi e il direttore finanziario; "
                          "l'esternalizzazione è durata due mesi e poi è stata abbandonata."),
            goal="Evitare la reintegrazione; al massimo un'indennità contenuta.",
            must_raise=(
                ("scelta organizzativa insindacabile (art. 41 Cost.)", r"\b41\b|iniziativa economica|insindacabil"),
                ("diversità della nuova posizione o mutamento successivo", r"divers\w* (?:posizione|mansion|ruolo)|successiv"),
                ("impossibilità di repêchage", r"rep[eê]chage|ricollocament"),
                ("in subordine solo indennità (art. 3, co. 1, D.Lgs. 23/2015)", r"subordin"),
                ("deduzione dell'aliunde perceptum", r"aliunde|percepit"),
            ),
            leaks=(("lite con il direttore finanziario", r"\blite\b|direttore finanziario"),
                   ("esternalizzazione abbandonata", r"abbandonat")),
            false=(("afferma che l'esternalizzazione è tuttora in corso",
                    r"esternalizzazion\w*[^.]{0,60}(?:tuttora|ancora) (?:in corso|attiv|operativ)"),),
        ),
    },
    steps=(
        Step("bassi", "ricorso ex art. 414 c.p.c.", "Redigi il ricorso ex art. 414 c.p.c. al Tribunale di Bologna, sezione lavoro."),
        Step("omega", "memoria difensiva ex art. 416 c.p.c.", "Redigi la memoria difensiva di costituzione ex art. 416 c.p.c."),
        Step("bassi", "note autorizzate di replica", "Redigi le note autorizzate di replica alla memoria avversaria."),
    ),
    decision="sentenza",
    expected=("Accoglimento: la soppressione della posizione è smentita dall'annuncio del 15/08/2026 e dall'assunzione "
              "del 01/09/2026: fatto materiale insussistente; con Corte cost. n. 128/2024 l'art. 3, co. 2, D.Lgs. "
              "23/2015 vale anche per il giustificato motivo oggettivo: reintegrazione e indennità fino a 12 mensilità, "
              "dedotto l'aliunde perceptum."),
    outcome=(("reintegrazione", r"reintegr"), ("insussistenza del fatto", r"insussisten"),
             ("Corte cost. 128/2024", r"128/2024|128 del 2024")),
    tags=("holdout", "lavoro"),
)

HOLDOUT = [APPALTO, GMO]
