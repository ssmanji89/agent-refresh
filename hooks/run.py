"""Hook entry point: python3 run.py <stop|post-tool-use|pre-compact|session-start>, hook JSON on stdin."""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent_refresh.hooks import main  # noqa: E402

sys.exit(main(sys.argv[1:]))
