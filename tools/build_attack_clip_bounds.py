"""0.7.56 local Dreamcast test. Bound inclusive user clips to 640 x 480."""
import argparse
import json
import struct
from pathlib import Path

from audit_attack_draw_state import bits, value
from audit_attack_frame_paths import FrameCPU
from audit_attack_renderer import RAM, fixture, run
from build_attack_background_diagnostic import ROOT, SOURCE_SHA, read, save, sha
from build_battle_clip_fix import ENTRY, helper as prior_helper
from sh4_asm import Assembler

VERSION, PRIOR = '0.7.56', '0.7.51'
OFFSET = ENTRY - 0x8c010000
X_MAX, Y_MAX = 640 // 32 - 1, 480 // 32 - 1
README = """Rayblade English 0.7.56 - Ranged attack clipping test

Apply this DCP to the original Japanese disc with Retro Trans Tools.
Cold boot on the affected Dreamcast and load a normal VMU save.
This local test uses 0.7.51 with a change to the tile clipping routine.
All diagnostic colors have been removed. Hardware confirmation is pending.

Use Cut-In ALL and repeat the same ranged attack and counterattack.
Watch for terrain, units and effects in both panes throughout each attack.
Report any blank area, cropped lower edge or drawing across the divider.
Please include target selection and return to the map in a recording.
Check a melee attack, movies, loading, New Game and mission dialogue too.
"""


def helper():
    # The caller already doubled a private stack copy of the rectangle.
    # Expand each inclusive maximum by one tile, saturating at the last
    # screen tile. R0 walks offsets 8 and 12, R2 holds 19 then 14.
    a = Assembler(ENTRY)
    a.rr('mov', 4, 0)
    a.emit(0x8802)                 # CMP/EQ #2,R0
    a.branch('bf', 'tail')
    a.emit(0xf19d)                 # FLDI1 FR1
    a.imm(8, 0)
    a.imm(X_MAX, 2)
    a.label('axis')
    a.emit(0x425a)                 # LDS R2,FPUL
    a.emit(0xf22d)                 # FLOAT FPUL,FR2
    a.emit(0xf056)                 # FMOV.S @(R0,R5),FR0
    a.emit(0xf010)                 # FADD FR1,FR0
    a.emit(0xf025)                 # FCMP/GT FR2,FR0
    a.branch('bf', 'store')
    a.emit(0xf02c)                 # FMOV FR2,FR0
    a.label('store')
    a.emit(0xf507)                 # FMOV.S FR0,@(R0,R5)
    a.addi(Y_MAX - X_MAX, 2)
    a.addi(4, 0)
    a.emit(0x8810)                 # CMP/EQ #16,R0
    a.branch('bf', 'axis')
    a.label('tail')
    a.lit(0x8c0a7c06, 3)
    a.emit(0x432b)                 # JMP @R3
    a.emit(0x0009)
    code = a.pool_and_finish()
    assert ENTRY + len(code) <= 0x8c07bbe0
    return code


def compose():
    old = (ROOT/f'work/output/{PRIOR}/1ST_READ.BIN').read_bytes()
    assert sha(old) == SOURCE_SHA
    assert struct.unpack_from('<I', old, 0x6b7a4)[0] == ENTRY
    code = helper()
    end = OFFSET + len(code)
    assert old[OFFSET:0x6bbe0] == prior_helper() + bytes.fromhex('0900') * 8
    return old, old[:OFFSET] + code + old[end:]


def clips(cpu):
    return [struct.unpack_from('<4I', p, 16) for p in cpu.packets
            if struct.unpack_from('<I', p)[0] == 0x20000000]


