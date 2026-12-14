
"""Fail-closed, read-only Google Sheets -> public JSON publisher.

Festivals stores master data.
Festival Editions stores annual event records.

Only manually approved editions are published.
Invalid approved rows stop the entire publication.
No date inference from prose.
"""

import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'festivals-data.json'

SHEET_ID = '1K4Z9_v0L7PBW6QSxLl912wODt4am1Z_43r7kZoaza6o'

FESTIVALS_RANGE = "'Festivals'!A1:K"
EDITIONS_RANGE = "'Festival Editions'!A1:U"

FESTIVAL_HEADERS = [
    'festival_id',
    'name_original',
    'name_zh',
    'name_en',
    'city',
    'province',
    'usual_months',
    'type',
    'categories',
    'official_url',
    'annual_rule'
]

EDITION_HEADERS = [
    'edition_id',
    'festival_id',
    'name_zh',
    'year',
    'source_url',
    'annual_date_status',
    'verification_notes',
    'annual_schedule',
    'last_checked',
    'review_status',
    'review_notes',
    'start_date',
    'end_date',
    'date_type',
    'weekly_rule',
    'seasonal_months',
    'key_events_zh',
    'key_events_en',
    'website_notes_zh',
    'website_notes_en',
    'date_scope'
]

KINDS = {
    'confirmed',
    'fixed',
    'estimated',
    'historical',
    'seasonal',
    'weeklyFri',
    'weeklyThu'
}

CATEGORIES = {
    '傳統與民俗',
    '花卉與季節',
    '美食',
    '文化與藝術',
    '地方特色慶典'
}


def clean_row(raw, width):
    return [
        str(x).strip() if x is not None else ''
        for x in (raw + [''] * width)[:width]
    ]


def date_value(value, label):
    if not value:
        return None

    if not re.fullmatch(r'20\d\d-\d\d-\d\d', value):
        raise ValueError(
            f'{label}: date must use YYYY-MM-DD'
        )

    return dt.date.fromisoformat(value)


def validate_url(value, label):
    if not value:
        return

    parsed = urlparse(value)

    if parsed.scheme != 'https' or not parsed.netloc:
        raise ValueError(
            f'{label}: URL must use https'
        )


def recurrence(value):
    if not value:
        return []

    result = []

    for part in value.split(';'):
        m = re.fullmatch(
            r'(MON|TUE|WED|THU|FRI|SAT|SUN)'
            r'(?:@((?:0[1-9]|1[0-2])'
            r'(?:-(?:0[1-9]|1[0-2]))?))?',
            part.strip()
        )

        if not m:
            raise ValueError(
                f'Invalid weekly rule: {part}'
            )

        months = None

        if m.group(2):
            a, _, b = m.group(2).partition('-')
            start, end = int(a), int(b or a)

            if end < start:
                raise ValueError(
                    'Weekly rule month range is reversed'
                )

            months = list(range(start, end + 1))

        result.append({
            'weekday': m.group(1),
            'months': months
        })

    return result


def validate_master(row, row_number):
    (
        ident,
        nl,
        zh,
        en,
        city,
        province,
        months,
        typ,
        cats_raw,
        url,
        annual_rule
    ) = row

    prefix = f'Festivals row {row_number} ({ident})'

    if not re.fullmatch(r'[FS]\d{2}-\d{2}', ident):
        raise ValueError(prefix + ': invalid festival ID')

    if not all([nl, zh, en, city, province, months]):
        raise ValueError(
            prefix + ': missing required name, location or months'
        )

    if typ not in {'festival', 'seasonal'}:
        raise ValueError(prefix + ': invalid festival type')

    cats = [
        c.strip()
        for c in cats_raw.replace('，', ',').split(',')
        if c.strip()
    ]

    if (
        not cats
        or len(cats) != len(set(cats))
        or any(c not in CATEGORIES for c in cats)
    ):
        raise ValueError(prefix + ': invalid categories')

    validate_url(url, prefix + ' official URL')

    return {
        'festivalId': ident,
        'nl': nl,
        'zh': zh,
        'en': en,
        'city': city,
        'province': province,
        'months': months,
        'type': typ,
        'cats': cats,
        'url': url,
        'annualRule': annual_rule
    }


