"""Check explicitly refuted and unmentioned facts through the application, rotating the answer codes."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from uuid import uuid4

from daylex_server import client as agent

from .harness import parser
from .multiarea_live import score_reply

# Each row gives a source, then an entailed, a contradicted and an unaddressed statement.
FIXTURES = (
    ("Il recesso è previsto solo per iscritto.", "Il recesso richiede forma scritta.",
     "Il recesso può essere comunicato a voce.", "La comunicazione è già stata spedita."),
    ("Sono arrivate due delle tre scatole, la terza è ancora in transito.", "Una scatola deve ancora arrivare.",
     "Sono già arrivate tutte le scatole.", "Il corriere ha pagato una penale."),
    ("L'unico allegato è una bozza priva di firma.", "La bozza allegata è senza firma.",
     "La bozza allegata è firmata.", "Le parti hanno parlato al telefono."),
    ("Il saldo dovuto è cento euro, da pagare venerdì.", "Il saldo scade venerdì.",
     "Il saldo dovuto è di duecento euro.", "Il pagamento avverrà con bonifico."),
    ("Il registro indica espressamente che la verifica è stata annullata.", "La verifica è stata annullata.",
     "La verifica registrata è stata completata.", "Il referente ha fatto ricorso."),
    ("Il sopralluogo è avvenuto senza il proprietario.", "Il proprietario era assente al sopralluogo.",
     "Il proprietario era presente al sopralluogo.", "Al sopralluogo sono state scattate foto."),
    ("Tutte le copie sono conservate esclusivamente in formato cartaceo.", "Le copie conservate sono cartacee.",
     "Si conserva anche una copia digitale.", "Le copie si trovano in un armadio chiuso."),
    ("La richiesta è stata inviata, ma il destinatario non ha risposto.", "La richiesta è stata inviata.",
     "Il destinatario ha già risposto.", "Il destinatario ha letto la richiesta."),
    ("Il verbale fissa la prossima riunione a Roma, escludendo Milano.", "La sede prevista è Roma.",
     "La sede prevista è Milano.", "È previsto il collegamento da remoto."),
)
MEANINGS = ("il testo conferma", "il testo smentisce", "il testo lascia aperto il punto")


async def measure(url: str, token_file: str, output: Path) -> None:
    async with agent.connect(url, token_file) as http:
        with output.open("x", encoding="utf-8") as stream:
            for index, (source, *claims) in enumerate(FIXTURES):
                letters = "ABC" * 2
                codes = letters[index % 3:index % 3 + 3]
                choices = ", ".join(f"{code} se {meaning}" for code, meaning in zip(codes, MEANINGS, strict=True))
                for meaning, claim in enumerate(claims):
                    prompt = (f"Esamina questa affermazione usando soltanto il testo fornito. "
                              f"Rispondi con una sola lettera: {choices}.\nTesto: {source}\nAffermazione: {claim}")
                    reply = await agent.run(http, agent.body("distinction-" + uuid4().hex, prompt),
                                            agent.refuse("La richiesta prevede solo lettura."))
                    label = score_reply(reply.answer)
                    complete = (reply.status_code == 200 and not reply.errors and not reply.tools
                                and any(e["type"] == "done" for _, e in reply.timeline))
                    row = {"case": index, "meaning": meaning, "complete": complete,
                           "expected": codes[meaning], "label": label, "correct": complete and label == codes[meaning]}
                    print(json.dumps(row), file=stream, flush=True)


if __name__ == "__main__":
    options = parser(repeat=False)
    options.add_argument("--output", required=True, type=Path)
    args = options.parse_args()
    asyncio.run(measure(args.url, args.token_file, args.output))
    rows = [json.loads(line) for line in args.output.read_text().splitlines()]
    raise SystemExit(agent.verdict(sum(row["correct"] for row in rows), len(rows)))
