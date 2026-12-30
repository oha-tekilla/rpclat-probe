# Endpoint file notes

`rpclat` reads one endpoint per line.

- Blank lines and lines starting with `#` are ignored.
- `label url` names an endpoint for output and database rows.
- A bare URL uses the URL as its label.
- Only `http://` and `https://` URLs are accepted.

Example:

```text
local http://127.0.0.1:8545
mainnet https://cloudflare-eth.com
```
