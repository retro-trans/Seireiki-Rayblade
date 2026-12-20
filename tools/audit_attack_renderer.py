"""Replay one captured animation renderer through real SDK packet emission.

Resources come from historical emulator RAM, not a failing hardware capture.
No resource loading or GPU rasterization is simulated.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path

from audit_attack_clip_commands import ROOT, ClipCommandCPU, fixture, run, value

ENTRY = 0x8c024ce2
RAM = ROOT/'work/source/issue-1/animated-split-0722.ram'


class RendererCPU(ClipCommandCPU):
    def execute(self, pc, delay=False):
        if pc in (0x8c0ab898, 0x8c0ab714):
            p, count = self.reg[4:6]
            stride = 24 if pc == 0x8c0ab898 else 16
            self.boundaries.append(dict(callee=hex(pc), count=count,
                texture=self.reg[6] if stride == 24 else None,
                blend=self.reg[7] if stride == 24 else self.reg[6],
                vertices=[dict(x=value(self.read(p+i*stride,4)),
                               y=value(self.read(p+i*stride+4,4)),
                               z=value(self.read(p+i*stride+8,4)),
                               color=hex(self.read(p+i*stride+stride-4,4)))
                          for i in range(count)]))
        return super().execute(pc,delay)


def replay(image, ram=None):
    c = fixture(image, RAM.read_bytes() if ram is None else ram)
    c.__class__ = RendererCPU
    c.boundaries = []
    steps = run(c,ENTRY,1000000)
    assert not c.sz
    return c, steps


def audit():
    ram = RAM.read_bytes()
    paths = ['work/source/disc/1ST_READ.BIN','work/output/0.7.51/1ST_READ.BIN']
    results = [replay((ROOT/p).read_bytes(),ram) for p in paths]
    old,new = [c.packets for c,_ in results]
    assert len(old) == len(new) == 135
    vertices = 0
    for a,b in zip(old,new):
        expected = bytearray(a)
        cmd = struct.unpack_from('<I',a)[0] >> 28
        if cmd in (14,15):
            vertices += 1
            for off in (4,8):
                struct.pack_into('<f',expected,off,struct.unpack_from('<f',a,off)[0]*2)
            used = 32
        else:
            assert cmd == 8 and struct.unpack_from('<I',a)[0] & 8
            used = 16  # Textured header's remaining queue bytes are unspecified.
        assert b[:used] == expected[:used], (a.hex(),b.hex())
    draws = results[1][0].boundaries
    assert len(draws) == 27 and vertices == 108
    return dict(fixture=RAM.relative_to(ROOT).as_posix(),
        fixture_sha256=hashlib.sha256(ram).hexdigest(),entry=hex(ENTRY),
        executables=[dict(path=p,sha256=hashlib.sha256((ROOT/p).read_bytes()).hexdigest(),
                          instructions=steps) for p,(_,steps) in zip(paths,results)],
        packets=len(old),vertices=vertices,draws=draws,
        result='All defined packet fields match original except doubled XY; renderer returns with callee-saved registers intact.',
        limits=['One historical emulator animation-state snapshot with already loaded resources.',
                'No asset loading, GPU rasterization, hardware cache timing or failing hardware state.'])


if __name__ == '__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--report',type=Path)
    args=ap.parse_args()
    result=audit()
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='draws'},indent=2))
