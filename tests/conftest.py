"""In parallel (`-n 4`), each worker keeps to its share of the processor. NumPy and Polars open one
thread per core in every worker, and then a file of 13 s has taken over 2 minutes."""

import os

if workers := os.environ.get("PYTEST_XDIST_WORKER_COUNT"):
    share = str(max(1, (os.cpu_count() or 1) // int(workers)))
    for library in ("OPENBLAS_NUM_THREADS", "POLARS_MAX_THREADS"):
        os.environ.setdefault(library, share)
