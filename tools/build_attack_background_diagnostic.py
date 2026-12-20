"""0.7.53: white background-clear diagnostic, based on unchanged 0.7.51."""
import argparse
import hashlib
import json
import struct
import sys
import zipfile
from pathlib import Path

from audit_attack_draw_state import ROOT, bits, audit
from audit_attack_clip_commands import fixture, audit as clip_audit

VERSION, PRIOR = '0.7.53', '0.7.51'
SOURCE_SHA = '8f9a660cc3f586df2c3b34a5989acaa35d69e43118537852521a27399a4a75e1'
OFFSETS = (0x10cba,0x10cbc,0x10cbe)
README = """Rayblade English 0.7.53 - BACKGROUND CLEAR DIAGNOSTIC (not a fix)

Apply this DCP to the ORIGINAL JAPANESE disc with Retro Trans Tools.
Cold boot the resulting image. Use a normal VMU save, not a save state.
Baseline is 0.7.51, including its UI and previously tested hardware fixes.
The red-fade probe from 0.7.52 is removed. Exactly three executable bytes
change from 0.7.51: the three background-triangle colors become white.
The scene, textures, clipping, depth, timing and memory budgets are unchanged.

Record from cold boot through a ranged attack, counterattack and map return.
Include Clovis / Wired Break Arm or Ai / Zein Rifle with Cut-In ALL.
Watch the CENTRAL attack area separately from the dark blue border bars:
- WHITE: the background clear is exposed; the attack scene is not covering it.
  This narrows the investigation but does not distinguish missing submission,
  clipping, depth rejection or transparency.
- BLACK, with a visible white background elsewhere in the same session:
  another layer is supplying black; the background clear alone is not its source.
- BLACK with no white control seen: inconclusive. Send the complete boot/attack
  clip and confirm the DCP filename. Do not infer a cause from no color change.
- Animation visible or partly visible: record it and any color changes.

White uncovered backgrounds are intentional. No new white boxes are drawn
on top of the game. No changes to portraits, damage numbers or blue bars are
intended. Check New Game/mission dialogue and one melee attack for regression.
Restore 0.7.51 after testing. This is not a release or a confirmed repair.
Native checks validate the background writes and DCP contents; they do not
simulate the GPU or establish a physical-hardware pass.
"""


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2)+'\n', encoding='utf-8')


def compose():
    old = (ROOT/f'work/output/{PRIOR}/1ST_READ.BIN').read_bytes()
    assert sha(old) == SOURCE_SHA
    exe = bytearray(old)
    for off, opcode in zip(OFFSETS,(0xe600,0xe500,0xe400)):
        assert struct.unpack_from('<H',old,off)[0] == opcode
        exe[off] = 0xff  # MOV #0,R6/R5/R4 -> MOV #-1,R6/R5/R4
    assert [i for i,(a,b) in enumerate(zip(old,exe)) if a!=b] == list(OFFSETS)
    return old, bytes(exe)


