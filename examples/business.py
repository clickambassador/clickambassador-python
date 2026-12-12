"""Act as a business: an organization token (ca_org_...) in CLICKAMBASSADOR_API_KEY.

    CLICKAMBASSADOR_API_KEY=ca_org_... python examples/business.py

Creates a draft campaign (nothing is visible to creators and no money moves), checks with a dry run whether it
could be published, then archives the draft.
"""

from clickambassador import ClickAmbassador, InvalidRequestError


def main() -> None:
    with ClickAmbassador() as client:
        me = client.me.get()
        assert me.organization is not None, "This example needs an organization token (ca_org_...)"
        print(f"Acting in {me.organization.name} as {me.organization.role}; scopes: {', '.join(me.scopes)}")

        for campaign in client.campaigns.list(status="active"):  # walks every page
            print(f"  active: {campaign.name}")

        draft = client.campaigns.create(
            name="SDK example (draft)",
            type="clipping",
            budget_cents=50_000,  # money is always integer cents
            currency="USD",
            platforms=["tiktok", "youtube"],
        )
        print(f"Created draft {draft.id}")
        try:
            client.campaigns.publish(draft.id, dry_run=True)  # validates only
            print("The draft could be published")
        except InvalidRequestError as error:
            print(f"Not ready to publish: {error.message}")
            for detail in error.details:
                print(f"  {detail.path}: {detail.message}")
        finally:
            client.campaigns.archive(draft.id)
            print("Archived the draft")


if __name__ == "__main__":
    main()
