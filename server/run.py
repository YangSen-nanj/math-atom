"""Optional local launcher for the web app plus an existing llama.cpp installation."""
import argparse
import os
import subprocess
from pathlib import Path

import uvicorn


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--host", default="127.0.0.1")
    cli.add_argument("--port", type=int, default=3000)
    cli.add_argument("--llama-server", default="llama-server")
    cli.add_argument("--gguf", type=Path)
    cli.add_argument("--model", default=os.getenv("MATH_ATOM_LOCAL_MODEL", "qwen3:4b"))
    args = cli.parse_args()
    model = None
    try:
        if args.gguf:
            if not args.gguf.is_file():
                cli.error("--gguf requires an existing GGUF file")
            os.environ["MATH_ATOM_LOCAL_MODEL"] = args.model
            model = subprocess.Popen([
                args.llama_server, "-m", str(args.gguf), "-a", args.model,
                "-c", "12288", "-np", "1", "-t", "4", "--host", "127.0.0.1",
                "--port", "11434", "--no-webui",
            ])
        uvicorn.run("server.app:app", host=args.host, port=args.port)
    finally:
        if model is not None and model.poll() is None:
            model.terminate()
            try:
                model.wait(timeout=10)
            except subprocess.TimeoutExpired:
                model.kill()
                model.wait()


if __name__ == "__main__":
    main()
