"""Local fixture MCP; never bind a network listener or expose approval operations."""
from mcp.server.fastmcp import FastMCP

from .agent import Inputs, ask

server = FastMCP("DataDance Merchant Fixture")

@server.tool()
def onboarding_checklist(version: str) -> dict:
    """Get the fixture SDK checklist for an exact version."""
    return ask(Inputs(task="onboarding",version=version))

@server.tool()
def diagnose_membership(chain_id: int, tx_hash: str, scenario: str="behind") -> dict:
    """Inspect a Membership transaction using only synthetic evidence."""
    return ask(Inputs(task="diagnose",chain_id=chain_id,tx_hash=tx_hash,scenario=scenario))

@server.tool()
def sdk_evidence(version: str, question: str) -> dict:
    """Return version-scoped evidence from the fixture knowledge base."""
    return ask(Inputs(task="knowledge",version=version,question=question))

if __name__ == "__main__":
    server.run(transport="stdio")
