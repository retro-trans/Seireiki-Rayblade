"""0.7.54: replace animation textured strips with solid magenta geometry."""
import argparse
import json
import struct
from pathlib import Path

from audit_attack_clip_commands import fixture, run
from audit_attack_renderer import replay, audit as renderer_audit, RAM
from build_attack_background_diagnostic import ROOT, SOURCE_SHA, sha, read, save
from build_battle_target_fix import raw_adapter, ENTRY
from sh4_asm import Assembler

VERSION, PRIOR = '0.7.54', '0.7.51'
COLOR = 0xffff00ff
README = """Rayblade English 0.7.54 - ATTACK GEOMETRY DIAGNOSTIC (not a fix)

Apply to the ORIGINAL JAPANESE disc using Retro Trans Tools. Cold boot.
Use a normal VMU save, not a save state. Baseline is public 0.7.51;
the white backgrounds from 0.7.53 and red fade from 0.7.52 are removed.

This probe replaces the animation engine's textured strips with solid
MAGENTA (pink/purple) shapes. Missing artwork and rectangular silhouettes
are intentional. Only the two animation-engine textured draw call paths
are affected. Movies, loading content, fonts and UI retain their usual
renderers. All assets and the previous compatibility fixes are retained.
Coordinates, depth and vertex counts are preserved; texture/UV sampling
and original vertex colors are bypassed. Original blend selector is kept.

Record a ranged attack, enemy counterattack and return to the map, using
Clovis / Wired Break Arm or Ai / Zein Rifle with Cut-In ALL if possible.
- Moving MAGENTA SHAPES in the previously empty panes: animation geometry
  reaches the screen through the untextured path. Investigate the textured
  path, texture/palette data or transparency next; this is not proof of a
  specific palette bug.
- Still BLACK: this probe has not established visible animation geometry.
  Submission, clipping/depth and other frame state remain candidates.
- Some shapes appear, others do not: send the entire clip and describe it.
Also check New Game/mission dialogue and one melee attack for regression.

This is a LOCAL DIAGNOSTIC, not a release or confirmed repair. Native CPU
replay checks actual SDK packet output, not physical GPU rendering.
Restore 0.7.51 after testing.
"""


def adapter():
    a=Assembler(ENTRY)
    a.push(8);a.emit(0x4f22);a.rr('mov',15,8)
    a.rr('mov',5,3);a.unary('shll2',3);a.unary('shll2',3);a.rr('sub',3,15)
    a.rr('mov',4,1);a.rr('mov',15,2);a.rr('mov',5,3);a.lit(COLOR,6)
    a.rr('tst',3,3);a.branch('bt','draw')
    a.label('points')
    for _ in range(2):
        a.emit(0xf019);a.emit(0xf000);a.emit(0xf20a);a.addi(4,2)
    a.emit(0x6016);a.store('l',0,2);a.addi(4,2)  # Copy Z bit-for-bit.
    a.addi(12,1)  # Skip U, V and original ARGB.
    a.store('l',6,2);a.addi(4,2)
    a.unary('dt',3);a.branch('bf','points')
    a.label('draw');a.rr('mov',15,4);a.rr('mov',7,6)
    a.lit(0x8c0ab714,3);a.emit(0x430b);a.emit(0x0009)
    a.rr('mov',8,15);a.emit(0x4f26);a.pop(8);a.emit(0x000b);a.emit(0x0009)
    return a.pool_and_finish()


def compose():
    old=(ROOT/f'work/output/{PRIOR}/1ST_READ.BIN').read_bytes()
    assert sha(old)==SOURCE_SHA
    off=ENTRY-0x8c010000
    previous=raw_adapter(ENTRY,24,0x8c0ab898)
    code=adapter()
    assert len(code)==len(previous)==88
    assert old[off:off+len(code)]==previous
    # No other game caller can enter the replaced helper through a literal.
    uses=[i for i in range(0,len(old)-4,2) if old[i:i+4]==struct.pack('<I',ENTRY)]
    assert uses==[0x16a98,0x174b4]
    exe=bytearray(old);exe[off:off+len(code)]=code
    assert exe[:off]==old[:off] and exe[off+len(code):]==old[off+len(code):]
    return old,bytes(exe)


