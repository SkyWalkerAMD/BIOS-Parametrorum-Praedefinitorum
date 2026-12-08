"""Exact ASUS support identities. Slugs are the only accepted CLI board selectors."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BOARDS = {
    'asus-rog-maximus-z790-hero': ('ROG MAXIMUS Z790 HERO', 'ASUS-Z790-HERO', 'Intel Z790'),
    'asus-proart-z790-creator-wifi': ('ProArt Z790-CREATOR WIFI', 'ASUS-Z790-CREATOR', 'Intel Z790'),
    'asus-pro-ws-w790e-sage-se': ('Pro WS W790E-SAGE SE', 'ASUS-W790E-SAGE-SE', 'Intel W790'),
    'asus-pro-ws-w790-ace': ('Pro WS W790-ACE', 'ASUS-W790-ACE', 'Intel W790'),
    'asus-pro-ws-w890e-sage-se': ('Pro WS W890E-SAGE SE', 'ASUS-W890E-SAGE-SE', 'Intel W890'),
    'asus-pro-ws-w890-sage': ('Pro WS W890-SAGE', 'ASUS-W890-SAGE', 'Intel W890'),
    'asus-pro-ws-wrx90e-sage-se': ('Pro WS WRX90E-SAGE SE', 'ASUS-WRX90E-SAGE-SE', 'AMD WRX90'),
    'asus-pro-ws-trx50-sage-wifi': ('Pro WS TRX50-SAGE WIFI', 'ASUS-TRX50-SAGE-WIFI', 'AMD TRX50'),
    'asus-pro-ws-trx50-sage-wifi-a': ('Pro WS TRX50-SAGE WIFI A', 'ASUS-TRX50-SAGE-WIFI-A', 'AMD TRX50'),
}


def write_json(path, data):
    import json
    import os
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', newline='\n', dir=path.parent,
                                     delete=False, suffix='.part') as stream:
        tmp = Path(stream.name)
        try:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
        except BaseException:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
