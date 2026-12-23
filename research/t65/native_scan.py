"""Offline inspection of exact, public wheel files. Does not execute binaries or fetch URLs.
Usage: python native_scan.py WHEEL_DIRECTORY [--targets wheel-targets.json]
Optional: GNU readelf installed on Linux/WSL. DT_NEEDED proves declared dynamic dependency,
not resolution at runtime; symbols/strings are leads, not proof of static linkage.
"""
import argparse, base64, csv, hashlib, io, json, pathlib, shutil, subprocess, tempfile, zipfile

def scan(path, expected):
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    if digest!=expected["sha256"]:
        raise ValueError(f"Hash mismatch: {path.name}")
    result={"file":path.name,"sha256":digest,"native":[],"notices":[],"record_errors":[]}
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        records=[n for n in names if n.endswith(".dist-info/RECORD")]
        if len(records)!=1:
            raise ValueError("Expected one RECORD")
        rows=list(csv.reader(io.StringIO(z.read(records[0]).decode())))
        seen=set()
        for name,h,size in rows:
            seen.add(name)
            if name not in names:
                result["record_errors"].append([name,"missing"]);continue
            if h:
                algo, expected_b64=h.split("=",1)
                data=z.read(name)
                actual=base64.urlsafe_b64encode(hashlib.new(algo,data).digest()).decode().rstrip("=")
                if actual!=expected_b64 or (size and len(data)!=int(size)):
                    result["record_errors"].append([name,"mismatch"])
        result["unlisted_files"]=[n for n in names if n not in seen and not n.endswith("/")]
        for n in names:
            if any(k in pathlib.PurePosixPath(n).name.lower() for k in ("license","licence","copying","notice","copyright")):
                result["notices"].append(n)
            if n.endswith("/"):continue
            with z.open(n) as stream:
                if stream.read(4)!=b"\x7fELF":continue
            data=z.read(n)
            item={"name":n,"sha256":hashlib.sha256(data).hexdigest()}
            if shutil.which("readelf"):
                with tempfile.TemporaryDirectory() as d:
                    f=pathlib.Path(d)/"binary"
                    f.write_bytes(data)
                    for key, args in [("dynamic",["-dW"]),("build_id",["-nW"])]:
                        cp=subprocess.run(["readelf",*args,str(f)],capture_output=True,text=True,timeout=30)
                        item[key]=[line.strip() for line in cp.stdout.splitlines()
                                   if any(x in line for x in ("NEEDED","SONAME","RPATH","RUNPATH","Build ID"))]
                        if cp.returncode:item[key+"_error"]=cp.stderr[:500]
            else:item["readelf"]="unavailable"
            result["native"].append(item)
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("directory",type=pathlib.Path)
    parser.add_argument("--targets",type=pathlib.Path,default=pathlib.Path(__file__).with_name("wheel-targets.json"))
    a=parser.parse_args()
    output=[]
    for target in json.loads(a.targets.read_text()):
        path=a.directory/target["filename"]
        output.append(scan(path,target) if path.is_file() else {"file":target["filename"],"status":"missing"})
    print(json.dumps(output,indent=2))
if __name__=="__main__":main()
