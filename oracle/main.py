"""ORACLE CLI entry point."""
import asyncio
import json
import logging
import sys
import click
from .core.orchestrator import OracleOrchestrator
from .core.config import OracleConfig


def setup_logging(level: str):
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


@click.group()
def cli():
    """ORACLE — AI-powered market intelligence agent."""
    pass


@cli.command()
@click.option("--asset", "-a", default="ETH", help="Asset to analyze (BTC, ETH, SOL...)")
@click.option("--timeframe", "-t", default="4h", help="Analysis timeframe")
@click.option("--output", "-o", type=click.Choice(["json", "markdown", "summary"]), default="summary")
@click.option("--log-level", default="INFO")
def analyze(asset: str, timeframe: str, output: str, log_level: str):
    """Run full analysis pipeline for an asset."""
    setup_logging(log_level)
    config = OracleConfig.from_env()
    orchestrator = OracleOrchestrator(config)

    async def run():
        trace = await orchestrator.run(asset)
        if output == "json":
            click.echo(trace.model_dump_json(indent=2))
        elif output == "markdown":
            click.echo(trace.to_markdown())
        else:
            sig = trace.final_signal
            if sig:
                click.echo(f"\n{'='*50}")
                click.echo(f"  ORACLE Signal: {sig.signal} {sig.asset}")
                click.echo(f"  Confidence: {sig.confidence:.0f}% | Risk: {sig.risk_level}")
                if sig.entry_target:
                    click.echo(f"  Entry: ${sig.entry_target:,.2f} | Target: ${sig.exit_target:,.2f} | Stop: ${sig.stop_loss:,.2f}")
                click.echo(f"  {sig.reasoning_summary[:200]}")
                click.echo(f"  Trace ID: {sig.trace_id}")
                click.echo(f"{'='*50}\n")

    asyncio.run(run())


@cli.command()
@click.option("--host", default="0.0.0.0")
@click.option("--port", default=8000)
def serve(host: str, port: int):
    """Start the ORACLE API server."""
    import uvicorn
    from .api.server import app
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    cli()
