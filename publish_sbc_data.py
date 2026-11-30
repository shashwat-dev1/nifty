"""Owner CLI: publish only to private Firestore, never the public source repository."""
from pathlib import Path
import hashlib,zipfile
from cloud_firebase import upload_snapshot,document

def publish():
    root=Path(__file__).resolve().parent/'archive/sbc'
    files=('data.json.gz','sepl_18.se1','semo_18.se1')
    bundle=root/'private-sbc.zip'
    with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as z:
        for name in files:z.write(root/name,name)
    digest=hashlib.sha256(bundle.read_bytes()).hexdigest();identifier='sbc-'+digest[:16]
    if document('research_snapshots/'+identifier) is None:upload_snapshot(bundle,identifier,workers=2)
    document('research_sbc/current',{'snapshot':identifier,'sha256':digest})
    print('Private SBC snapshot published:',identifier,'bytes:',bundle.stat().st_size)

if __name__=='__main__':publish()
