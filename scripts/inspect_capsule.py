"""Read the pinned ASUS capsule header and check physically present PI firmware-volume headers."""

import argparse
import hashlib
import json
import struct
import uuid

if __package__:
    from .board_inventory import BOARDS, ROOT
else:
    from board_inventory import BOARDS, ROOT


APTIO_SIGNED = '4a3ca68b-7723-48fb-803d-578cc1fec44d'
CERT_TYPES = {
    'a7717414-c616-4977-9420-844712a735bf': 'EFI_CERT_TYPE_RSA2048_SHA256_GUID',
    '4aafd29d-68df-49ee-8aa9-347d375665a7': 'EFI_CERT_TYPE_PKCS7_GUID',
}


def guid(data, offset):
    return str(uuid.UUID(bytes_le=data[offset:offset + 16]))


def linear_volumes(data):
    start = 0
    while True:
        hit = data.find(b'_FVH', start)
        if hit < 0:
            return
        start = hit + 4
        base = hit - 40
        if base < 0 or base + 64 > len(data):
            continue
        size = struct.unpack_from('<Q', data, base + 32)[0]
        length = struct.unpack_from('<H', data, base + 48)[0]
        if length < 64 or length % 2 or not length <= size <= len(data) - base:
            continue
        header = data[base:base + length]
        if sum(word[0] for word in struct.iter_unpack('<H', header)) & 0xffff:
            continue
        total = 0
        for pos in range(56, length - 7, 8):
            count, block = struct.unpack_from('<II', header, pos)
            if not count or not block:
                if count == block == 0 and total == size:
                    yield dict(cap_offset=base, length=size, header_bytes=length, filesystem=guid(data,base+16))
                break
            total += count * block


def inspect(board):
    folder = ROOT/'boards'/board
    if (folder/'board.yaml').exists():
        base=json.loads((folder/'board.yaml').read_text(encoding='utf-8'))['baseline']
    else:
        base=json.loads((ROOT/'work'/board/'reports/S01_fetch.json').read_text(encoding='utf-8'))
    path=(ROOT/base['cap_path']).resolve()
    if path.parent!=(ROOT/'bios_raw'/board).resolve():
        raise ValueError('Wrong board capsule directory')
    data=path.read_bytes()
    digest=hashlib.sha256(data).hexdigest()
    if digest!=base['cap_sha256'].lower() or len(data)<56:
        raise ValueError('Unrecognized baseline')
    capsule=guid(data,0)
    header,flags,image_bytes=struct.unpack_from('<III',data,16)
    if image_bytes!=len(data) or not 28<=header<=len(data):
        raise ValueError('Capsule bounds mismatch')
    outer=None
    if capsule==APTIO_SIGNED:
        rom,layout=struct.unpack_from('<HH',data,28)
        cert_len,revision,kind=struct.unpack_from('<IHH',data,32)
        if header<56 or not 0<rom<=len(data) or not 24<=cert_len<=header-32 or layout>=header:
            raise ValueError('Aptio certificate bounds mismatch')
        cert_guid=guid(data,40)
        outer=dict(cert_file_offset=32,cert_length=cert_len,revision=revision,
                   win_certificate_type=kind,cert_guid=cert_guid,cert_type=CERT_TYPES.get(cert_guid),
                   rom_image_offset=rom,rom_layout_offset=layout)
    return dict(board_slug=board,cap_sha256=digest,capsule_guid=capsule,header_bytes=header,
                flags=flags,image_bytes=image_bytes,aptio=outer,linear_fvs=list(linear_volumes(data)),
                embedded_signature_verification='not evaluated by this reader',
                hardware='UNVERIFIED_ON_HW')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board',required=True,choices=list(BOARDS))
    args=parser.parse_args()
    print(json.dumps(inspect(args.board),indent=2))
