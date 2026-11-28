"""Training facts for the executor's fine-tune (rfc/063): two per area and per sector, disjoint from legal_domains.

legal_domains holds the facts the evaluation splits freeze (q8 and q8_hard: dev the first, test the second); these
are written apart so that no fact a fine-tune learns is one a measure reads. Synthetic assertions, each with its
contrary, authored together: development fixtures, not legal gold.
"""

TRAIN_AREAS: dict[str, tuple[tuple[str, str], tuple[str, str]]] = {
    "contratti": (
        ("Il contratto prevede il rinnovo tacito alla scadenza annuale.",
         "Il contratto esclude il rinnovo tacito alla scadenza annuale."),
        ("Il fornitore ha confermato per iscritto l'ordine di acquisto.",
         "Il fornitore ha rifiutato per iscritto l'ordine di acquisto.")),
    "credito": (
        ("Il debitore ha riconosciuto il debito con la lettera di marzo.",
         "Il debitore ha contestato il debito con la lettera di marzo."),
        ("L'atto di precetto è stato notificato al domicilio eletto.",
         "L'atto di precetto è stato notificato alla sede legale.")),
    "responsabilita": (
        ("Il testimone colloca l'urto sul lato destro del veicolo.",
         "Il testimone colloca l'urto sul lato sinistro del veicolo."),
        ("La relazione attribuisce l'infiltrazione alla rottura della tubazione condominiale.",
         "La relazione attribuisce l'infiltrazione alla rottura della tubazione privata.")),
    "famiglia": (
        ("Il ricorso chiede il collocamento prevalente del minore presso la madre.",
         "Il ricorso chiede il collocamento prevalente del minore presso il padre."),
        ("Le parti concordano un assegno mensile per il mantenimento dei figli.",
         "Le parti escludono un assegno mensile per il mantenimento dei figli.")),
    "successioni": (
        ("La donazione è stata accettata dal beneficiario con atto pubblico.",
         "La donazione è stata rifiutata dal beneficiario con atto pubblico."),
        ("L'inventario comprende il conto corrente cointestato.",
         "L'inventario esclude il conto corrente cointestato.")),
    "immobili": (
        ("Il regolamento condominiale vieta l'installazione di insegne sulla facciata.",
         "Il regolamento condominiale consente l'installazione di insegne sulla facciata."),
        ("La perizia conferma la conformità catastale dell'immobile.",
         "La perizia esclude la conformità catastale dell'immobile.")),
    "locazioni": (
        ("Il locatore ha comunicato la disdetta entro il termine contrattuale.",
         "Il locatore ha comunicato la disdetta oltre il termine contrattuale."),
        ("Il contratto pone le spese di manutenzione straordinaria a carico del locatore.",
         "Il contratto pone le spese di manutenzione straordinaria a carico del conduttore.")),
    "lavoro": (
        ("Il lavoratore ha impugnato il licenziamento entro sessanta giorni.",
         "Il lavoratore ha impugnato il licenziamento dopo sessanta giorni."),
        ("Il contratto individuale prevede il patto di non concorrenza.",
         "Il contratto individuale esclude il patto di non concorrenza.")),
    "previdenza": (
        ("L'ente ha riconosciuto il diritto alla pensione anticipata.",
         "L'ente ha negato il diritto alla pensione anticipata."),
        ("La domanda di indennità è stata presentata entro il termine.",
         "La domanda di indennità è stata presentata oltre il termine.")),
    "societario": (
        ("L'assemblea ha approvato il bilancio con il voto favorevole di tutti i soci.",
         "L'assemblea ha respinto il bilancio con il voto contrario di tutti i soci."),
        ("Lo statuto prevede la clausola di prelazione sulle quote.",
         "Lo statuto esclude la clausola di prelazione sulle quote.")),
    "crisi": (
        ("Il piano prevede il pagamento integrale dei creditori privilegiati.",
         "Il piano prevede il pagamento parziale dei creditori privilegiati."),
        ("Il commissario ha espresso parere favorevole sulla proposta.",
         "Il commissario ha espresso parere contrario sulla proposta.")),
    "bancario": (
        ("La banca ha accolto la richiesta di sospensione delle rate del mutuo.",
         "La banca ha respinto la richiesta di sospensione delle rate del mutuo."),
        ("L'estratto conto riporta l'addebito della commissione contestata.",
         "L'estratto conto riporta lo storno della commissione contestata.")),
    "finanziario": (
        ("Il prospetto indica un profilo di rischio elevato per il prodotto.",
         "Il prospetto indica un profilo di rischio basso per il prodotto."),
        ("Il cliente ha sottoscritto l'ordine dopo aver ricevuto l'informativa.",
         "Il cliente ha sottoscritto l'ordine prima di aver ricevuto l'informativa.")),
    "assicurativo": (
        ("La compagnia ha accolto la denuncia del sinistro.",
         "La compagnia ha respinto la denuncia del sinistro."),
        ("La polizza copre i danni causati da eventi atmosferici.",
         "La polizza esclude i danni causati da eventi atmosferici.")),
    "tributario": (
        ("L'avviso di accertamento è stato notificato a mezzo PEC.",
         "L'avviso di accertamento è stato notificato a mezzo posta ordinaria."),
        ("Il contribuente ha aderito alla definizione agevolata.",
         "Il contribuente ha rinunciato alla definizione agevolata.")),
    "amministrativo": (
        ("Il Comune ha accolto l'istanza di autotutela.",
         "Il Comune ha respinto l'istanza di autotutela."),
        ("Il provvedimento è stato comunicato all'interessato con raccomandata.",
         "Il provvedimento è stato pubblicato senza comunicazione all'interessato.")),
    "appalti": (
        ("La stazione appaltante ha ammesso il concorrente al soccorso istruttorio.",
         "La stazione appaltante ha negato al concorrente il soccorso istruttorio."),
        ("Il contratto prevede la revisione dei prezzi in corso di esecuzione.",
         "Il contratto esclude la revisione dei prezzi in corso di esecuzione.")),
    "urbanistica": (
        ("Il sopralluogo accerta la conformità dell'opera al titolo edilizio.",
         "Il sopralluogo accerta la difformità dell'opera dal titolo edilizio."),
        ("Il Comune ha rilasciato il certificato di agibilità.",
         "Il Comune ha negato il certificato di agibilità.")),
    "ambiente": (
        ("L'autorizzazione consente lo scarico delle acque nel corpo idrico.",
         "L'autorizzazione vieta lo scarico delle acque nel corpo idrico."),
        ("Il gestore ha trasmesso il piano di monitoraggio nei termini.",
         "Il gestore ha trasmesso il piano di monitoraggio fuori termine.")),
    "penale": (
        ("L'imputato ha reso dichiarazioni spontanee in udienza.",
         "L'imputato si è avvalso della facoltà di non rispondere in udienza."),
        ("La perquisizione è avvenuta alla presenza del difensore.",
         "La perquisizione è avvenuta in assenza del difensore.")),
    "penale_impresa": (
        ("Il modello organizzativo è stato aggiornato dopo la modifica normativa.",
         "Il modello organizzativo è rimasto invariato dopo la modifica normativa."),
        ("L'audit interno ha rilevato una violazione della procedura acquisti.",
         "L'audit interno ha escluso violazioni della procedura acquisti.")),
    "privacy": (
        ("Il titolare ha notificato la violazione dei dati entro settantadue ore.",
         "Il titolare ha notificato la violazione dei dati oltre settantadue ore."),
        ("L'informativa indica la conservazione dei dati per dieci anni.",
         "L'informativa indica la conservazione dei dati per due anni.")),
    "proprieta_intellettuale": (
        ("La domanda di marchio è stata accolta per la classe richiesta.",
         "La domanda di marchio è stata respinta per la classe richiesta."),
        ("Il contratto attribuisce al committente i diritti sul software sviluppato.",
         "Il contratto riserva allo sviluppatore i diritti sul software sviluppato.")),
    "concorrenza": (
        ("L'accordo di distribuzione prevede l'esclusiva territoriale.",
         "L'accordo di distribuzione esclude l'esclusiva territoriale."),
        ("L'Autorità ha archiviato il procedimento istruttorio.",
         "L'Autorità ha avviato il procedimento istruttorio.")),
    "consumatori": (
        ("Il consumatore ha esercitato il recesso entro quattordici giorni.",
         "Il consumatore ha esercitato il recesso oltre quattordici giorni."),
        ("Il venditore ha sostituito il prodotto difettoso.",
         "Il venditore ha rifiutato di sostituire il prodotto difettoso.")),
    "sanitario": (
        ("Il modulo di consenso informato risulta firmato dal paziente.",
         "Il modulo di consenso informato risulta privo della firma del paziente."),
        ("La cartella registra la somministrazione della terapia alle ore otto.",
         "La cartella registra la sospensione della terapia alle ore otto.")),
    "immigrazione": (
        ("La questura ha rinnovato il permesso di soggiorno per lavoro.",
         "La questura ha rifiutato il rinnovo del permesso di soggiorno per lavoro."),
        ("La commissione ha riconosciuto la protezione sussidiaria.",
         "La commissione ha negato la protezione sussidiaria.")),
    "internazionale": (
        ("Il contratto sceglie la legge italiana come legge applicabile.",
         "Il contratto sceglie la legge francese come legge applicabile."),
        ("La clausola compromissoria prevede un arbitrato con sede a Milano.",
         "La clausola compromissoria prevede un arbitrato con sede a Ginevra.")),
    "trasporti": (
        ("Il vettore ha consegnato la merce nel termine pattuito.",
         "Il vettore ha consegnato la merce oltre il termine pattuito."),
        ("Il passeggero ha presentato reclamo per il bagaglio danneggiato.",
         "Il passeggero ha rinunciato al reclamo per il bagaglio danneggiato.")),
    "agrario": (
        ("L'affittuario ha esercitato il diritto di prelazione sul fondo.",
         "L'affittuario ha rinunciato al diritto di prelazione sul fondo."),
        ("Il disciplinare consente l'uso della denominazione per il prodotto.",
         "Il disciplinare vieta l'uso della denominazione per il prodotto.")),
    "sport_terzosettore": (
        ("L'assemblea dell'associazione ha approvato il rendiconto annuale.",
         "L'assemblea dell'associazione ha respinto il rendiconto annuale."),
        ("Il regolamento federale consente il tesseramento del giocatore.",
         "Il regolamento federale vieta il tesseramento del giocatore.")),
    "processuale": (
        ("Il giudice ha concesso i termini per le memorie integrative.",
         "Il giudice ha negato i termini per le memorie integrative."),
        ("La parte ha depositato la comparsa di risposta nei termini.",
         "La parte ha depositato la comparsa di risposta fuori termine.")),
}

