# ADR 006 — OCR isolato, copertura documentale esplicita e quattro slot da 32k

## Status
Accepted — 2026-11-02; rilascio autorizzato, RFC023. Documento compresso; misure nel rapporto dedicato.

## Context
OCR condivideva risorse API; qualità aggregata, originali runtime solo PDF e taglio silenzioso nel renderer.
27B8×16384; nessun classificatore CPU aveva superato insieme qualità e carico.

## Decision
Attivare4×32768, stessi pesi e contesto totale; limiti API derivati da /props.
OCR su socket Unix privato:2worker,coda12,CPU200%,affinità8,9,20,21,RAM2GiB; nessun fallback locale.
Ingestion2thread/capacità8,429 su saturazione; cancellazione non libera thread ancora occupati.
Originali SHA/sessione,qualità per pagina,omissioni,FTS esistente e offset per leggere pagine oltre budget.
Copertura separa estrazione e passaggi forniti: nessuna certificazione automatica di comprensione o verità.
Retry OCR conserva SHA/numero;eventi UI deterministici fuori history;PDF overflow bloccato mantenendo1:1editor/PDF.
Gemma270M candidato CPU200%/2GiB,affinità10,11,22,23,inattivo:23false ammissioni su62casi noti.
Intent resta27B; nessuna delega a Gemma della risposta giuridica o degli stati. Qualifica futura RFC022.

## Consequences
Produzione553ec1b143d8,Windowsb8 firmato,Mac sorgentib8;510testPython,304Flutter+1skip,verifica12/12.
4prompt21624token:89–92s,piccoGPU13686MiB;3utenti sull'Istanza17.6–19.6s con citazioni valide e zero scritture.
Il confronto sintetico favorisce4slot,ma campione singolo/cache non dimostrano SLA o miglioramento generale.
Code in memoria: ripresentare dopo crash; dati legacy senza qualità restano ignoti; nessuna ripaginazione automatica.
Prove e rollback: docs/RAPPORTO-OCR-CAPACITA-2026-11-02.txt; nessuna garanzia di correttezza semantica generale.
