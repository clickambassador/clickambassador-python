"""The asynchronous client, as a creator (ca_cre_... in CLICKAMBASSADOR_API_KEY). Reads only.

CLICKAMBASSADOR_API_KEY=ca_cre_... python examples/async_creator.py
"""

import asyncio

from clickambassador import AsyncClickAmbassador


async def main() -> None:
    async with AsyncClickAmbassador() as client:
        balance, publications = await asyncio.gather(client.creator.balance.get(), client.creator.publications.list(limit=50))
        print(f"{balance.available_cents} cents available")
        async for publication in publications:  # walks every page
            print(f"  {publication.status}: {publication.url}")


if __name__ == "__main__":
    asyncio.run(main())
