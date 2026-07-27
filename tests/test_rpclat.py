import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import rpclat


class EndpointParsingTest(unittest.TestCase):
    def test_comment_and_blank_are_skipped(self):
        self.assertIsNone(rpclat.parse_endpoint_line(''))
        self.assertIsNone(rpclat.parse_endpoint_line('   # note'))

    def test_named_endpoint(self):
        endpoint = rpclat.parse_endpoint_line('local http://127.0.0.1:8545')
        self.assertEqual(endpoint, rpclat.Endpoint('local', 'http://127.0.0.1:8545'))

    def test_bare_url_uses_url_as_name(self):
        endpoint = rpclat.parse_endpoint_line('https://cloudflare-eth.com')
        self.assertEqual(endpoint.name, 'https://cloudflare-eth.com')

    def test_bad_scheme_is_rejected(self):
        with self.assertRaises(ValueError):
            rpclat.parse_endpoint_line('local ws://127.0.0.1:8545')

    def test_load_endpoints_reads_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'endpoints.txt'
            path.write_text('# comment\nlocal http://127.0.0.1:8545\n', encoding='utf-8')
            endpoints = rpclat.load_endpoints(path)
        self.assertEqual(len(endpoints), 1)
        self.assertEqual(endpoints[0].name, 'local')


class SummaryTest(unittest.TestCase):
    def test_empty_summary(self):
        self.assertIsNone(rpclat.summarize([]))

    def test_summary_values(self):
        summary = rpclat.summarize([4.0, 6.0])
        self.assertEqual(summary['min_ms'], 4.0)
        self.assertEqual(summary['median_ms'], 5.0)
        self.assertEqual(summary['max_ms'], 6.0)

    def test_format_age_units(self):
        now = 1_000_000
        self.assertEqual(rpclat.format_age(now - 12, now), '12s')
        self.assertEqual(rpclat.format_age(now - 120, now), '2m')
        self.assertEqual(rpclat.format_age(now - 7200, now), '2h')
        self.assertEqual(rpclat.format_age(now - 172800, now), '2d')

    def test_format_table_contains_endpoint(self):
        result = {
            'endpoint': 'local',
            'url': 'http://127.0.0.1:8545',
            'samples': 1,
            'latency': {'min_ms': 1.0, 'median_ms': 2.0, 'max_ms': 3.0, 'mean_ms': 2.0},
            'block_number': 10,
            'block_timestamp': 900,
            'errors': [],
        }
        table = rpclat.format_table([result], now=1000)
        self.assertIn('local', table)
        self.assertIn('1m', table)


class ProbeTest(unittest.TestCase):
    def test_probe_collects_latency_and_block(self):
        responses = [('0x10', 4.0), ('0x12', 6.0), ({'timestamp': '0x64'}, 1.0)]
        with mock.patch('rpclat.rpc_request', side_effect=responses):
            result = rpclat.probe_endpoint(
                rpclat.Endpoint('node', 'http://127.0.0.1:8545'), 2, 1.0
            )
        self.assertEqual(result['block_number'], 18)
        self.assertEqual(result['block_timestamp'], 100)
        self.assertEqual(result['latency']['median_ms'], 5.0)
        self.assertEqual(result['errors'], [])

    def test_probe_records_errors(self):
        with mock.patch('rpclat.rpc_request', side_effect=RuntimeError('boom')):
            result = rpclat.probe_endpoint(
                rpclat.Endpoint('node', 'http://127.0.0.1:8545'), 1, 1.0
            )
        self.assertIsNone(result['latency'])
        self.assertEqual(result['errors'], ['boom'])


class StorageTest(unittest.TestCase):
    def test_save_results_writes_row(self):
        result = {
            'endpoint': 'local',
            'url': 'http://127.0.0.1:8545',
            'samples': 1,
            'latency': {'min_ms': 1.0, 'median_ms': 2.0, 'max_ms': 3.0, 'mean_ms': 2.0},
            'block_number': 10,
            'block_timestamp': 900,
            'errors': [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'probes.sqlite'
            rpclat.save_results(db, [result])
            with sqlite3.connect(db) as connection:
                row = connection.execute(
                    'SELECT endpoint, block_number FROM probes'
                ).fetchone()
        self.assertEqual(row, ('local', 10))


class MainTest(unittest.TestCase):
    def test_main_prints_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'endpoints.txt'
            path.write_text('local http://127.0.0.1:8545\n', encoding='utf-8')
            fake = {
                'endpoint': 'local',
                'url': 'http://127.0.0.1:8545',
                'samples': 1,
                'latency': {'min_ms': 1.0, 'median_ms': 2.0, 'max_ms': 3.0, 'mean_ms': 2.0},
                'block_number': 10,
                'block_timestamp': 900,
                'errors': [],
            }
            output = io.StringIO()
            with mock.patch('rpclat.probe_endpoint', return_value=fake), mock.patch('sys.stdout', output):
                code = rpclat.main([str(path), '--samples', '1'])
        self.assertEqual(code, 0)
        self.assertIn('local', output.getvalue())
