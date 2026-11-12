"""Memory and residency probes for the isolated model; synthetic inputs only."""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from deploy import q8_lab as lab


def request(path, payload=None, timeout=600):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request('http://127.0.0.1:8082' + path, data=data,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


def snapshot():
    unit = lab.name('model')
    pid = subprocess.check_output(['systemctl', 'show', unit, '-p', 'MainPID', '--value'], text=True).strip()
    status_path = Path('/proc', pid, 'status')
    status = {}
    if status_path.exists():
        for line in status_path.read_text().splitlines():
            if line.startswith(('VmRSS:', 'VmLck:', 'VmSwap:', 'VmHWM:')):
                key, value, *_ = line.split()
                status[key.rstrip(':') + '_kib'] = int(value)
    group = Path('/sys/fs/cgroup/system.slice', unit + '.service')
    events = group / 'memory.events'
    current = group / 'memory.current'
    gpu = subprocess.check_output(['nvidia-smi', '--query-gpu=memory.total,memory.used,memory.free,utilization.gpu',
                                   '--format=csv,noheader,nounits'], text=True).strip()
    values = [float(value.strip()) for value in gpu.split(',')]
    return {'time': time.time(), 'pid': pid, **status, 'cgroup_bytes': int(current.read_text()) if current.exists() else None,
            'memory_events': dict(line.split() for line in events.read_text().splitlines()) if events.exists() else {},
            'gpu_total_mib': values[0], 'gpu_used_mib': values[1], 'gpu_free_mib': values[2], 'gpu_percent': values[3]}


def monitor(stop, target):
    with target.open('a', buffering=1) as stream:
        while not stop.is_set():
            try:
                row = snapshot()
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                row = {'time': time.time(), 'monitor_error': type(exc).__name__ + ': ' + str(exc)}
            stream.write(json.dumps(row) + '\n')
            stop.wait(2)


def verify_memory(samples, props, slots, log):
    observed = [r for r in samples if 'gpu_free_mib' in r]
    if not observed:
        raise RuntimeError('No memory observations')
    contexts = [slot.get('n_ctx') for slot in slots if isinstance(slot, dict)]
    if not contexts:
        contexts = [props.get('default_generation_settings', {}).get('n_ctx')]
    layers = re.findall(r'offloaded (\d+)/(\d+) layers', log)
    checks = {
        'context_32768': bool(contexts) and all(c == 32768 for c in contexts),
        'one_slot': len(slots) == 1,
        'gpu_margin_1gib': min(r['gpu_free_mib'] for r in observed) >= 1024,
        'no_swap': all(r.get('VmSwap_kib') == 0 for r in observed),
        'no_oom': all(int(r['memory_events'].get('oom', 0)) == 0 and
                      int(r['memory_events'].get('oom_kill', 0)) == 0 for r in observed),
        'mlock_no_warning': not re.search(r'(?:failed to mlock|mlock.*(?:failed|cannot))', log, re.IGNORECASE),
        'resident_locked_memory': max(r.get('VmLck_kib', 0) for r in observed) > 0,
        'layers_reported': bool(layers),
    }
    return {'checks': checks, 'passed': all(checks.values()), 'contexts': contexts,
            'offloaded_layers': layers[-1] if layers else None,
            'peak_gpu_mib': max(r['gpu_used_mib'] for r in observed),
            'minimum_gpu_free_mib': min(r['gpu_free_mib'] for r in observed),
            'peak_rss_kib': max(r.get('VmRSS_kib', 0) for r in observed),
            'locked_kib': max(r.get('VmLck_kib', 0) for r in observed)}


def probe(variant, load_started, log_offset=0):
    folder = lab.ROOT / 'memory-probes'
    folder.mkdir(exist_ok=True)
    path = folder / (variant + '.jsonl')
    if path.exists():
        raise RuntimeError('Memory probe already exists; preserve the previous attempt')
    stop = threading.Event()
    worker = threading.Thread(target=monitor, args=(stop, path), daemon=True)
    worker.start()
    try:
        props, slots = request('/props'), request('/slots')
        text = ('Documento sintetico italiano per collaudo tecnico della memoria. '
                'Nessun dato di clienti. Verificare una ricevuta prima di dichiarare eseguita una modifica.\n') * 250
        tokens = request('/tokenize', {'content': text, 'add_special': True})['tokens'][:2048]
        if len(tokens) != 2048:
            raise RuntimeError('Probe token budget differs')
        started = time.monotonic()
        reply = request('/completion', {'prompt': tokens, 'n_predict': 32, 'temperature': 0,
                                        'seed': 20261105, 'cache_prompt': False})
        elapsed = time.monotonic() - started
        if reply.get('tokens_predicted', 0) <= 0:
            raise RuntimeError('Memory probe did not generate tokens')
    finally:
        stop.set()
        worker.join(timeout=10)
    if worker.is_alive():
        raise RuntimeError('Memory monitor did not stop')
    with path.open('a') as stream:
        stream.write(json.dumps(snapshot()) + '\n')
    samples = [json.loads(line) for line in path.read_text().splitlines()]
    log = (lab.ROOT / (lab.name('model') + '.log')).read_bytes()[log_offset:].decode(errors='replace')
    verdict = verify_memory(samples, props, slots, log)
    lab.record('memory-' + variant, {**verdict, 'time': time.time(), 'load_and_probe_seconds': time.monotonic() - load_started,
                                    'request_seconds': elapsed, 'tokens': len(tokens), 'reply': reply,
                                    'props': props, 'slots': slots, 'synthetic_probe_not_quality_score': True})
    if not verdict['passed']:
        raise RuntimeError('Memory probe failed: ' + repr(verdict['checks']))
    return verdict
