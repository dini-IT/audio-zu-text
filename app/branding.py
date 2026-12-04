# SPDX-License-Identifier: AGPL-3.0-only
"""Operator branding without remote images, inline CSS, or arbitrary file routes."""
import os
import re
from dataclasses import dataclass
from pathlib import Path

from flask import Blueprint, Response, abort, current_app

bp = Blueprint('branding', __name__, url_prefix='/branding')


@dataclass(frozen=True)
class Branding:
    name: str = 'Audio-zu-Text'
    tagline: str = ''
    primary_color: str = '#1f2937'
    accent_color: str = '#2563eb'
    logo: str = ''
    directory: Path = Path('/branding')

    def __post_init__(self):
        for name, limit in [('name', 80), ('tagline', 140)]:
            value = getattr(self, name)
            if len(value) > limit or any(ord(c) < 32 for c in value) or (name == 'name' and not value.strip()):
                raise ValueError(f'BRAND_{name.upper()} muss lesbarer Text mit höchstens {limit} Zeichen sein.')
        for name in ('primary_color', 'accent_color'):
            if not re.fullmatch(r'#[0-9a-fA-F]{6}', getattr(self, name)):
                raise ValueError(f'BRAND_{name.upper()} muss ein Hex-Farbwert wie #1f2937 sein.')
        if self.logo and not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}\.(?:png|jpe?g|webp)', self.logo, re.I):
            raise ValueError('BRAND_LOGO muss ein einfacher PNG-, JPEG- oder WebP-Dateiname sein.')

    @classmethod
    def from_env(cls):
        return cls(**{field: os.environ.get('BRAND_' + field.upper(), getattr(cls, field))
                      for field in ('name', 'tagline', 'primary_color', 'accent_color', 'logo')})

    def load_logo(self):
        if not self.logo:
            return None
        root = self.directory.resolve()
        path = (root / self.logo).resolve()
        if path.parent != root:
            raise ValueError('Das Logo muss im Branding-Verzeichnis liegen.')
        # Bound memory use even if a configured file is replaced during startup.
        with path.open('rb') as file:
            data = file.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            raise ValueError('Das Logo darf höchstens 2 MiB gross sein.')
        if data.startswith(b'\x89PNG\r\n\x1a\n'):
            mime = 'image/png'
        elif data.startswith(b'\xff\xd8\xff'):
            mime = 'image/jpeg'
        elif data.startswith(b'RIFF') and data[8:12] == b'WEBP':
            mime = 'image/webp'
        else:
            raise ValueError('Das Logo muss eine PNG-, JPEG- oder WebP-Datei sein; SVG/HTML sind nicht erlaubt.')
        return data, mime


@bp.get('/logo')
def logo():
    value = current_app.extensions['brand_logo']
    if value is None:
        abort(404)
    return Response(value[0], mimetype=value[1])


@bp.get('/theme.css')
def theme():
    brand = current_app.extensions['settings'].branding
    return Response(':root { --navy: ' + brand.primary_color + '; --brand: ' + brand.accent_color
                    + '; --brand-soft: color-mix(in srgb, ' + brand.accent_color + ' 8%, white); }',
                    mimetype='text/css')
