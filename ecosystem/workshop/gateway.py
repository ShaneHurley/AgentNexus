"""Forward localhost traffic to the isolated workshop. No data or credentials mounted."""
import asyncio


async def pump(reader, writer):
    while chunk := await reader.read(65536):
        writer.write(chunk)
        await writer.drain()
    writer.write_eof()


async def relay(reader, writer):
    remote = None
    try:
        source, remote = await asyncio.open_connection("workshop", 8765)
        await asyncio.wait_for(asyncio.gather(pump(reader, remote), pump(source, writer)), 15)
    except (OSError, TimeoutError):
        pass
    finally:
        writer.close()
        if remote:
            remote.close()


async def main():
    async with await asyncio.start_server(relay, "0.0.0.0", 8765) as server:
        await server.serve_forever()


asyncio.run(main())
