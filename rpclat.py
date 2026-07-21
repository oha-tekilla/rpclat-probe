'''Probe JSON-RPC endpoints for latency and latest block freshness.'''

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
import sys
import time
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

DEFAULT_TIMEOUT = 5.0
LATEST_METHOD = 'eth_blockNumber'
BLOCK_METHOD = 'eth_getBlockByNumber'


@dataclass(frozen=True)
class Endpoint:
    name: str
    url: str


def parse_quantity(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError('quantity cannot be a boolean')
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.startswith(('0x', '0X')):
            return int(text, 16)
        return int(text, 10)
    raise ValueError(f'unsupported quantity: {value!r}')


def parse_endpoint_line(line: str) -> Endpoint | None:
    text = line.strip()
    if not text or text.startswith('#'):
        return None
    parts = text.split(maxsplit=1)
    if len(parts) == 1:
        url = parts[0]
        name = url
    else:
        name, url = parts
    if not url.startswith(('http://', 'https://')):
        raise ValueError(f'endpoint URL must start with http:// or https://: {url}')
    if not name:
        raise ValueError('endpoint name cannot be empty')
    return Endpoint(name=name, url=url)


def load_endpoints(path: Path) -> list[Endpoint]:
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError as exc:
        raise ValueError(f'cannot read endpoint file: {path}') from exc
    endpoints: list[Endpoint] = []
    for number, line in enumerate(lines, 1):
        try:
            endpoint = parse_endpoint_line(line)
        except ValueError as exc:
            raise ValueError(f'{path}:{number}: {exc}') from exc
        if endpoint is not None:
            endpoints.append(endpoint)
    if not endpoints:
        raise ValueError(f'no endpoints found in {path}')
    return endpoints


def rpc_request(url: str, method: str, params: list[Any], timeout: float) -> tuple[Any, float]:
    payload = json.dumps({
        'jsonrpc': '2.0',
        'id': 1,
        'method': method,
        'params': params,
    }).encode('utf-8')
    request = urllib.request.Request(
        url,
        data=payload,
        headers={'Content-Type': 'application/json', 'Accept': 'application/json'},
        method='POST',
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000.0
    try:
        document = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError('response was not valid JSON') from exc
    if not isinstance(document, dict):
        raise RuntimeError('response was not a JSON object')
    error = document.get('error')
    if error is not None:
        raise RuntimeError(f'JSON-RPC error: {error}')
    return document.get('result'), elapsed_ms


def summarize(values: Iterable[float]) -> dict[str, float] | None:
    numbers = [float(value) for value in values]
    if not numbers:
        return None
    ordered = sorted(numbers)
    return {
        'min_ms': ordered[0],
        'median_ms': statistics.median(ordered),
        'max_ms': ordered[-1],
        'mean_ms': statistics.fmean(ordered),
    }


def probe_endpoint(endpoint: Endpoint, samples: int, timeout: float) -> dict[str, Any]:
    latencies: list[float] = []
    blocks: list[int] = []
    errors: list[str] = []
    for _ in range(samples):
        try:
            result, elapsed = rpc_request(endpoint.url, LATEST_METHOD, [], timeout)
            blocks.append(parse_quantity(result))
            latencies.append(elapsed)
        except (OSError, RuntimeError, ValueError) as exc:
            errors.append(str(exc))
    latest = max(blocks) if blocks else None
    timestamp = None
    if latest is not None:
        try:
            detail, _ = rpc_request(endpoint.url, BLOCK_METHOD, [hex(latest), False], timeout)
            if isinstance(detail, dict):
                timestamp = parse_quantity(detail.get('timestamp'))
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            errors.append(f'block detail: {exc}')
    return {
        'endpoint': endpoint.name,
        'url': endpoint.url,
        'samples': samples,
        'latency': summarize(latencies),
        'block_number': latest,
        'block_timestamp': timestamp,
        'errors': errors,
    }


def format_age(timestamp: int | None, now: float | None = None) -> str:
    if timestamp is None:
        return '-'
    current = time.time() if now is None else now
    seconds = max(0, int(current - timestamp))
    if seconds < 60:
        return f'{seconds}s'
    if seconds < 3600:
        return f'{seconds // 60}m'
    if seconds < 86400:
        return f'{seconds // 3600}h'
    return f'{seconds // 86400}d'


def format_table(results: list[dict[str, Any]], now: float | None = None) -> str:
    headers = ['endpoint', 'ok', 'min ms', 'median ms', 'max ms', 'block', 'age', 'errors']
    rows: list[list[str]] = []
    for result in results:
        latency = result['latency'] or {}
        min_ms = latency.get('min_ms')
        median_ms = latency.get('median_ms')
        max_ms = latency.get('max_ms')
        rows.append([
            str(result['endpoint']),
            'yes' if latency else 'no',
            f'{min_ms:.1f}' if min_ms is not None else '-',
            f'{median_ms:.1f}' if median_ms is not None else '-',
            f'{max_ms:.1f}' if max_ms is not None else '-',
            str(result['block_number']) if result['block_number'] is not None else '-',
            format_age(result['block_timestamp'], now),
            str(len(result['errors'])),
        ])
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines = ['  '.join(header.ljust(widths[index]) for index, header in enumerate(headers))]
    lines.append('  '.join('-' * width for width in widths))
    for row in rows:
        lines.append('  '.join(cell.ljust(widths[index]) for index, cell in enumerate(row)))
    return '\n'.join(lines)


def save_results(db_path: Path, results: list[dict[str, Any]]) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    run_at = datetime.now(timezone.utc).isoformat(timespec='seconds')
    rows = []
    for result in results:
        latency = result['latency'] or {}
        rows.append((
            run_at,
            result['endpoint'],
            result['url'],
            result['samples'],
            latency.get('min_ms'),
            latency.get('median_ms'),
            latency.get('max_ms'),
            result['block_number'],
            result['block_timestamp'],
            json.dumps(result['errors']),
        ))
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            'CREATE TABLE IF NOT EXISTS probes ('
            'run_at TEXT NOT NULL, '
            'endpoint TEXT NOT NULL, '
            'url TEXT NOT NULL, '
            'samples INTEGER NOT NULL, '
            'min_ms REAL, '
            'median_ms REAL, '
            'max_ms REAL, '
            'block_number INTEGER, '
            'block_timestamp INTEGER, '
            'errors TEXT NOT NULL'
            ')'
        )
        connection.executemany(
            'INSERT INTO probes ('
            'run_at, endpoint, url, samples, min_ms, median_ms, max_ms, '
            'block_number, block_timestamp, errors'
            ') VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            rows,
        )
        connection.commit()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='rpclat',
        description='Measure JSON-RPC latency and latest block freshness.',
    )
    parser.add_argument('endpoints', type=Path, help='file with one endpoint per line')
    parser.add_argument('--samples', type=int, default=5, help='number of latency samples per endpoint')
    parser.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT, help='request timeout in seconds')
    parser.add_argument('--db', type=Path, help='write probe history to this sqlite database')
    parser.add_argument('--json', action='store_true', help='print JSON instead of a table')
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.samples < 1:
        parser.error('--samples must be at least 1')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    try:
        endpoints = load_endpoints(args.endpoints)
    except ValueError as exc:
        parser.error(str(exc))
    results = []
    for endpoint in endpoints:
        print(f'probing {endpoint.name} ({endpoint.url})', file=sys.stderr)
        results.append(probe_endpoint(endpoint, args.samples, args.timeout))
    if args.db is not None:
        save_results(args.db, results)
    if args.json:
        print(json.dumps(results, indent=2, sort_keys=True))
    else:
        print(format_table(results))
    return 0 if any(result['latency'] for result in results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
