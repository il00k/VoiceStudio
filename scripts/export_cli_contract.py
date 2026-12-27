"""Export the CLI request contract from the backend's OpenAPI schema.

Run when backend request contracts change:

    uv run python scripts/export_cli_contract.py
"""
import functools
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'cli'))
from voicestudio_cli.registry import COMMANDS


@functools.cache
def openapi_schema() -> dict:
    sys.path.insert(0, str(ROOT / 'backend'))
    import main  # noqa: PLC0415 — backend import needs the sys.path above

    main._phase_a_build()
    main._phase_a_finalize()
    main.app.openapi_schema = None
    return main.app.openapi()


def build_contract():
    schema = openapi_schema()
    result = {}
    def shape(path):
        return re.sub(r'\{[^}]+\}', '{}', path)
    for command in COMMANDS:
        if command.route.startswith('/audio/') and command.name == 'history download':
            continue  # Starlette's static mount is intentionally absent from OpenAPI.
        if command.route == '/openapi.json':
            continue
        path = next(p for p in schema['paths'] if shape(p) == shape(command.route))
        operation = schema['paths'][path][command.method.lower()]
        request = operation.get('requestBody', {})
        content = request.get('content', {})
        encoding = next(iter(content), '')
        body = content.get(encoding, {}).get('schema', {})
        # An optional body (`Optional[Model] = None`) is `anyOf: [$ref, null]`;
        # its fields still bind whenever a body is sent.
        body = next((option for option in body.get('anyOf', []) if '$ref' in option), body)
        if '$ref' in body:
            body = schema['components']['schemas'][body['$ref'].rsplit('/', 1)[-1]]
        result[command.name] = {
            'encoding': encoding,
            'body_required': bool(request.get('required')),
            'required': body.get('required', []),
            'fields': list(body.get('properties', {})),
            'query': [p['name'] for p in operation.get('parameters', []) if p['in'] == 'query'],
            'required_query': [p['name'] for p in operation.get('parameters', [])
                               if p['in'] == 'query' and p.get('required')],
        }
    return result


if __name__ == '__main__':
    target = ROOT / 'cli/voicestudio_cli/contracts.json'
    target.write_text(json.dumps(build_contract(), indent=2, sort_keys=True) + '\n', encoding='utf-8')
