"""
Chay tu thu muc chua file nay:
    python run.py

Hoac tu bat ky dau:
    python run.py
"""
import sys
import os

# Them thu muc chua file nay vao sys.path
# de khanh_tool/ duoc tim thay du chay tu dau
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from khanh_tool.run import main
sys.exit(main())
