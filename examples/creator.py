"""Act as a creator: a personal token (ca_cre_...) in CLICKAMBASSADOR_API_KEY.

    CLICKAMBASSADOR_API_KEY=ca_cre_... python examples/creator.py

Reads the creator's balance and campaigns, searches the marketplace, and checks with a dry run whether the best
paying clipping campaign could be joined. Changes nothing.
"""

from clickambassador import APIError, ClickAmbassador


def main() -> None:
    with ClickAmbassador() as client:
        me = client.me.get()
        assert me.creator is not None, "This example needs a personal creator token (ca_cre_...)"
        balance = client.creator.balance.get()
        print(f"@{me.creator.username}: {balance.available_cents} cents available, {balance.pending_cents} pending")

        for mine in client.creator.campaigns.list(limit=10).data:
            print(f"  {mine.group}: {mine.campaign.name} ({mine.participation.status})")

        found = client.marketplace.campaigns.search(type="clipping", sort="highest_cpm", available_only=True, limit=5)
        for campaign in found.data:
            print(f"  open: {campaign.name}")
        if found.data:
            try:
                client.creator.campaigns.join(found.data[0].id, dry_run=True)  # validates only
                print(f"Could join {found.data[0].name}")
            except APIError as error:
                print(f"Cannot join {found.data[0].name}: {error.code}: {error.message}")


if __name__ == "__main__":
    main()
