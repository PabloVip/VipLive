import multiprocessing
import os
import sys

os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

if __name__ == "__main__":
    # en la app empaquetada, los procesos hijos (multiprocessing) no deben abrir la app
    multiprocessing.freeze_support()
    if len(sys.argv) == 4 and sys.argv[1] == "--selftest":
        from viplive.selftest import run
        sys.exit(run(sys.argv[2], sys.argv[3]))
    from viplive.gui import main
    main()
