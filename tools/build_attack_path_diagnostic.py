"""0.7.55: per-dispatch background colors identify raw animation path activity.

No extra polygons, textures, heap allocations or persistent counters. Each
tail wrapper changes only the three background ARGB words before entering
the unchanged callee. Normal artwork and all 0.7.51 draw packets remain.
"""
import argparse
import json
import struct
from pathlib import Path

from sh4_asm import Assembler
from audit_attack_frame_paths import FrameCPU
from audit_attack_renderer import fixture, run, RAM
from build_attack_background_diagnostic import ROOT, SOURCE_SHA, sha, read, save

VERSION, PRIOR = '0.7.55', '0.7.51'
BASE = 0x8c010000
BACKGROUND = (0x8c461c78, 0x8c461c88, 0x8c461c98)
RED, BLUE, GREEN = 0xffff0000, 0xff0000ff, 0xff00ff00
# All three locations are unreachable padding emitted by existing builders.
# Header padding begins AFTER the append-mode BRA delay slot at 0x6abb4.
PROBES = (
    ('dispatcher', 0x6b918, 40, RED, 0x8c022cd8, (0x10240,)),
    ('raw_renderer', 0x6abb8, 40, BLUE, 0x8c024ce2, (0x12e64,)),
    ('textured_call', 0xac3c0, 52, GREEN, 0x8c07b9a0, (0x16a98, 0x174b4)),
)
README = """Rayblade English 0.7.55 - ATTACK PATH DIAGNOSTIC (not a fix)

Apply to the ORIGINAL JAPANESE disc with Retro Trans Tools. Cold boot and
load a normal VMU save. This build uses 0.7.51 as its baseline and removes
0.7.54's magenta silhouettes. Normal textures/artwork are retained.

Record target selection, the entire ranged attack, enemy counter and map
return on the affected HARDWARE. Watch the exposed CENTRAL battle panes,
not the dark blue border bars. Send the clip; colors may change by phase.

RED   = the main drawing dispatcher ran, but its raw animation renderer
        was not entered in that dispatch.
BLUE  = that renderer was entered, but neither of its two instrumented
        textured-strip calls was reached afterward in that dispatch.
GREEN = one of those textured-strip calls was reached. This records a CPU
        call, not successful GPU output or proof of valid texture data.

Other drawing paths, including ordinary sprites, are not counted. Red or
blue does NOT mean the entire game submitted no geometry. Opaque artwork
can hide these colors. A color at target selection is not an attack result.
Transitions may reflect frame buffering; record the sustained attack phase.

Colored exposed backgrounds elsewhere (loading, title, movie bars) are
intentional. No colored overlay boxes or extra geometry are added. Check
New Game, mission dialogue, movies and one melee attack for regression.
If the failed area stays BLACK, report that and whether colors were visible
elsewhere; do not infer a path result without a visible diagnostic control.

Test Clovis / Wired Break Arm or Ai / Zein Rifle with Cut-In ALL if possible.
Restore 0.7.51 after testing. Local diagnostic only; no release or confirmed
repair. Native replay is not a physical Dreamcast or GPU validation.
"""


def wrapper(entry, color, callee):
    a = Assembler(entry)
    a.lit(BACKGROUND[0], 0)
    a.lit(color, 1)
    a.store('l', 1, 0)
    a.emit(0x1014)  # MOV.L R1,@(16,R0)
    a.emit(0x1018)  # MOV.L R1,@(32,R0)
    a.lit(callee, 3)
    a.emit(0x432b); a.emit(0x0009)  # Tail jump; PR, stack, args and FPU intact.
    raw = a.pool_and_finish()
    assert len(raw) == 28
    return raw