def check_boxes(exe):
    ram = RAM.read_bytes()
    # Keep independent expected packets for oversized and in-range cases.
    boxes = [
        ((0, 0, 4, 8), (0, 0, 9, 14)),
        ((5, 0, 10, 8), (10, 0, 19, 14)),
        ((0, 0, 10, 3), (0, 0, 19, 7)),
        ((0, 4, 10, 8), (0, 8, 19, 14)),
        ((0, 0, 9, 7), (0, 0, 19, 14)),
        ((0, 0, 4, 6), (0, 0, 9, 13)),
        ((5, 0, 9, 6), (10, 0, 19, 13)),
        ((1, 2, 7, 5), (2, 4, 15, 11)),
    ]
    steps = 0
    for box, want in boxes:
        for previous in (0, 2):
            c = fixture(exe, ram)
            c.write(0x8c119fac, previous, 4)
            p = 0x8cf00000
            c.reg[4:6] = [2, p]
            for i, x in enumerate(box):
                c.write(p + 4*i, bits(x), 4)
            steps += run(c, 0x8c07b77c, 200000)
            assert not c.sz and clips(c)[-2:] == [want, want], (box, clips(c))
            assert bytes(c.read(p+i, 1) for i in range(16)) == struct.pack('<4f', *box)
            bounds = [value(c.read(0x8c419340 + i*4, 4)) for i in range(4)]
            assert bounds == [32*x + (31 if i >= 2 else 0) for i, x in enumerate(want)]
    return dict(boxes=boxes, previous_modes=[0, 2], instructions=steps)


def replay(image, ram):
    c = fixture(image, ram)
    c.__class__ = FrameCPU
    c.boundaries, c.sprites, c.sprite_caller = [], [], 0
    steps = run(c, 0x8c022cd8, 1500000)
    assert not c.sz
    return c, steps


def check_frame(old, exe, name):
    ram = RAM.with_name(name + '.ram').read_bytes()
    a, before = replay(old, ram)
    b, after = replay(exe, ram)
    assert a.boundaries == b.boundaries and a.sprites == b.sprites
    assert len(a.packets) == len(b.packets)
    original, bounded = clips(a), clips(b)
    assert bounded == [(x, y, min(u, 19), min(v, 14)) for x, y, u, v in original]
    if name in ('animated-split-0722', 'split-final-0723'):
        assert (0, 0, 9, 17) in original and (10, 0, 21, 17) in original
        assert (0, 0, 9, 14) in bounded and (10, 0, 19, 14) in bounded
        assert len(b.boundaries) == 27 and len(b.sprites) == 3
        # Sega System Architecture 3.7.4.4.2. Check that the polygon headers
        # actually enable inside clipping while the rectangles are active.
        for cpu, expected_y in ((a, 17), (b, 14)):
            active_y = None
            headers = 0
            for packet in cpu.packets:
                word = struct.unpack_from('<I', packet)[0]
                if word == 0x20000000:
                    active_y = struct.unpack_from('<I', packet, 28)[0]
                elif word >> 29 == 4:
                    assert word & (1 << 23) and (word >> 16) & 3 == 2
                    assert active_y == expected_y
                    headers += 1
            assert headers == len(cpu.boundaries) + len(cpu.sprites)
    else:
        assert a.packets == b.packets
    changed = residue = 0
    for p, q in zip(a.packets, b.packets):
        if p == q:
            continue
        command = struct.unpack_from('<I', p)[0]
        if command == 0x20000000:
            assert p[:24] == q[:24]
            changed += 1
        else:
            # Reused store queues retain the previous clip's Y maximum
            # in word 7 of these headers and non-offset-color vertices.
            assert command in (0x828e000a, 0xe0000000, 0xf0000000)
            assert p[:28] == q[:28] and p[28:] == struct.pack('<I', 17)
            assert q[28:] == struct.pack('<I', 14)
            residue += 1
    return dict(fixture=name, ram_sha256=sha(ram), baseline_instructions=before,
                instructions=after, raw_draws=len(b.boundaries), sprites=len(b.sprites),
                packets=len(b.packets), changed_clip_packets=changed,
                unused_word_changes=residue, original=sorted(set(original)),
                bounded=sorted(set(bounded)))