def validate_edition(row, master, row_number):
    (
        edition_id,
        festival_id,
        display_name_zh,
        year_raw,
        source_url,
        annual_date_status,
        verification_notes,
        annual_schedule,
        last_checked,
        review_status,
        review_notes,
        start_raw,
        end_raw,
        kind,
        weekly_raw,
        season_raw,
        highlight_zh,
        highlight_en,
        note_zh,
        note_en,
        date_scope
    ) = row

    prefix = (
        f'Festival Editions row {row_number} '
        f'({edition_id})'
    )

    if not re.fullmatch(r'20\d{2}', year_raw):
        raise ValueError(prefix + ': invalid year')

    year = int(year_raw)

    if edition_id != f'{festival_id}-{year}':
        raise ValueError(prefix + ': invalid edition ID')

    if display_name_zh and display_name_zh != master['zh']:
        raise ValueError(
            prefix + ': Chinese name does not match master data'
        )

    if kind not in KINDS:
        raise ValueError(prefix + ': invalid date kind')

    if not all([note_zh, note_en]):
        raise ValueError(
            prefix + ': missing bilingual website notes'
        )

    validate_url(source_url, prefix + ' source URL')

    start = date_value(start_raw, prefix + ' start')
    end = date_value(end_raw, prefix + ' end')

    if bool(start) != bool(end):
        raise ValueError(prefix + ': incomplete date range')

    if start and end < start:
        raise ValueError(prefix + ': reversed date range')

    if start and start.year != year:
        raise ValueError(
            prefix + ': start date does not match edition year'
        )

    if kind != 'seasonal' and not start:
        raise ValueError(
            prefix + ': dates required for nonseasonal events'
        )

    if kind == 'seasonal' and not season_raw:
        raise ValueError(
            prefix + ': seasonal months required'
        )

    if kind != 'seasonal' and season_raw:
        raise ValueError(
            prefix + ': seasonal months only valid for seasonal events'
        )

    season_months = []

    if season_raw:
        for part in season_raw.split(','):
            part = part.strip()

            if not re.fullmatch(r'(?:[1-9]|1[0-2])', part):
                raise ValueError(
                    prefix + ': invalid seasonal month'
                )

            season_months.append(int(part))

        if len(season_months) != len(set(season_months)):
            raise ValueError(
                prefix + ': duplicate seasonal month'
            )

    weekly = recurrence(weekly_raw)

    if kind in {'weeklyFri', 'weeklyThu'} and not weekly:
        raise ValueError(prefix + ': missing weekly rule')

    if kind not in {'weeklyFri', 'weeklyThu'} and weekly:
        raise ValueError(
            prefix + ': weekly rule on nonweekly event'
        )

    if bool(highlight_zh) != bool(highlight_en):
        raise ValueError(prefix + ': highlight must be bilingual')

    return {
        'id': edition_id,
        'festivalId': festival_id,
        'year': year,
        'nl': master['nl'],
        'zh': master['zh'],
        'en': master['en'],
        'city': master['city'],
        'province': master['province'],
        'months': master['months'],
        'type': master['type'],
        'start': start.isoformat() if start else '',
        'end': end.isoformat() if end else '',
        'kind': kind,
        'cats': master['cats'],
        'url': master['url'],
        'sourceUrl': source_url,
        'annualRule': master['annualRule'],
        'dateScope': date_scope,
        'note': note_zh,
        'noteEn': note_en,
        'highlight': highlight_zh,
        'highlightEn': highlight_en,
        'weeklyRules': weekly,
        'seasonMonths': season_months
    }


