"""Acquire the reviewed historical filings in bounded, resumable partitions."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from urllib.request import Request, urlopen


def verify(path, meta):
    if path.is_symlink() or path.stat().st_size != meta["bytes"]:
        raise ValueError("archive size")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != meta["sha256"]:
            raise ValueError("archive digest")


def acquire(folder, year):
    folder.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(Path(__file__).with_name("holdings.json").read_text())
    for name in (f"{year}-filings.parquet", f"{year}-holdings.parquet"):
        m = manifest[name]
        url = m["url"]
        if not url.startswith("https://huggingface.co/datasets/ZipLime/institutional-portfolio-13f/resolve/"):
            raise ValueError("unreviewed host")
        dest = folder / name
        if dest.exists():
            verify(dest, m)
            continue
        if shutil.disk_usage(folder).free < 8*1024**3 + m["bytes"]:
            raise ValueError("low disk")
        with urlopen(Request(url, headers={"User-Agent":"OpenBBResearch/1.0"}),timeout=50) as response:
            if response.status != 200:
                raise ValueError("capture unavailable")
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                while chunk := response.read(1024**2):
                    if tmp.tell()+len(chunk)>m["bytes"]:
                        raise ValueError("response too large")
                    tmp.write(chunk)
        path = Path(tmp.name)
        verify(path, m)
        dest.hardlink_to(path)
        path.unlink()
        with dest.with_suffix(".receipt.json").open("x") as f:
            json.dump(dict(**m, completed=dt.datetime.now(dt.timezone.utc).isoformat()), f, indent=2)
        print(name, m["bytes"], flush=True)
