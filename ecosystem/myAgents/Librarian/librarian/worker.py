"""Owner-created, single assignment, private pipe. No filesystem or MCP tools."""
import time

from . import broker, contracts


def session(ws, project, *, ttl, ledger_store=None, **selection):
    """Only the owner opens the process. Possession of its pipe grants the selection."""
    bs = broker.BrokerSession(
        ws, project, ttl=ttl, ledger_store=ledger_store, clock=time.monotonic, **selection
    )
    return bs.handle_request


def serve(ws, project, **options):
    def _parse(line: bytes):
        parsed = broker.parse_broker_request(line)
        contracts.parse_json_strict(line)
        return parsed
    broker.serve_broker(ws, project, parser=_parse, **options)
