import tempfile
import unittest
from pathlib import Path

import rpclat


class EndpointErrorTest(unittest.TestCase):
    def test_missing_url_is_rejected(self):
        with self.assertRaises(ValueError):
            rpclat.parse_endpoint_line('local')

    def test_websocket_scheme_is_rejected(self):
        with self.assertRaises(ValueError):
            rpclat.parse_endpoint_line('local ws://127.0.0.1:8545')

    def test_empty_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'endpoints.txt'
            path.write_text('# only comments\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                rpclat.load_endpoints(path)
