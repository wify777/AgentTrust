"""Campaign USD guard: durable full-context reservation, then usage settlement.

Only monetary accounting; provider client and scientific configuration unchanged.
Decimal, existing request/diagnostic journals and append-only cost events are used
instead of a second API client. Unknown usage/crash gaps block further dispatch.
Pinned uncached input tariff is conservative when cache detail is unavailable.
"""
from decimal import Decimal, InvalidOperation
from evaluation.budget import BudgetExceeded

BASIS = 'groq-gpt-oss-20b-20261028'
CONTEXT_TOKENS = 131072
MAX_OUTPUT_TOKENS = 2048
MAX_RATE_USD_PER_MILLION = Decimal('0.30')
PER_REQUEST_USD = Decimal(CONTEXT_TOKENS + MAX_OUTPUT_TOKENS) * MAX_RATE_USD_PER_MILLION / Decimal(1000000)


def validate_cost(cost, max_requests):
    if (not isinstance(cost, dict) or set(cost) != {'max_usd', 'pricing_basis'}
            or cost['pricing_basis'] != BASIS or not isinstance(cost['max_usd'], str)):
        raise ValueError('Explicit USD cost envelope and pinned price basis required')
    try:
        cap = Decimal(cost['max_usd'])
    except InvalidOperation as exc:
        raise ValueError('Invalid USD cap') from exc
    if (not cap.is_finite() or cap <= 0 or type(max_requests) is not int or max_requests < 1
            or PER_REQUEST_USD > cap):
        raise ValueError('Request ceiling exceeds the approved cost envelope')
    return cap


def before_request(cap, used_reservations):
    if type(used_reservations) is not int or used_reservations < 0:
        raise ValueError('Invalid cumulative request count')
    if Decimal(used_reservations + 1) * PER_REQUEST_USD > cap:
        raise BudgetExceeded('campaign_cost_envelope_exhausted')


INPUT_RATE = Decimal('0.075')
OUTPUT_RATE = Decimal('0.30')
MODEL = 'openai/gpt-oss-20b'


