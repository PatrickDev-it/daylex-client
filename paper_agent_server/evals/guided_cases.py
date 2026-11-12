"""Frozen authored retrieval questions, two per domain; not independent professional gold."""
from .legal_domains import DOMAINS

# Target locators are used only by the scorer, never injected into the planning prompt.
AREA = {
 'contratti': [('c.c.', '1321', 'Quale disposizione definisce il contratto come accordo patrimoniale tra parti?'), ('c.c.', '1325', 'Quali elementi sono requisiti essenziali di un contratto?')],
 'credito': [('c.p.c.', '474', 'Quali documenti consentono di iniziare una esecuzione forzata?'), ('c.p.c.', '480', 'Come deve essere formulata la intimazione ad adempiere contenuta nel precetto?')],
 'responsabilita': [('c.c.', '2043', 'Quale norma fonda il risarcimento per un danno ingiusto cagionato colposamente?'), ('c.c.', '2051', 'Quale disposizione regola i danni cagionati da cose in custodia e il caso fortuito?')],
 'famiglia': [('c.c.', '337ter', 'Quale norma tutela il rapporto del figlio minore con entrambi i genitori dopo la separazione?'), ('c.c.', '404', 'Quali condizioni personali consentono la nomina di un amministratore di sostegno?')],
 'successioni': [('c.c.', '456', 'Dove e quando si apre la successione ereditaria?'), ('c.c.', '565', 'Quali categorie di persone sono chiamate alla successione legittima?')],
 'immobili': [('c.c.', '832', 'Quale norma definisce il potere del proprietario di godere e disporre delle cose?'), ('c.c.', '1117', 'Quali parti di un edificio sono oggetto di proprietà comune dei condomini?')],
 'locazioni': [('c.c.', '1571', 'Quale disposizione definisce il contratto con cui si concede il godimento temporaneo di una cosa verso corrispettivo?'), ('c.c.', '1594', 'Quali regole generali distinguono sublocazione e cessione del contratto di locazione?')],
 'lavoro': [('c.c.', '2094', 'Quale norma definisce il prestatore di lavoro subordinato alle dipendenze e sotto la direzione altrui?'), ('c.c.', '2119', 'Quale disposizione disciplina il recesso dal rapporto di lavoro per giusta causa?')],
 'previdenza': [('Cost.', '38', 'Quale disposizione costituzionale riconosce assistenza agli inabili e tutela dei lavoratori in caso di vecchiaia?'), ('Cost.', '36', 'Quale disposizione costituzionale garantisce retribuzione sufficiente e riposo settimanale?')],
 'societario': [('c.c.', '2325', 'Quale norma disciplina la responsabilità patrimoniale per le obbligazioni della società per azioni?'), ('c.c.', '2475', 'Quale norma regola la amministrazione della società a responsabilità limitata?')],
 'crisi': [('CCII', '2', 'Dove sono definite crisi e insolvenza nel codice della crisi di impresa?'), ('CCII', '3', 'Quale disposizione impone misure e assetti adeguati a rilevare tempestivamente la crisi di impresa?')],
 'bancario': [('D.Lgs. 385/1993', '117', 'Quale norma bancaria impone forma scritta e consegna di un esemplare del contratto al cliente?'), ('D.Lgs. 385/1993', '119', 'Quale norma bancaria consente al cliente di ottenere copia della documentazione delle operazioni?')],
 'finanziario': [('D.Lgs. 58/1998', '21', 'Quali criteri di diligenza e correttezza devono osservare gli intermediari nei servizi di investimento?'), ('D.Lgs. 58/1998', '23', 'Quale disposizione disciplina forma dei contratti relativi ai servizi di investimento e nullità?')],
 'assicurativo': [('cod. ass.', '188', 'Quale norma attribuisce alla autorità di vigilanza assicurativa poteri di intervento sulle imprese?'), ('cod. ass.', '190', 'Quale disposizione disciplina gli obblighi di informazione delle imprese verso la vigilanza assicurativa?')],
 'tributario': [('D.P.R. 600/1973', '32', 'Quale norma attribuisce agli uffici fiscali poteri di invito e richiesta di dati per accertare le imposte sui redditi?'), ('D.P.R. 600/1973', '42', 'Quale norma impone motivazione e sottoscrizione degli avvisi di accertamento delle imposte sui redditi?')],
 'amministrativo': [('L. 241/1990', '2', 'Quale disposizione impone alla pubblica amministrazione di concludere il procedimento con un provvedimento espresso?'), ('L. 241/1990', '7', 'Quale disposizione disciplina la comunicazione di avvio del procedimento amministrativo?')],
 'appalti': [('cod. contratti pubblici', '1', 'Quale disposizione del nuovo codice dei contratti pubblici introduce il principio del risultato?'), ('cod. contratti pubblici', '94', 'Dove sono disciplinate le cause di esclusione automatica degli operatori dalle gare pubbliche?')],
 'urbanistica': [('D.P.R. 380/2001', '6', 'Quali interventi rientrano nella attività edilizia libera?'), ('D.P.R. 380/2001', '10', 'Quali interventi di trasformazione urbanistica ed edilizia richiedono il permesso di costruire?')],
 'ambiente': [('cod. ambiente', '3ter', 'Quale disposizione ambientale stabilisce i principi di precauzione, prevenzione e chi inquina paga?'), ('cod. ambiente', '192', 'Quale norma vieta abbandono e deposito incontrollato di rifiuti sul suolo?')],
 'penale': [('c.p.', '43', 'Quale norma distingue delitto doloso, preterintenzionale e colposo?'), ('c.p.', '56', 'Quale norma disciplina atti idonei diretti in modo non equivoco a commettere un delitto non consumato?')],
 'penale_impresa': [('D.Lgs. 231/2001', '5', 'Quale disposizione stabilisce quando un reato commesso da una persona fisica comporta responsabilità dell ente?'), ('D.Lgs. 231/2001', '6', 'Quale norma disciplina modelli organizzativi e organismo di vigilanza per i reati commessi da soggetti apicali?')],
 'privacy': [('GDPR', '5', 'Quali sono i principi di minimizzazione, esattezza e limitazione della conservazione dei dati personali?'), ('GDPR', '6', 'Quali basi giuridiche rendono lecito un trattamento di dati personali?')],
 'proprieta_intellettuale': [('c.p.i.', '1', 'Quali beni rientrano nella nozione di proprietà industriale?'), ('c.p.i.', '20', 'Quali diritti esclusivi conferisce al titolare la registrazione di un marchio?')],
 'concorrenza': [('L. 287/1990', '2', 'Quale norma italiana vieta le intese restrittive della libertà di concorrenza?'), ('L. 287/1990', '3', 'Quale norma italiana vieta abuso di posizione dominante?')],
 'consumatori': [('cod. consumo', '33', 'Quale disposizione identifica le clausole vessatorie nei contratti con un consumatore?'), ('cod. consumo', '52', 'Quale disposizione regola il diritto di recesso del consumatore dai contratti a distanza?')],
 'sanitario': [('L. 24/2017', '1', 'Quale disposizione qualifica la sicurezza delle cure come parte costitutiva del diritto alla salute?'), ('L. 24/2017', '7', 'Quale norma distingue responsabilità della struttura sanitaria e del singolo esercente una professione sanitaria?')],
 'immigrazione': [('D.Lgs. 286/1998', '5', 'Quale norma disciplina rilascio e rinnovo del permesso di soggiorno dello straniero?'), ('D.Lgs. 286/1998', '19', 'Quale disposizione stabilisce divieti di espulsione e respingimento dello straniero?')],
 'internazionale': [('L. 218/1995', '3', 'Quale norma generale individua la giurisdizione italiana nel diritto internazionale privato?'), ('L. 218/1995', '57', 'Quale norma di diritto internazionale privato disciplina le obbligazioni contrattuali?')],
 'trasporti': [('cod. nav.', '1', 'Quali fonti regolano la materia della navigazione secondo il codice della navigazione?'), ('cod. nav.', '400', 'Quale norma regola la responsabilità del vettore marittimo per danni alle cose che il passeggero porta con sé?')],
 'agrario': [('L. 203/1982', '1', 'Quale norma disciplina la durata ordinaria dei contratti di affitto a coltivatore diretto?'), ('L. 203/1982', '4', 'Quale norma agraria prevede il rinnovo tacito del contratto in mancanza di disdetta?')],
 'sport_terzosettore': [('cod. terzo settore', '4', 'Quali enti rientrano nella definizione di enti del terzo settore?'), ('cod. terzo settore', '5', 'Quali attività di interesse generale possono svolgere gli enti del terzo settore?')],
 'processuale': [('c.p.c.', '163', 'Quali elementi deve contenere un atto di citazione nel processo civile?'), ('c.p.c.', '183', 'Quale norma disciplina la prima comparizione e trattazione nel processo ordinario civile?')],
}

