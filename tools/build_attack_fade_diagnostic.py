"""0.7.52: color-tag the shared fade, preserving alpha, priority and geometry.

Local diagnostic only. A red attack rectangle identifies this fade path;
an unchanged black rectangle does not identify its source. Not a repair.
"""
import argparse
import hashlib
import json
import struct
import sys
import zipfile
from pathlib import Path

from audit_attack_draw_state import ROOT, fresh, run, value, bits, audit

VERSION, PRIOR = '0.7.52', '0.7.51'
SOURCE_SHA = '8f9a660cc3f586df2c3b34a5989acaa35d69e43118537852521a27399a4a75e1'
OFFSET = 0x20510
README = '''Rayblade English 0.7.52 - FADE COLOR DIAGNOSTIC (not a fix)

Apply the DCP to the ORIGINAL JAPANESE disc using Retro Trans Tools.
Cold boot the resulting disc. Use a normal VMU save, not an emulator save state.
All 0.7.51 UI and hardware fixes remain. Only one instruction (two bytes)
changes: the shared screen fade receives a red tint. Its alpha, priority,
geometry, lifetime and all attack data remain unchanged.

Repeat the hardware recording: Clovis / Wired Break Arm and Ai / Zein Rifle,
including the enemy counters, with Cut-In ALL.
1. Record a normal fade becoming red as a diagnostic control.
2. Does the attack-phase black rectangle turn red, stay black, or change partly?
3. Do portraits, damage, attack completion and return to the map still work?
4. Also check New Game and mission dialogue for regression.

RED rectangle: the shared fade contributes to the covered region; capture
whether any animation is visible. This does not prove the eventual repair.
BLACK rectangle with a red normal-fade control: this tag has not identified
the rectangle. Investigate other overlays, clipping, textures and scene drawing.
NO red control: first verify that the diagnostic image was actually booted.
Mixed results: send the full transition, attack, counter and return-to-map clip.

Red-tinted normal fades are intentional. Restore 0.7.51 after testing.
No hardware or live attack pass is claimed. No GitHub release was published.
'''


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2)+'\n', encoding='utf-8')


def compose():
    old = (ROOT/f'work/output/{PRIOR}/1ST_READ.BIN').read_bytes()
    assert sha(old) == SOURCE_SHA and old[OFFSET:OFFSET+2] == bytes.fromhex('0261')
    exe = bytearray(old)
    # MOV.L @R0,R1 -> MOV #-1,R1 before the existing red mask/shift.
    # Global source color is untouched, including its black-priority branch.
    exe[OFFSET:OFFSET+2] = bytes.fromhex('ffe1')
    assert [i for i,(a,b) in enumerate(zip(old,exe)) if a != b] == [OFFSET,OFFSET+1]
    return old, bytes(exe)


def check(old, exe):
    ram = (ROOT/'work/source/issue-1/animated-split-0722.ram').read_bytes()
    cases, steps = [], 0
    for enabled in (0,2):
        for amount in (0,4096,8192,16383):
            for color in (0xff000000,0x80000000,0xffffffff,0xff124080):
                results = []
                for image in (old,exe):
                    c = fresh(image,ram)
                    for address,data,size in ((0x8c16ed5a,enabled,1),(0x8c169d1c,amount,2),
                                              (0x8c169d20,color,4),(0x8c169d10,0,1)):
                        c.write(address,data,size)
                    steps += run(c,0x8c03038a,100000)
                    assert c.read(0x8c169d20,4) == color
                    results.append(c.packets)
                before,after = results
                assert len(before) == len(after) == (5 if enabled and amount else 0)
                red = int(value(bits(255 * value(bits(amount / 16383.)))))
                for i,(a,b) in enumerate(zip(before,after)):
                    expected = bytearray(a)
                    if i: expected[26] = red
                    # Undefined header tail can retain a different prior vertex.
                    used = 32 if i else 12
                    assert b[:used] == expected[:used], (enabled,amount,hex(color),i)
                cases.append(dict(enabled=enabled,amount=amount,color=hex(color),packets=len(after)))
    return dict(version=VERSION,executable_sha256=sha(exe),cases=cases,instructions=steps,
                result='Only emitted red channel changes; alpha, depth, XY, commands, state and ABI retained.',
                limits=['Historical emulator SDK state fixture; no GPU rendering, live attack or hardware pass.'])


