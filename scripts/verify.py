#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path
import py_compile
import re

from _common import PatchKitError, load_manifest, load_profile


def verify_self(repo_root: Path) -> None:
    required = [
        repo_root / 'README.md',
        repo_root / 'README.ru.md',
        repo_root / 'profiles/minimal.yaml',
        repo_root / 'scripts/apply.py',
        repo_root / 'scripts/migrate_profile_config.py',
        repo_root / 'scripts/install_operator_policy.py',
        repo_root / 'scripts/pin_runtime_dependencies.py',
        repo_root / 'scripts/doctor.py',
        repo_root / 'templates/office-operator-policy.md',
        repo_root / 'docs/en/profile-source-of-truth.md',
        repo_root / 'docs/ru/profile-source-of-truth.md',
    ]
    missing = [str(path.relative_to(repo_root)) for path in required if not path.exists()]
    if missing:
        raise PatchKitError(f'Missing required files: {", ".join(missing)}')

    manifests = sorted((repo_root / 'manifests').glob('*.yaml'))
    profiles = sorted((repo_root / 'profiles').glob('*.yaml'))
    if not manifests:
        raise PatchKitError('No manifests found')
    if not profiles:
        raise PatchKitError('No profiles found')
    manifest_contexts = {manifest: load_manifest(manifest) for manifest in manifests}
    for profile in profiles:
        selected = load_profile(profile)
        match = re.match(r'^(v\d{4}\.\d+\.\d+(?:\.\d+)?)-', profile.stem)
        if match is None:
            continue
        manifest_path = repo_root / 'manifests' / f'upstream-{match.group(1)}.yaml'
        context = manifest_contexts.get(manifest_path)
        if context is None:
            raise PatchKitError(f'Missing manifest for release profile: {profile.name}')
        seen: set[str] = set()
        for patch_id in selected:
            patch = context.patch_map.get(patch_id)
            if patch is None:
                raise PatchKitError(f'Unknown patch {patch_id!r} in profile {profile.name}')
            missing = [dep for dep in patch.get('depends_on', []) if dep not in seen]
            if missing:
                raise PatchKitError(
                    f'Profile {profile.name} selects {patch_id!r} before dependencies: '
                    f'{", ".join(missing)}'
                )
            seen.add(patch_id)

    for script in (repo_root / 'scripts').glob('*.py'):
        py_compile.compile(str(script), doraise=True)


def main() -> int:
    parser = argparse.ArgumentParser(description='Verify PatchKit scaffold or a target workflow setup.')
    parser.add_argument('--self-check', action='store_true', help='Validate the PatchKit repository itself')
    args = parser.parse_args()

    try:
        repo_root = Path(__file__).resolve().parent.parent
        if args.self_check:
            verify_self(repo_root)
            print('Self-check passed.')
            return 0
        raise PatchKitError('No verification mode selected. Try --self-check.')
    except Exception as exc:
        print(f'ERROR: {exc}')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
