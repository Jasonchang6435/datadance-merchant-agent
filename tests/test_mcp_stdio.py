import asyncio
import os
import sys
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

class MCPTests(unittest.TestCase):
    def test_stdio_tools_are_read_only(self):
        async def run():
            async with stdio_client(StdioServerParameters(command=sys.executable,args=["-m","merchant_mvp.mcp_stdio"],env={"PYTHONPATH":os.getenv("PYTHONPATH","")})) as (read,write):
                async with ClientSession(read,write) as session:
                    await session.initialize()
                    listing=await session.list_tools()
                    self.assertEqual({t.name for t in listing.tools},{"onboarding_checklist","diagnose_membership","sdk_evidence"})
                    response=await session.call_tool("sdk_evidence",{"version":"fixture-v1","question":"JsonRpcProvider"})
                    self.assertFalse(response.isError)
                    self.assertIn("fixture://sdk/v1/provider",str(response.content))
                    denied=await session.call_tool("broadcast",{})
                    self.assertTrue(denied.isError)
        asyncio.run(asyncio.wait_for(run(),timeout=18))
