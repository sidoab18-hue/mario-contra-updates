#!/usr/bin/env python3
"""
build_manifest.py - regenerate manifest.json + releases/<version>.json from the
core repository, inside GitHub Actions.

  * finds the newest core release with an .nes asset (or the newest successful
    `build-rom` artifact when no release exists yet)
  * downloads the ROM, verifies the ROM contract (size / PRG / CHR / mapper)
  * writes the stable channel pointer, the immutable release record and the
    root manifest with sha256 + size + contract data
  * keeps history: existing releases/*.json are never overwritten unless
    --force is passed

Exit codes: 0 written, 2 could not reach the core repo (nothing to sync yet),
1 verification failed (the manifest is NOT written).
"""
import argparse
import datetime as dt
import hashlib
import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile

API = 'https://api.github.com'
CORE = os.environ.get('CORE_REPO', 'sidoab18-hue/mario-contra')
TOKEN = os.environ.get('GITHUB_TOKEN') or ''


def gh(path):
    req = urllib.request.Request(API + path)
    req.add_header('Accept', 'application/vnd.github+json')
    if TOKEN:
        req.add_header('Authorization', 'Bearer ' + TOKEN)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def dl(url, accept=None):
    """Download a release asset or an Actions artifact archive.

    Three things about this endpoint cost a lot of silence:

    * artifact archives answer 415 Unsupported Media Type for BOTH
      "application/octet-stream" and "application/zip" - only "Accept: */*"
      works, and the old code sent octet-stream, so the sync reported
      "nothing to sync" while the core had dozens of good builds;
    * the request answers 302 to signed blob storage. urllib either forwards an
      empty Authorization header (storage answers 400) or re-signs badly (401),
      so the transfer is done with curl, which drops the Authorization header on
      a cross-host redirect by default;
    * the header is handed to curl through a 0600 config file, never on the
      command line, so the token cannot show up in a process listing or a log.
    """
    argv = ['curl', '-sS', '--fail', '-L', '--max-time', '180', '-o', '-']
    if accept:
        argv += ['-H', f'Accept: {accept}']
    cfg = None
    if TOKEN:
        import tempfile
        fd, cfg = tempfile.mkstemp(prefix='gh-hdr-', dir='/tmp')
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w') as fh:
            fh.write(f'header = "Authorization: Bearer {TOKEN}"\n')
        argv += ['-K', cfg]
    argv.append(url)
    try:
        r = subprocess.run(argv, capture_output=True)
    finally:
        if cfg:
            try:
                os.unlink(cfg)
            except OSError:
                pass
    if r.returncode != 0:
        raise RuntimeError(f'curl exit {r.returncode} for {url.split("?")[0]}: '
                           f'{r.stderr.decode()[:200].strip()}')
    return r.stdout


def rom_contract(data):
    if data[:4] != b'NES\x1a':
        return {'ok': False, 'reason': 'bad iNES magic'}
    prg, chr_ = data[4], data[5]
    mapper = (data[6] >> 4) | (data[7] & 0xF0)
    prg_bytes, chr_bytes = prg * 16384, chr_ * 8192
    # NROM-256: 2 x 16 KiB PRG = 32768 B, 1 x 8 KiB CHR = 8192 B, mapper 0.
    ok = (len(data) == 16 + prg_bytes + chr_bytes and mapper == 0
          and prg_bytes == 32768 and chr_bytes == 8192)
    return {
        'ok': ok,
        'bytes': len(data),
        'prg_bytes': prg_bytes,
        'chr_bytes': chr_bytes,
        'mapper': mapper,
        'tiles': '8x8 2bpp',
        'geometry': 'NROM-256',
        'sha256': hashlib.sha256(data).hexdigest(),
        'md5': hashlib.md5(data).hexdigest(),
    }


def find_rom():
    """-> (version, tag, source, rom_bytes)"""
    try:
        rel = gh(f'/repos/{CORE}/releases/latest')
        for a in rel.get('assets', []):
            if a['name'].endswith('.nes'):
                return rel['tag_name'], rel['tag_name'], f"release asset {a['name']}", dl(a['url'])
    except Exception as e:                              # noqa: BLE001
        print(f'no release yet ({type(e).__name__})')
    runs = gh(f'/repos/{CORE}/actions/runs?per_page=30')['workflow_runs']
    for run in runs:
        if run['name'] != 'build-rom' or run['conclusion'] != 'success':
            continue
        for a in gh(f"/repos/{CORE}/actions/runs/{run['id']}/artifacts")['artifacts']:
            if a['name'] != 'mario-contra-rom' or a['expired']:
                continue
            raw = dl(a['archive_download_url'], accept='*/*')
            if raw[:4] == b'NES\x1a':        # some builds publish the bare ROM
                return f"run-{run['id']}", None, \
                    f"workflow run {run['id']} artifact {a['name']}", raw
            z = zipfile.ZipFile(io.BytesIO(raw))
            for n in z.namelist():
                if n.endswith('.nes'):
                    ver = f"run-{run['id']}"
                    return ver, None, f"workflow run {run['id']} artifact {n}", z.read(n)
    raise RuntimeError('no published ROM found in the core repository')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--channel', default='stable')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    try:
        version, tag, source, rom = find_rom()
    except Exception as e:                              # noqa: BLE001
        print(f'NOTHING TO SYNC: {type(e).__name__}: {e}')
        return 2
    contract = rom_contract(rom)
    if not contract['ok']:
        print('ROM contract failed: ' + json.dumps(contract))
        return 1

    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')
    os.makedirs('releases', exist_ok=True)
    os.makedirs('channels', exist_ok=True)
    rel_path = f'releases/{version}.json'
    if os.path.exists(rel_path) and not a.force:
        print(f'{rel_path} already recorded (immutable) - refreshing channel pointers only')
        record = json.load(open(rel_path))
    else:
        record = {
            'product': 'mario-contra',
            'version': version,
            'tag': tag,
            'channel': a.channel,
            'published_at': now,
            'source': source,
            'core_repo': CORE,
            'rom': contract,
            'notes': f'ROM {contract["bytes"]} bytes, PRG {contract["prg_bytes"]} B, '
                     f'CHR {contract["chr_bytes"]} B, mapper {contract["mapper"]}',
        }
        json.dump(record, open(rel_path, 'w'), indent=1)

    json.dump({'channel': a.channel, 'version': version, 'tag': tag,
               'updated_at': now, 'rom_sha256': contract['sha256']},
              open(f'channels/{a.channel}.json', 'w'), indent=1)

    manifest = {
        'schema_version': 1,
        'product': 'mario-contra',
        'generated_at': now,
        'generated_by': 'mario-contra-updates/tools/updates/build_manifest.py',
        'channels': {},
        'current': {'channel': a.channel, 'version': version},
        'rom': contract,
        'artefacts': [],
    }
    for fn in sorted(os.listdir('channels')):
        if fn.endswith('.json'):
            ch = json.load(open(os.path.join('channels', fn)))
            manifest['channels'][ch['channel']] = ch
    for fn in sorted(os.listdir('releases')):
        if fn.endswith('.json'):
            manifest['artefacts'].append(f'releases/{fn}')
    json.dump(manifest, open('manifest.json', 'w'), indent=1)
    print(json.dumps(manifest, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