def check(old, exe):
    ram = (ROOT/'work/source/issue-1/animated-split-0722.ram').read_bytes()
    cases, steps = [], 0
    for width,height in ((320.,240.),(640.,480.)):
        results = []
        for image in (old,exe):
            c = fixture(image,ram)
            c.write(0x8c419328,bits(width),4)
            c.write(0x8c41932c,bits(height),4)
            saved, floats = list(c.reg[8:]),list(c.fr[12:])
            c.pc = 0x8c020cba
            # Execute the real three argument instructions, JSR, SDK background
            # triangle constructor and callback. Stop after its normal return.
            for n in range(10000):
                if c.pc == 0x8c020cc6: break
                c.pc = c.execute(c.pc)
            else: raise AssertionError(('background execution limit',hex(c.pc)))
            steps += n
            assert c.reg[8:] == saved and c.fr[12:] == floats and not c.sz
            assert not c.packets  # Setter writes persistent background state.
            results.append(bytes(c.regions[0][1]))
        before,after = results
        # Outside temporary stack storage, only three stored ARGB words differ.
        changes = [i for i,(a,b) in enumerate(zip(before[:0xf00000],after[:0xf00000]))
                   if a!=b and i not in [0x10000+off for off in OFFSETS]]
        expected = [off+i for off in (0x461c78,0x461c88,0x461c98) for i in range(4)]
        assert changes == expected
        for off in (0x461c78,0x461c88,0x461c98):
            assert struct.unpack_from('<I',before,off)[0] == 0
            assert struct.unpack_from('<I',after,off)[0] == 0xffffffff
        cases.append(dict(width=width,height=height,stored_colors=['0xffffffff']*3,
                          only_persistent_changes=[hex(0x8c000000+i) for i in expected]))
    return dict(version=VERSION,executable_sha256=sha(exe),cases=cases,instructions=steps,
                result='Actual startup arguments and SDK background setter change only three persistent ARGB words; geometry, SDK state and ABI retained.',
                limits=['Historical SDK RAM fixture, not GPU rasterization or a live hardware attack.',
                        'A black result without a visible white-background control remains inconclusive.'])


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
    p[7].update(kind='White background-clear diagnostic; not an attack repair',
        component_manifest_name='attack-background-component.json',readme_component_text=README,
        current_native_evidence={'background':'attack-background-native-test.json'},current_live_evidence={},
        proof_scope=proof['result'],pending=proof['limits'])
    write_plan(p,VERSION,PRIOR,{'1ST_READ.BIN':exe})
    out = ROOT/f'work/output/{VERSION}'
    record = dict(version=VERSION,baseline=PRIOR,date='2026-12-02',diagnostic=True,fix_claimed=False,
        source_executable_sha256=sha(old),executable_sha256=sha(exe),
        edits=[dict(file_offset=hex(off),address=hex(0x8c010000+off),old='00',new='ff') for off in OFFSETS],
        scope='Only startup background colors passed to 0x8c0a76a2 change from zero to white. All other executable bytes and assets exact 0.7.51; 0.7.52 red fade not retained.',
        hardware_result='pending',published=False,native_validation=proof,
        baseline_draw_state_audit=baseline_audit,baseline_clip_command_audit=clip_audit())
    save(out/'attack-background-component.json',record)
    save(out/'attack-background-native-test.json',proof)
    save(out/'font-mode-details.json',mode)
    save(out/'font-mode-component.json',mode)
    manifest = read(out/'font4x-patch.json')
    manifest.update(version=VERSION,previous_build=PRIOR,status='Local white-background diagnostic; not a fix',
                    current_payload_identities=p[7]['files'],attack_background_diagnostic=record)
    manifest['files']['1ST_READ.BIN']['target_sha256'] = sha(exe)
    save(out/'font4x-patch.json',manifest)
    (out/'READ-ME.txt').write_text(README,encoding='utf-8')
    save(ROOT/'docs/attack-background-diagnostic.json',record)
    print('Built and verified local disc',VERSION,flush=True)


def package(rtt, *, version=VERSION, prior=PRIOR, compose_fn=compose,
            readme=README, probe='BACKGROUND', document='attack-background-diagnostic.json',
            investigation='White background-clear tag; not a repair; hardware result pending'):
    VERSION, PRIOR, compose, README = version, prior, compose_fn, readme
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
    patch = out/f'Rayblade-English-v{VERSION}-{probe}-DIAGNOSTIC.dcp'
    dcp.run('build',{'source':source['gdi'],'target':target['gdi'],'output':str(patch)},out/'build-original',progress=progress)
    metadata = dict(retro_trans_dcp=1,game_id='seireiki-rayblade',source_version='original',version=VERSION,
        diagnostic=True,baseline=PRIOR,game_files=140,font='Native Skies 1x only',
        source_tree_sha256=dcp.tree_hash(source['files']),target_tree_sha256=dcp.tree_hash(target['files']),
        bootsector_invariant_sha256=target['bootsector_invariant_sha256'],
        investigation=investigation)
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
    doc = read(ROOT/'docs'/document);doc['DCP']=record
    save(ROOT/'docs'/document,doc)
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
