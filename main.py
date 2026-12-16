import os
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
from viplive.gui import main

if __name__ == "__main__":
    main()