def compose():
    old = (ROOT/f'work/output/{PRIOR}/1ST_READ.BIN').read_bytes()
    assert sha(old) == SOURCE_SHA
    # Establish padding provenance, including the return/pool before the
    # movie tail and the branch/delay slot before the text-header tail.
    from build_movie_edge_fix import geometry_code, START, END
    assert old[START:END] == geometry_code()
    assert old[0x6abb2:0x6abb6] == bytes.fromhex('22a00900')
    from build_startup_memory_fix import startup
    from build_battle_memory_fix import UNITS
    reservation=bytearray(startup());struct.pack_into('<I',reservation,16,UNITS)
    assert old[0x6b900:0x6b918] == reservation
    exe = bytearray(old); allowed = set()
    for _, off, capacity, color, callee, sites in PROBES:
        assert old[off:off+capacity] == b'\x09\x00'*(capacity//2)
        raw = wrapper(BASE+off, color, callee)
        exe[off:off+len(raw)] = raw
        allowed.update(range(off,off+len(raw)))
        for site in sites:
            assert struct.unpack_from('<I',old,site)[0] == callee
            struct.pack_into('<I',exe,site,BASE+off)
            allowed.update(range(site,site+4))
    assert len(exe) == len(old)
    assert all(i in allowed for i,(a,b) in enumerate(zip(old,exe)) if a != b)
    return old, bytes(exe)


class PathCPU(FrameCPU):
    def execute(self, pc, delay=False):
        if pc == 0x8c024ce2:
            self.renderer_entries += 1
        return super().execute(pc, delay)


def cpu(image, ram):
    c = fixture(image,ram); c.__class__ = PathCPU
    c.boundaries=[]; c.sprites=[]; c.sprite_caller=0; c.renderer_entries=0
    return c


def check(old, exe):
    ram = RAM.read_bytes()
    # Execute each wrapper to its real tail destination, checking every
    # register other than the three documented volatile scratch registers.
    wrappers=[]
    for label,off,_,color,callee,_ in PROBES:
        c=cpu(exe,ram); regs=c.reg[:]; floats=c.fr[:]; pr=c.pr
        before=bytes(c.regions[0][1]); pc=BASE+off
        for n in range(20):
            if pc==callee: break
            pc=c.execute(pc)
        else: raise AssertionError('Wrapper did not reach its unchanged callee')
        assert all(c.reg[i]==regs[i] for i in range(16) if i not in (0,1,3))
        assert c.fr==floats and c.pr==pr
        expected=bytearray(before)
        for address in BACKGROUND: struct.pack_into('<I',expected,address-0x8c000000,color)
        assert bytes(c.regions[0][1])==expected
        wrappers.append(dict(label=label,instructions=n,callee=hex(callee),color=hex(color)))
    cases=[]
    for name in ('animated-split-0722','split-final-0723','battle-split-0722','forecast-0723','after-combat-0723'):
        snapshot=(ROOT/f'work/source/issue-1/{name}.ram').read_bytes()
        for flags in (None,0x00):
            results=[]
            for image in (old,exe):
                c=cpu(image,snapshot)
                if flags is not None: c.write(0x8c1dbf61,flags,1)
                entry=struct.unpack_from('<I',image,0x10240)[0]
                try:
                    steps=run(c,entry,1500000)
                except Exception as error:
                    raise RuntimeError((name,flags,'baseline' if image==old else 'diagnostic',hex(c.pc))) from error
                results.append((c,steps))
            (a,na),(b,nb)=results
            assert a.packets==b.packets and a.boundaries==b.boundaries and a.sprites==b.sprites
            assert a.renderer_entries==b.renderer_entries
            want=GREEN if any(x['callee']=='0x8c0ab898' for x in b.boundaries) else BLUE if b.renderer_entries else RED
            assert [b.read(x,4) for x in BACKGROUND]==[want]*3
            cases.append(dict(fixture=name,flags=flags,renderer_entries=b.renderer_entries,
                textured_draws=sum(x['callee']=='0x8c0ab898' for x in b.boundaries),
                sprite_draws=len(b.sprites),packets=len(b.packets),color=hex(want),
                instructions=nb,baseline_instructions=na))
    # Controlled BLUE case: clear the active bit in all 272 animation
    # descriptors (root + 0x30fa, stride 20). Leave loaded resources, global
    # renderer enable and unrelated sprite state intact.
    empty=[]
    for image in (old,exe):
        c=cpu(image,ram); root=c.read(0x8c169c68,4)
        for i in range(0x110):
            p=root+0x30fb+i*20;c.write(p,c.read(p,1)&0x7f,1)
        steps=run(c,struct.unpack_from('<I',image,0x10240)[0],1500000)
        empty.append((c,steps))
    (a,na),(b,nb)=empty
    assert a.packets==b.packets and a.boundaries==b.boundaries and a.sprites==b.sprites
    assert a.renderer_entries==b.renderer_entries==1 and not b.boundaries
    assert [b.read(x,4) for x in BACKGROUND]==[BLUE]*3
    cases.append(dict(fixture='animated-split-0722 with 272 descriptor active bits cleared',
        renderer_entries=1,textured_draws=0,sprite_draws=len(b.sprites),
        packets=len(b.packets),color=hex(BLUE),instructions=nb,baseline_instructions=na))
    # Append-text header entry still jumps over the instrumentation cavity.
    c=cpu(exe,ram)
    assert c.execute(BASE+0x6abb2)==BASE+0x6abfa
    assert {r['color'] for r in cases} >= {hex(RED),hex(GREEN)}
    # Execute actual SDK upload loop: the colored words reach the VRAM copy.
    upload=[]
    for color in (RED,BLUE,GREEN):
        c=cpu(exe,ram)
        for p in BACKGROUND:c.write(p,color,4)
        dest=0xa5000000;c.regions.append((dest,bytearray(192)))
        c.reg[4:7]=[dest,48,0x8c461c60]; pc=0x8c0e8332
        for n in range(500):
            if pc==0x8c0e833e:break
            pc=c.execute(pc)
        else:raise AssertionError('SDK background-copy loop bound')
        assert [c.read(dest+p-0x8c461c60,4) for p in BACKGROUND]==[color]*3
        upload.append(dict(color=hex(color),instructions=n))
    return dict(version=VERSION,executable_sha256=sha(exe),wrappers=wrappers,cases=cases,
        background_upload=upload,
        result='All replayed geometry packets, raw calls and sprite calls match 0.7.51 exactly. Wrappers write only three ARGB words; arguments, FPU, stack and PR preserved. SDK copy loop transfers all three colors.',
        limits=['Historical emulator RAM fixtures do not establish exact attack phase.',
                'No resource-loading, GPU, full-frame timing or physical hardware replay.',
                'Only the raw renderer and its two textured call sites are instrumented; other paths remain uncounted.'])


def build():
    from build_native_font_mode_disc import plan
    from build_movie_test_disc import write_plan
    old,exe=compose(); proof=check(old,exe)
    base=ROOT/f'work/output/{PRIOR}'; mode=read(base/'font-mode-details.json')
    mode.update(version=VERSION,source_build=PRIOR,executable_sha256=sha(exe))
    archive=(base/'WIN00.AFS').read_bytes()
    p,_=plan(compose_fn=lambda:(exe,archive,b'',{},mode),prior=PRIOR,version=VERSION)
    assert [n for n in p[3] if p[3][n]!=p[2][n]]==['1ST_READ.BIN']
    p[7].update(kind='Per-dispatch animation path diagnostic; not a repair',
        component_manifest_name='attack-path-component.json',readme_component_text=README,
        current_native_evidence={'path':'attack-path-native-test.json'},current_live_evidence={},
        proof_scope=proof['result'],pending=proof['limits'])
    write_plan(p,VERSION,PRIOR,{'1ST_READ.BIN':exe})
    out=ROOT/f'work/output/{VERSION}'
    record=dict(version=VERSION,baseline=PRIOR,date='2026-12-10',diagnostic=True,fix_claimed=False,
        source_executable_sha256=sha(old),executable_sha256=sha(exe),
        changed_bytes=sum(a!=b for a,b in zip(old,exe)),
        probes=[dict(label=s[0],entry=hex(BASE+s[1]),bytes=28,color=hex(s[3]),callee=hex(s[4]),literal_offsets=[hex(x) for x in s[5]]) for s in PROBES],
        padding_provenance={'0x6b918':'Unused tail after graphics-reservation helper, before grid adapter.',
            '0x6abb8':'Skipped text-header padding; append-mode BRA and its delay slot retained.',
            '0xac3c0':'Unreachable padding after complete movie-edge routine and its literal pool.'},
        scope='Three padding-resident tail wrappers and four call literals. Only three background ARGB words change at runtime. Every asset and all original drawing routines remain exact 0.7.51.',
        hardware_result='pending',published=False,native_validation=proof)
    for name,obj in [('attack-path-component.json',record),('attack-path-native-test.json',proof),
                     ('font-mode-details.json',mode),('font-mode-component.json',mode)]:save(out/name,obj)
    m=read(out/'font4x-patch.json');m.update(version=VERSION,previous_build=PRIOR,
        status='Local per-dispatch path diagnostic; not a fix',current_payload_identities=p[7]['files'],attack_path_diagnostic=record)
    m['files']['1ST_READ.BIN']['target_sha256']=sha(exe);save(out/'font4x-patch.json',m)
    (out/'READ-ME.txt').write_text(README,encoding='utf-8')
    save(ROOT/'docs/attack-path-diagnostic.json',record)
    print('Built and verified local disc '+VERSION,flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--write',action='store_true');ap.add_argument('--package',action='store_true');ap.add_argument('--rtt',type=Path)
    args=ap.parse_args()
    if args.package:
        assert args.write and args.rtt
        from build_attack_background_diagnostic import package
        package(args.rtt,version=VERSION,prior=PRIOR,compose_fn=compose,readme=README,
            probe='PATH',document='attack-path-diagnostic.json',investigation='Per-dispatch background color identifies raw renderer/call activity; not a repair')
    elif args.write:build()
    else:
        proof=check(*compose());print(json.dumps(proof,indent=2))
