"""Shared helpers: LLM factory (later also MCP client, classification rules, pricing)."""
import os

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = os.getenv("ORGANIZER_MODEL", "openai/gpt-4o-mini")  # final choice in milestone 3


def get_llm(fake_responses: list[str]):
    """Return a chat model. Called inside nodes only, never at import time.

    FAKE_LLM=1 returns a fake model that answers with `fake_responses` in order,
    so the graph can run without an API key or network.
    """
    if os.getenv("FAKE_LLM") == "1":
        from langchain_core.language_models.fake_chat_models import FakeListChatModel
        return FakeListChatModel(responses=fake_responses)

    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=os.environ["OPENROUTER_API_KEY"],
        stream_usage=True,
    )
