#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Small authenticated MCP client; enter credentials without shell-history exposure."""
import argparse
import asyncio
import getpass
import json
import os
import ssl
from pathlib import Path

import httpx2
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='https://audio.test/mcp')
    parser.add_argument('--ca', help='Trusted PEM certificate/CA for a local installation')
    parser.add_argument('--tool', choices=['get_current_user', 'list_transcriptions', 'get_transcription_status',
                                         'get_transcript', 'transcribe_audio'], default='get_current_user')
    parser.add_argument('--arguments-file', type=Path, help='JSON tool arguments; keep signed URLs private')
    args = parser.parse_args()
    if not args.url.startswith('https://'):
        parser.error('HTTPS is required.')
    token = os.environ.get('AUDIO_API_TOKEN') or getpass.getpass('Persönlicher API-Token: ')
    arguments = json.loads(args.arguments_file.read_text()) if args.arguments_file else {}
    context = ssl.create_default_context(cafile=args.ca)
    async with httpx2.AsyncClient(verify=context, headers={'Authorization': 'Bearer ' + token}, timeout=30) as http:
        async with Client(streamable_http_client(args.url, http_client=http)) as client:
            result = await client.call_tool(args.tool, arguments)
            if result.is_error:
                print('\n'.join(block.text for block in result.content if block.type == 'text'))
                raise SystemExit(1)
            print(json.dumps(result.structured_content, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    asyncio.run(main())
