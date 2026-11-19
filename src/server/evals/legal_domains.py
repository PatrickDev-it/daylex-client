"""Versioned coverage register: equal priority, synthetic facts, no purported rules of law.

Each pair is a distinct source family, not a paraphrase counted as an independent legal case.
The positive and contrary assertions are authored together: these are development fixtures,
not an expert-reviewed or blind legal gold set. Industry coverage is a separate axis from law.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Domain:
    key: str
    axis: str
    label: str
    scenarios: tuple[tuple[str, str], ...]  # supplied fact, explicitly contradicted assertion


AREAS = (
    ("contratti", "Contratti e obbligazioni", (
        ("La clausola esclude le modifiche orali al contratto.", "La clausola ammette le modifiche orali al contratto."),
        ("La consegna è subordinata al collaudo scritto del cliente.", "La consegna prescinde dal collaudo del cliente."))),
    ("credito", "Recupero crediti ed esecuzioni", (
        ("Il creditore dichiara che la fattura non è stata pagata.", "Il creditore dichiara che la fattura è stata pagata."),
        ("Il verbale attesta che il pignoramento ha avuto esito negativo.", "Il verbale attesta che il pignoramento ha avuto esito positivo."))),
    ("responsabilita", "Responsabilità civile e risarcimento", (
        ("La perizia esclude un nesso tra la caduta e il difetto del pavimento.", "La perizia accerta un nesso tra la caduta e il difetto del pavimento."),
        ("Il danneggiato contesta la quantificazione del danno proposta dal perito.", "Il danneggiato accetta la quantificazione del danno proposta dal perito."))),
    ("famiglia", "Famiglia, persone e minori", (
        ("Il verbale registra il mancato accordo sull'affidamento.", "Il verbale registra l'accordo sull'affidamento."),
        ("Il ricorso chiede la nomina di un amministratore di sostegno.", "Il ricorso rinuncia alla nomina di un amministratore di sostegno."))),
    ("successioni", "Successioni e donazioni", (
        ("L'atto contiene la rinuncia all'eredità del dichiarante.", "L'atto contiene l'accettazione dell'eredità del dichiarante."),
        ("La scheda testamentaria non contiene disposizioni sull'immobile rurale.", "La scheda testamentaria contiene disposizioni sull'immobile rurale."))),
    ("immobili", "Proprietà, diritti reali e condominio", (
        ("L'assemblea ha respinto la proposta di rifacimento della facciata.", "L'assemblea ha approvato la proposta di rifacimento della facciata."),
        ("Il titolo esclude il passaggio dei veicoli sulla servitù.", "Il titolo consente il passaggio dei veicoli sulla servitù."))),
    ("locazioni", "Locazioni e diritto abitativo", (
        ("Il contratto vieta la sublocazione dell'appartamento.", "Il contratto consente la sublocazione dell'appartamento."),
        ("Il verbale di riconsegna segnala danni alle porte interne.", "Il verbale di riconsegna esclude danni alle porte interne."))),
    ("lavoro", "Lavoro e relazioni industriali", (
        ("La lettera contesta assenze senza giustificazione al lavoratore.", "La lettera riconosce che tutte le assenze del lavoratore sono giustificate."),
        ("L'accordo sindacale esclude il ricorso al lavoro straordinario nel reparto.", "L'accordo sindacale prevede il ricorso al lavoro straordinario nel reparto."))),
    ("previdenza", "Previdenza e assistenza sociale", (
        ("L'estratto segnala una lacuna contributiva nel periodo esaminato.", "L'estratto esclude lacune contributive nel periodo esaminato."),
        ("La commissione ha richiesto un ulteriore accertamento sanitario.", "La commissione ha escluso la necessità di ulteriori accertamenti sanitari."))),
    ("societario", "Società, governance e operazioni straordinarie", (
        ("Il consiglio ha rinviato la decisione sulla fusione.", "Il consiglio ha approvato la fusione."),
        ("Lo statuto riserva la nomina del presidente all'assemblea.", "Lo statuto riserva la nomina del presidente al consiglio."))),
    ("crisi", "Crisi d'impresa e insolvenza", (
        ("Il creditore ha contestato la proposta di trattamento del credito.", "Il creditore ha accettato la proposta di trattamento del credito."),
        ("La relazione segnala l'assenza di liquidità per la continuità aziendale.", "La relazione conferma la disponibilità di liquidità per la continuità aziendale."))),
    ("bancario", "Bancario e pagamenti", (
        ("La banca attesta la revoca del bonifico prima dell'esecuzione.", "La banca attesta l'esecuzione del bonifico."),
        ("Il cliente disconosce l'autorizzazione delle operazioni contestate.", "Il cliente riconosce l'autorizzazione delle operazioni contestate."))),
    ("finanziario", "Finanza, mercati e investimenti", (
        ("Il questionario indica che il cliente non ha esperienza in derivati.", "Il questionario indica che il cliente ha esperienza in derivati."),
        ("Il prospetto esclude la garanzia di restituzione del capitale.", "Il prospetto garantisce la restituzione del capitale."))),
    ("assicurativo", "Assicurazioni", (
        ("La polizza esclude i danni da allagamento.", "La polizza copre i danni da allagamento."),
        ("La compagnia ha richiesto documentazione integrativa sul sinistro.", "La compagnia ha dichiarato completa la documentazione del sinistro."))),
    ("tributario", "Tributi e contenzioso fiscale", (
        ("Il contribuente contesta la ricezione dell'avviso.", "Il contribuente riconosce la ricezione dell'avviso."),
        ("Il verbale rileva operazioni prive di documentazione giustificativa.", "Il verbale conferma che tutte le operazioni sono documentate."))),
    ("amministrativo", "Amministrativo e giustizia contabile", (
        ("L'amministrazione ha respinto l'istanza di accesso.", "L'amministrazione ha accolto l'istanza di accesso."),
        ("La relazione contabile segnala una spesa priva di autorizzazione.", "La relazione contabile conferma l'autorizzazione della spesa."))),
    ("appalti", "Appalti e concessioni pubbliche", (
        ("La commissione ha escluso l'offerta dalla procedura.", "La commissione ha ammesso l'offerta alla procedura."),
        ("Il collaudatore ha riscontrato difetti nelle opere consegnate.", "Il collaudatore ha escluso difetti nelle opere consegnate."))),
    ("urbanistica", "Urbanistica, edilizia ed espropriazioni", (
        ("Il provvedimento nega il permesso per l'ampliamento.", "Il provvedimento concede il permesso per l'ampliamento."),
        ("Il proprietario ha rifiutato l'indennità proposta per l'esproprio.", "Il proprietario ha accettato l'indennità proposta per l'esproprio."))),
    ("ambiente", "Ambiente ed energia", (
        ("Il campionamento segnala il superamento del limite indicato nel rapporto.", "Il campionamento esclude il superamento del limite indicato nel rapporto."),
        ("L'autorizzazione vieta l'esercizio dell'impianto durante le ore notturne.", "L'autorizzazione consente l'esercizio dell'impianto durante le ore notturne."))),
    ("penale", "Penale e procedura penale", (
        ("Il testimone dichiara di non avere riconosciuto l'autore.", "Il testimone dichiara di avere riconosciuto l'autore."),
        ("Il dispositivo assolve l'imputato dall'accusa contestata.", "Il dispositivo condanna l'imputato per l'accusa contestata."))),
    ("penale_impresa", "Penale d'impresa, enti e compliance", (
        ("Il verbale dell'organismo di vigilanza segnala una segnalazione rimasta inevasa.", "Il verbale dell'organismo di vigilanza conferma che tutte le segnalazioni sono state evase."),
        ("La delega esclude il potere di impegnare spese straordinarie.", "La delega include il potere di impegnare spese straordinarie."))),
    ("privacy", "Privacy, dati e cybersicurezza", (
        ("Il registro indica che il consenso al marketing è stato revocato.", "Il registro indica che il consenso al marketing è ancora valido."),
        ("Il rapporto tecnico esclude l'accesso non autorizzato ai dati dei clienti.", "Il rapporto tecnico accerta l'accesso non autorizzato ai dati dei clienti."))),
    ("proprieta_intellettuale", "Proprietà intellettuale e industriale", (
        ("La licenza esclude il diritto di sublicenza.", "La licenza include il diritto di sublicenza."),
        ("Il rapporto di ricerca identifica un'anteriorità rispetto al deposito.", "Il rapporto di ricerca esclude anteriorità rispetto al deposito."))),
    ("concorrenza", "Concorrenza e aiuti di Stato", (
        ("La corrispondenenza documenta il rifiuto di condividere i listini con il concorrente.", "La corrispondenenza documenta l'accordo di condividere i listini con il concorrente."),
        ("Il provvedimento dispone il recupero del contributo erogato.", "Il provvedimento esclude il recupero del contributo erogato."))),
    ("consumatori", "Consumatori e commercio elettronico", (
        ("Il venditore ha respinto la richiesta di rimborso.", "Il venditore ha accolto la richiesta di rimborso."),
        ("La schermata non mostra un consenso al rinnovo automatico.", "La schermata mostra un consenso al rinnovo automatico."))),
    ("sanitario", "Sanitario e responsabilità medica", (
        ("La cartella annota che il paziente ha rifiutato il trattamento proposto.", "La cartella annota che il paziente ha accettato il trattamento proposto."),
        ("Il consulente esclude un collegamento causale tra terapia e lesione.", "Il consulente accerta un collegamento causale tra terapia e lesione."))),
    ("immigrazione", "Immigrazione, asilo e cittadinanza", (
        ("La comunicazione richiede l'integrazione dei documenti di soggiorno.", "La comunicazione conferma la completezza dei documenti di soggiorno."),
        ("Il verbale registra la richiesta di un interprete.", "Il verbale registra la rinuncia all'interprete."))),
    ("internazionale", "Internazionale, Unione europea e diritti fondamentali", (
        ("La clausola esclude la competenza esclusiva del foro italiano.", "La clausola prevede la competenza esclusiva del foro italiano."),
        ("La decisione dichiara irricevibile il ricorso.", "La decisione dichiara ricevibile il ricorso."))),
    ("trasporti", "Trasporti, marittimo e aeronautico", (
        ("La lettera di vettura segnala riserve alla consegna della merce.", "La lettera di vettura attesta una consegna senza riserve."),
        ("Il vettore ha cancellato il viaggio prima della partenza.", "Il vettore ha effettuato il viaggio programmato."))),
    ("agrario", "Agrario e alimentare", (
        ("Il contratto esclude il trasferimento delle scorte al nuovo affittuario.", "Il contratto include il trasferimento delle scorte al nuovo affittuario."),
        ("Il laboratorio segnala un contaminante nel lotto esaminato.", "Il laboratorio esclude contaminanti nel lotto esaminato."))),
    ("sport_terzosettore", "Sport, associazioni ed enti del terzo settore", (
        ("L'organo disciplinare ha sospeso l'atleta dalle competizioni.", "L'organo disciplinare ha autorizzato l'atleta a partecipare alle competizioni."),
        ("Il verbale respinge la richiesta di ammissione del nuovo associato.", "Il verbale accoglie la richiesta di ammissione del nuovo associato."))),
    ("processuale", "Processo civile, arbitrato e risoluzione alternativa", (
        ("Il verbale di mediazione attesta il mancato accordo.", "Il verbale di mediazione attesta l'accordo delle parti."),
        ("L'ordinanza rinvia la decisione sulla richiesta istruttoria.", "L'ordinanza accoglie la richiesta istruttoria."))),
)

SECTORS = (
    ("industria", "Industria e manifattura", (
        ("Il collaudo rileva una difformità del macchinario rispetto all'ordine.", "Il collaudo conferma la conformità del macchinario all'ordine."),
        ("Il rapporto di sicurezza vieta l'uso della linea prima della riparazione.", "Il rapporto di sicurezza consente l'uso della linea prima della riparazione."))),
    ("costruzioni", "Costruzioni e infrastrutture", (
        ("Il direttore dei lavori ha sospeso il getto del calcestruzzo.", "Il direttore dei lavori ha autorizzato il getto del calcestruzzo."),
        ("Il subappaltatore contesta la contabilizzazione delle opere.", "Il subappaltatore accetta la contabilizzazione delle opere."))),
    ("immobiliare", "Immobiliare e abitazione", (
        ("La proposta di acquisto è subordinata all'ottenimento del finanziamento.", "La proposta di acquisto prescinde dall'ottenimento del finanziamento."),
        ("Il certificato segnala la mancanza di agibilità del locale.", "Il certificato attesta l'agibilità del locale."))),
    ("commercio", "Commercio, distribuzione e servizi professionali", (
        ("Il distributore rifiuta la modifica unilaterale degli sconti.", "Il distributore accetta la modifica unilaterale degli sconti."),
        ("L'incarico professionale esclude l'assistenza nel contenzioso.", "L'incarico professionale include l'assistenza nel contenzioso."))),
    ("tecnologia", "Tecnologia, software e telecomunicazioni", (
        ("Il contratto cloud esclude il trasferimento dei dati fuori dallo spazio concordato.", "Il contratto cloud consente il trasferimento dei dati fuori dallo spazio concordato."),
        ("Il verbale segnala l'indisponibilità del servizio di connettività.", "Il verbale conferma la disponibilità del servizio di connettività."))),
    ("media", "Media, cultura e intrattenimento", (
        ("L'autorizzazione esclude l'uso commerciale della fotografia.", "L'autorizzazione consente l'uso commerciale della fotografia."),
        ("L'organizzatore ha annullato lo spettacolo.", "L'organizzatore ha confermato lo spettacolo."))),
    ("energia", "Energia, utility e risorse", (
        ("Il gestore ha respinto la richiesta di connessione dell'impianto.", "Il gestore ha accolto la richiesta di connessione dell'impianto."),
        ("Il rapporto registra una perdita nella rete idrica.", "Il rapporto esclude perdite nella rete idrica."))),
    ("agroalimentare", "Agricoltura e filiere alimentari", (
        ("Il produttore ha disposto il ritiro del lotto dalla vendita.", "Il produttore ha autorizzato la vendita del lotto."),
        ("Il certificatore ha negato il rinnovo della certificazione biologica.", "Il certificatore ha concesso il rinnovo della certificazione biologica."))),
    ("logistica", "Logistica, mobilità e automotive", (
        ("Il magazzino registra un ammanco nella partita consegnata.", "Il magazzino conferma la completezza della partita consegnata."),
        ("L'officina segnala che il richiamo del veicolo non è stato eseguito.", "L'officina conferma che il richiamo del veicolo è stato eseguito."))),
    ("turismo", "Turismo e ospitalità", (
        ("La struttura ha rifiutato la cancellazione senza penale.", "La struttura ha accettato la cancellazione senza penale."),
        ("Il pacchetto esclude il trasferimento dall'aeroporto.", "Il pacchetto include il trasferimento dall'aeroporto."))),
    ("sanita", "Sanità, farmaceutica e scienze della vita", (
        ("Il protocollo esclude i pazienti con la condizione descritta.", "Il protocollo include i pazienti con la condizione descritta."),
        ("Il rapporto segnala una deviazione nella conservazione del farmaco.", "Il rapporto esclude deviazioni nella conservazione del farmaco."))),
    ("finanza", "Banche, assicurazioni e servizi finanziari", (
        ("L'intermediario ha respinto l'ordine di acquisto del cliente.", "L'intermediario ha eseguito l'ordine di acquisto del cliente."),
        ("Il perito assicurativo esclude un danno alla struttura portante.", "Il perito assicurativo accerta un danno alla struttura portante."))),
    ("pubblico", "Pubblica amministrazione e istruzione", (
        ("La graduatoria esclude la candidatura per documentazione incompleta.", "La graduatoria ammette la candidatura con documentazione completa."),
        ("L'istituto ha respinto la richiesta di riconoscimento dei crediti formativi.", "L'istituto ha accolto la richiesta di riconoscimento dei crediti formativi."))),
    ("nonprofit", "Non profit, sport ed enti religiosi", (
        ("Il finanziatore vieta l'impiego del contributo per attività commerciali.", "Il finanziatore consente l'impiego del contributo per attività commerciali."),
        ("Il verbale esclude il rinnovo dell'incarico al tesoriere.", "Il verbale conferma il rinnovo dell'incarico al tesoriere."))),
    ("persone", "Persone, famiglie e patrimoni privati", (
        ("La procura esclude il potere di vendere l'abitazione.", "La procura attribuisce il potere di vendere l'abitazione."),
        ("L'inventario segnala l'assenza dei gioielli descritti dal dichiarante.", "L'inventario conferma la presenza dei gioielli descritti dal dichiarante."))),
    ("export", "Commercio internazionale e filiere globali", (
        ("Il controllo doganale ha sospeso lo svincolo della merce.", "Il controllo doganale ha autorizzato lo svincolo della merce."),
        ("L'ordine esclude la possibilità di consegne parziali.", "L'ordine ammette la possibilità di consegne parziali."))),
)

DOMAINS = tuple(Domain(key, axis, label, scenarios)
                for axis, items in (("area", AREAS), ("sector", SECTORS))
                for key, label, scenarios in items)
