"""Entry point of the package. `python run.py --help` says what it can do."""
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent / 'src'
if SRC.is_dir():      # inside the executable it is already there
    sys.path.insert(0, str(SRC))

if __name__ == '__main__':
    from feid_quality.bootstrap.main import main
    sys.exit(main(sys.argv[1:]))
