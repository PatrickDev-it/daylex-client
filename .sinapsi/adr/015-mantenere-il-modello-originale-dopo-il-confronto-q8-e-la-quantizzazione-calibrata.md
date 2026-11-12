# ADR 015 — Mantenere il modello originale dopo il confronto Q8 e la quantizzazione calibrata

Stato: ACCETTATA, 5 novembre 2026. Esperimento RFC031.

## Decisione
Mantenere Qwen3.8-27B-UD-IQ3_XXS; non adottare il candidato calibrato da Q8.
La ricetta fallisce i criteri fissati prima della prova: non accede alle verifiche operative di promozione.
Casi, verificatore, soglie e tutti i fallimenti restano conservati e invariati.

## Evidenza e conseguenze
384casi:originale336pass/48fail,calibrato304pass/80fail;delta-8,33pp,18regressioni critiche.
Peggioramenti in20/32aree e12/16settori;pari peso preservato. Bootstrapdescrittivo[-12,76;-3,91]pp.
Falliti riduzione fallimenti>=20%,assenza regressioni e limiteinferiore>0.
Stessi96casi:originale71,calibrato59,Q8 49;Q8evidenze18/32 contro11/32originale,adempimenti0/32 contro28/32.
I32adempimentiQ8 si fermano alla classificazione a25s;calcoloHTTP valido. Misura operativa,non conoscenza isolata.
Q8usa32livelliGPU+CPU;API/runtime/contesto uguali,OS aggiornato/cacheestrazione dichiarati.
PrimoQ8 interrotto da needrestart:38ConnectError,archivio integro;secondo96senza errori di trasporto.
Ripristino11:00:59UTC:originale4slot32768,4thread,config/corpus invariati,APIpubblica tools/schema200.
Laboratorio inattivo,protezione temporanea rimossa,pesi originali conservati;384/384/96ID ehash verificati.
Citazioni ricalcolate30/32originale,31/32calibrato;Q8subset non include flussocitazione.
Goldprofessionale0,controlli sintetici correlati,parità marginale non512incroci,adempimentiHTTP non toolagentici diretti.
NessunSFT/LoRA/RL.Un nuovo esperimento richiede ipotesi e criteri propri predefiniti.
Prove:docs/q8-esperimento-2026-11-04/STATO.txt,paired-96-final.json,*-final-audit.json,final-server-verification.json.
