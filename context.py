import os

OUTPUT_FILE = "proyecto_completo.txt"

# Carpetas y extensiones a ignorar para no saturar
IGNORE_DIRS = {'.git', '__pycache__', '.venv', 'venv', 'env', 'build', 'dist', '.pytest_cache', '.idea', '.vscode'}
IGNORE_EXTS = {'.pyc', '.png', '.jpg', '.jpeg', '.gif', '.zip', '.tar', '.gz', '.db', '.sqlite3', '.exe'}

def generate_context(root_dir="."):
    with open(OUTPUT_FILE, "w", encoding="utf-8") as out:
        out.write("=== ESTRUCTURA DEL PROYECTO ===\n")
        for root, dirs, files in os.walk(root_dir):
            dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
            level = root.replace(root_dir, '').count(os.sep)
            indent = ' ' * 4 * level
            out.write(f"{indent}{os.path.basename(root)}/\n")
            subindent = ' ' * 4 * (level + 1)
            for f in files:
                if not any(f.endswith(ext) for ext in IGNORE_EXTS) and f != OUTPUT_FILE:
                    out.write(f"{subindent}{f}\n")

        out.write("\n\n=== CONTENIDO DE LOS ARCHIVOS ===\n")
        for root, dirs, files in os.walk(root_dir):
            dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
            for file in files:
                if not any(file.endswith(ext) for ext in IGNORE_EXTS) and file != OUTPUT_FILE and file != "export_context.py":
                    filepath = os.path.join(root, file)
                    relpath = os.path.relpath(filepath, root_dir)
                    out.write(f"\n{'='*60}\n")
                    out.write(f"ARCHIVO: {relpath}\n")
                    out.write(f"{'='*60}\n\n")
                    try:
                        with open(filepath, 'r', encoding='utf-8') as f:
                            out.write(f.read())
                    except Exception as e:
                        out.write(f"[Error al leer el archivo: {e}]\n")

if __name__ == "__main__":
    generate_context()
    print(f"✅ ¡Listo! Archivo generado: {OUTPUT_FILE}")