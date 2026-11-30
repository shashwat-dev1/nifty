"""Restore private immutable research snapshot before starting Render."""
import hashlib,os,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def restore(archive,expected,destination):
    with open(archive,'rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    if len(expected)!=64 or digest!=expected.lower():raise ValueError('Snapshot checksum mismatch')
    destination=Path(destination).resolve()
    with zipfile.ZipFile(archive) as z:
        if sum(i.file_size for i in z.infolist())>2_000_000_000:raise ValueError('Snapshot exceeds size limit')
        for i in z.infolist():
            target=(destination/i.filename).resolve()
            if not target.is_relative_to(destination) or not i.filename.startswith('archive/') or '\\' in i.filename:raise ValueError('Invalid snapshot path')
            if (i.external_attr>>16)&0o170000==0o120000:raise ValueError('Links forbidden')
        z.extractall(destination)
    if not (destination/'archive/research.duckdb').is_file():raise ValueError('Research database missing')
    if not list((destination/'archive/full-day-kp').glob('*/index.sqlite3')):raise ValueError('KP slot archive missing')

def restore_sbc(archive,expected,destination):
    """Independent private SBC payload; never accepts arbitrary extraction paths."""
    with open(archive,'rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    if digest!=expected:raise ValueError('SBC snapshot checksum mismatch')
    target=Path(destination)/'archive/sbc';target.mkdir(parents=True,exist_ok=True)
    allowed={'data.json.gz','sepl_18.se1','semo_18.se1'}
    with zipfile.ZipFile(archive) as z:
        if set(z.namelist())!=allowed or len(z.infolist())!=3:raise ValueError('Invalid SBC snapshot paths')
        if sum(i.file_size for i in z.infolist())>32*1024*1024:raise ValueError('SBC snapshot exceeds budget')
        for name in allowed:(target/name).write_bytes(z.read(name))

if __name__=='__main__':
    from cloud_firebase import download_snapshot
    temporary=ROOT/'snapshot-download.zip'
    download_snapshot(temporary,os.environ['FIREBASE_SNAPSHOT_ID'])
    restore(temporary,os.environ['FIREBASE_SNAPSHOT_SHA256'],ROOT)
    temporary.unlink()
    import duckdb
    from search_index import build
    with duckdb.connect(str(ROOT/'archive/research.duckdb')) as con:
        con.execute("SET memory_limit='128MB'");con.execute('SET threads=1');build(con)
    print('Verified snapshot scalar search lookup built.')
    from cloud_firebase import document
    try:
        sbc=document('research_sbc/current')
        if sbc:
            temporary=ROOT/'sbc-download.zip'
            download_snapshot(temporary,sbc['snapshot'])
            restore_sbc(temporary,sbc['sha256'],ROOT)
            temporary.unlink()
            print('Private SBC archive checksum verified and restored.')
    except Exception:
        # SBC failure must not take the established KP workspace offline.
        print('SBC private snapshot unavailable; SBC requests remain blocked. KP restore unaffected.')
    print('Private snapshot checksum verified and restored. Cloud research worker disabled.')
