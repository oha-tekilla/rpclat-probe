# rpclat-probe

`rpclat-probe` is a small JSON-RPC probe for checking endpoint latency and block freshness. It is useful when you have more than one RPC URL and want to know which one is slow or behind.

## Quick start

```sh
git clone https://github.com/oha-tekilla/rpclat-probe.git
cd rpclat-probe
python rpclat.py endpoints.txt --samples 5
```

The command prints one row per endpoint:

```text
endpoint  ok   min ms  median ms  max ms  block     age  errors
local     yes  4.2     5.1       9.8     21849201  3s   0
mainnet   yes  48.3    55.2      70.1    21849201  12s  0
```

Use `--json` when another script should read the result:

```sh
python rpclat.py endpoints.txt --samples 3 --json
```

## Endpoint file

Each line is either a bare URL or a label followed by a URL.

```text
# label url
local http://127.0.0.1:8545
mainnet https://cloudflare-eth.com
```

Blank lines and lines starting with `#` are ignored. Labels are used in the table and in the SQLite history.

## What it measures

For every endpoint the probe:

- sends `eth_blockNumber` once per sample and records the round-trip time in milliseconds;
- reports the minimum, median, and maximum latency;
- reads the latest block timestamp with `eth_getBlockByNumber`;
- prints the block age so a stale node is easy to spot;
- keeps request errors in the `errors` column instead of stopping the run.

## Options

| Option | Default | Purpose |
| --- | --- | --- |
| `--samples` | `5` | number of latency samples per endpoint |
| `--timeout` | `5.0` | request timeout in seconds |
| `--db` | none | write each run to a SQLite database |
| `--json` | off | print JSON instead of a table |

Example with history:

```sh
python rpclat.py endpoints.txt --samples 3 --db probes.sqlite
```

The `probes` table stores the run time, endpoint label, URL, sample count, latency values, block number, block timestamp, and errors.

## Development and tests

The project uses only the Python standard library. Run the tests from the repository root:

```sh
python -m unittest discover -s tests
```

## Limitations

The probe checks only the methods above. It does not compare chain IDs, verify block hashes, or retry failed requests. A slow DNS lookup or a busy local machine can affect the numbers, so compare samples from the same run.
