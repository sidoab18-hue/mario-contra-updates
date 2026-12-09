#!/usr/bin/env python3
"""smoke_test_fetch.py - exercise find_rom() for real, inside CI, so a silent
'NOTHING TO SYNC' can never again be mistaken for 'the core has no build'.

Runs with the same GITHUB_TOKEN and CORE_REPO the sync uses.
"""
import io
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_manifest as bm  # noqa: E402


def main():
    print(f'core repo: {bm.CORE}')
    print(f'token present: {bool(bm.TOKEN)}')
    try:
        rel = bm.gh(f'/repos/{bm.CORE}/releases/latest')
        print(f'latest release: {rel.get("tag_name")} '
              f'({len(rel.get("assets", []))} assets)')
    except Exception as e:                              # noqa: BLE001
        print(f'latest release lookup: {type(e).__name__}: {e}')

    runs = bm.gh(f'/repos/{bm.CORE}/actions/runs?per_page=30')['workflow_runs']
    cand = [r for r in runs if r['name'] == 'build-rom' and r['conclusion'] == 'success']
    print(f'successful build-rom runs visible: {len(cand)}')
    for r in cand[:3]:
        arts = bm.gh(f"/repos/{bm.CORE}/actions/runs/{r['id']}/artifacts")['artifacts']
        print(f"  run {r['id']}: " + ', '.join(
            f"{a['name']}({a['size_in_bytes']}B,expired={a['expired']})" for a in arts))

    if not cand:
        print('SMOKE FAIL: no successful build-rom run is visible to this token')
        return 1

    # fetch the archive exactly the way find_rom does
    run = cand[0]
    arts = [a for a in bm.gh(f"/repos/{bm.CORE}/actions/runs/{run['id']}/artifacts")['artifacts']
            if not a['expired']]
    if not arts:
        print('SMOKE FAIL: the run has no unexpired artifacts')
        return 1
    raw = bm.dl(arts[0]['archive_download_url'], accept='application/zip')
    print(f'downloaded {len(raw)} bytes, magic={raw[:4]!r}')
    if raw[:2] == b'PK':
        z = zipfile.ZipFile(io.BytesIO(raw))
        print('zip entries: ' + ', '.join(z.namelist()[:8]))
    elif raw[:4] == b'NES\x1a':
        print('bare ROM archive')
    else:
        print('SMOKE FAIL: unexpected payload')
        return 1

    ver, tag, src, rom = bm.find_rom()
    print(f'find_rom -> version={ver} source={src} bytes={len(rom)}')
    contract = bm.rom_contract(rom)
    print('contract: ' + str(contract))
    if not contract['ok']:
        print('SMOKE FAIL: the core ROM does not satisfy the contract')
        return 1
    print('SMOKE OK: the core ROM is reachable, downloadable and valid')
    return 0


if __name__ == '__main__':
    sys.exit(main())
