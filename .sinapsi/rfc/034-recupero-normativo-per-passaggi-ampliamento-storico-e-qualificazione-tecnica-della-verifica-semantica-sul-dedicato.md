# RFC 034 — Recupero per passaggi, storico e verifica semantica

Stato: implementazione tecnica consolidata il 5 novembre 2026; qualifica universale e semantica aperte.
Autorizzazione utente: massimizzare recupero normativo, copertura storica e verifica semantica sul dedicato.

## Problema ed evidenze
Dense Recall@20=83,33% su 132 quesiti pubblici già visti; obiettivo tecnico >=95%.
Troncamento del riordinatore a 512 token dopo ricostruzione dell'articolo: perdita dei passaggi riprodotta.
Storico iniziale23 osservazioni/11articoli/8atti; semantica off/shadow non qualificata.

## Confini
Tutte le inferenze e gli embedding sul server SSH gpu; Q3 originale invariato, nessun addestramento.
Nessun dato riservato, servizio a pagamento, modello esterno o ripresa del confronto quantizzazioni.
Produzione API/LLM bloccata off; laboratorio isolato; casi, errori e denominatori conservati.

## Implementazione consolidata
Passaggi canonici con identità/versione/offset; riordinamento su massimo tre finestre per candidato.
Piano Q3: due query, sei citazioni candidate, massimo240token, temperatura0, nessun testo generato come fonte.
Risoluzione nel corpus e nel medesimo perimetro temporale; ricerca originale preservata e rami degradati espliciti.
Integrazione nello scheduler e nel contesto esistenti; verifica capacità e ritorno al contesto originale se non entra.
Finestra fonti massima24000caratteri; il precedente limite5000 perdeva riferimenti già recuperati.
Il controllo dell'effettiva presenza usa intestazioni complete anche multilinea; audit iniziale sottostimava le fonti.
LEGAL_QUERY_PLANNING resta off per default: disponibile e collaudato, non qualificato uniformemente.
Storico:192richieste,32aree×2articoli×3date; quote uniformi16settori amministrative, non qualifica sostanziale.
188osservazioni ufficiali aggiunte; quattro richieste senza testo efficace e sei abrogazioni restano esplicite.
Costituzione identificata dalla pubblicazione; DPR380 disambiguato; nessuna sostituzione con testo corrente.
Riconosciute domande esplicite sul testo vigente con data anteposta, senza convertire comuni date del caso.
Contratto semantico V2 condiviso runtime/eval: ID separato, citazioni letterali e due fonti distinte per conflitto.
V1 e V3 conservate come tentativi scartati; V3 selezionava ID di passaggi ma peggiorava i casi complessi.
Servizio CPU dichiara DynamicUser=yes: prima dipendeva dall'identità temporanea dell'API spenta.

## Verificatori e risultati
Soglie invariate: Recall20>=95%; area>=90% per qualifica uniforme; semantica>=95%,zero false_clear,errori<=1%.
132regressioni:130/132=98,48% Recall20;93,18%Recall8;20recuperi e zero regressioni dal denso.
Piano+recupero p50=2,61s,p95=4,00s,errori0,degradazioni0; non latenza della risposta completa.
Riproduzione piani sul corpus ampliato:130/132 anche fra fonti effettivamente renderizzate entro24000caratteri.
Budget5000/8000/12000/16000/24000:Recall fonti89,39/93,18/97,73/98,48/98,48%; sviluppo sul set visto.
Rerank81,06%@20 non supera dense83,33%: nessuna promozione globale del riordinamento.
Storico211osservazioni/74articoli/31atti;182risolte,6abrogate,4sconosciute su192richieste.
64controlli temporali negativi PASS; tabelle base e osservazioni pregresse conservate integralmente.
V2 complessi115/130=88,46%,invalidi2,false_clear0; paritari377/384=98,18%,false_clear6.
V3 complessi112/130=86,15%,false_clear1; paritari378/384=98,44%,false_clear5: respinta.
Paritari384=48domini×8,quattro classi; sintetici di sviluppo, non gold professionale né holdout indipendente.
Semantica resta off; disponibile solo osservativa, qualified=false, nessuna autorizzazione automatica.

## Verifica e rilascio
731test Windows PASS,19skip;130test Linux PASS;Ruff PASS;warning preesistente Starlette.
Riproduzioni fallite prima e riuscite dopo per passaggi, identità Costituzione e data anteposta.
Tre prove API pubbliche sintetiche finali PASS: corrente,2020,1800noncoperto; /v1/tools e /v1/schema200.
Tempi risposte complete56,3/48,2/16,8s: campione funzionale, non benchmark latenza generale.
Prima prova fallita e diagnosi preservate; nessuna modifica al verificatore per farla passare.
Ciclo apply→rollback→apply riuscito; codice13file API,3copie CPU e identità servizio aggiornati.
Corpus SHAabc4b704dc202a6a3be67ba09287765e70ad231295ba57a9ce8a1730af08d5f7, indice42218chunk.
Generazione90ee56df3841fa6bb3ca26b05cf37e26650da94818b4a8e0b4468877ec76b305.
29controlli finali PASS: hash, accesso utente runtime, tabelle conservate, hold, servizi e cleanup.
Guardia conclusa; nove servizi produzione/lab inactive, protezione needrestart rimossa, config_drift=[].
Rapporto e grezzi: docs/recupero-normativo-2026-11-05; rootserver /srv/paperagent/experiments/retrieval-20261105.

## Limiti e seguito
132quesiti già visti non qualificano32aree/16settori; serve nuovo insieme cieco paritario.
Due mancate ricerche:cpp335 e cpc414; citazione esistente non equivale a riferimento pertinente.
Storico per date e articoli selezionati; non corpus completo o vigenza universale.
Controllo semantico non supera soglie: nessuna dichiarazione di accuratezza giuridica certificata.
Prima dell'attivazione globale: prove cieche perdominio, carico, capacità con fascicoli e revisione professionale successiva.

## Perimetro successivo confermato dall'utente
Dal5novembre2026 il Q3 è l'unica base prevista; nessun ritorno al Q8 o nuovo confronto di modelli più grandi.
Prima congelare prove cieche paritarie; poi allineare fonti del critico, qualificare semantica, ampliare copertura e misurare
costo completo.
La nuova priorità non autorizza a riattivare la produzione o ad abbassare i criteri già fissati.

## Aggiornamento successivo — RFC035 / ADR017
Il5nov la ricerca guidata è abilitata nella configurazione; API/LLM restano sotto blocco persistente e semanticaoff.
Nuovo corpus127atti/21388articoli, stessa storia211; sette moduli corretti, rilascio e ripristino verificati.
Non sostituire le misure sopra: nuova fusione128/132 contro130/132,96/96 paritari e96/96 localizzatori separati.
Rapporto completo docs/diagnosi-q3-2026-11-05/STATO.txt; limiti semantici e revisione professionale rimangono aperti.
