"""Recognize a byte-proven x64 call that supplies two HII packages and their FormSet GUID."""

import hashlib
import struct
import uuid


def sections(data):
    if not data.startswith(b'MZ') or len(data) < 64:
        return []
    pe = int.from_bytes(data[60:64], 'little')
    if pe + 24 > len(data) or data[pe:pe+6] != b'PE\0\0\x64\x86':
        return []
    count = struct.unpack_from('<H', data, pe+6)[0]
    optional = struct.unpack_from('<H', data, pe+20)[0]
    start = pe + 24 + optional
    if not 0 < count <= 96 or start + count*40 > len(data):
        return []
    result = []
    for pos in range(start,start+count*40,40):
        _, rva, size, raw = struct.unpack_from('<IIII',data,pos+8)
        flags = struct.unpack_from('<I',data,pos+36)[0]
        if raw + size > len(data):
            return []
        result.append((raw,rva,size,bool(flags & 0x20000000)))
    return result


def paired_packages(data, packages):
    """Return static code witnesses. No inference about CPU branch selection or live registration."""
    segs = sections(data)
    if not segs:
        return {}
    def file_at(rva):
        matches = [raw+rva-base for raw,base,size,_ in segs if base <= rva < base+size]
        return matches[0] if len(matches)==1 else None
    blobs = {}
    for p in packages:
        off, size = p['offset'],p['length']
        if (p['format']=='uefi' and 4<=off and size>=4 and off+size<=len(data)
                and struct.unpack_from('<I',data,off-4)[0]==size+4):
            blobs[off-4] = p
    result = {}
    for raw,base,size,execute in segs:
        if not execute:
            continue
        pos = raw
        while True:
            pos = data.find(b'\x4c\x8d\x0d',pos,raw+size)
            if pos < 0:
                break
            start,pos = pos,pos+1
            code = data[start:start+34]
            if (len(code)!=34 or start+34>raw+size or code[7:10]!=b'\x4c\x8d\x05'
                    or code[14:17]!=b'\x48\x8d\x15' or code[21:25]!=b'\x48\x8b\x4c\x24'
                    or code[26:30]!=b'\x48\x8b\x44\x24' or code[25]!=code[30]
                    or code[31:34]!=b'\xff\x50\x10'):
                continue
            def rip(i):
                disp = struct.unpack_from('<i',code,i+3)[0]
                return file_at(base+start-raw+i+7+disp)
            string,form,guid_at = blobs.get(rip(0)),blobs.get(rip(7)),rip(14)
            if not string or not form or guid_at is None or string['kind']!='string' or form['kind']!='form':
                continue
            f,s = form['offset'],string['offset']
            if form['length']<22 or data[f+4]!=0x0e or data[guid_at:guid_at+16]!=data[f+6:f+22]:
                continue
            witness = dict(method='paired_x64_call',module_offset=start,instruction_bytes=code.hex(),
                call_offset=start+31,formset_guid=str(uuid.UUID(bytes_le=data[guid_at:guid_at+16])).upper(),
                guid_offset=guid_at,form_offset=f,form_bytes=form['length'],string_offset=s,string_bytes=string['length'],
                form_sha256=hashlib.sha256(data[f:f+form['length']]).hexdigest(),
                string_sha256=hashlib.sha256(data[s:s+string['length']]).hexdigest())
            result[(form['index'],string['index'])] = witness
    return result
