"""`python -m feid_quality`: the same as `python run.py`."""
import sys

from feid_quality.bootstrap.main import main

sys.exit(main(sys.argv[1:]))
