import asyncio
from app.db.connection import AsyncSessionLocal
from app.db.repositories import DocumentRepository

async def main():
    factory = AsyncSessionLocal()
    async with factory() as db:
        repo = DocumentRepository(db)
        docs = await repo.list_active(limit=10)
        print("Total docs:", len(docs))
        for d in docs:
            print(f"- {d.id} | {d.filename} | Status: {d.status} | Chunks: {d.total_chunks}")

asyncio.run(main())
