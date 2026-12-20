"""Stage and verify public 0.7.56 DCP assets. Does not upload or publish."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile
from prepare_hardware_public_release import read, save, sha, zip_members, progress

ROOT = Path(__file__).resolve().parents[1]
VERSION, PREVIOUS = '0.7.56', '0.7.51'
OUT = ROOT / 'work/output/release-0.7.56-dcp'
READY = OUT / 'publish'
LOCAL = ROOT / 'work/output/dcp-0.7.56-diagnostic'
EXE = '6cb6959f4492aab140d70e28af2757cfda57bf0a3c9513e63abc8056fce445a4'
IDS = [{'platform': 'Dreamcast', 'kind': 'project', 'id': 'seireiki-rayblade'}]
PACKAGES = [('original', f'Rayblade-English-v{VERSION}.dcp'),
            (PREVIOUS, f'Rayblade-English-v{PREVIOUS}-to-v{VERSION}-upgrade.dcp')]
HARDWARE = 'The project owner confirmed the 0.7.56 ranged attack fix on Dreamcast. Individual test cases were not itemized.'
LIMITS = ['Stage 9 CG issue #5, Chapter 6 save label overlap and one unidentified room tag.',
          '503 held story rows, independent proofreading, full routes and extended sessions remain open.']
REPO = 'retro-trans/Seireiki-Rayblade'
TARGET = '6879490c8da3ebfdef3595861971b65d2672d5070900c7a3bb8ff3b8f2baf1fd'


def sources():
    return {'original': ROOT / 'Seireiki Rayblade (Japan).cue',
            PREVIOUS: ROOT / 'work/output/release-0.7.51-dcp/roundtrip-original/disc.gdi'}


def public_manifest():
    published = read(OUT / 'previous-public-release.json')
    assert published['tagName'] == 'v'+PREVIOUS and not published['isDraft'] and not published['isPrerelease']
    path = OUT / 'previous-public/DCP-AUTOMATIC.json'
    remote = next(a for a in published['assets'] if a['name'] == path.name)
    assert remote['digest'] == 'sha256:'+sha(path)
    manifest = read(path)
    assert manifest['version'] == PREVIOUS
    issued = OUT / 'previous-public/Rayblade-English-v0.7.51.dcp'
    record = next(r for r in manifest['patches'] if r['metadata']['source_version'] == 'original')
    assert sha(issued) == record['sha256']
    assert next(a['digest'] for a in published['assets'] if a['name'] == issued.name) == 'sha256:'+sha(issued)
    assert published['targetCommitish'] == manifest['source_commit']
    return manifest


def track_identity(descriptor):
    from retro_trans.dcp_automatic import descriptor_tracks
    return [dict(bytes=p.stat().st_size, sha256=sha(p)) for p in descriptor_tracks(descriptor)]


def build():
    from retro_trans import dcp
    manifest = public_manifest()
    trees = {}
    for version, source in sources().items():
        print('Inspecting actual input: '+version, flush=True)
        trees[version] = dcp.inspect_disc(source, OUT/('inspect-'+version), progress=progress)
        save(OUT/('tree-'+version+'.json'), trees[version])
    old_meta = manifest['patches'][0]['metadata']
    assert dcp.tree_hash(trees[PREVIOUS]['files']) == old_meta['target_tree_sha256']
    assert trees[PREVIOUS]['bootsector_invariant_sha256'] == old_meta['bootsector_invariant_sha256']
    assert dcp.tree_hash(trees['original']['files']) == old_meta['source_tree_sha256']
    assert track_identity(sources()['original']) == manifest['patches'][0]['source_tracks']
    target = dcp.inspect_disc(LOCAL/'roundtrip-original/disc.gdi', OUT/'inspect-target', progress=progress)
    save(OUT/'target-tree.json', target)
    package()


def package():
    """Resume packaging from completed inspections without re-extracting discs."""
    from retro_trans import dcp
    manifest = public_manifest()
    trees = {version: read(OUT/('tree-'+version+'.json')) for version in sources()}
    target = read(OUT/'target-tree.json')
    local_target = read(LOCAL/'target-tree.json')
    # Rebuilt IP.BIN contains a new track table; compare game files and the
    # invariant boot code, as the DCP applier does, rather than raw IP.BIN.
    assert dcp.tree_hash(target['files']) == dcp.tree_hash(local_target['files'])
    assert target['bootsector_invariant_sha256'] == local_target['bootsector_invariant_sha256']
    old_meta = manifest['patches'][0]['metadata']
    assert dcp.tree_hash(trees[PREVIOUS]['files']) == old_meta['target_tree_sha256']
    assert dcp.tree_hash(trees['original']['files']) == old_meta['source_tree_sha256']
    assert trees[PREVIOUS]['bootsector_invariant_sha256'] == old_meta['bootsector_invariant_sha256']
    assert track_identity(sources()['original']) == manifest['patches'][0]['source_tracks']
    for version, disc in [(PREVIOUS, sources()[PREVIOUS]), (VERSION, LOCAL/'roundtrip-original/disc.gdi')]:
        expected = read(disc.parent/'DCP-VALIDATION.json')['output_files']
        for name, identity in expected.items():
            file = disc.parent/name
            assert file.stat().st_size == identity['bytes'] and sha(file) == identity['sha256']
    assert dcp.tree_hash(target['files']) == TARGET
    READY.mkdir()
    assert target['files']['1ST_READ.BIN']['sha256'] == EXE
    proof = read(ROOT/'work/output/0.7.56/attack-clip-native-test.json')
    assert proof['executable_sha256'] == EXE
    assert len(target['files']) == 141
    assert {n for n in target['files'] if target['files'][n] != trees[PREVIOUS]['files'][n]} == {'1ST_READ.BIN'}
    records = []
    for version, name in PACKAGES:
        patch = READY/name
        if version == 'original':
            local = LOCAL/'Rayblade-English-v0.7.56-CLIP-BOUNDS-DIAGNOSTIC.dcp'
            assert sha(local) == read(LOCAL/'package-validation.json')['sha256'] == read(ROOT/'docs/attack-clip-bounds.json')['DCP']['sha256']
            shutil.copy2(local, patch)
        else:
            dcp.run('build', dict(source=trees[version]['gdi'], target=target['gdi'], output=str(patch)), OUT/'build-upgrade', progress=progress)
        before = zip_members(patch)
        metadata = dict(retro_trans_dcp=1, game_id='seireiki-rayblade', game_name='Seireiki Rayblade',
            disc=1, source_version=version, target_version=VERSION, version=VERSION,
            source_tree_sha256=dcp.tree_hash(trees[version]['files']), target_tree_sha256=dcp.tree_hash(target['files']),
            bootsector_invariant_sha256=target['bootsector_invariant_sha256'], game_files=140,
            engine='Universal Dreamcast Patcher 2.1.8', upstream_commit=dcp.UPSTREAM,
            font='Original Skies Native 1x only', diagnostic=False, public_release=True, package_ids=IDS,
            hardware_result=HARDWARE,
            known_issues=LIMITS)
        with zipfile.ZipFile(patch, 'a') as z:
            z.comment = json.dumps(metadata, separators=(',', ':')).encode()
            assert z.testzip() is None
            if version == 'original': assert z.read('bootsector/IP.BIN')[0x3d:0x3e] == b'1'
        assert zip_members(patch) == before
        assert dcp.inspect_patch(patch)['metadata'] == metadata
        records.append(dict(patch=name, bytes=patch.stat().st_size, sha256=sha(patch), edition='jp-disc1',
                            metadata=metadata, source_tracks=track_identity(sources()[version])))
    save(OUT/'packages.json', records)


def automatic(live=False):
    """Exercise Automatic using the verified cache before release and a fresh download after."""
    from retro_trans import catalog, dcp_automatic
    from retro_trans.game_library import validate_registration
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    manifest_path = READY/'DCP-AUTOMATIC.json'
    phase = 'live' if live else 'staged'
    cache = OUT/('cache-' + phase)
    catalog_data = catalog.refresh_catalog(cache=cache)
    if live:
        manifest = read(manifest_path)
        assert manifest['source_commit'] == commit
        current = next(r for r in catalog_data.data['dcp_releases']
                       if r['repo'] == REPO and r['tag'] == 'v'+VERSION)
        assert current['manifest_sha256'] == sha(manifest_path) and current['manifest'] == manifest
    else:
        manifest = dict(schema_version=1, format='DCP', game_id='seireiki-rayblade',
                        game_name='Seireiki Rayblade', platform='Dreamcast', language='en',
                        version=VERSION, minimum_app_version='0.5.20', source_commit=commit,
                        package_ids=IDS, patches=read(OUT/'packages.json'))
        dcp_automatic.validate_manifest(manifest)
        validate_registration(manifest, REPO)
        save(manifest_path, manifest)
        prefix = f'https://github.com/{REPO}/releases/download/v{VERSION}/'
        assets = {}
        (cache/'dcp').mkdir(exist_ok=True)
        for row in manifest['patches']:
            name = row['patch']
            assert sha(READY/name) == row['sha256']
            shutil.copyfile(READY/name, cache/'dcp'/(row['sha256'] + '.download'))
            assets[name] = prefix + name
        data = catalog_data.data
        data['dcp_releases'].append(dict(repo=REPO, tag='v'+VERSION, manifest=manifest,
            manifest_sha256=sha(manifest_path), assets=assets, prerelease=False))
        catalog_data = catalog.Catalog(data)
    expected = read(LOCAL/'roundtrip-original/DCP-VALIDATION.json')
    routes = []
    for version, name in PACKAGES:
        source = sources()[version]
        row = next(r for r in manifest['patches'] if r['patch'] == name)
        found = [s for s in catalog.recognize(source, catalog_data) if s.version == version]
        assert len(found) == 1
        plan = catalog_data.plan(found[0])
        assert plan.version == VERSION and plan.edges[0].name == name
        print('Automatic', phase, version, name, flush=True)
        with tempfile.TemporaryDirectory(prefix='rayblade-0756-') as tmp:
            proof = catalog.apply_plan(source, Path(tmp)/'output', plan, catalog_data,
                                       cache=cache, progress=progress)
            save(OUT/f'{phase}-{version}.json', proof)
            assert proof['release_metadata_verified'] and proof['audio_tracks_preserved']
            assert proof['verified_game_tree_sha256'] == TARGET
            assert proof['bootsector_invariant_sha256'] == expected['bootsector_invariant_sha256']
            assert proof['output_files'] == expected['output_files'], 'GDI/track size or checksum mismatch'
        assert track_identity(source) == row['source_tracks']
        routes.append(dict(source_version=version, input=source.suffix, patch=name,
                           patch_sha256=row['sha256'], target_tree_sha256=TARGET,
                           bootsector_invariant_sha256=proof['bootsector_invariant_sha256'],
                           all_game_files_verified=140, audio_tracks_preserved=True,
                           output_files_match=True, source_preserved=True))
    save(OUT/f'{phase}-validation.json', dict(version=VERSION, source_commit=commit,
         executable_sha256=EXE, format='DCP', client='Retro Trans Tools 0.5.28 Windows',
         automatic=phase, routes=routes, output_files=expected['output_files'],
         native_checks='docs/attack-clip-bounds.json', hardware_status=HARDWARE, limits=LIMITS))
    print('Automatic passed both routes', phase, flush=True)


def seal():
    verification = read(OUT/'staged-validation.json')
    manifest = read(READY/'DCP-AUTOMATIC.json')
    assert verification['source_commit'] == manifest['source_commit']
    assert [(r['source_version'], r['patch']) for r in verification['routes']] == PACKAGES
    save(READY/'VALIDATION.json', verification)
    notes = f'RELEASE-NOTES-v{VERSION}.md'
    readme = f'README-v{VERSION}.txt'
    shutil.copyfile(ROOT/'THIRD_PARTY_NOTICES.txt', READY/'THIRD_PARTY_NOTICES.txt')
    shutil.copyfile(ROOT/f'docs/releases/v{VERSION}.md', READY/notes)
    (READY/readme).write_text(f"""Seireiki Rayblade English v{VERSION} for Dreamcast T-42201M

