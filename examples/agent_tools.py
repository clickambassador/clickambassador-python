"""The API as tools for an agent. Needs no token to list them; running one needs the token of its audience.

python examples/agent_tools.py
"""

import json

from clickambassador import ClickAmbassador, tools


def main() -> None:
    # Give a model only what the job needs: here, a creator finding campaigns, with nothing that moves money.
    definitions = tools.anthropic_tools(audience="creator", areas=["marketplace", "campaigns", "public"], allow_money_movement=False)
    print(f"{len(definitions)} tools, for example:")
    print(json.dumps(definitions[0], indent=2)[:600])
    # The same selection for OpenAI: tools.openai_tools(...) or tools.openai_responses_tools(...).

    # When the model answers with a tool call, run it. Public reads work without a token.
    with ClickAmbassador() as client:
        answer = tools.call_tool(client, "public_categories_list", {})
        print(f"public_categories_list returned {len(answer['data'])} categories")


if __name__ == "__main__":
    main()
