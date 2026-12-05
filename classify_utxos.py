#!/usr/bin/env python3
"""Classify Bitcoin UTXO script types and sum exposed supply.

Input: CSV produced by
  bitcoin-utxo-dump -f count,txid,vout,amount,type,script -o utxo_H.csv
(columns may be in any order; 'amount' is BTC in bitcoin-utxo-dump, but this
script accepts satoshis too -- see --unit.)

The classifier is intentionally independent of the dump's 'type' column: it
parses the scriptPubKey hex, so a dump with a broken/missing classifier still
works. Run `python3 classify_utxos.py --selftest` first.

Exposure buckets:
  p2pk        : raw public key in the output script (structural)
  p2tr        : witness v1, 32-byte x-only key (structural; key path)
  p2pkh/p2sh/p2wpkh/p2wsh : hash-based; only "exposed" after a spend from the
                same address, which needs the full-chain join in query.md
"""
import argparse
import csv
import sys

P2PK_33 = "21"          # push 33 bytes
P2PK_65 = "41"          # push 65 bytes
CHECKSIG = "ac"


def classify(script_hex: str) -> str:
    s = (script_hex or "").strip().lower()
    n = len(s)
    if n == 0:
        return "empty"
    # P2PK: <push pubkey> OP_CHECKSIG
    if n == 2 + 66 + 2 and s.startswith(P2PK_33) and s.endswith(CHECKSIG):
        return "p2pk"
    if n == 2 + 130 + 2 and s.startswith(P2PK_65) and s.endswith(CHECKSIG):
        return "p2pk"
    # P2TR: OP_1 OP_PUSH32 <32 bytes>
    if s.startswith("5120") and n == 68:
        return "p2tr"
    # P2PKH: OP_DUP OP_HASH160 OP_PUSH20 <20> OP_EQUALVERIFY OP_CHECKSIG
    if s.startswith("76a914") and s.endswith("88ac") and n == 50:
        return "p2pkh"
    # P2SH: OP_HASH160 OP_PUSH20 <20> OP_EQUAL
    if s.startswith("a914") and s.endswith("87") and n == 46:
        return "p2sh"
    # P2WPKH: OP_0 OP_PUSH20 <20>
    if s.startswith("0014") and n == 44:
        return "p2wpkh"
    # P2WSH: OP_0 OP_PUSH32 <32>
    if s.startswith("0020") and n == 68:
        return "p2wsh"
    # bare multisig / other standard-ish patterns
    if s.startswith(("51", "52", "53", "54", "55", "56", "57", "58", "59", "5a", "5b", "5c", "5d", "5e", "5f", "60")) and s.endswith("ae"):
        return "multisig"
    if s.startswith("6a"):
        return "op_return"
    return "other"


SELF_TESTS = {
    # compressed P2PK (Satoshi block 9 style is 65-byte; this is a synthetic 33)
    "21" + "02" * 33 + "ac": "p2pk",
    "41" + "04" * 65 + "ac": "p2pk",
    "5120" + "11" * 32: "p2tr",
    "76a914" + "22" * 20 + "88ac": "p2pkh",
    "a914" + "33" * 20 + "87": "p2sh",
    "0014" + "44" * 20: "p2wpkh",
    "0020" + "55" * 32: "p2wsh",
    "6a" + "00": "op_return",
    "51ae": "multisig",
}


def selftest() -> int:
    bad = 0
    for script, want in SELF_TESTS.items():
        got = classify(script)
        if got != want:
            bad += 1
            print(f"FAIL {want}: got {got} for {script[:20]}...")
    if bad == 0:
        print(f"selftest OK ({len(SELF_TESTS)} vectors)")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--unit", choices=["btc", "sats"], default="btc")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.csv:
        ap.error("CSV path required (or --selftest)")

    totals = {}
    counts = {}
    with open(args.csv, newline="") as f:
        r = csv.DictReader(f)
        cols = {c.lower(): c for c in (r.fieldnames or [])}
        if "script" not in cols or "amount" not in cols:
            print("CSV needs 'script' and 'amount' columns", file=sys.stderr)
            return 2
        for row in r:
            t = classify(row[cols["script"]])
            try:
                amt = float(row[cols["amount"]])
            except (TypeError, ValueError):
                continue
            if args.unit == "sats":
                amt /= 1e8
            totals[t] = totals.get(t, 0.0) + amt
            counts[t] = counts.get(t, 0) + 1

    exposed = sum(totals.get(k, 0.0) for k in ("p2pk", "p2tr"))
    print(f"{'type':<10}{'utxos':>14}{'BTC':>20}")
    for k in sorted(totals):
        print(f"{k:<10}{counts[k]:>14}{totals[k]:>20.8f}")
    print(f"\nstructural exposure (P2PK + P2TR): {exposed:.8f} BTC")
    print("reuse exposure requires the full-chain join in query.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
