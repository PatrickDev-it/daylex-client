"""The model knows one conversation: beta testers saw it cite facts "from earlier chats" it never received."""

from paperagent_server.agent.context import SESSION_SCOPE, SYSTEM_PROMPT


def test_the_prompt_confines_the_model_to_this_conversation():
    assert SESSION_SCOPE in SYSTEM_PROMPT
    assert "QUESTA conversazione" in SESSION_SCOPE
    assert "altre conversazioni" in SESSION_SCOPE


def test_the_rule_is_in_the_shared_static_prefix():
    # Static and byte-identical for every lawyer, so the prompt cache stays shared (see the context module).
    assert "{" not in SESSION_SCOPE and "}" not in SESSION_SCOPE