def check(old, exe):
    boxes = check_boxes(exe)
    # Modes 0/1 bypass expansion and saturation, even for oversized inputs.
    for mode in (0, 1):
        results = []
        for image in (old, exe):
            c = fixture(image, RAM.read_bytes())
            c.reg[4:6] = [mode, 0x8cf00000]
            for i, x in enumerate((5, 0, 10, 8)):
                c.write(c.reg[5] + 4*i, bits(x), 4)
            run(c, 0x8c07b77c, 200000)
            results.append((c.packets, [c.read(0x8c419340 + 4*i, 4) for i in range(4)]))
        assert results[0] == results[1]
    names = ('animated-split-0722', 'split-final-0723', 'battle-split-0722',
             'forecast-0723', 'after-combat-0723')
    frames = [check_frame(old, exe, name) for name in names]
    return dict(version=VERSION, executable_sha256=sha(exe), mode_2=boxes,
                unchanged_modes=[0, 1], frames=frames,
                result='SDK clip packets and pixel bounds checked. Raw draws and sprite calls match 0.7.51. Packet differences limited to clip maxima and unused store-queue word 7.',
                limits=['Historical emulator RAM with preloaded resources. Exact attack phase unknown.',
                        'No GPU rasterization or physical Dreamcast replay. Hardware confirmation pending.'])


def build():
    from build_native_font_mode_disc import plan
    from build_movie_test_disc import write_plan
    old, exe = compose()
    proof = check(old, exe)
    base = ROOT/f'work/output/{PRIOR}'
    mode = read(base/'font-mode-details.json')
    mode.update(version=VERSION, source_build=PRIOR, executable_sha256=sha(exe))
    archive = (base/'WIN00.AFS').read_bytes()
    p, _ = plan(compose_fn=lambda: (exe, archive, b'', {}, mode), prior=PRIOR, version=VERSION)
    assert [n for n in p[3] if p[3][n] != p[2][n]] == ['1ST_READ.BIN']
    p[7].update(kind='Local ranged attack clip bounds candidate',
                component_manifest_name='attack-clip-component.json', readme_component_text=README,
                current_native_evidence={'clip':'attack-clip-native-test.json'}, current_live_evidence={},
                proof_scope=proof['result'], pending=proof['limits'])
    write_plan(p, VERSION, PRIOR, {'1ST_READ.BIN': exe})
    out = ROOT/f'work/output/{VERSION}'
    record = dict(version=VERSION, baseline=PRIOR, date='2026-12-17', diagnostic=True,
                  fix_claimed=False, source_executable_sha256=sha(old), executable_sha256=sha(exe),
                  changed_bytes=sum(a != b for a, b in zip(old, exe)),
                  helper=hex(ENTRY), helper_bytes=len(helper()),
                  reference='https://segaretro.org/images/7/78/DreamcastDevBoxSystemArchitecture.pdf#page=175',
                  finding='The 0.7.51 split dispatcher emits Y max 17, outside the documented 0 to 14. The right pane also extends to X 21 beyond the 640-pixel viewport. Earlier synthetic rectangles stopped at source row 6.',
                  scope='Keep the doubled minima. Cap inclusive mode 2 maxima at column 19 and row 14 in the private copy before SDK conversion. All assets and the rest of 0.7.51 are unchanged. No diagnostic colors.',
                  hardware_result='pending', published=False, native_validation=proof)
    for name, obj in [('attack-clip-component.json', record), ('attack-clip-native-test.json', proof),
                      ('font-mode-details.json', mode), ('font-mode-component.json', mode)]:
        save(out/name, obj)
    manifest = read(out/'font4x-patch.json')
    manifest.update(version=VERSION, previous_build=PRIOR, status='Local clipping candidate pending hardware validation',
                    current_payload_identities=p[7]['files'], attack_clip_bounds=record)
    manifest['files']['1ST_READ.BIN']['target_sha256'] = sha(exe)
    save(out/'font4x-patch.json', manifest)
    (out/'READ-ME.txt').write_text(README, encoding='utf-8')
    save(ROOT/'docs/attack-clip-bounds.json', record)
    print('Built and verified local disc', VERSION, flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--package', action='store_true')
    ap.add_argument('--rtt', type=Path)
    args = ap.parse_args()
    if args.package:
        assert args.write and args.rtt
        from build_attack_background_diagnostic import package
        package(args.rtt, version=VERSION, prior=PRIOR, compose_fn=compose, readme=README,
                probe='CLIP-BOUNDS', document='attack-clip-bounds.json',
                investigation='Clamp inclusive tile maxima to 19 and 14. Hardware result pending.')
    elif args.write:
        build()
    else:
        print(json.dumps(check(*compose()), indent=2))