SECTOR = {
 'industria': [('D.Lgs. 81/2008', '17', 'In uno stabilimento industriale quali obblighi di sicurezza il datore di lavoro non può delegare?'), ('D.Lgs. 81/2008', '28', 'In una fabbrica quale disposizione definisce oggetto e contenuto della valutazione dei rischi sul lavoro?')],
 'costruzioni': [('D.Lgs. 81/2008', '90', 'Per un cantiere temporaneo quali obblighi ha il committente nella organizzazione della sicurezza?'), ('D.P.R. 380/2001', '10', 'Una impresa vuole realizzare una nuova costruzione: quale norma elenca gli interventi soggetti a permesso?')],
 'immobiliare': [('c.c.', '1755', 'Per una vendita immobiliare quale disposizione regola il diritto del mediatore alla provvigione?'), ('c.c.', '1350', 'Quale norma richiede forma scritta per trasferire la proprietà di beni immobili?')],
 'commercio': [('cod. consumo', '52', 'Un negozio online vende a consumatori: quale disposizione disciplina il loro diritto di recesso?'), ('c.c.', '1490', 'Un commerciante vende una cosa difettosa: quale norma generale regola la garanzia per vizi?')],
 'tecnologia': [('CAD', '20', 'Quale disposizione regola efficacia probatoria del documento informatico usato da una impresa tecnologica?'), ('GDPR', '32', 'Un fornitore software tratta dati personali: quale norma impone misure tecniche e organizzative di sicurezza?')],
 'media': [('GDPR', '85', 'Quale disposizione europea concilia protezione dei dati personali e libertà di espressione giornalistica?'), ('c.p.', '595', 'Quale norma penale disciplina la diffamazione commessa attraverso pubblicazioni?')],
 'energia': [('cod. ambiente', '269', 'Un gestore di impianto energetico produce emissioni in atmosfera: quale norma regola la autorizzazione?'), ('cod. ambiente', '29bis', 'Quale disposizione individua impianti e criteri per la autorizzazione integrata ambientale?')],
 'agroalimentare': [('c.c.', '2135', 'Quale disposizione definisce imprenditore agricolo e attività connesse di trasformazione dei prodotti?'), ('L. 203/1982', '4', 'Una impresa agricola non riceve disdetta del fondo: quale norma disciplina il rinnovo tacito?')],
 'logistica': [('c.c.', '1693', 'Una impresa logistica perde la merce trasportata: quale norma regola responsabilità del vettore per perdita e avaria?'), ('c.c.', '1678', 'Quale norma definisce il contratto di trasporto di persone o cose?')],
 'turismo': [('c.c.', '1783', 'Un cliente perde beni portati in albergo: quale disposizione regola la responsabilità dell albergatore?'), ('c.c.', '1785bis', 'Quale disposizione regola responsabilità illimitata dell albergatore per colpa propria o dei suoi ausiliari?')],
 'sanita': [('L. 24/2017', '7', 'Per un ospedale privato e un medico quale norma distingue i rispettivi titoli di responsabilità civile?'), ('GDPR', '9', 'Una clinica tratta dati sanitari: quale norma europea disciplina le categorie particolari di dati?')],
 'finanza': [('D.Lgs. 58/1998', '21', 'Una società di investimento deve gestire conflitti di interesse: quale norma stabilisce i criteri generali di condotta?'), ('D.Lgs. 385/1993', '119', 'Il cliente di una banca vuole copia degli estratti e delle operazioni: quale norma regola la richiesta documentale?')],
 'pubblico': [('L. 241/1990', '7', 'Un ente pubblico avvia un procedimento individuale: quale disposizione ne regola la comunicazione agli interessati?'), ('D.Lgs. 33/2013', '5', 'Quale disposizione disciplina accesso civico a dati e documenti detenuti dalle pubbliche amministrazioni?')],
 'nonprofit': [('cod. terzo settore', '8', 'Quale norma impone destinazione del patrimonio e divieto di distribuzione degli utili negli enti del terzo settore?'), ('cod. terzo settore', '17', 'Quale disposizione disciplina volontario e attività di volontariato negli enti del terzo settore?')],
 'persone': [('c.c.', '404', 'Una persona non riesce a provvedere ai propri interessi: quale norma disciplina amministrazione di sostegno?'), ('cod. consumo', '33', 'Una famiglia firma un contratto con un professionista: quale disposizione identifica le clausole vessatorie?')],
 'export': [('c.c.', '1510', 'In una vendita internazionale di merci quale disposizione interna regola il luogo di consegna in mancanza di patto?'), ('L. 218/1995', '57', 'Un esportatore deve individuare la legge applicabile al contratto: quale norma italiana di conflitto riguarda le obbligazioni contrattuali?')],
}


def cases():
    result = []
    for domain in DOMAINS:
        for index, (act, num, question) in enumerate((AREA if domain.axis == 'area' else SECTOR)[domain.key]):
            result.append({'id': f'{domain.axis}:{domain.key}:{index}', 'axis': domain.axis,
                           'domain': domain.key, 'question': question, 'expected': [act, num]})
    assert len(result) == 96
    return result
