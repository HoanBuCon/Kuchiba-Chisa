"""Rebuild the Qdrant memory index from Postgres (MEM-011).

Usage: python scripts/rebuild_memory_index.py --all | --owner <subject key>
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

sys.path.append(os.getcwd())


async def _run(owner: str | None) -> int:
    from app.application.dependencies import container
    from app.application.usecases.rebuild_memory_index import RebuildMemoryIndexUseCase
    from app.infrastructure.database.engine import connect_database, disconnect_database

    await connect_database()
    try:
        use_case = RebuildMemoryIndexUseCase(
            container.memory_text_store, container.embedder, container.vector_store
        )
        return await use_case.execute(owner)
    finally:
        await disconnect_database()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--all", action="store_true", help="rebuild every owner")
    scope.add_argument("--owner", help="rebuild one memory subject key")
    args = parser.parse_args()
    count = asyncio.run(_run(None if args.all else args.owner))
    print(f"Rebuilt {count} memories")


if __name__ == "__main__":
    main()
