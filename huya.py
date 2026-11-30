import zipfile
import os
import sys

def extract_dex(zip_path, output_dir="dex_output"):
    """Ekstrak semua file .dex dari file ZIP/APK."""
    if not os.path.exists(zip_path):
        print(f"Error: File '{zip_path}' tidak ditemukan.")
        return

    os.makedirs(output_dir, exist_ok=True)

    with zipfile.ZipFile(zip_path, 'r') as zf:
        dex_files = [f for f in zf.namelist() if f.endswith('.dex')]

        if not dex_files:
            print("Tidak ada file .dex ditemukan.")
            return

        for dex in dex_files:
            data = zf.read(dex)
            out_name = os.path.basename(dex)
            out_path = os.path.join(output_dir, out_name)
            with open(out_path, 'wb') as f:
                f.write(data)
            print(f"Diekstrak: {out_name} ({len(data)} bytes)")

    print(f"\nSelesai! {len(dex_files)} file DEX di '{output_dir}/'")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python extract_dex.py <file.zip/apk> [output_dir]")
        sys.exit(1)

    zip_file = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "dex_output"
    extract_dex(zip_file, out_dir)   
