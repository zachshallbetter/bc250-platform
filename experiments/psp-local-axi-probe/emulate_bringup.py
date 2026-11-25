import sys
from unicorn import *
from unicorn.arm_const import UC_ARM_REG_PC
from capstone import Cs,CS_ARCH_ARM,CS_MODE_ARM,CS_MODE_LITTLE_ENDIAN
rom=open('/home/claude/fw/_raw/rom250.bin','rb').read(); ROMBASE=0xffff0000
md=Cs(CS_ARCH_ARM,CS_MODE_ARM|CS_MODE_LITTLE_ENDIAN)
uc=Uc(UC_ARCH_ARM,UC_MODE_ARM)
uc.mem_map(0x00000000,0x00100000); uc.mem_map(ROMBASE,0x10000); uc.mem_write(ROMBASE,rom)
counter={'v':0}
smn_reads={}; mmio_reads={}
# optional injections addr=val
INJ=dict((int(k,16),int(v,16)) for k,v in (p.split('=') for p in (sys.argv[1].split(',') if len(sys.argv)>1 and sys.argv[1] else [])))
def smn_rd(uc,off,size,u):
    a=0x01000000+off; smn_reads[a]=smn_reads.get(a,0)+1
    return INJ.get(a,0)
def smn_wr(uc,off,size,val,u): pass
def mmio_rd(uc,off,size,u):
    a=0x03000000+off
    if a==0x03200420: counter['v']+=0x40; return counter['v']
    if a==0x0300000c: return 1
    mmio_reads[a]=mmio_reads.get(a,0)+1
    return INJ.get(a,0)
def mmio_wr(uc,off,size,val,u): pass
uc.mmio_map(0x01000000,0x02000000,smn_rd,None,smn_wr,None)   # SMN apertures
uc.mmio_map(0x03000000,0x01000000,mmio_rd,None,mmio_wr,None) # PSP MMIO
pchits={}; last=[0]
def code(uc,addr,size,u):
    last[0]=addr; pchits[addr]=pchits.get(addr,0)+1
uc.hook_add(UC_HOOK_CODE,code)
other=[]
def unmapped(uc,access,addr,size,value,u):
    other.append((uc.reg_read(UC_ARM_REG_PC),addr,size,access)); return False
uc.hook_add(UC_HOOK_MEM_READ_UNMAPPED|UC_HOOK_MEM_WRITE_UNMAPPED|UC_HOOK_MEM_FETCH_UNMAPPED,unmapped)
try:
    uc.emu_start(ROMBASE,0,count=2_000_000); stop='exit/count'
except UcError as e: stop=f'{e}'
print("stop:",stop,"last PC",hex(last[0]))
loops=sorted(((c,a) for a,c in pchits.items() if c>1000),reverse=True)[:5]
print("tight loops (PC x>1000):",[(hex(a),c) for c,a in loops])
print("distinct SMN reads:",len(smn_reads)," distinct extra-MMIO reads:",len(mmio_reads))
print("SMN read addrs:",[hex(a) for a in sorted(smn_reads)][:20])
if other:
    pc,addr,size,acc=other[0]
    sp="SMN" if 0x01000000<=addr<0x03000000 else "PSPMMIO" if 0x03000000<=addr<0x04000000 else "FLASH?/other"
    print(f"first out-of-model access: PC={pc:#010x} addr={addr:#010x} size={size} space={sp}")
    off=pc-ROMBASE
    if 0<=off<len(rom):
        for ins in md.disasm(rom[max(0,off-0x10):off+0x8],ROMBASE+max(0,off-0x10)):
            print(("  >> " if ins.address==pc else "     ")+f"{ins.address:#010x}: {ins.mnemonic} {ins.op_str}")
