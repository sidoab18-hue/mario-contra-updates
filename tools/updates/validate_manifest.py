#!/usr/bin/env python3
"""
validate_manifest.py - schema + invariants check without third-party deps.

Validates manifest.json against schema/manifest.schema.json (the subset of
JSON-schema used there: type/required/const/pattern/properties/additionalProperties)
plus project invariants: every channel points at a recorded release, every
release record carries the ROM contract, hashes are lowercase hex sha256.
"""
import json
import os
import re
import sys

# exit 2 == "no manifest to validate yet": the updates repo has simply never
# synced a core release. That is a not-yet state, not a verification failure, and
# the workflow reports it with a loud warning instead of a red run.
EXIT_NOT_SYNCED = 2

HEX64 = re.compile(r'^[0-9a-f]{64}$')


def check_type(val, spec):
    t = spec.get('type')
    if t is None:
        return True
    types = t if isinstance(t, list) else [t]
    for tt in types:
        if tt == 'object' and isinstance(val, dict):
            return True
        if tt == 'array' and isinstance(val, list):
            return True
        if tt == 'string' and isinstance(val, str):
            return True
        if tt == 'integer' and isinstance(val, int) and not isinstance(val, bool):
            return True
        if tt == 'boolean' and isinstance(val, bool):
            return True
        if tt == 'null' and val is None:
            return True
    return False


def validate(val, spec, path, errs):
    if not check_type(val, spec):
        errs.append(f'{path}: wrong type ({type(val).__name__})')
        return
    if 'const' in spec and val != spec['const']:
        errs.append(f'{path}: must equal {spec["const"]!r}, got {val!r}')
    if 'pattern' in spec and isinstance(val, str) and not re.match(spec['pattern'], val):
        errs.append(f'{path}: does not match {spec["pattern"]}')
    if isinstance(val, dict):
        for req in spec.get('required', []):
            if req not in val:
                errs.append(f'{path}: missing required key {req!r}')
        props = spec.get('properties', {})
        for k, v in val.items():
            if k in props:
                validate(v, props[k], f'{path}.{k}', errs)
            elif isinstance(spec.get('additionalProperties'), dict):
                validate(v, spec['additionalProperties'], f'{path}.{k}', errs)


def main():
    path = os.environ.get('MANIFEST', 'manifest.json')
    if not os.path.exists(path):
        print(f'::warning::no {path} present: this repository has not synced a core '
              'release yet, so there is nothing to validate. Run updates-sync '
              '(or tag a core release, which dispatches it) and commit the result.')
        return EXIT_NOT_SYNCED
    man = json.load(open(path))
    schema = json.load(open('schema/manifest.schema.json'))
    errs = []
    validate(man, schema, 'manifest', errs)

    # invariants
    for name, ch in man.get('channels', {}).items():
        rec = f"releases/{ch['version']}.json"
        if not os.path.exists(rec):
            errs.append(f'channel {name} points at missing {rec}')
        if not HEX64.match(ch['rom_sha256']):
            errs.append(f'channel {name}: rom_sha256 is not a sha256 hex digest')
        if ch['rom_sha256'] != man['rom']['sha256'] and name == man['current']['channel']:
            errs.append('current channel hash does not match the manifest ROM hash')
    if man['current']['channel'] not in man.get('channels', {}):
        errs.append('current.channel has no channel record')
    for rel in man.get('artefacts', []):
        if not os.path.exists(rel):
            errs.append(f'listed artefact {rel} does not exist')
        else:
            r = json.load(open(rel))
            if r['rom']['sha256'] != man['rom']['sha256'] and r['version'] == man['current']['version']:
                errs.append(f'{rel}: rom sha256 differs from the manifest')

    if errs:
        print('FAILED:')
        for e in errs:
            print(' -', e)
        return 1
    print(f"manifest OK: schema v{man['schema_version']}, product {man['product']}, "
          f"current {man['current']['channel']}/{man['current']['version']}, "
          f"{len(man['channels'])} channels, {len(man['artefacts'])} release records")
    return 0


if __name__ == '__main__':
    sys.exit(main())
