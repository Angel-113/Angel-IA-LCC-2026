"""Start and supervise the local GalMorph servers (Linux/POSIX)."""

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
API_PORT = 8000
UI_PORT = 8501
API_URL = f"http://{HOST}:{API_PORT}"
UI_URL = f"http://{HOST}:{UI_PORT}"


def check_port(port: int) -> None:
    """Catch an existing server before launching a second one."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if sock.connect_ex((HOST, port)) == 0:
            raise RuntimeError(f"Port {port} is occupied. Stop the old server first.")


def start(command: list[str], env: dict[str, str]) -> subprocess.Popen:
    """Use the active interpreter and an independent process group."""
    return subprocess.Popen(
        [sys.executable, "-m", *command],
        cwd=ROOT,
        env=env,
        start_new_session=True,
    )


def wait_for_api(process: subprocess.Popen, timeout: float = 30) -> dict:
    """Wait for HTTP liveness, not RAG dependency readiness."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"FastAPI exited with code {process.returncode}.")
        try:
            with urlopen(f"{API_URL}/health", timeout=1) as response:
                health = json.load(response)
            if health.get("status") == "ok":
                return health
        except (OSError, ValueError):
            pass
        time.sleep(0.25)
    raise RuntimeError("FastAPI did not become live before the startup deadline.")


def stop(process: subprocess.Popen) -> None:
    """Stop the server and its subprocesses, including a reload worker."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass
    # The group leader may exit before its children. Clean up stragglers.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reload", action="store_true", help="Reload FastAPI on edits")
    args = parser.parse_args()
    processes: list[tuple[str, subprocess.Popen]] = []

    # Inherit credentials and other settings; configure the frontend explicitly.
    env = os.environ.copy()
    env.update(GALMORPH_MODE="api", GALMORPH_API_URL=API_URL)

    try:
        for relative in ("app/main.py", "ui/streamlit_app.py"):
            if not (ROOT / relative).is_file():
                raise RuntimeError(f"Missing project file: {relative}")
        check_port(API_PORT)
        check_port(UI_PORT)

        api_command = [
            "uvicorn",
            "app.main:app",
            "--host",
            HOST,
            "--port",
            str(API_PORT),
        ]
        if args.reload:
            api_command.append("--reload")
        api = start(api_command, env)
        processes.append(("FastAPI", api))
        health = wait_for_api(api)
        print(f"FastAPI: {API_URL}/docs", flush=True)
        if health.get("configured") is False:
            print(
                "Warning: RAG services are not configured; API operations return 503.",
                flush=True,
            )

        ui = start(
            [
                "streamlit",
                "run",
                "ui/streamlit_app.py",
                "--server.address",
                HOST,
                "--server.port",
                str(UI_PORT),
                "--server.headless",
                "true",
            ],
            env,
        )
        processes.append(("Streamlit", ui))
        print(f"Streamlit: {UI_URL} (open in your browser)", flush=True)
        print("Press Ctrl+C to stop both servers.", flush=True)

        while True:
            for name, process in processes:
                if process.poll() is not None:
                    print(
                        f"{name} exited with code {process.returncode}.",
                        file=sys.stderr,
                    )
                    return 1
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping GalMorph...", flush=True)
        return 0
    except (OSError, RuntimeError) as exc:
        print(f"GalMorph: {exc}", file=sys.stderr)
        return 1
    finally:
        for _, process in reversed(processes):
            stop(process)


if __name__ == "__main__":
    # Ensure a normal SIGTERM also goes through the cleanup path.
    def handle_termination(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, handle_termination)
    raise SystemExit(main())
