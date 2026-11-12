# RFC 020 — Ricerca esterna gratuita tramite API ufficiali e fonti giuridiche primarie

> Status: **PROPOSED** · Classification: **RESEARCH | FUTURE RELEASE**

## Release criterion
La ricerca esterna deve produrre riferimenti pertinenti con costo effettivo zero, nessuna carta o spesa automatica, nessuno
scraping dalla VPS e nessuna promessa di copertura esaustiva. Un provider esaurito o limitato deve fallire esplicitamente
senza compromettere l'IP dell'API Daylex. L'attribuzione giuridica richiede consultazione del testo primario, versione e data
di vigenza.

## Contesto e confine con RFC 017
RFC 017/ADR 004 hanno già distribuito DuckDuckGo Instant Answer senza chiave e predisposto Brave Search. DuckDuckGo fornisce
risposte sintetiche e link, non una ricerca web generale completa. Brave richiede carta per attivare il piano, quindi non
soddisfa il nuovo requisito di esercizio gratuito senza metodo di pagamento. Questa RFC estende il catalogo di provider e
l'instradamento, senza dichiarare superata né alterare la release precedente. Nessuna integrazione qui è ancora implementata
o distribuita.

## Candidati ufficiali da verificare
1. **DuckDuckGo Instant Answer**: mantenere la consultazione sintetica esistente, dichiarando il perimetro ridotto. Non
usarla come prova dell'assenza di documenti nel web.
2. **Tavily Search API**: piano Researcher con 1.000 crediti mensili ricorrenti, senza carta; ricerca `basic` a un credito.
Verificare in prova la pertinenza italiana e lo stop rigido a quota. La policy consente in alcuni casi l'inoltro della query
a indici terzi: solo termini pubblici generici, mai dati del fascicolo.
3. **Exa Search API** (il candidato chiamato “Hexa”): piano Starter con 10 USD di crediti mensili, senza metodo di pagamento.
Misurare costo per tipo di ricerca e stop alla quota. La policy prevede uso delle query per miglioramento/addestramento:
l'idoneità allo studio è subordinata a query rigorosamente non riservate e revisione privacy; se questa condizione non è
dimostrabile, escludere Exa dal percorso automatico.
4. **Normattiva Open Data** (il candidato chiamato “normativa”): API ufficiali di ricerca e dati normativi italiani anche
multivigenti. Verificare endpoint di esercizio, autenticazione, limiti, licenze, freschezza e corrispondenza di
articolo/versione prima dell'integrazione. Questo è un canale di autorità normativa, non una ricerca del web generale.
5. **CELLAR / EUR-Lex** (il candidato chiamato “Seller”): REST/SPARQL/RSS ufficiali dell'Ufficio delle pubblicazioni UE per
atti, metadati e versioni linguistiche. Verificare ricerca, identificatori CELEX/ELI, data e versione. Anche questo è un
canale primario di dominio, non un motore web generico.

## Proposta architetturale
Instradare prima alle fonti primarie quando l'obiettivo è identificare o controllare una norma italiana/UE; ricorrere a
Tavily per scoperta web pubblica. DuckDuckGo resta disponibile per sintesi limitate. Exa rimane candidato sotto vincolo di
privacy; Brave non deve essere necessario all'esercizio gratuito. Ogni provider è un adattatore separato dietro un contratto
comune: query, ambito, quota, tempo, risultati, origine, versione e stato di errore.

La politica di costo è **zero spesa**, non “gratuito illimitato”: nessun account a pagamento, carta, auto-ricarica o upgrade
automatico; contatore locale per provider con margine conservativo e blocco prima della quota. Una quota gratuita può
cambiare o cessare; il sistema deve controllare periodicamente condizioni e prezzi prima di riabilitare il provider. Quote e
limiti ufficiali non equivalgono a garanzia di servizio.

Le query verso provider esterni devono essere minimizzate e limitate a temi pubblici; nessun nome cliente, codice fiscale,
testo del fascicolo o dettaglio identificante. Il filtro attuale di identificatori evidenti non è anonimizzazione completa.
In risposta, risultati web rimangono `WEB_REFERENCE`, Normattiva/CELLAR diventano autorità giuridica solo dopo verifica di
documento, testo, versione e data. Non promuovere snippet, riassunti o metadati a fatti del caso o testo legale verificato.
Nessun fallback invisibile dopo 401/403/429, esaurimento quota, timeout o payload invalido.

## Scraping e IP della VPS: ipotesi esaminata, non assunta
L'affermazione “l'unico modo è fare scraping” è smentita dagli endpoint ufficiali sopra. La rotazione IP non impedisce in
assoluto ban o shadowban e può aggirare limiti imposti dal provider: non è criterio di sicurezza, né parte della soluzione
proposta. Se in futuro un'integrazione di scraping viene espressamente autorizzata e rispetta termini, robots e limiti del
sito, richiede una decisione separata, contenitore e rete isolati, egress distinto dalla VPS dell'API, rate limit,
identificazione del client e arresto su rifiuto. Non introdurre proxy o rotazione per aggirare blocchi. Il caso principale
resta API ufficiali con budget e trattamento controllato degli errori.

## Alternative e prove necessarie
Un unico provider generalista non copre bene normativa italiana/UE; le API primarie non sostituiscono la scoperta sul web
generale. Serper e proxy SERP non soddisfano il requisito di evitare scraping indiretto; Google Custom Search JSON è chiusa a
nuovi clienti. Nessuna API gratuita offre copertura web illimitata e garanzia assoluta contro limitazioni.

Prima di una decisione: provare su dati pubblici almeno ricerche di norme italiane vigenti/storiche, atti UE, precedenti e
temi generali con query identiche o equivalenti; misurare pertinenza, freschezza, attribuzione, falsi “nessun risultato”,
latenza, quota consumata e comportamento a 401/403/429. Verificare termini commerciali/privacy dei piani gratuiti per l'uso
in un prodotto legale, senza inviare dati cliente in prova. Simulare quota esaurita e provider indisponibile: spesa zero,
nessun retry o cambio provider nascosto, nessun effetto sul server API. Eseguire prima in shadow, poi prova comparativa
limitata; produzione solo dopo evidenza e rollback documentato.

## Fonti primarie consultate il 2 novembre 2026
- DuckDuckGo Instant Answer: https://github.com/duckduckgo/duckduckgo-publisher/blob/master/share/site/duckduckgo/api.tx
- Tavily prezzi e privacy: https://www.tavily.com/pricing ; https://www.tavily.com/privacy
- Exa prezzi e privacy: https://exa.ai/pricing ; https://exa.ai/privacy-policy
- Normattiva Open Data: https://dati.normattiva.it/Come-scaricare-i-dati ;
https://dati.normattiva.it/assets/come_fare_per/Normattiva%20OpenData.html
- CELLAR: https://op.europa.eu/en/web/cellar/cellar-data
- Google Custom Search: https://developers.google.com/custom-search/v1/overview
