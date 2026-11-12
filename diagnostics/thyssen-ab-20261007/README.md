# Evidenze diagnostiche – caso A/B ThyssenKrupp (2026-10-07)

Conservate prima di qualsiasi intervento. Accesso: solo l'utente locale (ACL senza ereditarietà).
Questa cartella NON fa parte di `paper_agent_server/` e non viene sincronizzata sul server.

| Cartella | Contenuto | Origine |
|---|---|---|
| `runs/` | chat e documenti finali dei run A (05/10), B (06/10), C (07/10); prompt del run C; messaggio utente del run C dopo il taglio; brief diagnostico | `%APPDATA%\PaperAgent\data` (export) e log del server |
| `server_tmp_copies/` | copie identiche (sha256 verificati 2026-10-08) dei file in `gpu:/tmp/pa_*`: testo per pagina della sentenza, matrici di B e C, script di lettura del fascicolo in sola lettura | fascicolo SQLite della sessione sul server |
| `scripts/` | `verify_rc.py` (16 controlli riproducibili), sonde dei sottoagenti | scratchpad della sessione diagnostica |

Dati riservati: le chat contengono i prompt dell'avvocato. La sentenza (Cass. SU 38343/2014) è pubblica e anonimizzata.
I file originali in `gpu:/tmp/pa_*` sono ora `root:root 600` e NON sono stati cancellati (cancellazione non autorizzata).

Integrità: `sha256sum -c MANIFEST.sha256`.
Rieseguire la verifica: `python -B scripts/verify_rc.py <cass_pen_18_09_14.pdf>` (il PDF è in `Downloads\`).
