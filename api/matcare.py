"""Single Vercel Python Function for the Matcare API."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as matcare
matcare.CLOUD = True

class handler(matcare.Handler):
    pass
