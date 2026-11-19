"""Build the human-readable report from the recorded observations, without hiding failed runs."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "paper_agent_server"))
from evals.legal_domains import DOMAINS


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


offline, live, retrieval = read("offline.json"), read("live-analysis.json"), read("retrieval-host.json")
model, resources = read("host-model.json"), read("resource-summary.json")
lines = [
    "DAYLEX — BENCHMARK MULTI-AREA: IMPLEMENTAZIONE E RISULTATI",
    "4 novembre 2026 — RFC026 / ADR010 — API 5a5c09213bb3",
    "",
    "ESITO",
    "Implementati benchmark paritario e contratto minimo delle evidenze. Qualificazione giuridica NON raggiunta.",
    "569 test di repository passati; Ruff pulito; cinque regressioni di identità riprodotte prima della modifica.",
    "Rilascio di cinque moduli API; 66 file sorgente verificati sul server. Nessun cambiamento ai pesi.",
    "",
    "PERIMETRO E PROVENIENZA",
    "32 aree e 16 settori, ciascuno con due scenari e lo stesso peso: 96 famiglie e 960 varianti tecniche.",
    "Non sono 960 pratiche indipendenti: campi e perturbazioni condivisi. Nessun gold professionale o holdout cieco.",
    "Split development/challenge per famiglia; hash e manifest salvati; nessun documento cliente o training.",
    "La tassonomia iniziale non esaurisce tutte le sottospecializzazioni degli studi.",
    "Caucus Bench v2.3: 171 casi MIT con file originale e hash verificato, separati dal punteggio paritario.",
    "Etichette esterne non revisionate da Daylex; 132 domande hanno target di retrieval, 39 sono escluse da quella misura.",
    "",
    "VERIFICATORI OFFLINE",
    "672/672 controlli strutturali passati; zero falsi blocchi sui 384 positivi di questo corpus.",
    "192/192 negativi semantici risultano TRACEABLE: identità, valori e localizzatore non provano entailment.",
    "La qualificazione --require-qualified restituisce correttamente exit code 2.",
    "Controllo aggiuntivo sul corpus preesistente: 31 negativi su 38 risultano tracciabili, zero falsi blocchi.",
    "Non è stato promosso un verificatore semantico, né attivato RL con questi giudizi come reward.",
    "",
    "BASELINE API — STESSI 288 CASI RIPETUTI A TRE LIVELLI DI CONCORRENZA",
    "Concorrenza | complete/tentate | corrette e conformi | fuori formato | label errate | p50/p95 complete | complete/min",
]
for batch in live["batches"]:
    q = batch["latency_seconds_completed"]
    lines.append(f"{batch['concurrency']} | {batch['completed']}/{batch['n']} | {batch['correct']}/{batch['n']} | "
                 f"{batch['format_violations_completed']} | {batch['wrong_labels']} | "
                 f"{q['p50']:.3f}s / {q['p95']:.3f}s (n={q['n']}) | {batch['completed_requests_per_minute']:.2f}")
lines += [
    "Il limite è tre richieste simultanee per holder autenticato (12 complessive), non quattro per singola credenziale.",
    "A concorrenza 4: 285 HTTP 429 con Retry-After. È una prova di sovraccarico, non di qualità del modello.",
    "La p95 di circa un millisecondo su tutti i tentativi a carico 4 misura soprattutto rifiuti: non è performance utile.",
    "Le tre risposte completate a carico 4 non consentono di stimare stabilmente la coda della distribuzione.",
    "A concorrenza 1 e 2 il throughput è circa 39 completamenti/min: nessun aumento osservato, p95 più alta a carico 2.",
    "Il caso con etichetta errata a carico 1 è sector-commercio-2-semantic_supported: C anziché A.",
    "Le 28 violazioni di formato dei primi due livelli restano non valutate semanticamente, senza punteggi postumi.",
    "Test brevi con risposte A/B/C; non rappresentano redazione, documenti lunghi o richieste RAG complesse.",
    "Temperatura 0.7, top_p 0.8, top_k 20; nessun seed fisso. Ordine dei carichi fisso, possibili effetti di cache.",
    "Latenza del primo testo visibile nell'API distinta dalla latenza interna del primo token del modello.",
    "",
    "RISULTATI PER AREA/SETTORE — NESSUNA COMPENSAZIONE CON LA MEDIA",
    "Ogni voce: 20 prove offline, 14 strutturali passate, due famiglie, sei domande API per livello.",
    "Voce | corrette/conformi API c1 | corrette/conformi API c2 | qualificazione giuridica",
]
for domain in DOMAINS:
    groups = [next(g for g in b["domains"] if (g["axis"], g["domain"]) == (domain.axis, domain.key))
              for b in live["batches"][:2]]
    lines.append(f"{domain.axis}: {domain.label} | {groups[0]['correct']}/6 | {groups[1]['correct']}/6 | NON QUALIFICATA")
summary = retrieval["summary_all"]
available = retrieval["summary_available_targets"]
missing = sorted({a["act"] for row in retrieval["rows"] for a in row["availability"] if a["reason"] == "source_absent"})
lines += [
    "",
    "BASELINE RAG — COMPONENTE LESSICALE, NON RAG END-TO-END",
    f"132 domande in {len(retrieval['categories'])} categorie esterne; k=8; matching per fonte e articolo.",
    f"Recall@8={summary['recall']:.4%}; MRR={summary['mrr']:.4f}; nDCG@8={summary['ndcg']:.4f}.",
    f"Target presenti per 108 domande: Recall@8={available['recall']:.4%}; 59 senza target nei primi otto risultati.",
    "Totale: 83 domande senza target nei primi otto risultati. Non equivale a 83 risposte giuridiche errate.",
    "19 target richiedono otto atti assenti nel corpus; cinque target UE non hanno un adapter, distinzione conservata.",
    "Atti assenti: " + "; ".join(missing) + ".",
    "GDPR, AI Act e NIS2: mapping non implementato; non inferire dalla sola assenza dell'adapter lo stato della fonte.",
    f"Ricerca sul server p50={summary['search_ms']['p50']:.3f}ms, p95={summary['search_ms']['p95']:.3f}ms; n=132.",
    "Database immutato durante la misura; SHA uguale alla copia locale. Risultati di retrieval identici sui due host.",
    "Ablation locale del solo CORE_BONUS 3→0: Recall@8 37.12%→35.61%; macro-categoria 37.65%→35.10%.",
    "Un caso migliora e tre peggiorano. Ranking di produzione invariato; non è una prova di ottimalità del bonus.",
    "",
    "EVIDENZE E RISORSE",
    "Source ID legato a sessione, originale noto, nome canonico, origine, voce e metadati; testo con SHA-256 completo.",
    "Schema audit versionato; offset Unicode nel testo estratto. Originale ignoto e span PDF restano null.",
    "Propagazione attraverso admission, dispatch, runstate e source_review; nessuna migrazione dati o nuova query.",
    "Restano aperti tenant authorization, span originali, unità DOCX/PDF e granularità temporale dei claim.",
    f"Modello: {model['LLM_MODEL_PATH']}; {model['model_size_bytes']} byte.",
    "SHA-256 pesi verificato: " + model["model_sha256_actual"],
    "Llama b1-7fe450e; RTX5060Ti; quattro slot da32768; KVq4_0; modello e configurazione invariati.",
    f"60 campioni risorse nel solo livello c2: GPU massimo osservato {resources['gpu_memory_MiB_max']:.0f}MiB; "
    f"API RSS massimo {resources['api_RSS_kB_max']}kB; LLM RSS massimo {resources['llm_RSS_kB_max']}kB.",
    "Campionamento ogni cinque secondi: non misura tutti i picchi e non è un test di memory leak.",
    "Smoketest operativo saldo/negazione: 2/2. I controlli di sottostringa non qualificano la semantica della risposta.",
    "Nello smoke la clausola 'non deve pagare prima' viene rafforzata in 'divieto di pagamento anticipato':",
    "formulazione da sottoporre ad aggiudicazione esperta; il pass operativo non la certifica.",
    "",
    "PROSSIME DECISIONI BASATE SULLE PROVE",
    "1. Completare casi giuridici indipendenti e revisionati per ogni voce: norma, tempo, rito, adempimenti, atti e tools.",
    "2. Colmare le lacune del registro fonti e misurare retrieval ibrido/reranker sugli stessi target, senza ottimizzare il test finale.",
    "3. Qualificare entailment e gestione dell'incertezza; mantenere separati valori letterali e conclusioni giuridiche.",
    "4. Misurare formato vincolato, backpressure, fairness e throughput con workload realistici prima di alzare i limiti.",
    "5. Completare gli span delle evidenze; solo dopo sperimentare training e compressione con reward qualificati.",
    "Protocollo completo e target proposti: docs/BENCHMARK-PARITARIO-PROTOCOLLO-2026-11-04.txt.",
    "",
    "RIPRODUZIONE E ARTEFATTI",
    "Da paper_agent_server: python -m pytest -q",
    "python -m evals.multiarea_benchmark --output evals/out/multiarea-replay --require-qualified  (atteso exit2)",
    "Sul server: python -m evals.multiarea_live --output NUOVA_CARTELLA --split all --concurrency 1 2 4",
    "python -m evals.retrieval_baseline --db PERCORSO_LEGAL_SQLITE --output NUOVO_REPORT.json",
    "Tutti gli output di questa sessione: docs/benchmark-multiarea-2026-11-04/.",
    "manifest/offline: casi, provenienza, etichette, hash e decisioni per riga; legacy-baseline: confronto preesistente.",
    "live.json/live-rows.jsonl originali; live-analysis.json aggiunge denominatori separati, senza cambiare le etichette.",
    "runner-final.tar.gz conserva esattamente il runner e il package usati nel carico live.",
    "source-before.zip/source-after.json/implementation.diff/source-live-check.json: tracciabilità del rilascio.",
    "tests-after.txt/xml, ruff-after.txt, evidence-before.txt, rollout.txt, host-model.json, resource-*.json*.",
    "Rollback package: /opt/paperagent/api-backups/paperagent_server.20261104T134248Z; nessun dato da migrare.",
    "Fonti e licenze: external-datasets.json e fixture Caucus con LICENSE/provenance.json.",
    "Caucus: https://github.com/gral-digital/caucus/tree/main/benchmark ; file originale SHA verificato.",
]
target = ROOT / "docs/BENCHMARK-MULTIAREA-RISULTATI-2026-11-04.txt"
target.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"{target}: {len(lines)} righe")
