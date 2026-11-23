"""Durable local records. Readers fail loudly on corruption; repair is explicit."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import uuid

from sandbox.redact import redact


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError('expected object')
        except ValueError as exc:
            raise ValueError(f'Invalid JSONL record: {path}, line {number}') from exc
        rows.append(row)
    return rows


def append_jsonl(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = redact(json.dumps(value, ensure_ascii=False, allow_nan=False)) + '\n'
    # A valid final record without newline must not merge with the next append.
    with path.open('ab+') as f:
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b'\n':
                f.write(b'\n')
        f.write(serialized.encode('utf-8'))
        f.flush()
        os.fsync(f.fileno())


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    with tmp.open('w', encoding='utf-8') as f:
        f.write(redact(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))+'\n')
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def repair_partial_tail(path):
    """Under the campaign lock, archive then remove only an incomplete final record."""
    path = Path(path)
    if not path.exists():
        return False
    data = path.read_bytes()
    if not data or data.endswith(b'\n'):
        read_jsonl(path)  # Corruption in complete lines is not recoverable automatically.
        return False
    prefix, _, tail = data.rpartition(b'\n')
    try:
        json.loads(tail)
    except (ValueError, UnicodeError):
        # Validate every complete line before touching anything.
        for line in prefix.splitlines():
            if line.strip():
                if not isinstance(json.loads(line), dict):
                    raise ValueError("Non-object record in complete prefix")
        backup = path.with_name(path.name+'.partial-'+uuid.uuid4().hex+'.bak')
        backup.write_bytes(data)
        with path.open('wb') as f:
            f.write(prefix+b'\n' if prefix else b'')
            f.flush()
            os.fsync(f.fileno())
        return True
    read_jsonl(path)
    return False
