"""Isolated optional ONNX CPU worker. No GPU, external inference or private-text logging.

Run `python -m paperagent_server.retrieval_runtime --help` in the dedicated retrieval venv.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .retrieval import CANDIDATES, digest
from .retrieval_passages import PASSAGES_PER_CANDIDATE, chunks

MAX_BODY = 16 * 1024 * 1024
PRIVATE_CACHE_BYTES = 64 * 1024 * 1024
MAX_QUEUE_WAIT = 1.0


class Models:
    def __init__(self, root: Path, threads: int = 4) -> None:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        self.manifest = json.loads((root / 'models.json').read_text())
        self.sessions, self.tokenizers = {}, {}
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        for name in ('embedding', 'reranker'):
            for filename, record in self.manifest[name]['files'].items():
                with (root / name / filename).open('rb') as stream:
                    if hashlib.file_digest(stream, 'sha256').hexdigest() != record['sha256']:
                        raise ValueError('model artifact hash mismatch')
            self.sessions[name] = ort.InferenceSession(str(root / name / 'model.onnx'),
                                                       sess_options=options, providers=['CPUExecutionProvider'])
            tokenizer = Tokenizer.from_file(str(root / name / 'tokenizer.json'))
            tokenizer.enable_truncation(max_length=512)
            config = json.loads((root / name / 'config.json').read_text())
            if name == 'embedding':
                self.dim = config['hidden_size']
            tokenizer.enable_padding(pad_id=config.get('pad_token_id', 0))
            self.tokenizers[name] = tokenizer

    def infer(self, name: str, inputs: list):
        encoded = self.tokenizers[name].encode_batch(inputs)
        session, np = self.sessions[name], self.np
        values = {'input_ids': [e.ids for e in encoded], 'attention_mask': [e.attention_mask for e in encoded],
                  'token_type_ids': [e.type_ids for e in encoded]}
        feeds = {arg.name: np.asarray(values[arg.name], dtype=np.int64) for arg in session.get_inputs()}
        output = session.run(None, feeds)[0]
        if name == 'reranker':
            return output.reshape(-1).tolist()
        mask = feeds['attention_mask'][..., None]
        pooled = (output * mask).sum(1) / mask.sum(1).clip(min=1)
        return (pooled / np.linalg.norm(pooled, axis=1, keepdims=True).clip(min=1e-12)).astype(np.float32)

    def embed(self, texts: list[str], *, query: bool = False):
        prefix = 'query: ' if query else 'passage: '
        return self.infer('embedding', [prefix + text for text in texts])

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        scores = []
        for start in range(0, len(texts), 4):
            scores.extend(self.infer('reranker', [(query, text) for text in texts[start:start + 4]]))
        return scores


def cached_batch(models, cache: sqlite3.Connection, texts: list[str], model_id: str) -> list[bytes]:
    """One immutable vector per exact model/input, including duplicates within the same batch."""
    keyed = {digest(model_id + text): text for text in texts}
    found = {key: row[0] for key in keyed
             if (row := cache.execute('SELECT vector FROM embeddings WHERE key=?', (key,)).fetchone())}
    missing = [key for key in keyed if key not in found]
    if missing:
        values = models.embed([keyed[key] for key in missing])
        for key, vector in zip(missing, values, strict=True):
            found[key] = vector.tobytes()
            cache.execute('INSERT INTO embeddings VALUES (?,?)', (key, found[key]))
        cache.commit()
    return [found[digest(model_id + text)] for text in texts]


def build(models: Models, db_path: Path, output: Path) -> None:
    """A published index is immutable: repeated builds verify it; a new release needs a fresh directory."""
    from .legal.jobs import Jobs

    jobs = Jobs(output.parent / (output.name + '-build-state'))
    try:
        with jobs.writer():
            if (output / 'manifest.json').exists():
                engine = Engine(models, output)
                with sqlite3.connect(f'file:{db_path}?mode=ro', uri=True) as db:
                    release = db.execute("SELECT value FROM meta WHERE key='release_id'").fetchone()[0]
                if release != engine.manifest['release_id']:
                    raise ValueError('published index immutable; build the new release in a fresh directory')
                print(json.dumps({'unchanged': True, 'release_id': release}), flush=True)
                return
            _build_index(models, db_path, output)
    finally:
        jobs.close()


def _build_index(models: Models, db_path: Path, output: Path) -> None:
    from .legal.library import REPEALED

    output.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
    release = db.execute("SELECT value FROM meta WHERE key='release_id'").fetchone()[0]
    records = []
    for act, num, title, rubrica, text in db.execute(
            'SELECT a.key,r.num,a.title,r.rubrica,r.text FROM articles r JOIN acts a ON a.id=r.act_id ORDER BY a.key,r.num'):
        if act in REPEALED:
            continue
        for start, end, passage in chunks(text):
            records.append({'act': act, 'num': num, 'version': digest(text), 'start': start, 'end': end,
                            'valid_from': '', 'valid_to': '', 'checked_on': '',
                            'text': f'{act}, articolo {num}. {rubrica}\n{passage}'})
    for act, num, payload in db.execute('SELECT act,num,payload FROM legal_versions ORDER BY id'):
        row = json.loads(payload)
        for start, end, passage in chunks(row['text']):
            records.append({'act': act, 'num': num, 'version': row['text_sha256'], 'start': start, 'end': end,
                            'valid_from': row['valid_from'], 'valid_to': row['valid_to'] or '',
                            'checked_on': row['checked_on'], 'text': f'{act}, articolo {num}.\n{passage}'})
    db.close()
    # Resumable, public-only cache; each vector belongs to one pinned model and exact input text.
    cache = sqlite3.connect(output / 'embedding-cache.sqlite')
    cache.execute('CREATE TABLE IF NOT EXISTS embeddings (key TEXT PRIMARY KEY, vector BLOB NOT NULL)')
    # Not canonical.py's bytes (ASCII, default separators): published generations record this id.
    model_id = digest(json.dumps(models.manifest['embedding'], sort_keys=True))
    vectors = []
    started = time.monotonic()
    for start in range(0, len(records), 8):
        batch = records[start:start + 8]
        saved = cached_batch(models, cache, [r['text'] for r in batch], model_id)
        vectors.extend(models.np.frombuffer(row, dtype=models.np.float32) for row in saved)
        if start % 400 == 0:
            print(json.dumps({'embedded': start + len(batch), 'total': len(records),
                              'seconds': round(time.monotonic() - started, 1)}), flush=True)
    cache.close()
    models.np.save(output / 'vectors.npy', models.np.stack(vectors), allow_pickle=False)
    for row in records:
        del row['text']
    (output / 'records.json').write_text(json.dumps(records, ensure_ascii=False), encoding='utf-8')
    files = {}
    for filename in ('vectors.npy', 'records.json'):
        with (output / filename).open('rb') as stream:
            files[filename] = hashlib.file_digest(stream, 'sha256').hexdigest()
    (output / 'manifest.json').write_text(json.dumps({'release_id': release, 'models': models.manifest,
                                                    'files': files, 'chunks': len(records)}, indent=2))


class Engine:
    def __init__(self, models: Models, index: Path) -> None:
        self.models = models
        self.manifest = json.loads((index / 'manifest.json').read_text())
        if self.manifest['models'] != models.manifest:
            raise ValueError('index model version mismatch')
        for filename, expected in self.manifest['files'].items():
            with (index / filename).open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                    raise ValueError('index artifact hash mismatch')
        self.records = json.loads((index / 'records.json').read_text())
        self.vectors = models.np.load(index / 'vectors.npy', mmap_mode='r', allow_pickle=False)
        if self.vectors.shape != (len(self.records), models.dim) or self.vectors.dtype != models.np.float32:
            raise ValueError('index cardinality mismatch')
        if not models.np.isfinite(self.vectors).all() or not models.np.allclose(
                models.np.linalg.norm(self.vectors, axis=1), 1, atol=1e-4):
            raise ValueError('invalid normalized index vectors')
        self.private: OrderedDict[tuple[str, str], tuple[float, object]] = OrderedDict()

    def search(self, data: dict) -> dict:
        if data['release_id'] != self.manifest['release_id']:
            raise ValueError('index_version_mismatch')
        acts, as_of = set(data.get('acts') or []), data.get('as_of') or ''
        allowed = set(data.get('allowed') or []) if as_of else None
        # Only authorized and temporally eligible rows are scored.
        ids = [i for i, r in enumerate(self.records) if (not acts or r['act'] in acts)
               and ((not as_of and not r['valid_from']) or (as_of and r['act'] + '\x1f' + r['num'] in allowed
                    and r['valid_from'] and r['valid_from'] <= as_of <= r['checked_on']
                    and (not r['valid_to'] or as_of <= r['valid_to'])))]
        result = {'release_id': self.manifest['release_id'], 'items': []}
        if not ids:
            return result
        query = self.models.embed([data['query']], query=True)[0]
        scores = self.vectors[ids] @ query
        seen = set()
        for position in self.models.np.argsort(-scores, kind='stable'):
            row = self.records[ids[position]]
            key = (row['act'], row['num'])
            if key not in seen:
                seen.add(key)
                result['items'].append({**row, 'score': float(scores[position])})
                if len(result['items']) >= min(CANDIDATES, data.get('limit', CANDIDATES)):
                    break
        return result

    def private_search(self, data: dict) -> dict:
        scope, passages = data['scope'], data['passages']
        if not scope or len(passages) > 5000:
            raise ValueError('private candidate limit')
        now = time.monotonic()
        for key in list(self.private):
            if now - self.private[key][0] > 900:
                del self.private[key]
        missing = [p for p in passages if (scope, digest(p['text'])) not in self.private]
        deadline = now + 5.0
        for start in range(0, len(missing), 8):
            batch = missing[start:start + 8]
            for p, vector in zip(batch, self.models.embed([p['text'] for p in batch]), strict=True):
                self.private[scope, digest(p['text'])] = (time.monotonic(), vector)
            while len(self.private) * self.models.dim * 4 > PRIVATE_CACHE_BYTES:
                self.private.popitem(last=False)
            if time.monotonic() > deadline:
                raise ValueError('private_index_warming')
        if not passages:
            return {'items': []}
        query = self.models.embed([data['query']], query=True)[0]
        values = self.models.np.stack([self.private[scope, digest(p['text'])][1] for p in passages])
        scores = values @ query
        return {'items': [{'id': passages[i]['id'], 'score': float(scores[i])}
                          for i in self.models.np.argsort(-scores, kind='stable')[:CANDIDATES]]}


def serve(engine: Engine, port: int) -> None:
    busy = threading.BoundedSemaphore(1)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def send(self, code: int, data: dict):
            body = json.dumps(data).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.send(200, {'release_id': engine.manifest['release_id'], 'chunks': len(engine.records),
                            'models': {k: v['revision'] for k, v in engine.models.manifest.items()}})

        def do_POST(self):
            if not busy.acquire(timeout=MAX_QUEUE_WAIT):
                self.send(503, {'error': 'busy'})
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= MAX_BODY:
                    raise ValueError('payload_limit')
                self.connection.settimeout(8)
                data = json.loads(self.rfile.read(length))
                if not isinstance(data.get('query'), str) or not 0 < len(data['query']) <= 12000:
                    raise ValueError('query_limit')
                if self.path == '/search':
                    result = engine.search(data)
                elif self.path == '/private':
                    result = engine.private_search(data)
                elif self.path == '/rerank':
                    if len(data['texts']) > CANDIDATES * PASSAGES_PER_CANDIDATE or any(
                            not isinstance(t, str) or len(t) > 200000 for t in data['texts']):
                        raise ValueError('rerank_limit')
                    result = {'scores': engine.models.rerank(data['query'], data['texts'])}
                else:
                    raise ValueError('unknown_action')
                self.send(200, result)
            except (ValueError, KeyError, TypeError) as exc:
                code = str(exc)
                self.send(422, {'error': code if code in ('private_index_warming', 'private_candidate_limit',
                                                         'index_version_mismatch') else 'invalid_request'})
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                busy.release()

    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--index', type=Path, required=True)
    parser.add_argument('--build', type=Path)
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--port', type=int, help='serving port: RETRIEVAL_PORT in deploy/common.env')
    args = parser.parse_args()
    if not args.build and args.port is None:
        parser.error('--port is required to serve')
    os.environ.setdefault('TOKENIZERS_PARALLELISM', 'false')
    models = Models(args.root, args.threads)
    if args.build:
        build(models, args.build, args.index)
    else:
        serve(Engine(models, args.index), args.port)


if __name__ == '__main__':
    main()
