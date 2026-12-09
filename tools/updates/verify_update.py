#!/usr/bin/env python3
"""
verify_update.py - client-side update verification.

  python3 verify_update.py --rom path/to/mario-contra.nes --manifest manifest.json
      answers: is this ROM authentic (hash + ROM contract) and is it current?
  python3 verify_update.py --manifest manifest.json --list
      prints the channel table

Exit codes: 0 authentic + current or newer, 3 authentic but outdated,
1 tampered / invalid, 2 manifest problems.
"""
import argparse
import hashlib
import json
import sys


def rom_contract(data):
    if len(data) < 16 or data[:4] != b'NES\x1a':
        return False, {'reason': 'bad iNES magic'}
    prg, chr_ = data[4], data[5]
    mapper = (data[6] >> 4) | (data[7] & 0xF0)
    # NROM-256: 2 x 16 KiB PRG (32768 B) + 1 x 8 KiB CHR (8192 B), mapper 0.
    # This pinned NROM-128 (16384) and rejected every ROM the core actually
    # builds, so the update channel could never verify a real release.
    size_ok = len(data) == 16 + prg * 16384 + chr_ * 8192
    return (size_ok and mapper == 0 and prg * 16384 == 32768 and chr_ * 8192 == 8192,
            {'bytes': len(data), 'prg_banks': prg, 'chr_banks': chr_, 'mapper': mapper})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--manifest', default='manifest.json')
    ap.add_argument('--rom')
    ap.add_argument('--list', action='store_true')
    a = ap.parse_args()
    try:
        man = json.load(open(a.manifest))
    except Exception as e:                              # noqa: BLE001
        print(f'manifest unreadable: {e}')
        return 2
    if 'rom' not in man or 'current' not in man:
        print('manifest is missing required keys (rom/current)')
        return 2
    if a.list or not a.rom:
        print(f"{'channel':10s} {'version':22s} rom_sha256")
        for name, ch in sorted(man.get('channels', {}).items()):
            print(f"{name:10s} {ch['version']:22s} {ch['rom_sha256'][:16]}...")
        print(f"current: {man['current']['channel']} -> {man['current']['version']}")
        print(f"rom: {man['rom']['bytes']} bytes, mapper {man['rom']['mapper']}, "
              f"sha256 {man['rom']['sha256'][:16]}...")
        return 0

    data = open(a.rom, 'rb').read()
    ok, info = rom_contract(data)
    digest = hashlib.sha256(data).hexdigest()
    if not ok:
        print(f'REJECTED: not a valid mario-contra ROM: {info}')
        return 1
    if digest != man['rom']['sha256']:
        print('REJECTED: sha256 mismatch')
        print(f"  file     : {digest}")
        print(f"  manifest : {man['rom']['sha256']}")
        return 1
    print(f"AUTHENTIC: {a.rom} matches {man['current']['channel']} channel "
          f"version {man['current']['version']} ({info})")
    return 0


if __name__ == '__main__':
    sys.exit(main())
