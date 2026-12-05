# Reproducing the exposure counts

Two measurements are used in the proposal. Both are pinned to a block height
(`H`) and published with the height, so a later reader can re-run or falsify
them.

## 1. Structural exposure: P2PK and P2TR

**Dataset.** The UTXO set of a fully validated node at height `H`. A pruned
node's `chainstate` is enough; a read-only copy is safer.

**Tool.** `bitcoin-utxo-dump` (Go):
https://github.com/in3rsha/bitcoin-utxo-dump

```bash
git clone https://github.com/in3rsha/bitcoin-utxo-dump
cd bitcoin-utxo-dump
go build

# -p2pkaddresses is optional; classification is done again from the script hex
./bitcoin-utxo-dump \
  -datadir=/data/bitcoin \
  -f count,txid,vout,amount,type,script \
  -o utxo_H.csv
```

**Classification.** `classify_utxos.py` re-parses the scriptPubKey and does not
trust the dump's `type` column:

```bash
python3 classify_utxos.py utxo_H.csv
# type            utxos                 BTC
# p2pk              ...
# p2tr              ...
# ...
# structural exposure (P2PK + P2TR): ... BTC
```

Script patterns (hex):

| Type | Pattern |
|---|---|
| P2PK | `21 <33-byte pubkey> ac` (compressed) or `41 <65-byte pubkey> ac` (uncompressed) |
| P2TR | `51 20 <32-byte x-only key>` |
| P2PKH | `76 a9 14 <20-byte hash> 88 ac` |
| P2SH | `a9 14 <20-byte hash> 87` |
| P2WPKH | `00 14 <20-byte hash>` |
| P2WSH | `00 20 <32-byte hash>` |

Run `python3 classify_utxos.py --selftest` first. It has 9 vectors and fails
closed if a pattern changes.

**What this does not give you.** It does not identify reused addresses. A P2PKH
output looks identical whether its key was ever revealed or not; the history is
outside the UTXO set. That is the next measurement.

## 2. Operational exposure: addresses ever spent from

**Definition.** `S` = the set of addresses that have ever appeared in a
transaction input. Exposure = the sum of current UTXO value whose address is in
`S`. This is an upper bound on "public key is on-chain": an address can have
both spent and unspent outputs, and a spend from one output reveals the key for
the whole address.

**Dataset.** Google BigQuery public dataset
`bigquery-public-data.crypto_bitcoin` (partitioned by block date; pin the month
and state it). Alternative: a BlockSci or `bitcoin-etl` full-chain import.

```sql
-- Pin the snapshot: replace the date with the last block you want included.
CREATE TEMP TABLE spent AS
SELECT DISTINCT a AS addr
FROM `bigquery-public-data.crypto_bitcoin.inputs`,
     UNNEST(addresses) AS a
WHERE a IS NOT NULL
  AND block_timestamp < TIMESTAMP '2026-12-01';

SELECT COUNT(*) AS exposed_utxos,
       SUM(o.value) AS exposed_satoshis
FROM `bigquery-public-data.crypto_bitcoin.outputs` o
JOIN spent s
  ON s.addr = o.addresses[SAFE_OFFSET(0)]
WHERE o.block_timestamp < TIMESTAMP '2026-12-01'
  AND NOT o.is_spent;
```

Cost note: the public dataset is large; a `LIMIT`/date filter still scans the
selected partitions. Run it once at a stated date and publish the bytes-scanned
and the query job id.

## 3. The P2PK subset

`classify_utxos.py` already sums all P2PK outputs. To split out the earliest
coins, join the P2PK outpoints to their block heights:

```sql
SELECT COUNT(*) AS p2pk_utxos, SUM(o.value) AS sats
FROM `bigquery-public-data.crypto_bitcoin.outputs` o
WHERE o.block_timestamp < TIMESTAMP '2011-01-01'
  AND o.type = 'pubkey';   -- BigQuery's type name for P2PK; verify on your snapshot
```

The ~1.1M BTC Patoshi figure is an attribution, not a script-type count: it
comes from the extraNonce pattern in Lerner (2013), so it should be quoted as an
estimate with that source, not recomputed from the UTXO set.

## 4. Reporting template

```
height: <H>
utxo_dump_sha256: <sha256 of utxo_H.csv>
p2pk_btc: <...>   p2pk_utxos: <...>
p2tr_btc: <...>   p2tr_utxos: <...>
reuse_btc: <...>  reuse_utxos: <...>  (query job id: <...>)
total_btc: <...>  percent_of_supply: <...>
```
