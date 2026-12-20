"""Compare actual SDK draw-state/header emission, using a historical RAM fixture.

This is instruction execution, not GPU emulation or a failing hardware trace.
The fixture supplies mutable SDK state; each executable supplies its own code.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from test_native_movie_font import DrawCPU, GeometryCPU, bits, value, run, STOP
from build_battle_target_fix import RAW_SITES

ROOT = Path(__file__).resolve().parents[1]


class StateCPU(DrawCPU):
    def area(self, address, count):
        if 0xac000000 <= address < 0xad000000:
            address -= 0x20000000
        # Two physical 32-byte store queues, irrespective of target address.
        if 0xe0000000 <= address < 0xe4000000:
            return self.sq, address & 63
        return super().area(address, count)

    def execute(self, pc, delay=False):
        w = self.read(pc, 2)
        n, m = w >> 8 & 15, w >> 4 & 15
        if w & 0xf0ff in (0xf08d, 0xf09d):
            self.fr[n] = bits(float((w >> 4 & 15) == 9))
            return pc + 2
        if w & 0xf0ff == 0xf04d:
            self.fr[n] ^= 0x80000000
            return pc + 2
        if w & 0xf00f == 0xf005:
            self.t = int(value(self.fr[n]) > value(self.fr[m]))
            return pc + 2
        if w & 0xf00f == 0xf004:
            self.t = int(value(self.fr[n]) == value(self.fr[m]))
            return pc + 2
        if w & 0xf00f == 0xf003:
            self.fr[n] = bits(value(self.fr[n]) / value(self.fr[m]))
            return pc + 2
        if w & 0xf00f == 0xf001:
            self.fr[n] = bits(value(self.fr[n]) - value(self.fr[m]))
            return pc + 2
        if w & 0xf0ff == 0xf00d:
            self.fr[n] = self.fpul
            return pc + 2
        if w & 0xf0ff == 0xf03d:
            self.fpul = int(value(self.fr[n])) & 0xffffffff
            return pc + 2
        if w & 0xf0ff == 0x005a:
            self.reg[n] = self.fpul
            return pc + 2
        if w & 0xf0ff == 0x0083:
            address = self.reg[w >> 8 & 15]
            if 0xe0000000 <= address < 0xe4000000:
                offset = address & 32
                packet = bytes(self.sq[offset:offset+32])
                self.packets.append(packet)
                # Model PREF's RAM destination using QACR; no GPU executes.
                qacr = self.read(0xff000038 + (address >> 5 & 1)*4, 4)
                dest = ((qacr & 0x1c) << 24) | (address & 0x03ffffe0)
                if 0x0c000000 <= dest < 0x0d000000:
                    data, off = self.area(dest + 0x80000000, 32)
                    data[off:off+32] = packet
            return pc + 2
        # Bypass the legacy polygon test recorder, execute its real first op.
        if pc == 0x8c0a9db0:
            return GeometryCPU.execute(self, pc, delay)
        return super().execute(pc, delay)


def fresh(image, ram):
    c = StateCPU(image, b'', 0, 0)
    memory = bytearray(ram)
    # Code and immutable executable tables; retain captured SDK BSS.
    memory[0x10000:0x10000+len(image)] = image
    memory[0x119f68:0x119f70] = ram[0x119f68:0x119f70]
    c.regions = [(0x8c000000, memory), (0xff000000, bytearray(64))]
    c.sq = bytearray(64)
    c.reg[15], c.pr = 0x8cfef000, STOP
    c.fr = [bits(i+.25) for i in range(16)]
    c.fpul, c.visited, c.packets = 0, set(), []
    c.strict_alignment = True
    return c


def audit():
    source = ROOT / 'work/source/issue-1/animated-split-0722.ram'
    ram = source.read_bytes()
    original = (ROOT/'work/source/disc/1ST_READ.BIN').read_bytes()
    current = (ROOT/'work/output/0.7.51/1ST_READ.BIN').read_bytes()
    cases, steps = [], 0
    for kind in ('polygon', 'colored strip', 'textured strip'):
        callee = {'polygon':0x8c0a9db0, 'colored strip':0x8c0ab714,
                  'textured strip':0x8c0ab898}[kind]
        entry = (0x8c07b728 if kind == 'polygon' else
                 struct.unpack_from('<I',current,RAW_SITES[callee][1][0])[0])
        for blend in (0, 1):
            for depth in (-339., -170., -9.):
                results = []
                for image, address in ((original, callee), (current, entry)):
                    c = fresh(image, ram)
                    p = 0x8cf00000
                    points = (0.,24.,320.,24.,0.,216.,320.,216.)
                    if kind == 'polygon':
                        payload = struct.pack('<4I8f4I',p+16,p+48,0,4,*points,*([0xff000000]*4))
                        c.reg[4:7] = [p,4,0x20 | blend*0x40]
                        c.fr[4] = bits(depth)
                    else:
                        payload = b''.join(
                            struct.pack('<5fI',points[2*i],points[2*i+1],1/depth,i/4,i/8,0xff000000)
                            if kind == 'textured strip' else
                            struct.pack('<3fI',points[2*i],points[2*i+1],1/depth,0xff000000)
                            for i in range(4))
                        c.reg[4:8] = [p,4,0 if kind == 'textured strip' else blend,blend]
                    c.regions[0][1][p-0x8c000000:p-0x8c000000+len(payload)] = payload
                    steps += run(c,address,200000)
                    assert bytes(c.regions[0][1][p-0x8c000000:p-0x8c000000+len(payload)]) == payload
                    state = [bytes(c.read(start+i,1) for i in range(size))
                             for start,size in ((0x8c4195b8,0xa0),(0x8c419a3c,0x20),
                                                (0x8c461b80,0x38),(0x8c462200,0x24),
                                                (0xff000038,8))]
                    results.append((c.packets,state))
                (a,state_a),(b,state_b) = results
                assert state_a == state_b
                assert len(a) == len(b) == 5
                vertices = 0
                for old,new in zip(a,b):
                    expected = bytearray(old)
                    cmd = struct.unpack_from('<I',old)[0] >> 28
                    if cmd in (14,15):
                        vertices += 1
                        for off in (4,8):
                            struct.pack_into('<f',expected,off,struct.unpack_from('<f',old,off)[0]*2)
                    # Colored headers have only 3 defined words; texture
                    # headers 4. The rest of the store queue is unspecified.
                    used = 32 if cmd in (14,15) else (16 if kind == 'textured strip' else 12)
                    assert new[:used] == expected[:used], (kind,blend,depth,old.hex(),new.hex())
                assert vertices == 4
                cases.append(dict(kind=kind,blend=blend,priority=depth,packets=len(a),vertices=vertices,
                                  header=[hex(x) for x in struct.unpack_from('<3I',a[0])]))
    return dict(executable_sha256=hashlib.sha256(current).hexdigest(),
                fixture=str(source.relative_to(ROOT)), fixture_sha256=hashlib.sha256(ram).hexdigest(),
                cases=cases, instructions=steps,
                result='Actual SDK state save/restore, header encoding, queue allocation and vertex emission match original except doubled XY.',
                limits=['Historical emulator RAM supplies SDK state, not the failing hardware state.',
                        'No GPU rasterization, cache timing, texture residency or full attack sequence simulated.',
                        'Does not prove a hardware fix or exclude an attack-specific overlay.'])


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--report',type=Path)
    args = ap.parse_args()
    result = audit()
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))
