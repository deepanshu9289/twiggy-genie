import unittest
try:
    from builtins import ExceptionGroup
except ImportError:
    from exceptiongroup import ExceptionGroup
from app.agent_conversation_service import classify_failure
from app.agent_mcp_client import AgentMCPConnectionError

class TestFailureDiagnostics(unittest.TestCase):
    def test_nested_mcp_error(self):
        error=ExceptionGroup("outer",[ExceptionGroup("inner",[AgentMCPConnectionError("private detail")])])
        self.assertEqual(classify_failure(error),"MCP_EXECUTION_ERROR")

    def test_mixed_failure_remains_generic(self):
        self.assertEqual(classify_failure(ExceptionGroup("mixed",[AgentMCPConnectionError("private"),ValueError("private")])),"INTERNAL_ERROR")
