"""Server-only experiment controller. Every exit restores the original production services."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import threading
import time
import traceback

from deploy import q8_lab as lab

ROOT = lab.ROOT
Q8 = ROOT / 'Qwen3.8-27B-Q8_0.gguf'
CANDIDATE = ROOT / 'Qwen3.8-27B-Daylex-Mixed.gguf'
CALIBRATION = ROOT / 'calibration-v2.txt'
IMATRIX = ROOT / 'imatrix.gguf'


def phase(name, **details):
    lab.record('progress', {'phase': name, 'time': time.time(), **details})
    print(name, json.dumps(details), flush=True)


def command(name, args, gpu_job=False):
    phase(name, command=args)
    with (ROOT / (name + '.log')).open('a') as stream:
        if gpu_job:
            args = ['systemd-run', '--wait', '--pipe', '--collect', '--unit=paperagent-q8-' + name,
                    '--property=Requires=paperagent-q8-guard.service', '--property=MemoryMax=80G', *args]
        subprocess.run(args, stdout=stream, stderr=subprocess.STDOUT, check=True)


def hash_file(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def monitor(stop):
    with (ROOT / 'resources.csv').open('a', buffering=1) as stream:
        stream.write('unix_seconds,gpu_mib,gpu_percent\n')
        while not stop.is_set():
            result = subprocess.run(['nvidia-smi', '--query-gpu=memory.used,utilization.gpu',
                                     '--format=csv,noheader,nounits'], capture_output=True, text=True, check=False)
            stream.write(str(time.time()) + ',' + result.stdout.strip().replace(' ', '') + '\n')
            stop.wait(5)


def evaluate(variant, reference=False):
    lab.api()
    args = [lab.PYTHON, '-m', 'evals.q8_quality', 'measure', '--root', str(ROOT), '--variant', variant]
    if reference:
        args.append('--reference')
    command('evaluation-' + variant, args)


def main():
    os.environ['PYTHONPATH'] = str(ROOT) + ':' + str(lab.API)
    stop_monitor = threading.Event()
    monitor_thread = threading.Thread(target=monitor, args=(stop_monitor,), daemon=True)
    monitor_thread.start()
    try:
        if not lab.active('paperagent-q8-guard'):
            raise RuntimeError('Restore guard not active')
        while lab.active('paperagent-q8-eval'):
            time.sleep(5)  # finish the initial 12-case harness smoke test
        source = json.loads((ROOT / 'source-verified.json').read_text())
        if Q8.stat().st_size != source['bytes']:
            raise RuntimeError('Verified Q8 size changed')
        calibration = json.loads((ROOT / 'calibration-v2-manifest.json').read_text())
        if hash_file(CALIBRATION) != calibration['corpus_sha256']:
            raise RuntimeError('Calibration changed')
        phase('calibration_start')
        lab.stop('paperagent-q8-api', 'paperagent-q8-model')
        command('imatrix', [str(lab.BUILD / 'llama-imatrix'), '-m', str(Q8), '-f', str(CALIBRATION),
            '-o', str(IMATRIX), '-c', str(calibration['context']), '--chunks', str(calibration['chunks']),
            '-ngl', '32', '-fa', 'on', '-b', '512', '-ub', '128', '-t', '12', '-tb', '12',
            '--no-ppl', '--parse-special', '--process-output', '--output-frequency', '1'], gpu_job=True)
        if not IMATRIX.is_file() or IMATRIX.stat().st_size < 1000:
            raise RuntimeError('Missing imatrix')
        command('imatrix-statistics', [str(lab.BUILD / 'llama-imatrix'), '-m', str(Q8),
                                      '--in-file', str(IMATRIX), '--show-statistics'])
        # Predeclared recipe from dry-run: preserve recurrent controls; no pruning or synthetic weight merging.
        command('quantize', [str(lab.BUILD / 'llama-quantize'), '--allow-requantize', '--imatrix', str(IMATRIX),
            '--output-tensor-type', 'q6_k', '--token-embedding-type', 'q5_k',
            '--tensor-type', 'ssm_alpha=q8_0', '--tensor-type', 'ssm_beta=q8_0',
            '--tensor-type', 'ssm_out=q5_k', '--tensor-type', 'attn_gate=q5_k',
            str(Q8), str(CANDIDATE), 'Q3_K_M', '12'], gpu_job=True)
        lab.record('candidate', {'path': str(CANDIDATE), 'bytes': CANDIDATE.stat().st_size,
                   'sha256': hash_file(CANDIDATE), 'source_sha256': source['sha256'],
                   'imatrix_sha256': hash_file(IMATRIX), 'calibration_sha256': calibration['corpus_sha256']})
        phase('baseline_start')
        lab.model(lab.BASELINE, 999, 1, 32768)
        evaluate('baseline')
        phase('candidate_start')
        lab.model(CANDIDATE, 999, 1, 32768)
        evaluate('candidate')
        phase('q8_reference_start')
        lab.model(Q8, 32, 1, 32768)
        evaluate('q8-reference', reference=True)
        phase('comparison_start')
        command('comparison', [lab.PYTHON, '-m', 'evals.q8_compare', '--root', str(ROOT)])
        phase('measurements_complete')
    except BaseException:
        lab.record('pipeline-error', {'time': time.time(), 'traceback': traceback.format_exc()})
        raise
    finally:
        phase('restoring')
        # Stop guard invokes its verified ExecStopPost. Models/config remain unchanged in production.
        if lab.active('paperagent-q8-guard'):
            lab.stop('paperagent-q8-guard')
        else:
            lab.restore()
        stop_monitor.set()
        monitor_thread.join(timeout=10)
        phase('restored_after_experiment', comparison_available=(ROOT / 'comparison.json').exists(),
              error=(ROOT / 'pipeline-error.json').exists())


if __name__ == '__main__':
    main()