def convert(festival_values, edition_values):
    if (
        not festival_values
        or festival_values[0] != FESTIVAL_HEADERS
    ):
        raise ValueError(
            'Unexpected Festivals headers; refusing to publish'
        )

    if (
        not edition_values
        or edition_values[0] != EDITION_HEADERS
    ):
        raise ValueError(
            'Unexpected Festival Editions headers; refusing to publish'
        )

    masters = {}

    for n, raw in enumerate(festival_values[1:], start=2):
        row = clean_row(raw, len(FESTIVAL_HEADERS))

        if not any(row):
            continue

        master = validate_master(row, n)
        ident = master['festivalId']

        if ident in masters:
            raise ValueError(
                f'Duplicate festival ID: {ident}'
            )

        masters[ident] = master

    if not masters:
        raise ValueError('No festival master records found')

    output = []
    seen = set()
    errors = []

    for n, raw in enumerate(edition_values[1:], start=2):
        row = clean_row(raw, len(EDITION_HEADERS))

        if not any(row):
            continue

        # Only publish manually approved editions.
        if row[9] != '已確認':
            continue

        try:
            edition_id = row[0]
            festival_id = row[1]

            if edition_id in seen:
                raise ValueError(
                    f'Duplicate edition ID: {edition_id}'
                )

            if festival_id not in masters:
                raise ValueError(
                    f'Unknown festival ID: {festival_id}'
                )

            item = validate_edition(
                row,
                masters[festival_id],
                n
            )

            seen.add(edition_id)
            output.append(item)

        except (ValueError, TypeError) as exc:
            errors.append(f'Edition row {n}: {exc}')

    if errors:
        raise ValueError(
            'Validation failed; no files changed:\n'
            + '\n'.join(errors)
        )

    if not output:
        raise ValueError(
            'No approved editions; refusing to overwrite'
        )

    print(f'Loaded {len(masters)} festival master records')

    return sorted(
        output,
        key=lambda item: (
            item['year'],
            item['festivalId']
        )
    )


def fetch_rows():
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession

    secret = os.environ.get(
        'GOOGLE_SERVICE_ACCOUNT_JSON'
    )

    if not secret:
        raise RuntimeError(
            'GOOGLE_SERVICE_ACCOUNT_JSON secret is missing'
        )

    info = json.loads(secret)

    credentials = (
        service_account.Credentials.from_service_account_info(
            info,
            scopes=[
                'https://www.googleapis.com/auth/spreadsheets.readonly'
            ]
        )
    )

    url = (
        'https://sheets.googleapis.com/v4/spreadsheets/'
        + SHEET_ID
        + '/values:batchGet'
    )

    params = [
        ('ranges', FESTIVALS_RANGE),
        ('ranges', EDITIONS_RANGE),
        ('valueRenderOption', 'FORMATTED_VALUE')
    ]

    with AuthorizedSession(credentials) as session:
        response = session.get(
            url,
            params=params,
            timeout=30
        )

        response.raise_for_status()
        ranges = response.json().get('valueRanges', [])

    if len(ranges) != 2:
        raise RuntimeError(
            'Expected two Google Sheets ranges'
        )

    return (
        ranges[0].get('values', []),
        ranges[1].get('values', [])
    )


def main():
    festival_rows, edition_rows = fetch_rows()

    items = convert(festival_rows, edition_rows)

    encoded = json.dumps(
        items,
        ensure_ascii=False,
        indent=2
    ) + '\n'

    # Atomic replacement only after validation succeeds.
    temporary = OUTPUT.with_suffix('.json.tmp')

    temporary.write_text(
        encoded,
        encoding='utf-8'
    )

    temporary.replace(OUTPUT)

    print(f'Published {len(items)} approved editions')

    years = {}

    for item in items:
        year = item['year']
        years[year] = years.get(year, 0) + 1

    for year, count in sorted(years.items()):
        print(f'  {year}: {count} editions')


if __name__ == '__main__':
    try:
        main()

    except Exception as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
