"""Execute SDK tile clipping through command emission, without GPU rasterization."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from audit_attack_draw_state import ROOT, StateCPU, GeometryCPU, fresh, run, bits, value


class ClipCommandCPU(StateCPU):
    def execute(self, pc, delay=False):
        if pc == 0x8c0a7c06:
            return GeometryCPU.execute(self, pc, delay)
        w = self.read(pc, 2)
        n, m = w >> 8 & 15, w >> 4 & 15
        if w == 0xf3fd:  # FSCHG: SDK aligned memory copy uses 64-bit FMOV.
            self.sz = not self.sz
            return pc + 2
        if self.sz and w & 0xf00f in (0xf009, 0xf00a):
            assert (n if w & 15 == 9 else m) % 2 == 0
            if w & 15 == 9:
                self.fr[n:n+2] = [self.read(self.reg[m]+i*4,4) for i in range(2)]
                self.reg[m] += 8
            else:
                for i in range(2): self.write(self.reg[n]+i*4,self.fr[m+i],4)
            return pc + 2
        if w & 0xf00f == 0xf00e:
            self.fr[n] = bits(value(self.fr[0])*value(self.fr[m])+value(self.fr[n]))
            return pc + 2
        return super().execute(pc, delay)


def fixture(image, ram):
    c = fresh(image, ram)
    c.__class__ = ClipCommandCPU
    c.sz = False
    # These initialized-data variables are mutable at runtime. Overlaying the
    # executable resets them, so explicitly restore the captured list enables,
    # mode and prior clipping rectangle (as well as texture state in fresh()).
    for off, size in ((0x119f30,20),(0x119fa0,48)):
        c.regions[0][1][off:off+size] = ram[off:off+size]
    return c


def audit():
    path = ROOT/'work/source/issue-1/animated-split-0722.ram'
    ram = path.read_bytes()
    old = (ROOT/'work/source/disc/1ST_READ.BIN').read_bytes()
    current = (ROOT/'work/output/0.7.51/1ST_READ.BIN').read_bytes()
    cases, steps = [], 0
    for box in ((0.,0.,9.,6.),(0.,0.,4.,6.),(5.,0.,9.,6.),(0.,0.,9.,3.),(0.,4.,9.,6.)):
        for previous in (0,2):
            for image, entry, scale in ((old,0x8c0a7c06,1),(current,0x8c07b77c,2)):
                c = fixture(image,ram)
                c.write(0x8c119fac,previous,4)
                c.reg[4:6] = [2,0x8cf00000]
                for i,x in enumerate(box): c.write(0x8cf00000+i*4,bits(x),4)
                steps += run(c,entry,200000)
                assert not c.sz
                packets = [struct.unpack('<8I',p) for p in c.packets]
                clips = [list(p[4:]) for p in packets if p[0] == 0x20000000]
                want = [int(x*scale+(scale-1 if i>=2 else 0)) for i,x in enumerate(box)]
                assert clips[-2:] == [want,want], (box,previous,scale,clips)
                bounds = [value(c.read(0x8c419340+i*4,4)) for i in range(4)]
                assert bounds == [x*32+(31 if i>=2 else 0) for i,x in enumerate(want)]
                assert bytes(c.read(0x8cf00000+i,1) for i in range(16)) == struct.pack('<4f',*box)
                cases.append(dict(source=list(box),previous_mode=previous,scale=scale,
                                  clip_commands=clips,pixel_bounds=bounds,packets=len(packets)))
    return dict(fixture=path.relative_to(ROOT).as_posix(),
                fixture_sha256=hashlib.sha256(ram).hexdigest(),
                executable_sha256=hashlib.sha256(current).hexdigest(),
                cases=cases,instructions=steps,
                result='Original and doubled inclusive clipping bounds reach actual SDK command packets; input and ABI preserved.',
                limits=['Historical emulator SDK state; enabled opaque and translucent lists only.',
                        'No GPU rasterization, hardware cache timing, failing hardware state or full attack execution.'])


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--report',type=Path)
    args = ap.parse_args()
    result = audit()
    if args.report: args.report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))
