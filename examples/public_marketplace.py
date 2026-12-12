"""Browse the public marketplace. Needs no token and changes nothing.

python examples/public_marketplace.py
"""

from clickambassador import ClickAmbassador


def main() -> None:
    with ClickAmbassador() as client:
        categories = client.public.categories.list()
        print(f"{len(categories)} categories, {len(client.public.industries.list())} industries with an open campaign")

        print("Creator levels:")
        for level in client.public.levels.list().levels:
            print(f"  {level.label}: {level.summary}")

        print("Open campaigns:")
        for campaign in client.public.campaigns.list().data[:5]:
            print(f"  {campaign.name} by {campaign.org_name}: {campaign.headline.label}")

        print("Creators:")
        for creator in client.public.creators.list().data[:5]:
            print(f"  @{creator.username} ({creator.level.label})")


if __name__ == "__main__":
    main()