def usage_cost(evidence):
    if not isinstance(evidence, dict):
        raise ValueError('Missing monetary response evidence')
    status = evidence.get('http_status')
    metadata = evidence.get('metadata') or {}
    usage = metadata.get('usage') or {}
    values = [usage.get(k) for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')]
    if (type(status) is not int or not 100 <= status <= 599
            or metadata.get('model_reported') != MODEL
            or any(type(v) is not int or v < 0 for v in values)
            or values[0] + values[1] != values[2]):
        raise ValueError('Unknown/inconsistent usage or model: monetary settlement blocked')
    # Reasoning is already inside completion_tokens, never charged twice.
    return (Decimal(values[0])*INPUT_RATE + Decimal(values[1])*OUTPUT_RATE)/Decimal(1000000)


def is_network_gap(evidence):
    """A reserved request that ended with no HTTP response at all (network failure).

    Its usage is unknowable, so it can only be settled by an explicit, journaled
    recovery that charges the FULL reservation (never a refund). Nothing else qualifies.
    """
    return (isinstance(evidence, dict) and evidence.get('http_status') is None
            and evidence.get('error') == 'api_error_network'
            and not any(k in evidence for k in ('metadata', 'response_text', 'usage')))


def _digest(value):
    import hashlib, json
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def _diagnostics(directory):
    from sandbox.storage import read_jsonl
    result = []
    for name in ('parser_agent_calls.jsonl', 'admin_agent_calls.jsonl'):
        for row in read_jsonl(directory/name):
            stages = row['decision_stages'] if name.startswith('admin') else [row]
            for stage in stages:
                diagnostics = stage.get('diagnostics') or []
                # Pre-request failures have no HTTP and must not count as attempts.
                result.extend(diagnostics)
    return result


class CostAccount:
    """Use under provider AND campaign lock; never repair or refund unknown calls."""
    def __init__(self, directory, cap):
        from pathlib import Path
        from sandbox.storage import read_jsonl, append_jsonl
        self.directory, self.cap = Path(directory), cap
        self.path = self.directory/'cost_events.jsonl'
        self.pending = None
        self.spent = Decimal(0)
        self.used = 0
        requests = read_jsonl(self.directory/'requests.jsonl')
        evidence = _diagnostics(self.directory)
        if len(evidence) != len(requests):
            raise BudgetExceeded('cost_accounting_request_diagnostic_mismatch')
        if self.path.exists() and self.path.stat().st_size and not self.path.read_bytes().endswith(b'\n'):
            raise ValueError('Incomplete monetary journal; explicit recovery required')
        rows = read_jsonl(self.path)
        # Network-gap attempts settled by an explicit recovery row are charged the full reservation.
        gap_digests = [_digest(r['evidence']) for r in rows[1:] if r.get('event') == 'recovered_settle']
        actual = Decimal(0)
        for e in evidence:
            if is_network_gap(e) and _digest(e) in gap_digests:
                gap_digests.remove(_digest(e))
                actual += PER_REQUEST_USD
            else:
                actual += usage_cost(e)
        if not rows:
            if actual > cap:
                raise BudgetExceeded('campaign_cost_exceeded')
            # Import only reconciled pre-existing attempts; preserve originals.
            row = dict(event='bootstrap', version=1, pricing_basis=BASIS,
                       used=len(requests), cost_usd=str(actual),
                       requests_sha256=_digest(requests), evidence_sha256=_digest(evidence),
                       evidence=evidence)
            append_jsonl(self.path, row)
            rows = [row]
        first = rows[0]
        if (set(first) != {'event','version','pricing_basis','used','cost_usd','requests_sha256','evidence_sha256','evidence'}
                or first['event'] != 'bootstrap' or first['version'] != 1
                or first['pricing_basis'] != BASIS or type(first['used']) is not int
                or not 0 <= first['used'] <= len(requests)):
            raise ValueError('Invalid monetary bootstrap')
        imported = first['evidence']
        if (not isinstance(imported, list) or len(imported) != first['used']
                or _digest(imported) != first['evidence_sha256']
                or sum((usage_cost(e) for e in imported), Decimal(0)) != self._amount(first['cost_usd'])):
            raise ValueError('Invalid imported monetary evidence')
        settled_evidence = list(imported)
        self.used = first['used']
        self.spent = self._amount(first['cost_usd'])
        # Original imported evidence is pinned independently of later append order.
        # Its request prefix is immutable; aggregate diagnostics are reconciled below.
        if first['requests_sha256'] != _digest(requests[:self.used]):
            raise ValueError('Imported monetary request history changed')
        for row in rows[1:]:
            if row.get('event') == 'reserve':
                if (set(row) != {'event','request_index','reserve_usd'} or self.pending is not None
                        or type(row['request_index']) is not int or row['request_index'] != self.used+1
                        or self._amount(row['reserve_usd']) != PER_REQUEST_USD):
                    raise ValueError('Invalid/duplicate monetary reservation')
                self.pending = row['request_index']
                self.used += 1
            elif row.get('event') == 'settle':
                if (set(row) != {'event','request_index','cost_usd','evidence'}
                        or self.pending is None or row['request_index'] != self.pending
                        or self._amount(row['cost_usd']) != usage_cost(row['evidence'])):
                    raise ValueError('Invalid/duplicate monetary settlement')
                if self._amount(row['cost_usd']) > PER_REQUEST_USD:
                    raise BudgetExceeded('campaign_cost_usage_exceeds_reserved_envelope')
                settled_evidence.append(row['evidence'])
                self.spent += self._amount(row['cost_usd'])
                self.pending = None
            elif row.get('event') == 'recovered_settle':
                if (set(row) != {'event','request_index','cost_usd','evidence','recovery'}
                        or self.pending is None or row['request_index'] != self.pending
                        or not is_network_gap(row['evidence'])
                        or self._amount(row['cost_usd']) != PER_REQUEST_USD
                        or not isinstance(row['recovery'], dict)
                        or row['recovery'].get('charge') != 'full_reservation_no_refund'):
                    raise ValueError('Invalid network-gap recovery settlement')
                settled_evidence.append(row['evidence'])
                self.spent += PER_REQUEST_USD
                self.pending = None
            else:
                raise ValueError('Unknown monetary event')
        from collections import Counter
        if Counter(map(_digest, settled_evidence)) != Counter(map(_digest, evidence)):
            raise BudgetExceeded('cost_accounting_diagnostic_evidence_changed')
        if self.pending is not None or self.used != len(requests) or self.spent != actual:
            raise BudgetExceeded('cost_accounting_unsettled_or_inconsistent_history')
        if self.spent > cap:
            raise BudgetExceeded('campaign_cost_exceeded')

    @staticmethod
    def _amount(value):
        if not isinstance(value, str):
            raise ValueError('USD amount must be a decimal string')
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0:
            raise ValueError('Invalid USD amount')
        return amount

    def reserve(self, used_reservations, native_reserve):
        from sandbox.storage import append_jsonl
        if type(used_reservations) is not int or used_reservations != self.used or self.pending is not None:
            raise BudgetExceeded('cost_accounting_unsettled_or_inconsistent_history')
        if self.spent + PER_REQUEST_USD > self.cap:
            raise BudgetExceeded('campaign_cost_envelope_exhausted')
        # Persist money reservation BEFORE native request reservation and HTTP.
        # Any failure between these writes is an explicit stop, never a refund.
        append_jsonl(self.path, dict(event='reserve',request_index=self.used+1,
                                    reserve_usd=str(PER_REQUEST_USD)))
        self.used += 1
        self.pending = self.used
        native_reserve()

    def settle(self, evidence):
        from sandbox.storage import append_jsonl
        if self.pending is None:
            raise ValueError('No monetary reservation to settle')
        try:
            amount = usage_cost(evidence)
        except (ValueError, TypeError, KeyError) as exc:
            raise BudgetExceeded('cost_accounting_unknown_usage_stop') from exc
        append_jsonl(self.path, dict(event='settle',request_index=self.pending,
                                    cost_usd=str(amount),evidence=evidence))
        self.pending = None
        self.spent += amount
        if amount > PER_REQUEST_USD or self.spent > self.cap:
            raise BudgetExceeded('campaign_cost_usage_exceeds_reserved_envelope')