This update restores long-range battle animations on Dreamcast hardware.
Refresh the catalog in Retro Trans Tools and select Automatic, then Latest.
https://github.com/retro-trans/retro-trans-tools/releases/latest

For manual installation, open DCP and use the patch matching your input.
Original Japanese CUE/BIN  {PACKAGES[0][1]}
Public v{PREVIOUS} GDI         {PACKAGES[1][1]}

Leave verification on. Select GDI and a new output folder. Keep all five
tracks beside disc.gdi. Cold boot and load a VMU save. See {notes}
for testing, remaining issues and credits. Feedback is welcome on Discord.
https://discord.gg/nZBZfTDfCP

Free unofficial fan patch. Supply your own game. Do not sell or paywall it.
""", encoding='utf-8')
    for _, name in PACKAGES:
        row = next(r for r in manifest['patches'] if r['patch'] == name)
        assert sha(READY/name) == row['sha256']
        bundle = READY/(name.removesuffix('.dcp')+'-DCP.zip')
        members = [name, readme, 'THIRD_PARTY_NOTICES.txt', notes]
        with zipfile.ZipFile(bundle, 'x', compression=zipfile.ZIP_DEFLATED) as z:
            for item in members:
                z.write(READY/item, item)
        assert zip_members(bundle) == {item: sha(READY/item) for item in members}
    assets = sorted(READY.iterdir())
    assert len(assets) == 9 and all(p.suffix in {'.dcp','.json','.txt','.zip','.md'} for p in assets)
    (READY/'SHA256SUMS.txt').write_text(''.join(sha(p)+'  '+p.name+'\n' for p in assets), encoding='utf-8')
    save(OUT/'sealed-validation.json', dict(version=VERSION, source_commit=manifest['source_commit'],
         assets=[dict(name=p.name, bytes=p.stat().st_size, sha256=sha(p)) for p in sorted(READY.iterdir())]))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rtt', type=Path, required=True)
    parser.add_argument('--phase', choices=('build', 'package', 'verify', 'seal', 'live'), required=True)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, str(args.rtt.resolve()))
    if args.write:
        {'build':build, 'package':package, 'verify':automatic,
         'seal':seal, 'live':lambda: automatic(True)}[args.phase]()
    else:
        print('Dry run', args.phase, READY)
