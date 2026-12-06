"""Zero-Docker single-command launcher for Target App (:8000) + AIOps Control Plane (:8001)."""

import signal
import subprocess
import sys
import time


def main() -> int:
    py = sys.executable
    procs = [
        subprocess.Popen(
            [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        ),
        subprocess.Popen(
            [py, "-m", "uvicorn", "aiops.api:app", "--host", "127.0.0.1", "--port", "8001"],
        ),
    ]
    print("[dev] Started Target Service at http://127.0.0.1:8000/docs")
    print("[dev] Started AIOps Control Plane at http://127.0.0.1:8001/docs")
    print("[dev] Press Ctrl+C to stop both services.")

    def _shutdown(_signum=None, _frame=None) -> None:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    try:
        while True:
            for p in procs:
                code = p.poll()
                if code is not None:
                    _shutdown()
                    return code
            time.sleep(0.5)
    except KeyboardInterrupt:
        _shutdown()
        return 0


if __name__ == "__main__":
    sys.exit(main())