# Each sector's two facts, the context a case states beside its own (q8_hard's sector_fact).
TRAIN_SECTORS: dict[str, tuple[str, str]] = {
    "industria": ("Il fornitore ha consegnato i ricambi con il certificato di conformità.",
                  "Il controllo qualità ha accettato il lotto dopo la seconda verifica."),
    "costruzioni": ("Il cantiere ha ripreso i lavori dopo il collaudo delle armature.",
                    "Il coordinatore della sicurezza ha approvato il piano operativo."),
    "immobiliare": ("L'agenzia ha trasmesso la planimetria aggiornata all'acquirente.",
                    "Il rogito è stato fissato dopo l'erogazione del mutuo."),
    "commercio": ("Il rivenditore ha accettato il nuovo listino dal mese di aprile.",
                  "Il consulente ha consegnato la relazione nei tempi concordati."),
    "tecnologia": ("Il fornitore del servizio ha ripristinato il sistema entro quattro ore.",
                   "Il contratto di licenza prevede aggiornamenti per tre anni."),
    "media": ("L'editore ha ottenuto la liberatoria per le immagini pubblicate.",
              "La produzione ha registrato le riprese nel calendario approvato."),
    "energia": ("Il distributore ha attivato la fornitura dopo la verifica del contatore.",
                "L'impianto fotovoltaico è entrato in esercizio a giugno."),
    "agroalimentare": ("Il laboratorio ha certificato l'assenza di residui nel campione.",
                       "La cooperativa ha conferito l'intero raccolto allo stabilimento."),
    "logistica": ("Il trasportatore ha firmato la bolla senza annotare riserve.",
                  "La flotta aziendale ha completato la revisione periodica."),
    "turismo": ("L'albergo ha confermato la prenotazione del gruppo per maggio.",
                "Il tour operator ha rimborsato l'acconto ai partecipanti."),
    "sanita": ("Il comitato etico ha approvato l'emendamento allo studio.",
               "La farmacia ospedaliera ha registrato la consegna del lotto."),
    "finanza": ("L'intermediario ha eseguito l'ordine al prezzo indicato dal cliente.",
                "La compagnia ha liquidato l'indennizzo dopo la perizia."),
    "pubblico": ("La scuola ha pubblicato la graduatoria definitiva all'albo.",
                 "L'ufficio ha protocollato la domanda nella stessa giornata."),
    "nonprofit": ("L'ente ha rendicontato il contributo entro la scadenza del bando.",
                  "La parrocchia ha concesso l'uso dei locali per l'iniziativa."),
    "persone": ("Il tutore ha depositato il rendiconto annuale della gestione.",
                "Gli eredi hanno concordato la divisione dei beni mobili."),
    "export": ("Lo spedizioniere ha presentato la dichiarazione doganale in tempo.",
               "L'acquirente estero ha aperto la lettera di credito confermata."),
}
