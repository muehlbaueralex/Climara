"""Test setup: mock mode must be on before app.main is imported
(it reads MOCK_MODE at import time)."""
import os

os.environ["MOCK_MODE"] = "1"
