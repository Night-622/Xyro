"""Tests never touch the owner's real archive: Recall goes to a throwaway folder."""
import os
import tempfile

os.environ["XYRO_RECALL_DIR"] = tempfile.mkdtemp(prefix="xyro-recall-tests-")
