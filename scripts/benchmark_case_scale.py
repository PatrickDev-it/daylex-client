"""Isolated ingestion/retrieval benchmark. No legal reasoning or training score is implied.

Run generation with the dedicated benchmark venv; run ingestion with the candidate package on PYTHONPATH.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import re
import resource
import time
import zipfile
from pathlib import Path


def generate(root: Path):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import simpleSplit
    from reportlab.pdfgen import canvas

    directory = root / "documents"
    directory.mkdir(exist_ok=True)
    source = json.loads((root / "source.json").read_text())
    records = []
    with zipfile.ZipFile(root / "corte-pronunce-2001-oggi.zip") as outer:
        for year in (2024, 2025):
            name = next(n for n in outer.namelist() if str(year) in n)
            with zipfile.ZipFile(io.BytesIO(outer.read(name))) as inner:
                payload = json.loads(inner.read(next(n for n in inner.namelist() if n.endswith('.json'))).decode('cp1252'))
                records.extend(payload['elenco_pronunce'])
    records.sort(key=lambda r: len(r.get('testo', '')), reverse=True)
    manifest = {'source': source, 'selection': '100 longest judgments of 2024/2025; load-biased, not representative',
                'pagination': 'Derived reflowed PDF, not official court pagination; separate judgments, not one case',
                'documents': []}
    for index, record in enumerate(records[:100], 1):
        name = f'corte-{index:03d}.pdf'
        text = html.unescape(re.sub('<[^>]+>', ' ', record['testo']))
        lines = []
        for paragraph in text.splitlines():
            lines.extend(simpleSplit(paragraph, 'Helvetica', 11, A4[0]-100) or [''])
        pdf = canvas.Canvas(str(directory / name), pagesize=A4, pageCompression=1)
        count = 0
        for start in range(0, len(lines), 48):
            count += 1
            pdf.setFont('Helvetica', 8)
            pdf.drawString(50, 815, f'Corte costituzionale - {record.get("ecli", "")} - CC BY-SA 3.0 - copia reimpaginata')
            block = pdf.beginText(50, 790)
            block.setFont('Helvetica', 11)
            block.setLeading(14)
            for line in lines[start:start+48]:
                block.textLine(line)
            pdf.drawText(block)
            pdf.setFont('Helvetica', 8)
            pdf.drawString(50, 35, f'Unita derivata {count}; fonte dati.cortecostituzionale.it')
            pdf.showPage()
        pdf.save()
        (directory / name.replace('.pdf', '.json')).write_text(json.dumps(record, ensure_ascii=False), encoding='utf-8')
        manifest['documents'].append({'name': name, 'pages': count, 'ecli': record.get('ecli'),
            'sha256': hashlib.sha256((directory / name).read_bytes()).hexdigest()})
    # Exact synthetic oracles, including a document beyond the old 800-page limit.
    for name, count in [('synthetic-1001.pdf', 1001), ('synthetic-scan.pdf', 3)]:
        pdf = canvas.Canvas(str(directory / name), pagesize=A4)
        for page in range(1, count+1):
            text = f'Prova controllata: identificativo ZXCASE{page:05d}. Importo dovuto {10000+page} euro.'
            if 'scan' in name:
                from PIL import Image, ImageDraw, ImageFont
                from reportlab.lib.utils import ImageReader
                image = Image.new('RGB', (1600, 500), 'white')
                draw = ImageDraw.Draw(image)
                font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 32)
                draw.text((40, 100), text, fill='black', font=font)
                pdf.drawImage(ImageReader(image), 30, 570, width=535, height=167)
            else:
                pdf.setFont('Helvetica', 11)
                pdf.drawString(40, 760, text)
            pdf.showPage()
        pdf.save()
        manifest['documents'].append({'name': name, 'pages': count, 'synthetic': True,
            'sha256': hashlib.sha256((directory / name).read_bytes()).hexdigest()})
    (root / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'documents': len(manifest['documents']), 'pages': sum(d['pages'] for d in manifest['documents'])}), flush=True)


def measure(root: Path, label: str):
    from paperagent_server.casefile.fascicolo import Store
    manifest = json.loads((root / 'manifest.json').read_text())
    target = root / ('store-' + label)
    if target.exists():
        raise SystemExit('Choose a fresh label: benchmark must not reuse indexed documents')
    store = Store(str(target))
    results = []
    started = time.monotonic()
    for doc in manifest['documents']:
        before = time.monotonic()
        card = store.add('benchmark', doc['name'], 'application/pdf', (root / 'documents' / doc['name']).read_bytes())
        last = store.source('benchmark', 'sha256:' + card['sourceId'], doc['pages'])
        results.append({'name': doc['name'], 'expected_pages': doc['pages'], 'indexed_pages': card['pages'],
                        'last_page_available': bool(last and last.get('text', '').strip()),
                        'seconds': round(time.monotonic()-before, 3), 'coverage': card.get('coverage')})
        if len(results) % 10 == 0:
            print(json.dumps({'indexed': len(results), 'elapsed_s': round(time.monotonic()-started, 1)}), flush=True)
    hits = []
    for page in (1, 199, 200, 799, 800, 801, 999, 1001):
        marker = f'ZXCASE{page:05d}'
        before = time.monotonic()
        found = store.search_tool('benchmark', marker, 'synthetic-1001.pdf')
        hits.append({'page': page, 'found': marker in found['summary'], 'seconds': time.monotonic()-before})
    scanned = [store.source('benchmark', 'synthetic-scan.pdf', p) for p in (1, 2, 3)]
    result = {'label': label, 'seconds': time.monotonic()-started,
        'peak_rss_mib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        'documents': results, 'synthetic_retrieval': hits,
        'ocr_markers': [bool(r and f'ZXCASE{p:05d}' in r['text']) for p, r in enumerate(scanned, 1)],
        'limitations': 'Extraction/retrieval only. No LLM understanding, concurrent-client SLO, or semantic truth score.'}
    (root / (label + '.json')).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'documents'}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('--generate', action='store_true')
    parser.add_argument('--label', default='candidate')
    args = parser.parse_args()
    generate(args.root) if args.generate else measure(args.root, args.label)
