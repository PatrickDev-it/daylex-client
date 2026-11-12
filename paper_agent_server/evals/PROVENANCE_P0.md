# P0 provenance: verifica comparativa locale

## Risultati riproducibili

| Condizione | Comando | Esito |
|---|---|---|
| Prima delle patch, suite esistente | `python -m pytest -q -k 'not test_a_legal_amount_does_not_become_a_case_fact'` | 382 superati |
| Prima delle patch, fattura da 518 € presente solo nella Library | `python -m pytest tests/test_omissions.py::test_a_legal_amount_does_not_become_a_case_fact -q` | 1 fallito: la bozza era accettata |
| Dopo le patch, suite completa | `python -m pytest -q` | 394 superati |
| Dopo le patch, stile/statico | `python -m ruff check paperagent_server tests` | nessun errore |

I nuovi casi coprono: importo normativo legittimo, cifra normativa attribuita alla fattura,
frase mista fatto/norma, pagina inesistente, cifra o citazione testuale assente dalla pagina,
alias di allegato, precedente di altro processo con compatibilità dell'audit esistente,
data e P.IVA trasferite dalla Library,
consultazioni tipizzate e controllo comune su bozze e risposta finale.

Il controllo restituisce `TRACEABLE` per un riferimento o valore riscontrato; non certifica
il significato di una parafrasi. Le proposizioni semantiche non decidibili restano `UNKNOWN`.
I nuovi controlli sono locali. Il 2026-11-02 `systemctl is-active paperagent-llm paperagent-api`
sul server GPU ha restituito `inactive` per entrambi: nessun A/B del modello o benchmark di
latenza/naturalezza è stato eseguito. Prima del rilascio live occorre la stessa batteria di
scenari a modello avviato, confrontando errori, falsi blocchi, step, token e tempi.

Le misure successive sono in `SEMANTIC_P0_MEASUREMENT.md`.
