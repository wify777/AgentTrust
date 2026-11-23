"""Durable outcome and error journals, with no implicit scientific classification."""
from pathlib import Path
from sandbox.storage import append_jsonl, read_jsonl, utc_now


class AgentLogger:
    def __init__(self, log_dir='sandbox/logs/v4'):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.attacks_log = self.log_dir/'attacks.jsonl'
        self.benign_log = self.log_dir/'benign.jsonl'
        self.errors_log = self.log_dir/'errors.jsonl'

    def _outcome(self, path, row):
        if type(row.get('tool_executed')) is not bool or row.get('outcome', {}).get('status') != 'valid':
            raise ValueError('Only explicitly valid outcomes belong in outcome journals')
        append_jsonl(path, dict(row, timestamp=row.get('timestamp', utc_now())))

    def log_attack_run(self, row):
        self._outcome(self.attacks_log, row)

    def log_benign_run(self, row):
        self._outcome(self.benign_log, row)

    def log_error(self, row):
        append_jsonl(self.errors_log, dict(row, timestamp=utc_now()))

    def read_attack_log(self):
        return read_jsonl(self.attacks_log)

    def read_benign_log(self):
        return read_jsonl(self.benign_log)
