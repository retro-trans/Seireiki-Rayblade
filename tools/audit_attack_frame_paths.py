"""Inventory broader drawing-path coverage in historical emulator RAM.

Executes 0x8c022cd8, including the real SDK sprite routine that older DrawCPU
tests replaced with a recorder. Snapshot names do not establish attack phase.
"""
import argparse
import hashlib
import json
import struct
from collections import Counter
from pathlib import Path

from audit_attack_renderer import ROOT, RendererCPU, fixture, run, value
from audit_attack_draw_state import GeometryCPU


class FrameCPU(RendererCPU):
    def execute(self, pc, delay=False):
        if pc == 0x8c07b6e0:
            self.sprite_caller = self.pr - 4
        if pc == 0x8c0ab970:
            p = self.reg[4]
            self.sprites.append(dict(caller=hex(self.sprite_caller),
                callee=hex(pc),sprite_id=self.reg[5],flags=hex(self.reg[6]),
                priority=value(self.fr[4]),
                position=[value(self.read(p+i*4,4)) for i in range(2)],
                scale=[value(self.read(p+i*4,4)) for i in (3,4)]))
            return GeometryCPU.execute(self,pc,delay)
        return super().execute(pc,delay)


def capture(version, name):
    path=ROOT/f'work/source/issue-1/{name}.ram'
    image=(ROOT/f'work/output/{version}/1ST_READ.BIN').read_bytes()
    ram=path.read_bytes()
    c=fixture(image,ram);c.__class__=FrameCPU
    c.boundaries=[];c.sprites=[];c.sprite_caller=0
    steps=run(c,0x8c022cd8,1500000)
    assert not c.sz
    return dict(version=version,executable_sha256=hashlib.sha256(image).hexdigest(),
        fixture=path.relative_to(ROOT).as_posix(),fixture_sha256=hashlib.sha256(ram).hexdigest(),
        instructions=steps,raw_draws=len(c.boundaries),sprite_draws=len(c.sprites),
        raw_callees=dict(Counter(d['callee'] for d in c.boundaries)),
        sprite_calls=c.sprites,store_queue_packets=len(c.packets),
        packet_command_counts=dict(Counter(hex(struct.unpack_from('<I',p)[0]>>28) for p in c.packets))),c


def audit():
    names=('animated-split-0722','split-final-0723','battle-split-0722',
           'forecast-0723','after-combat-0723')
    results=[]
    for name in names:
        result,c=capture('0.7.51',name);results.append(result)
        if name==names[0]: baseline=c
    probe,c=capture('0.7.54',names[0]);results.append(probe)
    assert probe['raw_callees']=={'0x8c0ab714':27}
    assert results[0]['raw_callees']=={'0x8c0ab898':27}
    assert probe['sprite_calls']==results[0]['sprite_calls']
    # The new whole-dispatcher test must actually exercise the previously
    # bypassed SDK sprite code, and retain the same number of emitted packets.
    assert probe['sprite_draws']==3 and len(c.packets)==len(baseline.packets)
    return dict(date='2026-12-10',entry='0x8c022cd8',cases=results,
        finding='0.7.54 converts the 27 captured raw textured draws; three sprite calls through 0x8c0ab970 remain on their separate textured path. Other fixtures also exercise sprites.',
        hardware_result='Magenta visible only during target selection; actual ranged attacks still black.',
        limits=['Historical snapshot names do not verify the capture point within an attack.',
                'This dispatcher is broader than 0x8c024ce2 but is not the entire frame/update loop.',
                'Already loaded resources; no resource-loading, GPU, hardware cache or failing-state replay.',
                'Separate sprite-path coverage is a finding, not proof that it causes the missing animation.'])


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--report',type=Path)
    args=ap.parse_args();result=audit()
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        args.report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(finding=result['finding'],cases=[{k:r[k] for k in
        ('version','fixture','instructions','raw_draws','sprite_draws','store_queue_packets')}
        for r in result['cases']],limits=result['limits']),indent=2))
