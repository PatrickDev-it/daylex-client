# RFC 024 — Fascicoli estesi, identità delle prove e copertura verificabile

## Status
Parzialmente implementata e verificata; decisione ADR007. Restano i limiti elencati sotto.
L'utente autorizza interventi, benchmark e rilascio; non dispone di un fascicolo reale1000p/100file.

## Evidenza iniziale
Produzione553ec1b143d8/b8: OCRisolato,code,qualità,originali e PDFoverflow già presenti.
Persistono PDF800p/OCR200p; dedup testuale con identità ambigua; DOCX incompleto; upload140MiB.
Controlli caricavano corpus/pagine e consideravano un prefisso1.5M; nessuna prova di analisi integrale.

## Decisioni attuate
Identità dei byte SHA-256; file diversi restano documenti distinti. Audit16DB:nessuna variantelegacyda migrare.
DOCX include tabelle/header/footer/note/commenti; sezioni dichiarate, contenuti non estratti segnalati.
PDF5000p; OCR900s più lavori pendenti, qualità, secondo tentativo sotto budget e riesame mirato10p.
Uploaddesktop differito, due trasferimenti globali, cancellazione coda e rilascio dei byte.
Controlli mirati su fonti citate, analisi materiale limitata, registro intervalli forniti con hash versione.
Attestazioni esplicite di analisi integrale del fascicolo subordinate a copertura del turno.
Registro e confidenza tecnica non certificano comprensione o verità semantica.

## Verifica del rilascio
API8f4976748bc9/65file,Windows0.1.0+9 firmato; verify_production12/12.
520testPython,Ruffpulito;307Flutter+1skip,analyzerpulito;9DOCXprivatileggibili.
SmokeAPIIstanza10.526s:linksezionevalido,zeroerrori/scritture,fascicolo temporaneo eliminato.
BenchmarkCorteCCBYSA3.0:100pronunce1848p derivate+1001p sintetiche+3scan=102file2852p.
Baseline2651→2852p indicizzate; marcatori5/8→8/8; piccoRSS82.67→82.91MiB.
OCR201p pulite:200→201marcatori,CER57/11457→0/11457;~26.5s,nessuna generalizzazione a scansioni degradate.
ExportFlutter1001p:1001marcatori verificati,1.14MB,0.642s,picco processo~460MiB; resta in memoria.
Fonte ufficiale,licenza,hash,JSON e PDFderivati conservati nel corpus pubblico separato;nessun training.
Rapporto docs/RAPPORTO-FASCICOLI-ESTESI-2026-11-02.txt; script scripts/benchmark_case_scale.py.

## Restante
ImpaginazioneWord,OCRincorporati/degradati,uniformazione etichette nelle schede strutturate.
Code persistenti e ripresa crash; workflow di esame esaustivo distribuito sulle pagine.
Recall semantico giuridico e falsi blocchi su gold esperto indipendente;SLO e carico concorrente.
Exportstreaming e stress con immagini pesanti;non dichiarare risoluzione totale né affidabilità certificata.

## Alternative escluse
Nessun aumento illimitato del contesto; nessuna dedup semantica delle prove o giudiceLLM generalizzato.
Nessun downloadmassivo da formulari senza riuso accertato; preferite fonti ufficiali con licenza esplicita.
