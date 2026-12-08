# RFC 071 — L5: un IBAN, un codice fiscale, una data o una cifra di forma impossibile rendono la pagina incerta

> Status: **ACCEPTED** — costruita in 18c1384 (`doc_extract` 0.8.0) · Classification: **LTS REQUIRED**
> Livello L5 di rfc/067. Nasce dalla revisione uno per uno degli errori silenziosi di rfc/070 §1 e dal residuo di
> rfc/068 §3, la cifra raggruppata a virgole.

## Release criterion
- Contratto pubblico: `doc_extract` 0.8.0. `identifiers.ITALIAN` riceve `DATE`. `IBAN`, `CODICE_FISCALE` e
  `GROUPED_FIGURE` riconoscono più forme sbagliate. Un testo che 0.7.0 lasciava `read` può uscire `uncertain`
  (`unverified_identifier`); niente cambia nel testo, salvo l'IBAN rimesso a posto dal suo controllo.
- Comportamento osservabile: sui banchi l'errore silenzioso (chiave alterata su una pagina non segnalata) scende, e
  le pagine segnalate senza errori restano poche. Si misura con le letture salvate, senza rileggere.

## Context
La revisione di hard1 (`review_v4.py`: V3 contro V4 + deform, chiave per chiave) trova errori silenziosi che nessun
controllo vede, ma che hanno una forma che nessun documento scrive:
- V4: `ITi1 N7i6 2429 …`, una `i` minuscola al posto di `1`. `_IBAN_START` vuole una cifra o `OIlSB` dopo il paese,
  quindi l'IBAN non viene nemmeno cercato. Rimesso `1`, è l'IBAN vero e il controllo mod 97 tiene.
- V4: `BFCVP98H22A682H`, un codice fiscale con una lettera persa. Ha 15 caratteri, e `_CF_TOKEN` guarda solo i 16.
- V3: `85 B747 1056 8803 9556 9045 698` e `6 Y874 5420 …`. Un timbro ha coperto `IT` e le cifre di controllo, e
  senza paese l'IBAN non viene riconosciuto.
- V3: `130/3/2025` e cinque date `06/07/202` in una tabella: un giorno che non esiste, un anno di tre cifre.
- rfc/068: le tabelle illeggibili lette intere danno `513,532,59`; `GROUPED_FIGURE` conosce solo `8.438.20`.

## Proposal (com'è stata costruita)
- **IBAN.**
  - `i` e `o` minuscole sono sosia di `1` e `0` dove la forma vuole una cifra, come già `l`.
  - Il corpo di un IBAN italiano (lettera CIN, 10 cifre di ABI e CAB, 12 del conto) che non ha davanti il paese e le
    cifre di controllo è un IBAN letto male: va nominato, a partire dalle cifre di controllo rimaste, e mai
    completato. Se il corpo cade dentro un IBAN già trovato, di qualunque paese, si lascia stare.
- **Codice fiscale.** 15 o 17 caratteri, con almeno 5 cifre, che hanno la forma del codice con un carattere perso o
  in più: vanno nominati. La forma va rispettata alla lettera, senza sosia, perché qui non c'è un controllo a
  confermarla.
- **`DATE`, nuovo.** Giorno, mese e anno separati da `/`, `.` o `-`; il mese ha al più due cifre, il giorno e il mese
  insieme al più quattro.
  - Un giorno fuori da 1-31, un mese fuori da 1-12 o un anno di tre cifre → la data va nominata.
  - Non si rimette mai a posto, perché il testo non dice quale cifra si è spostata o persa.
  - Il mese di due cifre al più tiene fuori `1.250.000`.
- **`GROUPED_FIGURE`.** Anche il raggruppamento a virgole che finisce in una o due cifre (`513,532,59`).
- Tutti chiamano `verified`, che rende la pagina `uncertain` con la stessa ragione.

## Alternatives
- **Rimettere a posto data e codice fiscale:** più correzioni possibili per lo stesso testo. Si nomina, come per le
  cifre raggruppate.
- **Accettare i sosia nel codice fiscale corto:** senza il carattere di controllo la forma è l'unica prova; con i sosia
  prenderebbe codici di altro genere.
- **Validare la data col calendario (31/02):** in un documento è una data sbagliata ma scritta così. Si guarda solo
  ciò che nessuna data scrive.

## Decision
Accettata e costruita (18c1384). Il check sull'host è verde sull'albero 89f26576bdc3: doc_extract 220 test, server 1786.

Misura dell'08-12 sulle letture salvate, senza rileggerle (`l5_marks.py` e `l5_score.py` in `$F/probe`, uscite in
`$F/probe/l5`):
- le stesse pagine sono controllate da 0.7.0 e da 0.8.0;
- ogni versione è valutata sul testo che lei stessa lascia;
- chiavi alterate su letture non segnalate:

| Banco · lettura | 0.7.0 | 0.8.0 | Letture segnalate in più | Senza errori (falsi allarmi) |
|---|---|---|---|---|
| hard1 · V3 (GPU) | 45 | 34 | 3 | 0 |
| hard1 · 1.0.5 V3, di nuovo | 43 | 32 | 3 | 0 |
| hard1 · 1.0.6 V4 + deform | 50 | 47 (1 IBAN rimesso giusto) | 1 | 0 |
| extreme1 · V3 | 58 | 58 | 0 | 0 |
| extreme1 · 1.0.6 V4 + deform | 80 | 59 | 1 | 0 |
| set4 · V3 (il quotidiano) | 1 | 1 | 0 | 0 |
| dm1 · matrice ad aghi | 246 | 186 | 6 | 0 |

- Presi:
  - i due IBAN senza paese di V3;
  - le nove date troncate della tabella timbrata;
  - `130/3/2025`;
  - il codice fiscale corto di V4;
  - IBAN e codici fiscali della matrice ad aghi.
- Nessuna lettura segnalata da 0.8.0 era giusta.

## Consequences
- Test che la smentirebbe: un testo che nessun documento scriverebbe diverso (un IBAN straniero valido, una data
  ISO, una numerazione di paragrafi) esce `uncertain`. È provato da `test_what_only_looks_like_an_identifier_is_left_
  alone`, che include l'IBAN francese, il telaio a 17 caratteri, `1.250.000`, `2024-01-15` e `n. 12/345/2024`.
- Restano silenziosi i codici senza controllo letti con un sosia (`730236O54` → `730236054`) e le cifre cambiate in
  una forma valida (`5,18%` → `5,13%`). L5 non può vederli: servono L6 (una seconda lettura) o L7 (dire al modello che
  la pagina è OCR).
- Il rilascio segue rfc/064.