def check(old,exe):
    ram=RAM.read_bytes()
    cases=[]
    for count in (3,4,8):
        for blend in (0,1):
            c=fixture(exe,ram);p=0x8cf00000
            points=[(float(10+i*13),float(20+(i%2)*70),1/32000.,i/8.,i/16.,0x12345678) for i in range(count)]
            raw=b''.join(struct.pack('<5fI',*v) for v in points)
            c.regions[0][1][p-0x8c000000:p-0x8c000000+len(raw)]=raw
            c.reg[4:8]=[p,count,11,blend]
            steps=run(c,ENTRY,200000)
            assert bytes(c.regions[0][1][p-0x8c000000:p-0x8c000000+len(raw)])==raw
            assert len(c.packets)==count+1
            assert not struct.unpack_from('<I',c.packets[0])[0]&8
            for i,packet in enumerate(c.packets[1:]):
                assert packet[4:16]==struct.pack('<3f',points[i][0]*2,points[i][1]*2,points[i][2])
                assert struct.unpack_from('<I',packet,24)[0]==COLOR
            cases.append(dict(vertices=count,blend=blend,instructions=steps))
    a,na=replay(old,ram);b,nb=replay(exe,ram)
    assert len(a.packets)==len(b.packets)==135
    vertices=0
    for old_packet,new_packet in zip(a.packets,b.packets):
        cmd=struct.unpack_from('<I',old_packet)[0]>>28
        if cmd in (14,15):
            assert new_packet[:16]==old_packet[:16]  # Flags, X, Y and Z exact.
            assert struct.unpack_from('<I',new_packet,24)[0]==COLOR
            vertices+=1
        else:
            pcw=struct.unpack_from('<I',old_packet)[0]
            new_pcw=struct.unpack_from('<I',new_packet)[0]
            assert pcw ^ new_pcw == 8  # Same list/clip, texture-enable cleared.
            # SDK clears texture-related ISP bits; retain depth/cull/Z-write.
            assert (struct.unpack_from('<I',old_packet,4)[0]^struct.unpack_from('<I',new_packet,4)[0]) & 0xfc000000 == 0
    assert vertices==108 and len(b.boundaries)==27
    assert all(d['callee']=='0x8c0ab714' for d in b.boundaries)
    assert all(d['blend']==s['blend'] for s,d in zip(a.boundaries,b.boundaries))
    return dict(version=VERSION,executable_sha256=sha(exe),cases=cases,
        replay=dict(baseline_instructions=na,diagnostic_instructions=nb,draws=27,vertices=vertices,packets=135),
        result='Two animation textured paths use untextured magenta strips; actual SDK packets preserve flags, XY/Z, list, clip, depth/cull/Z-write and blend selector. Inputs and callee-saved registers preserved.',
        limits=['One captured renderer state, plus six adapter input cases; no resource loading or GPU simulation.',
                'No live emulator or physical-hardware pass claimed.'])


def build():
    from build_native_font_mode_disc import plan
    from build_movie_test_disc import write_plan
    old,exe=compose();proof=check(old,exe);baseline=renderer_audit()
    base=ROOT/f'work/output/{PRIOR}'
    mode=read(base/'font-mode-details.json')
    mode.update(version=VERSION,source_build=PRIOR,executable_sha256=sha(exe))
    archive=(base/'WIN00.AFS').read_bytes()
    p,_=plan(compose_fn=lambda:(exe,archive,b'',{},mode),prior=PRIOR,version=VERSION)
    assert [n for n in p[3] if p[3][n]!=p[2][n]]==['1ST_READ.BIN']
    p[7].update(kind='Solid animation geometry diagnostic; not a repair',
        component_manifest_name='attack-geometry-component.json',readme_component_text=README,
        current_native_evidence={'geometry':'attack-geometry-native-test.json'},current_live_evidence={},
        proof_scope=proof['result'],pending=proof['limits'])
    write_plan(p,VERSION,PRIOR,{'1ST_READ.BIN':exe})
    out=ROOT/f'work/output/{VERSION}'
    record=dict(version=VERSION,baseline=PRIOR,date='2026-12-05',diagnostic=True,fix_claimed=False,
        source_executable_sha256=sha(old),executable_sha256=sha(exe),
        helper_address=hex(ENTRY),helper_bytes=88,changed_bytes=sum(a!=b for a,b in zip(old,exe)),
        scope='Replace only existing animation textured-strip adapter. All other executable bytes and every asset exact 0.7.51. White/red probes removed.',
        hardware_result='pending',published=False,native_validation=proof,baseline_renderer_audit=baseline)
    for name,obj in [('attack-geometry-component.json',record),('attack-geometry-native-test.json',proof),
                     ('font-mode-details.json',mode),('font-mode-component.json',mode)]: save(out/name,obj)
    m=read(out/'font4x-patch.json')
    m.update(version=VERSION,previous_build=PRIOR,status='Local animation geometry diagnostic; not a fix',
             current_payload_identities=p[7]['files'],attack_geometry_diagnostic=record)
    m['files']['1ST_READ.BIN']['target_sha256']=sha(exe)
    save(out/'font4x-patch.json',m)
    (out/'READ-ME.txt').write_text(README,encoding='utf-8')
    save(ROOT/'docs/attack-geometry-diagnostic.json',record)
    print('Built and verified local disc '+VERSION,flush=True)


def package(rtt):
    # Reuse the already verified original-input packaging route and its
    # independent full-tree, boot and audio round-trip checks.
    import build_attack_background_diagnostic as shared
    shared.package(rtt,version=VERSION,prior=PRIOR,compose_fn=compose,readme=README,
        probe='GEOMETRY',document='attack-geometry-diagnostic.json',
        investigation='Solid magenta animation geometry; not a repair; hardware result pending')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--write',action='store_true');ap.add_argument('--package',action='store_true')
    ap.add_argument('--rtt',type=Path)
    args=ap.parse_args()
    if args.write:
        if args.package:
            assert args.rtt
            package(args.rtt)
        else: build()
    else:
        print(json.dumps(check(*compose()),indent=2))
