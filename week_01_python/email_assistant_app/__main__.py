import argparse

from .app import run

parser = argparse.ArgumentParser(description="Email Assistant")
parser.add_argument("--provider", choices=("ollama", "gemini"))
arguments = parser.parse_args()

raise SystemExit(run(provider=arguments.provider))
