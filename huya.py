import zipfile
import os
import sys
import subprocess

def smali_to_dex(zip_path, smali_jar="smali.jar", api=33):
    """Ekstrak ZIP berisi .smali lalu assemble jadi .dex"""

    # 1. Ekstrak ZIP
    extract_dir = "smali_extracted"
    os.makedirs(extract_dir, exist_ok=True)

    with zipfile.ZipFile(zip_path, 'r') as zf:
        zf.extractall(extract_dir)
    print(f"ZIP diekstrak ke '{extract_dir}/'")

    # 2. Cari folder yang berisi .smali
    smali_dir = find_smali_dir(extract_dir)
    if not smali_dir:
        print("Error: Tidak ada file .smali ditemukan!")
        return

    smali_count = sum(1 for _, _, files in os.walk(smali_dir)
                      for f in files if f.endswith('.smali'))
    print(f"Ditemukan {smali_count} file .smali di '{smali_dir}/'")

    # 3. Assemble ke DEX
    out_dex = "classes.dex"
    cmd = [
        "java", "-jar", smali_jar,
        "assemble", smali_dir,
        "-o", out_dex,
        "--api", str(api)
    ]
    print(f"\nMenjalankan: {' '.join(cmd)}")

    result = subprocess.run(cmd, capture_output=True, text=True)

    if result.returncode == 0:
        size = os.path.getsize(out_dex)
        print(f"\n✅ Berhasil! '{out_dex}' ({size} bytes)")
    else:
        print(f"\n❌ Gagal assemble:")
        print(result.stderr)

def find_smali_dir(root):
    """Cari folder terdalam yang berisi .smali"""
    candidates = []
    for dirpath, _, files in os.walk(root):
        if any(f.endswith('.smali') for f in files):
            candidates.append(dirpath)
    if not candidates:
        return None
    # Ambil yang paling dalam (paling spesifik)
    return max(candidates, key=len)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python smali2dex.py <file.zip> [smali.jar] [api]")
        sys.exit(1)

    zfile = sys.argv[1]
    jar = sys.argv[2] if len(sys.argv) > 2 else "smali.jar"
    api = int(sys.argv[3]) if len(sys.argv) > 3 else 33
    smali_to_dex(zfile, jar, api)   