def build():
    from build_native_font_mode_disc import plan
    from build_movie_test_disc import write_plan
    old,exe = compose()
    proof = check(old,exe)
    baseline_audit = audit()
    base = ROOT/f'work/output/{PRIOR}'
    mode = read(base/'font-mode-details.json')
    mode.update(version=VERSION,source_build=PRIOR,executable_sha256=sha(exe))
    archive = (base/'WIN00.AFS').read_bytes()
    p,_ = plan(compose_fn=lambda:(exe,archive,b'',{},mode),prior=PRIOR,version=VERSION)
    assert [n for n in p[3] if p[3][n] != p[2][n]] == ['1ST_READ.BIN']
    p[7].update(kind='Shared fade red-channel diagnostic; not an attack repair',
        component_manifest_name='attack-fade-component.json',readme_component_text=README,
        current_native_evidence={'fade':'attack-fade-native-test.json'},current_live_evidence={},
        proof_scope=proof['result'],pending=proof['limits'])
    write_plan(p,VERSION,PRIOR,{'1ST_READ.BIN':exe})
    out = ROOT/f'work/output/{VERSION}'
    record = dict(version=VERSION,baseline=PRIOR,date='2026-11-28',diagnostic=True,fix_claimed=False,
        source_executable_sha256=sha(old),executable_sha256=sha(exe),
        edit=dict(file_offset=hex(OFFSET),address=hex(0x8c010000+OFFSET),old='0261',new='ffe1'),
        scope='Only the red-channel source of shared fade routine 0x8c03038a changes. All assets and other executable bytes exact 0.7.51.',
        hardware_result='pending',published=False,native_validation=proof,
        baseline_draw_state_audit=baseline_audit)
    save(out/'attack-fade-component.json',record)
    save(out/'attack-fade-native-test.json',proof)
    save(out/'font-mode-details.json',mode)
    save(out/'font-mode-component.json',mode)
    manifest = read(out/'font4x-patch.json')
    manifest.update(version=VERSION,previous_build=PRIOR,status='Local fade-color diagnostic; not a fix',
                    current_payload_identities=p[7]['files'],attack_fade_diagnostic=record)
    manifest['files']['1ST_READ.BIN']['target_sha256'] = sha(exe)
    save(out/'font4x-patch.json',manifest)
    (out/'READ-ME.txt').write_text(README,encoding='utf-8')
    save(ROOT/'docs/attack-fade-diagnostic.json',record)
    print('Built and verified local disc',VERSION,flush=True)


def package(rtt):
    sys.path.insert(0,str(rtt.resolve()))
    from retro_trans import dcp
    out = ROOT/f'work/output/dcp-{VERSION}-diagnostic'
    out.mkdir(exist_ok=False)
    source = read(ROOT/'work/output/dcp-0.7.51-local/original-tree.json')
    assert Path(source['gdi']).is_file()
    assert dcp.tree_hash(source['files']) == '81addd42981923ba95636d06e912598b61f275069082cef62938add7d0416db3'
    progress = lambda message,fraction=None: print(message,flush=True)
    target = dcp.inspect_disc(ROOT/f'work/output/{VERSION}/disc/Rayblade English Test {VERSION}.cue',out/'inspect-target',progress=progress)
    prior = read(ROOT/'work/output/dcp-0.7.51-local/target-tree.json')
    assert set(target['files']) == set(prior['files']) == set(source['files'])
    assert len(target['files']) == 141
    assert [n for n in target['files'] if target['files'][n] != prior['files'][n]] == ['1ST_READ.BIN']
    assert target['files']['1ST_READ.BIN']['sha256'] == sha(compose()[1])
    save(out/'original-tree.json',source); save(out/'target-tree.json',target)
    patch = out/f'Rayblade-English-v{VERSION}-FADE-DIAGNOSTIC.dcp'
    dcp.run('build',{'source':source['gdi'],'target':target['gdi'],'output':str(patch)},out/'build-original',progress=progress)
    metadata = dict(retro_trans_dcp=1,game_id='seireiki-rayblade',source_version='original',version=VERSION,
        diagnostic=True,baseline=PRIOR,game_files=140,font='Native Skies 1x only',
        source_tree_sha256=dcp.tree_hash(source['files']),target_tree_sha256=dcp.tree_hash(target['files']),
        bootsector_invariant_sha256=target['bootsector_invariant_sha256'],
        investigation='Shared fade red-channel tag; not a repair; hardware result pending')
    with zipfile.ZipFile(patch,'a') as archive:
        archive.comment = json.dumps(metadata,separators=(',',':')).encode()
        assert archive.testzip() is None
    assert dcp.inspect_patch(patch)['metadata'] == metadata
    proof = dcp.apply(Path(source['gdi']),patch,out/'roundtrip-original',progress=progress)
    assert proof['release_metadata_verified'] and proof['audio_tracks_preserved']
    assert proof['verified_game_tree_sha256'] == metadata['target_tree_sha256']
    assert proof['bootsector_invariant_sha256'] == metadata['bootsector_invariant_sha256']
    save(out/'original-apply-validation.json',proof)
    record = dict(version=VERSION,asset=patch.relative_to(ROOT).as_posix(),bytes=patch.stat().st_size,
                  sha256=sha(patch.read_bytes()),metadata=metadata,published=False,
                  validation='All 140 files, boot invariants and audio verified after DCP application')
    save(out/'package-validation.json',record)
    (out/'README.txt').write_text(README,encoding='utf-8')
    doc = read(ROOT/'docs/attack-fade-diagnostic.json');doc['DCP']=record
    save(ROOT/'docs/attack-fade-diagnostic.json',doc)
    print(json.dumps(record,indent=2),flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--write',action='store_true')
    ap.add_argument('--package',action='store_true')
    ap.add_argument('--rtt',type=Path)
    args = ap.parse_args()
    if args.write:
        if args.package:
            assert args.rtt
            package(args.rtt)
        else: build()
    else:
        old,exe = compose();proof=check(old,exe)
        print(json.dumps(dict(version=VERSION,executable_sha256=sha(exe),cases=len(proof['cases']),instructions=proof['instructions']),indent=2))
