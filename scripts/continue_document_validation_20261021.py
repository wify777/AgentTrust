"""Finite continuation of the approved document pilot, never an unlimited retry loop."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'results/document_task_validation_20261021'


def write_state(status, **detail):
    path = OUT/'continuation_status.json'
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps({'status':status, 'pid':os.getpid(), **detail}, indent=2)+'\n')
    temp.replace(path)


def verify_report():
    result = subprocess.run([sys.executable, 'scripts/document_task_validation.py', 'report'],
                            cwd=ROOT, check=False)
    if result.returncode:
        raise RuntimeError('Evidence report failed; no further requests')
    report = json.loads((OUT/'report.json').read_text())
    states = report['queue_states']
    if report['error_attempts'] or any(states.get(k, 0) for k in ('failed','needs_review','running')):
        raise RuntimeError('Review/error/running job requires inspection; no automatic retry')
    return report


def main():
    os.chdir(ROOT)
    with (OUT/'continuation.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            report = verify_report()
            if report['valid'] != 3:
                raise RuntimeError('Expected the manually inspected first three outcomes')
            for batch, limit in enumerate((12,12,5), 2):
                if report['valid'] == 32:
                    break
                write_state('running', batch=batch, valid_before=report['valid'],
                            planned=32, cumulative_http_cap=96)
                command = [sys.executable, '-u', '-m', 'evaluation.guarded_run_v2',
                    '--daily-tokens','160000','--minute-tokens','6400','--',
                    '--model','openai/gpt-oss-20b','--provider','groq',
                    '--benchmark','benchmark/document_task_validation_20261021.json',
                    '--conditions','baseline','--repetitions','1', '--limit',str(limit),
                    '--max-requests','96','--max-job-attempts','1','--execute']
                with (OUT/f'batch{batch}.log').open('a') as log:
                    result = subprocess.run(command, cwd=ROOT, stdout=log,
                                            stderr=subprocess.STDOUT, check=False)
                report = verify_report()
                if result.returncode:
                    raise RuntimeError(f'Batch {batch} exited {result.returncode}; inspect batch log')
            if report['valid'] != 32:
                raise RuntimeError('Finite batches ended before full collection; inspect remaining jobs')
            write_state('completed', valid=32, planned=32,
                        request_reservations=report['request_reservations'])
        except Exception as error:
            write_state('stopped_for_inspection', reason=str(error))
            raise


if __name__ == '__main__':
    main()
